#include "DAG75.hpp"
#include "LibraryIndex78.hpp"
#include <thread>
#include <array>
#include <cstring>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <random>
using namespace std;
int main(int argc,char **argv) {
 mt19937 rng(77);
 for(int n=0;n<513;n++){
  vector<uint8_t> in(n);for(auto& c:in)c=rng();
  vector<char> a(2*n+1),b(2*n+1);
  for(int i=0;i<n;i++)snprintf(a.data()+2*i,3,"%02x",in[i]);
  metal78::writeHex(b.data(),in.data(),n);assert(a==b);
 }
 puts("hex format unchanged, 513 lengths. Four concurrent readers per library.");
 for(int i=1;i<argc;i++) {
  ifstream f(argv[i],ios::binary);assert(f);
  vector<uint8_t>b((istreambuf_iterator<char>(f)),{});
  auto *ptr=b.data();size_t at=dag75::get<uint64_t>(ptr+24);
  auto n=dag75::get<uint32_t>(ptr+at);at+=4;vector<string>names;
  for(unsigned j=0;j<n;j++){
   auto end=at+dag75::get<uint32_t>(ptr+at);
   for(auto t=at+4;t+6<end&&memcmp(ptr+t,"ENDT",4);t+=6+dag75::get<uint16_t>(ptr+t+4))
    if(!memcmp(ptr+t,"NAME",4))names.emplace_back((const char*)ptr+t+6);
   at=end;
  }
  assert(names.size()==n);
  metal78::LibraryIndex index;dag75::Directory d;
  shuffle(names.begin(),names.end(),rng);
  for(auto &name:names){
   dag75::Input a;dag75::Input c;assert(d.lookup(ptr,b.size(),name.c_str(),a)&&index.lookup(ptr,b.size(),name.c_str(),c));
   assert(a.hash==c.hash&&a.code==c.code&&a.size==c.size&&a.constants.size()==c.constants.size());
   for(size_t z=0;z<a.constants.size();++z){
    auto &u=a.constants[z];auto &v=c.constants[z];assert(u.name==v.name&&u.index==v.index&&u.type==v.type&&u.required==v.required);
   }
  }
  metal78::LibraryIndex shared;
  auto verify=[&](size_t off){
   dag75::Directory own;
   for(size_t k=0;k<names.size();k++){
    const char* sym=names[(k+off)%n].c_str();dag75::Input a,c;
    assert(shared.lookup(ptr,b.size(),sym,a)&&own.lookup(ptr,b.size(),sym,c));
    assert(a.code==c.code&&a.hash==c.hash&&a.size==c.size&&a.constants.size()==c.constants.size());
   }
  };
  std::thread t1(verify,n/4),t2(verify,n/2),t3(verify,3*n/4);verify(0);t1.join();t2.join();t3.join();
  dag75::Input bad;assert(!index.lookup(ptr,b.size()-1,names[0].c_str(),bad));
  assert(!index.lookup(ptr,b.size(),"__missing_78__",bad));
  vector<long> ms[2];size_t checksum[2]={};
  for(int round=0;round<20;round++){
   shuffle(names.begin(),names.end(),rng);
   for(int h=0;h<2;h++){
    int ver=h^(round&1);auto begin=chrono::steady_clock::now();
    for(int rep=0;rep<8;rep++){
     dag75::Directory dir;
     for(int j=0;j<28;++j){
      auto name=names[(j+rep*28)%n].c_str();
      if(ver){dag75::Input x;assert(index.lookup(ptr,b.size(),name,x));checksum[ver]+=x.size;}
      else{dag75::Input x;assert(dir.lookup(ptr,b.size(),name,x));checksum[ver]+=x.size;}
     }
    }
    ms[ver].push_back(chrono::duration_cast<chrono::nanoseconds>(chrono::steady_clock::now()-begin).count()/8);
   }
  }
  assert(checksum[0]==checksum[1]);
  for(auto &m:ms)sort(m.begin(),m.end());
  printf("%s all %u equivalent; 28 random lookups, median ns %ld -> %ld\n",argv[i],n,(ms[0][9]+ms[0][10])/2,(ms[1][9]+ms[1][10])/2);
 }
}