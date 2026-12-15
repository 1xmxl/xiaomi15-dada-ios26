#include "LibraryIndex78.hpp"
#include "Specialize77.hpp"
#include <cassert>
#include <cstdio>
#include <vector>
int main(){
 FILE* f=fopen("replies.bin","rb");assert(f);
 uint32_t h[4];unsigned n=0,bad=0;
 while(fread(h,sizeof h,1,f)==1){
  std::vector<uint8_t> bytes(h[0]);auto d=bytes.data();
  assert(fread(d,bytes.size(),1,f)==1);
  size_t at=0,len=0;
  auto accept=[&](size_t z){return metal78::replyLayout(d,z)&&spec77::reply(d,z,at,len);};
  assert(accept(h[0])&&at==104+h[1]&&len==h[2]&&at+len+h[3]==h[0]);
  for(unsigned pos:{0u,8u,12u,40u,44u,48u,52u,(unsigned)at}){
   d[pos]^=1;assert(!accept(h[0]));d[pos]^=1;bad++;
  }
  for(unsigned z:{0u,103u,104u,h[0]-1}){assert(!accept(z));bad++;}
  n++;
 }
 assert(feof(f)&&n==504);
 fclose(f);printf("%u ARM64 replies passed, %u truncated or modified rejected.\n",n,bad);
}