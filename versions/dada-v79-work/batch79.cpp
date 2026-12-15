#include "Stitch79.hpp"
#include "LibraryIndex78.hpp"
#include <cassert>
#include <fstream>
#include <cstdio>
#include <random>
#include <chrono>
#include <algorithm>
using namespace std;
size_t cases, bytes, moved, resizes, oldcap, newcap, libs, oldNs, newNs;
void replay(const vector<dag75::Input>& in,const string& text,bool timing) {
 vector<uint8_t>a,b;
 auto begin=chrono::steady_clock::now();
 stitch79::Batch batch;assert(batch.begin(text.c_str(),text.size()+1,in.size()));
 for(auto&part:in)assert(batch.add(part.code,part.size));
 assert(batch.finish(b));
 auto middle=chrono::steady_clock::now();
 size_t n=0,reloc=0;
 auto word=[&](uint32_t v){if(a.size()+4>a.capacity()){++n;reloc+=a.size();}dag75::word(a,v);};
 auto add=[&](const uint8_t *s,size_t len){if(a.size()+len>a.capacity()){++n;reloc+=a.size();}a.insert(a.end(),s,s+len);};
 word(0x64616720);add((const uint8_t*)text.c_str(),text.size()+1);
 word(0x6e756d66);word(in.size());
 for(auto&p:in){word(0x62697463);word(p.size);add(p.code,p.size);}
 for(auto t:{0x6e756d73,0,0x7074666d,0,0x61726964,0})word(t);
 auto end=chrono::steady_clock::now();
 assert(a==b);++cases;
 if(timing){
  oldNs+=(end-middle).count();newNs+=(middle-begin).count();
  bytes+=b.size();moved+=reloc;resizes+=n;oldcap+=a.capacity();newcap+=b.capacity();
 }
}
int main(int argc,char**argv) {
 mt19937 rng(79);unsigned long invalid=0;
 for(int i=1;i<argc;i++){
  ifstream f(argv[i],ios::binary);vector<uint8_t>b((istreambuf_iterator<char>(f)),{});
  assert(b.size()>88);auto *ptr=b.data();size_t at=dag75::get<uint64_t>(ptr+24);
  auto n=dag75::get<uint32_t>(ptr+at);at+=4;vector<string>names;
  for(unsigned j=0;j<n;j++){
   auto end=at+dag75::get<uint32_t>(ptr+at);
   for(auto t=at+4;t+6<end&&memcmp(ptr+t,"ENDT",4);t+=6+dag75::get<uint16_t>(ptr+t+4))
    if(!memcmp(ptr+t,"NAME",4))names.emplace_back((const char*)ptr+t+6);
   at=end;
  }
  assert(names.size()==n);++libs;
  metal78::LibraryIndex index;vector<dag75::Input> pieces;
  for(auto&name:names){dag75::Input in;assert(index.lookup(ptr,b.size(),name.c_str(),in));pieces.push_back(in);}
  for(unsigned j=0;j<64;j++){
   vector<dag75::Input> input;
   for(unsigned k=0;k<28;k++)input.push_back(pieces[rng()%n]);
   replay(input,string(j*35+1,'x'),true);
  }
 }
 vector<uint8_t> bin(2048,42);
 for(int j=0;j<4096;j++) {
  vector<dag75::Input> in;for(unsigned n=rng()%100+1;n;n--){dag75::Input p;p.code=bin.data();p.size=rng()%bin.size()+1;in.push_back(p);}
  replay(in,string(rng()%500,'z'),false);
 }
 stitch79::Batch c;vector<uint8_t> bad;
 assert(!c.finish(bad)&&!c.begin("",1,0)&&!c.begin("q",1,1)&&!c.begin("",1,UINT32_MAX)&&!c.begin("",SIZE_MAX,1));
 assert(c.begin("x",2,2)&&!c.add(nullptr,1)&&!c.add(bin.data(),0)&&!c.add(bin.data(),SIZE_MAX));
 assert(c.add(bin.data(),1)&&!c.finish(bad)&&!c.add(bin.data(),UINT32_MAX)&&c.add(bin.data(),2048)&&!c.add(bin.data(),1)&&c.finish(bad)&&!c.finish(bad));
 for(int j=0;j<100000;j++){
  uint32_t h=j%3?rng()%256:rng(),warn=j%4?rng()%512:rng();
  size_t len=rng()%bin.size(),off=0,w=0;
  memcpy(bin.data()+8,&h,4);memcpy(bin.data()+12,&warn,4);
  bool ok=stitch79::payload(bin.data(),len,off,w);
  assert(ok==(h>=16 && (uint64_t)h+warn<len));
  if(ok)assert(off==h+warn&&w==warn);else ++invalid;
 }
 assert(libs==8&&cases==4608);
 printf("libraries=%zu equivalent=%zu groups28=%zu bytes=%zu realloc_copy_bytes=%zu->0 output_allocs=%zu->%zu capacity_sum=%zu->%zu invalid_replies=%lu/100000\n",libs,cases,libs*64,bytes,moved,resizes,libs*64,oldcap,newcap,invalid);
}