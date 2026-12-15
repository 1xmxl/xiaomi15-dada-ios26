#include "DAG75.hpp"
#include "prev.hpp"
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <random>
using namespace std;
int main(int argc,char **argv) {
 mt19937 rng(77);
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
  dag75::Directory d;
  shuffle(names.begin(),names.end(),rng);
  for(auto &name:names){
   dag75::Input a;prev::Input c;assert(d.lookup(ptr,b.size(),name.c_str(),a)&&prev::find(ptr,b.size(),name.c_str(),c));
   assert(a.hash==c.hash&&a.code==c.code&&a.size==c.size&&a.constants.size()==c.constants.size());
   for(size_t z=0;z<a.constants.size();++z){
    auto &u=a.constants[z];auto &v=c.constants[z];assert(u.name==v.name&&u.index==v.index&&u.type==v.type&&u.required==v.required);
   }
  }
  vector<long> ms[2];size_t checksum[2]={};
  for(int round=0;round<20;round++){
   shuffle(names.begin(),names.end(),rng);
   for(int h=0;h<2;h++){
    int ver=h^(round&1);auto begin=chrono::steady_clock::now();
    for(int rep=0;rep<8;rep++){
     dag75::Directory dir;
     for(int j=0;j<28;++j){
      auto name=names[(j+rep*28)%n].c_str();
      if(ver){dag75::Input x;assert(dir.lookup(ptr,b.size(),name,x));checksum[ver]+=x.size;}
      else{prev::Input x;assert(prev::find(ptr,b.size(),name,x));checksum[ver]+=x.size;}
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