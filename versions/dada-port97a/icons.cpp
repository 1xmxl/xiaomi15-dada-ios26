#include <cassert>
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
void oldCreate(Surface *s, size_t alloc) { auto sh=s->shared(); (void)sh;
memcpy(s->snapshot->getBytesNoCopy(), s->kpixels, alloc);
s->snapshotSeed = s->shared()->seed;
sh->seed = 1;
}
void newCreate(Surface *s, size_t alloc) { auto sh=s->shared(); (void)sh;
s->shared()->seed = 1;
memcpy(s->snapshot->getBytesNoCopy(), s->kpixels, alloc);
s->snapshotSeed = s->shared()->seed;
}
void take(Surface *s,size_t length){auto copy=s->snapshot;
if (s->shared()->seed != s->snapshotSeed) {
			memcpy(copy->getBytesNoCopy(), s->kpixels, (size_t) length);
			s->snapshotSeed = s->shared()->seed;
		}
		}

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
