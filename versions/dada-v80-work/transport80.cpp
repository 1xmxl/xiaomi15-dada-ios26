#include "NativeAdrenoABI.h"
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
struct rw_bo {
   uint32_t handle;
   uint64_t iova, size;
   char metadata[NativeAdrenoAbiMetadataBytes];
   uint32_t metadata_bytes;
   bool surface;                            /* an IOSurface's import (selector 0x7e), not a GEM_NEW buffer */
   bool host;                               /* the caller's own pages (RW_HOST): named in every submission, for the kernel's cache pushes */
   uint32_t refs;                           /* the backend's BOs on this kernel handle: RedwoodGPU gives a surface this client
                                             * has imported already the same handle again, and one GEM_CLOSE ends it for all */
};

static struct {
   pthread_mutex_t lock;
   struct rw_bo *bos;                       /* by handle */
   uint32_t capacity;
   struct { uint32_t id; uint64_t base, bytes; } surfaces[256];
   unsigned surface_next;
   uint32_t queue;                          /* the msm submit queue (0: the default one) */
   uint32_t hosts[512];                     /* the live RW_HOST handles */
   unsigned host_count;
   /*
    * dada: the live IOSurface imports, also named in every submission. RedwoodGPU marks a surface "drawn" by the last
    * submission that names it, and the display's driver waits for that one before it copies the surface to the panel
    * (MiniIOSurfaceDrawn). Only the command buffers were named, so no surface was ever "drawn": the window server's
    * frames went to the panel while the GPU was still drawing them -- the wallpaper drawn and the interface not yet, or
    * the top of a frame new and the bottom old (dada g2k37s/g2k38s recordings: the flicker and tearing of every swipe).
    */
   uint32_t surfs[256];
   unsigned surf_count;
} rw = { .lock = PTHREAD_MUTEX_INITIALIZER };

static struct rw_bo *
rw_bo_slot(uint32_t handle, bool grow)
{
   if (handle >= rw.capacity) {
      if (!grow)
         return NULL;
      uint32_t capacity = MAX2(rw.capacity * 2, MAX2(handle + 1, 1024u));
      struct rw_bo *bos = (struct rw_bo *)realloc(rw.bos, capacity * sizeof(*bos));
      if (!bos)
         return NULL;
      memset(bos + rw.capacity, 0, (capacity - rw.capacity) * sizeof(*bos));
      rw.bos = bos;
      rw.capacity = capacity;
   }
   return &rw.bos[handle];
}

static uint64_t
rw_bo_iova(uint64_t handle)
{
   pthread_mutex_lock(&rw.lock);
   struct rw_bo *b = rw_bo_slot((uint32_t)handle, false);
   uint64_t iova = b && b->handle ? b->iova : 0;
   pthread_mutex_unlock(&rw.lock);
   return iova;
}

struct drm_msm_gem_submit_cmd {
	uint32_t type, submit_idx, submit_offset, size, pad, nr_relocs;
	uint64_t relocs;
};
struct drm_msm_gem_submit_bo {
	uint32_t flags, handle;
	uint64_t presumed;
};

struct Output {drm_msm_gem_submit_bo bos[896];drm_msm_gem_submit_cmd cmds[128];};
__attribute__((noinline)) int base(const NativeAdrenoAbiSubmit*s, Output &out){auto *bos=out.bos;auto*cmds=out.cmds;
      unsigned nbos = 0;
      for (unsigned i = 0; i < s->buffer_count; i++) {
         const NativeAdrenoAbiSubmitBuffer *b = &s->buffers[i];
         uint64_t base = rw_bo_iova(b->handle);
         if (!base || b->iova < base)
            return kIOReturnBadArgument;
         unsigned at = 0;
         while (at < nbos && bos[at].handle != (uint32_t)b->handle)
            at++;
         if (at == nbos)
            bos[nbos++] = (struct drm_msm_gem_submit_bo){.flags = MSM_SUBMIT_BO_READ, .handle = (uint32_t)b->handle, .presumed = base};
         cmds[i] = (struct drm_msm_gem_submit_cmd){.type = MSM_SUBMIT_CMD_BUF, .submit_idx = at,
                                                   .submit_offset = (uint32_t)(b->iova - base), .size = (uint32_t)b->bytes};
      }
      /* the caller's own pages (RW_HOST) in every submission: the kernel pushes them out of the cache for the GPU to read */
      pthread_mutex_lock(&rw.lock);
      for (unsigned h = 0; h < rw.host_count; h++) {
         unsigned at = 0;
         while (at < nbos && bos[at].handle != rw.hosts[h])
            at++;
         if (at == nbos) {
            struct rw_bo *hb = rw_bo_slot(rw.hosts[h], false);
            bos[nbos++] = (struct drm_msm_gem_submit_bo){.flags = MSM_SUBMIT_BO_READ, .handle = rw.hosts[h],
                                                         .presumed = hb ? hb->iova : 0};
         }
      }
      for (unsigned h = 0; h < rw.surf_count; h++) {
         unsigned at = 0;
         while (at < nbos && bos[at].handle != rw.surfs[h])
            at++;
         if (at == nbos) {
            struct rw_bo *sb = rw_bo_slot(rw.surfs[h], false);
            /* (0x8000, RedwoodGPU's GPU_SUBMIT_BO_TRACK: named for the "drawn" mark only, no cache push -- the plugin pushes
             * the surfaces a command uses itself, and a push of every surface of the process at every submission would cost) */
            bos[nbos++] = (struct drm_msm_gem_submit_bo){.flags = MSM_SUBMIT_BO_READ | MSM_SUBMIT_BO_WRITE | 0x8000, .handle = rw.surfs[h],
                                                         .presumed = sb ? sb->iova : 0};
         }
      }
      pthread_mutex_unlock(&rw.lock);
return nbos;}
__attribute__((noinline)) int nextver(const NativeAdrenoAbiSubmit*s, Output &out){auto *bos=out.bos;auto*cmds=out.cmds;
      unsigned nbos = 0;
      /* One coherent snapshot. Hold rw.lock only while reading the BO
       * table and constructing descriptors. Drop it before any wait or IPC.
       * The kernel accepts 1..8192. Unknown ranges fall back to a scan. */
      uint64_t present[128];
      pthread_mutex_lock(&rw.lock);
      const bool mask = s->buffer_count + rw.host_count + rw.surf_count >= 12;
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
return nbos;}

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
