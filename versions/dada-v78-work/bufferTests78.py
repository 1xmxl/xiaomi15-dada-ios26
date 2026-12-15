from pathlib import Path
import subprocess
w=Path(__file__).resolve().parent
s=(w/'RedwoodGPU.cpp').read_text()
old=(w.parent/'dada-v77'/'RedwoodGPU.cpp').read_text()
def clip(s,a,b):
 i=s.index(a)
 return s[i:s.index(b,i)]
def fn(s,name):
 a=s.index('RedwoodGPUUserClient::'+name+'(')
 return s[a:s.index('\n}',a)+2].replace('RedwoodGPUUserClient::','')
def pool(t,suffix):
 a=fn(t,'keep').replace('keep(', 'keep'+suffix+'(').replace('if (fKept[i].memory == NULL)', '++probes;if (fKept[i].memory == NULL)')
 find=clip(t,'struct gpu_kept * found = NULL;', 'if (needTlbFlush && redwood_gpu_ready()').replace('struct gpu_kept * k = &fKept[i];','++probes; struct gpu_kept * k = &fKept[i];')
 return 'bool '+a+'\ngpu_kept *find'+suffix+'(uint64_t began, uint64_t size, uint32_t flags){gpu_zpool_batch zbatch={};bool needTlbFlush=false;\n'+find+'return found;}\n'
code=r'''#include <cassert>
#include <cstdint>
#include <cstdio>
#include <random>
#include <algorithm>
struct Resource{
 int released=0;
 void release(){assert(++released==1);}
 uint8_t*getBytesNoCopy(){return nullptr;}
};
using MiniIOSurface=Resource;using IOMemoryDescriptor=Resource;using IOMemoryMap=Resource;
struct gpu_zpool_batch{};
#define OSDynamicCast(T,x) (x)
#define IOLog(...) ((void)0)
#define GPU_BUFFER_HOST 128
#define NSEC_PER_SEC 1
void nanoseconds_to_absolutetime(uint64_t a,uint64_t*b){*b=a;}
void MiniIOSurfaceDrop(Resource*r){r->release();}
int gGPUKeep=1;
bool redwood_gpu_ready(){return true;}
bool hakios_dada_gpu_ready(){return true;}
bool gpuZeroPoolStage(...){return false;}
void dada_gpu_unmap_deferred(uint64_t,uint64_t){}
void redwood_gpu_unmap(uint64_t,uint64_t){}
unsigned freed;
void redwood_gpu_address_free(uint64_t,uint64_t){freed++;}
void dada_gpu_tlb_flush(){}
uint64_t tick=1000;
uint64_t mach_absolute_time(){return tick;}
uint32_t pendingTicket=0,calls=0;
bool redwood_gpu_done(uint32_t ticket){calls++;return !pendingTicket||ticket!=pendingTicket;}
'''+clip(s,'struct gpu_buffer {','static TUNABLE(uint32_t, gGPUKeep')+r'''
struct Client{
 gpu_kept fKept[GPU_KEPT]={};
 gpu_left fLeft[GPU_LEFT]={};
 unsigned fLeftCount=0,fBufferCount=0,unindexed=0,waited=0;
 uint64_t fKeptBytes=0,fBufferBytes=0,probes=0;
 bool replace=false,finish=false;
 gpu_buffer slot={};Resource next;
 void dropKeptDeferred(gpu_kept*k,gpu_zpool_batch*){assert(k&&k->memory);k->memory=nullptr;fKeptBytes-=k->size;}
 void unindexSurface(gpu_buffer*b){assert(b==&slot&&b->surface);unindexed++;}
 bool gpuWait(uint32_t ticket,uint64_t ms){
  assert(ticket==pendingTicket&&ms==1000&&!slot.memory&&!slot.surface&&!slot.map);
  waited++;
  if(replace){slot={};slot.memory=&next;slot.size=64;slot.generation=2;fBufferCount++;fBufferBytes+=64;}
  if(finish)pendingTicket=0;
  return finish;
 }
'''+pool(old,'Old')+pool(s,'')+'\nvoid '+fn(old,'reap').replace('reap(','reapOld(')+'\nvoid '+fn(s,'reap')+'\nvoid '+fn(s,'freeBuffer')+r'''
};
int main(){
 Resource memory;
 Client a,b;
 std::mt19937 g(78);
 for(unsigned n=0;n<150000;n++){
  tick+=g()%3;
  auto size=16384ull<<(g()%((n&32768)?13:4));uint32_t flags=g()%3;
  if(g()%3){
   assert(a.keepOld(&memory,nullptr,n,size,flags,nullptr)==b.keep(&memory,nullptr,n,size,flags,nullptr));
  }else{
   auto i=a.findOld(tick,size,flags),j=b.find(tick,size,flags);
   assert((!i&&!j)||(i&&j&&i-a.fKept==j-b.fKept));
   if(i){a.dropKeptDeferred(i,nullptr);b.dropKeptDeferred(j,nullptr);}
  }
  assert(a.fKeptBytes==b.fKeptBytes);
  for(int k=0;k<GPU_KEPT;k++){
   auto x=a.fKept[k],y=b.fKept[k];assert(x.memory==y.memory&&x.since==y.since&&x.size==y.size&&x.address==y.address);
  }
 }
 printf("150000 paired pool operations, identical choices, slot probes %llu -> %llu\n",(unsigned long long)a.probes,(unsigned long long)b.probes);
 a={};b={};
 a.keepOld(&memory,nullptr,1,16384,0,nullptr);b.keep(&memory,nullptr,1,16384,0,nullptr);
 assert(!a.findOld(tick-1,16384,0)&&b.find(tick-1,16384,0)&&b.find(tick+60,16384,0)&&!b.find(tick+61,16384,0));
 puts("fresh concurrent insert preserved, boundary 60 kept, 61 expired");
 gGPUKeep=0;
 for(unsigned count=1;count<=64;count++){
  Client x,y;
  Resource l[64],r[64];
  pendingTicket=19;
  x.fLeftCount=y.fLeftCount=count;
  for(unsigned i=0;i<count;i++){x.fLeft[i].memory=l+i;y.fLeft[i].memory=r+i;x.fLeft[i].fence=y.fLeft[i].fence=19;}
  calls=0;x.reapOld(nullptr);assert(calls==count&&x.fLeftCount==count);
  calls=0;y.reap(nullptr);assert(calls==1&&y.fLeftCount==count);
  pendingTicket=0;x.reapOld(nullptr);y.reap(nullptr);
  assert(!x.fLeftCount&&!y.fLeftCount);
  for(unsigned i=0;i<count;i++)assert(l[i].released&&r[i].released);
 }
 puts("1..64 identical pending tickets each checked once per pass, next pass releases all completed entries");
 for(int k=0;k<128;k++){
  Client c;Resource mem,map,surf,slots[64];
  bool withSurf=k&1,withMap=k&2,full=k&4,room=k&8,ready=k&16;
  c.replace=k&32;c.finish=k&64;
  c.fBufferCount=1;c.fBufferBytes=4096;c.slot.generation=1;
  c.slot.memory=&mem;c.slot.size=4096;c.slot.fence=7;
  if(withMap)c.slot.map=&map;
  if(withSurf)c.slot.surface=&surf;
  pendingTicket=ready?0:7;
  c.fLeftCount=full?64:63;
  for(unsigned i=0;i<c.fLeftCount;i++){c.fLeft[i].fence=(room&&i==0)?5:7;c.fLeft[i].memory=slots+i;}
  c.freeBuffer(&c.slot,nullptr,false);
  bool waits=!ready&&full&&!room,replace=waits&&c.replace,done=ready||(waits&&c.finish);
  assert(c.unindexed==withSurf&&c.waited==waits);
  assert(c.fBufferCount==replace&&c.fBufferBytes==(replace?64:0));
  assert(c.slot.memory==(replace?&c.next:nullptr)&&!c.next.released);
  assert(mem.released==done&&map.released==(withMap&&done)&&surf.released==(withSurf&&done));
  assert(c.fLeftCount<=64);
  pendingTicket=0;c.reap(nullptr);assert(!c.fLeftCount);
  bool pinned=waits&&!c.finish;
  assert(mem.released==!pinned&&surf.released==(withSurf&&!pinned)&&map.released==(withMap&&!pinned));
  for(int i=0;i<(full?64:63);i++)assert(slots[i].released);
 }
 puts("128 close cases incl. full, reclaimable, timeout, completion, handle reuse, mapping and display slot lifetime passed");
}
'''
(w/'buffer78.cpp').write_text(code)
subprocess.run(['g++','-std=c++20','-O2','-no-pie','-fsanitize=address,undefined','-fno-sanitize-recover=all','buffer78.cpp','-o','buffer78'],check=True)
subprocess.run(['./buffer78'],check=True)
