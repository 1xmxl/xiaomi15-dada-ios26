from pathlib import Path
import subprocess
w=Path(__file__).resolve().parent
r=(w/'RedwoodGPU.cpp').read_text().split('RedwoodGPUUserClient::submit(')[1]
h=(w/'hakios_cpu_idle.c').read_text()
c=(w/'hakios_dada_cpu.c').read_text()
def block(src,a,b):
 i=src.index(a);return src[i:src.index(b,i)]
lookup=block(r,'struct gpu_buffer * b = buffer(bos[i].handle);','const bool host =')
cmd=block(r,'struct gpu_buffer * b = NULL;\n\t\tif (cmds[i].submit_idx','if (cmds[i].type')
fence=block(r,'struct gpu_buffer * b = (bos[i].handle ?','big +=')
assert r.count(fence.strip())==2
idle=block(h,'uint64_t\nhakios_cpu_idle_at(int cpu, uint64_t now)','int hakios_cpu_cluster(')
window=block(c,'uint64_t idle = hakios_cpu_idle_at((int)c, now);','cpu_busy_sum[c] += b;')
code=r'''#include <cstdio>
#include <cstdint>
#include <cassert>
#include <random>
#include <cstddef>
#define __improbable(x) (x)
#define os_atomic_load_wide(p,o) read_stamp()
#define os_atomic_load(p,o) read_idle()
#define PROCESSOR_NULL nullptr
struct recount_processor {uint64_t rpr_idle_time_mach,rpr_state_last_abs_time;};
struct processor {recount_processor pr_recount;};processor a;
using processor_t=processor *;
processor_t cpu_to_processor(int n){return n>=0?&a:nullptr;}
uint64_t stamps[2],acc[2],idx,jdx;
uint64_t read_stamp(){return stamps[idx++];}
uint64_t read_idle(){return acc[jdx++];}
'''+idle+r'''
uint64_t run(uint64_t t0,uint64_t t1,uint64_t i0,uint64_t i1,uint64_t now){
 stamps[0]=t0;stamps[1]=t1;acc[0]=i0;acc[1]=i1;idx=jdx=0;return hakios_cpu_idle_at(0,now);
}
uint32_t window_sample(uint64_t prev,uint64_t now,uint64_t elapsed){
 uint64_t idle_was[1]={prev};int c=0;idx=jdx=0;
'''+window+r'''
 assert(idle_was[0]>=prev);return b;
}
struct gpu_buffer {int memory;};gpu_buffer fBuffers[8192];
struct bo {uint32_t handle;};struct cmd {unsigned submit_idx;};struct request_t{unsigned nr_bos;};
gpu_buffer *buffer(unsigned h){return !h||h>8192||!fBuffers[h-1].memory?nullptr:fBuffers+h-1;}
int main(){
 const uint64_t mask=1ULL<<63;
 assert(run(mask+100,mask+100,150,0,135)==185);
 assert(run(mask+100,100,150,178,135)==178);
 assert(run(100,mask+141,150,178,135)==178);
 assert(window_sample(200,135,30)==1000);
 assert(run(mask+135,mask+135,0,0,135)==0);
 assert(hakios_cpu_idle_at(-1,123)==0);
 std::mt19937 gen(77);uint64_t cases=0;
 for(int n=0;n<1000000;n++){
  unsigned t=gen()%800+100,now=gen()%1100,b=gen()%1000;
  assert(run(mask+t,mask+t,b,0,now)==b+(now>t?now-t:0));
  assert(window_sample(gen()%1100,now,100)<=1000);
 }
 for(auto &b:fBuffers)b.memory=(gen()%4);
 for(int rep=0;rep<5000;rep++){
  unsigned n=gen()%512+1;request_t row{n};request_t *request=&row;
  bo bos[512];gpu_buffer *orig[512];cmd cmds[512];
  for(unsigned i=0;i<n;++i){
   bos[i].handle=(i%12==0?0:i%12==1?UINT32_MAX:i%12==2?8192:gen()%9000);
   orig[i]=buffer(bos[i].handle);cmds[i].submit_idx=gen()%(n+3);
  }
  for(unsigned i=0;i<n;++i){
'''+lookup+r'''
   assert(b==orig[i]);
  }
  for(unsigned i=0;i<n;++i){
   {'''+cmd+r'''assert(b==(cmds[i].submit_idx<n?orig[cmds[i].submit_idx]:nullptr));}
   {'''+fence+r'''assert(b==orig[i]);}
   ++cases;
  }
 }
 printf("1000000 idle windows and transitions, %lu submit handle comparisons passed\n",cases);
}
'''
(w/'bounds77.cpp').write_text(code)
subprocess.run(['g++','-O2','-std=c++17','-fsanitize=address,undefined','-fno-sanitize-recover=all','bounds77.cpp','-o','bounds77'],check=True)
subprocess.run(['./bounds77'],check=True)
