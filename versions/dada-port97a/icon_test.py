from pathlib import Path as P
gpu=P('RedwoodGPU.cpp').read_text()
before=P('orig/MiniIOSurface.cpp').read_text()
after=P('MiniIOSurface.cpp').read_text()
def part(c,a,b):
 i=c.index(a)
 return c[i:c.index(b,i)]
def make(c,name):
 body=part(c,'s->kbase = (uint8_t *) s->memory->getBytesNoCopy();','sh->valuesSeed = 1;')
 stmts=[line.strip() for line in body.splitlines() if line.strip().startswith(('s->shared()->seed =','sh->seed =','s->snapshotSeed =','memcpy(s->snapshot->'))]
 assert len(stmts)==3
 return 'void '+name+'(Surface *s, size_t alloc) { auto sh=s->shared(); (void)sh;\n'+'\n'.join(stmts)+'\n}\n'
src=r'''#include <cassert>
#include <cstdint>
#include <cstring>
#include <cstdio>
struct Shared { uint32_t seed; };
struct Copy { unsigned char bytes[8192]; void* getBytesNoCopy(){return bytes;} };
struct Surface {
 Shared sh;
 Copy *snapshot;
 uint32_t snapshotSeed;
 unsigned char *kpixels;
 Shared* shared(){return &sh;}
};
'''
src+=make(before,'oldCreate')+make(after,'newCreate')
imp=part(gpu,'if (s->shared()->seed != s->snapshotSeed) {','uint64_t mapped = copy->getLength();')
assert imp in P('rm-RedwoodGPU.cpp').read_text()
assert imp in P('V84.cpp').read_text()
src+='void take(Surface *s,size_t length){auto copy=s->snapshot;\n'+imp+'}\n'
src+=r'''
int main(){
 unsigned char pixels[8192];
 unsigned lost[2]={};
 for(unsigned test=0;test<2;test++)
 for(unsigned i=0;i<16384;i++){
   Copy a,b;
   size_t len=(i%8192)+1;
   unsigned char val=i%253+1;
   memset(pixels,val,len);
   Surface s={{0},&a,0,pixels};
   (test?newCreate:oldCreate)(&s,len);
   assert(s.shared()->seed==1);
   if(i%4) memset(pixels,i%4==1?0:255,len);
   take(&s,len);
   if(a.bytes[0]!=val) ++lost[test];
   if(test || i%4==0)
      for(size_t j=0;j<len;j++) assert(a.bytes[j]==val);
   memset(pixels,77,len);
   s.shared()->seed++;
   take(&s,len);
   for(size_t j=0;j<len;j++) assert(a.bytes[j]==77);
   auto t=Surface{{0},&b,0,pixels};
   newCreate(&t,len);
   memset(pixels,0,len);
   take(&s,len);
   take(&t,len);
   for(size_t j=0;j<len;j++) assert(b.bytes[j]==77 && a.bytes[j]==77);
 }
 assert(lost[0]==12288 && lost[1]==0);
 printf("PASS scratch reuse and zeroing: old %u mismatches, new %u in 16384 scenarios each. Valid updates and repeat imports preserved.\n",lost[0],lost[1]);
}
'''
P('icons.cpp').write_text(src)
