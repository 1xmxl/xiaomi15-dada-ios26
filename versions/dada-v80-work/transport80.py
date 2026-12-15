from pathlib import Path
import subprocess,difflib,hashlib
w=Path(__file__).resolve().parent
original=(w/'tu_knl_darwin_redwood.h').read_text()
def part(s,a,b):
 p=s.index(a);return s[p:s.index(b,p)]
a=original.index('      unsigned nbos = 0;')
b=original.index('      if (s->wait_fence)',a)
candidate=r'''      unsigned nbos = 0;
      /* One coherent snapshot. Hold rw.lock only while reading the BO
       * table and constructing descriptors. Drop it before any wait or IPC.
       * The kernel accepts 1..8192. Unknown ranges fall back to a scan. */
      uint64_t present[128];
      const bool indexed = s->buffer_count >= 12;
      pthread_mutex_lock(&rw.lock);
      const bool mask = indexed || s->buffer_count + rw.host_count + rw.surf_count >= 12;
      if (mask) memset(present, 0, sizeof(present));
      auto already = [&](uint32_t handle) {
         const uint32_t n = handle - 1u;
         if (mask && n < 8192u) {
            uint64_t &word = present[n >> 6];
            uint64_t bit = 1ull << (n & 63u);
            if (word & bit) return true;
            word |= bit;
            return false;
         }
         for (unsigned i = 0; i < nbos; ++i)
            if (bos[i].handle == handle) return true;
         return false;
      };
      for (unsigned i = 0; i < s->buffer_count; ++i) {
         const NativeAdrenoAbiSubmitBuffer *b = &s->buffers[i];
         const uint32_t handle = (uint32_t)b->handle;
         const struct rw_bo *slot = rw_bo_slot(handle, false);
         const uint64_t base = slot && slot->handle ? slot->iova : 0;
         if (!base || b->iova < base) {
            pthread_mutex_unlock(&rw.lock);
            return kIOReturnBadArgument;
         }
         unsigned at = nbos;
         if (!mask || already(handle)) {
            at = 0;
            while (at < nbos && bos[at].handle != handle) ++at;
         }
         if (at == nbos)
            bos[nbos++] = (struct drm_msm_gem_submit_bo){.flags = MSM_SUBMIT_BO_READ, .handle = handle, .presumed = base};
         cmds[i] = (struct drm_msm_gem_submit_cmd){.type = MSM_SUBMIT_CMD_BUF, .submit_idx = at,
                        .submit_offset = (uint32_t)(b->iova - base), .size = (uint32_t)b->bytes};
      }
      auto append = [&](uint32_t handle, uint32_t flags) {
         if (already(handle)) return;
         const struct rw_bo *slot = rw_bo_slot(handle, false);
         bos[nbos++] = (struct drm_msm_gem_submit_bo){.flags = flags, .handle = handle, .presumed = slot ? slot->iova : 0};
      };
      for (unsigned i = 0; i < rw.host_count; ++i)
         append(rw.hosts[i], MSM_SUBMIT_BO_READ);
      /* Retain every live display import and its original tracking bits. */
      for (unsigned i = 0; i < rw.surf_count; ++i)
         append(rw.surfs[i], MSM_SUBMIT_BO_READ | MSM_SUBMIT_BO_WRITE | 0x8000);
      pthread_mutex_unlock(&rw.lock);
'''
candidate=candidate.replace('      const bool indexed = s->buffer_count >= 12;\n','').replace('indexed || s->','s->')
mod=(original[:a]+candidate+original[b:]).replace('uint64_t started = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);','uint64_t started = method == NativeAdrenoMethodWaitFence ? 0 : clock_gettime_nsec_np(CLOCK_UPTIME_RAW);')
assert mod.count('method == NativeAdrenoMethodWaitFence ? 0')==1
(w/'transport80-candidate.diff').write_text(''.join(difflib.unified_diff(original.splitlines(True),mod.splitlines(True),'a/src/freedreno/vulkan/tu_knl_darwin_redwood.h','b/src/freedreno/vulkan/tu_knl_darwin_redwood.h')))
(w/'transport80-candidate.h').write_text(mod)
t=r'''#include "NativeAdrenoABI.h"
#include <cassert>
#include <cstring>
#include <cstdlib>
#include <random>
#include <cstdio>
#include <chrono>
#include <algorithm>
#include <pthread.h>
#define MSM_SUBMIT_BO_READ 1u
#define MSM_SUBMIT_BO_WRITE 2u
#define MSM_SUBMIT_CMD_BUF 1u
#define kIOReturnBadArgument -1
#define MAX2(a,b) std::max(a,b)
#define ARRAY_SIZE(x) (sizeof(x)/sizeof(*(x)))
static_assert(NativeAdrenoAbiMaxBuffers==128);
''' +part(original,'struct rw_bo {','static kern_return_t\nrw_raw(')+part(original,'static struct rw_bo *\nrw_bo_slot','/* A buffer the kernel made')+part((w/'RedwoodGPU.cpp').read_text(),'struct msm_gem_submit_cmd {','struct msm_gem_submit {').replace('msm_gem','drm_msm_gem')+r'''
struct Output {drm_msm_gem_submit_bo bos[896];drm_msm_gem_submit_cmd cmds[128];};
'''
for k,s in [('base',original[a:b]),('nextver',candidate)]:
 t+='__attribute__((noinline)) int '+k+'(const NativeAdrenoAbiSubmit*s, Output &out){auto *bos=out.bos;auto*cmds=out.cmds;\n'+s+'return nbos;}\n'
t+=r'''
using namespace std::chrono;
static std::mt19937 rng(80);
static NativeAdrenoAbiSubmit s;
static Output a,b;
static void prep(unsigned n,unsigned hosts,unsigned surfaces,bool randomize){
 rw.host_count=hosts;rw.surf_count=surfaces;s.buffer_count=n;
 auto handle=[&](unsigned x)->unsigned{
  if(!randomize)return x;
  switch(rng()%9){case 0:return 8192;case 1:return 8193;case 2:return 1;default:return 1+rng()%8192;}
 };
 for(unsigned i=0;i<n;i++){
  unsigned h=handle(1+i);
  s.buffers[i]={h,rw.bos[h].iova+4*i,8u*i+4};
 }
 for(unsigned i=0;i<hosts;i++)rw.hosts[i]=handle(n+1+i);
 for(unsigned i=0;i<surfaces;i++)rw.surfs[i]=handle(n+hosts+1+i);
}
static void compare(){
 int prev=base(&s,a),now=nextver(&s,b);
 assert(prev==now);if(prev>=0){
 assert(!memcmp(a.bos,b.bos,prev*sizeof(*a.bos)));
 assert(!memcmp(a.cmds,b.cmds,s.buffer_count*sizeof(*a.cmds)));
 }
 assert(pthread_mutex_trylock(&rw.lock)==0);pthread_mutex_unlock(&rw.lock);
}
int main(){
 assert(rw_bo_slot(8193,true));for(unsigned i=1;i<=8193;i++){rw.bos[i].handle=i;rw.bos[i].iova=(uint64_t)i<<20;}
 for(unsigned i=0;i<25000;i++){
  prep(1+rng()%128,rng()%513,rng()%257,i%3!=1);
  if(i%17==0)s.buffers[rng()%s.buffer_count].iova=1;
  if(i%31==0)s.buffers[rng()%s.buffer_count].handle=0;
  if(i%37==0)s.buffers[rng()%s.buffer_count].handle=1000000;
  compare();
 }
 prep(128,512,256,false);compare();assert(base(&s,a)==896);
 puts("25001 submit lists match handles, flags, order, offsets and command indices including host/surface duplicates, 8192 boundary, malformed and full lists");
 for(unsigned n:{1,3,6,11,12,16,32,64,88,128,256,896}){
  unsigned cmds=std::min(n,3u);if(n==896)cmds=128;
  unsigned hosts=std::min(512u,(n-cmds)/2);if(n==896)hosts=512;
  prep(cmds,hosts,n-cmds-hosts,false);compare();
  int repeat=std::max(100,120000/(int)n);unsigned check=0;double ns[2][9]={};
  for(unsigned k=0;k<9;k++)for(unsigned j=0;j<2;j++){
   unsigned who=(k+j)%2;auto f=who?nextver:base;auto start=steady_clock::now();
   for(int z=0;z<repeat;z++){check+=f(&s,a);check+=a.bos[z%n].handle;}
   ns[who][k]=duration<double,std::nano>(steady_clock::now()-start).count()/repeat;
  }
  for(auto &vec:ns)std::sort(vec,vec+9);
  printf("host only total %u cmd %u old %.1f ns new %.1f ns guard %u\n",n,cmds,ns[0][4],ns[1][4],check);
 }
 free(rw.bos);
}
'''
(w/'transport80.cpp').write_text(t)
for flags in (['-no-pie','-fsanitize=address,undefined','-fno-sanitize-recover=all'],[]):
 subprocess.run(['g++' if flags else 'clang++-21','-std=c++20','-O3','-pthread',*flags,'transport80.cpp','-o','transport80'],check=True)
 subprocess.run(['./transport80'],check=True)