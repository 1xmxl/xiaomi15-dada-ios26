#include "DAG75.hpp"
#include <fstream>
#include <iostream>
#include <cassert>
#include <random>
#include <algorithm>
#include <unordered_set>
using namespace dag75;
using namespace std;
static uint64_t constantBytes(uint64_t type) {
 switch(type) {
  case 3:case 29:case 33:return 4;
  case 4:case 30:case 34:return 8;
  case 5:case 31:case 35:return 12;
  case 6:case 32:case 36:return 16;
  case 16:case 37:case 41:case 121:return 2;
  case 17:case 38:case 42:case 122:return 4;
  case 18:case 39:case 43:case 123:return 6;
  case 19:case 40:case 44:case 124:return 8;
  case 45:case 49:case 53:return 1;
  case 46:case 50:case 54:return 2;
  case 47:case 51:case 55:return 3;
  case 48:case 52:case 56:return 4;
  case 81:case 85:return 8;
  case 82:case 86:return 16;
  case 83:case 87:return 24;
  case 84:case 88:return 32;
  default:return 0;
 }
}
int main(int argc,char **argv){
 unsigned nfn=0,nconst=0,script=0;
 for(int k=1;k<argc;++k){
  ifstream f(argv[k],ios::binary);assert(f);
  vector<uint8_t>b((istreambuf_iterator<char>(f)),{}); auto data=b.data();
  auto base=get<uint64_t>(data+24);unsigned n=get<uint32_t>(data+base);size_t at=base+4;
  unsigned nmeta=0,decl=0;unordered_set<string> symbols;
  for(unsigned i=0;i<n;++i){
   auto end=at+get<uint32_t>(data+at);assert(end<=b.size());
   string name;size_t off=0,pub=0,sz=0;
   for(size_t a=at+4;a+6<=end && memcmp(data+a,"ENDT",4);){
    string tag((char*)data+a,4);auto v=data+a+6;unsigned len=get<uint16_t>(v-2);
    if(tag=="NAME")name=(char*)v;
    if(tag=="OFFT"){off=get<uint64_t>(data+72)+get<uint64_t>(v+16);pub=get<uint64_t>(data+40)+get<uint64_t>(v);}
    if(tag=="MDSZ")sz=get<uint64_t>(v);
    a+=6+len;
   }
   assert(symbols.emplace(name).second);
   Input x;
   if(!dag75::find(data,b.size(),name.c_str(),x)){cerr<<"FAIL "<<argv[k]<<" entry "<<i<<" "<<name<<endl;return 1;}
   assert(data+off==x.code && sz==x.size && x.hash);
   size_t found=0;
   for(size_t t=pub+4;t+6<=b.size() && memcmp(data+t,"ENDT",4);t+=6+get<uint16_t>(data+t+4)){
    if(!memcmp(data+t,"CNST",4)){
     found=get<uint16_t>(data+t+6);
     size_t pos=t+8;
     assert(found==x.constants.size());
     for(auto &c:x.constants){
      string nm((char*)data+pos);pos+=nm.size()+1;
      assert(constantBytes(c.type)>0);
      assert(nm==c.name && c.type==data[pos] && c.index==get<uint16_t>(data+pos+1) && c.required==data[pos+3]);pos+=4;
     }
    }
   }
   assert(x.constants.size()==found);
   nmeta+=found!=0;decl+=found;nfn++;at=end;
  }
  script+=nmeta;nconst+=decl;
  cout<<argv[k]<<" functions="<<n<<" with_constants="<<nmeta<<" declarations="<<decl<<endl;
  Input bad;
  assert(!dag75::find(data,b.size(),"__nb_no_such_symbol",bad));
  for(auto length:{0u,3u,4u,84u,87u,88u,106u})assert(!dag75::find(data,length,"_add",bad));
  for(unsigned h:{24u,40u,48u,72u,80u}){
   auto saved=get<uint64_t>(data+h);memset(data+h,255,8);
   assert(!dag75::find(data,b.size(),symbols.begin()->c_str(),bad));memcpy(data+h,&saved,8);
  }
 }
 assert(argc==9 && nfn==8499 && nconst==7774 && script==2004);
 vector<uint8_t>a;word(a,0x6e756d73);word(a,2);uint8_t s[]={11,22,33};
 for(unsigned i=0;i<2;++i)assert(append(a,0x61736372,s,3));
 assert(a.size()==30 && get<unsigned>(&a[8])==0x61736372 && get<unsigned>(&a[23])==3 && a[29]==33);
 assert(!append(a,0x61736372,nullptr,1) && !append(a,1,s,UINT32_MAX));
 uint8_t record[]={19,0,0,0,'C','N','S','T',8,0,1,0,'a',0,53,9,0,1,'E','N','D','T'};
 for(unsigned size:{18u,22u}){
  record[0]=size;Input q;assert(metadata(record,sizeof record,q)&&q.constants.size()==1);
  for(size_t len=0;len<sizeof record;++len){Input x;assert(!metadata(record,len,x));}
 }
 mt19937 rng(75);
 for(int i=0;i<50000;i++){
  vector<uint8_t>b(record,record+sizeof record);b[rng()%b.size()]=rng()%256;Input q;metadata(b.data(),b.size(),q);
 }
 cout<<"real libraries, all constant type sizes, metadata, truncation, malformed input, script framing OK"<<endl;
}