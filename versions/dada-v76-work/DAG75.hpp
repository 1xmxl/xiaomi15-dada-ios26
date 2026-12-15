// SPDX-License-Identifier: MIT
#pragma once
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace dag75 {
struct Constant {
 std::string name;
 uint16_t index;
 uint8_t type;
 bool required;
};
struct Input {
 const uint8_t *code=nullptr,*hash=nullptr;
 uint32_t size=0;
 std::vector<Constant> constants;
};
template<class T> static inline T get(const uint8_t *p) {T v;memcpy(&v,p,sizeof v);return v;}

// Decode a single bounded public metadata record. Some tools include the size word itself.
inline bool metadata(const uint8_t *p,size_t n,Input &out) {
 if(n<8)return false;
 const size_t size=get<uint32_t>(p);
 if(size<4 || size>n)return false;
 bool found=false;
 size_t at=4;
 while(n-at>=4 && at<=size) {
  const uint8_t *tag=p+at;
  if(!memcmp(tag,"ENDT",4))return at==size || at+4==size;
  if(n-at<6)return false;
  const size_t count=get<uint16_t>(tag+4);
  at+=6;
  if(count>n-at)return false;
  const size_t end=at+count;
  if(!memcmp(tag,"CNST",4)) {
   if(found || count<2)return false;
   found=true;
   const uint16_t entries=get<uint16_t>(p+at);at+=2;
   if(entries>(end-at)/5)return false;
   for(unsigned i=0;i<entries;++i) {
    const auto *z=static_cast<const uint8_t *>(memchr(p+at,0,end-at));
    if(!z || z==p+at || p+end-z<5 || z[4]>1)return false;
    out.constants.push_back({std::string((const char*)p+at,z-(p+at)),get<uint16_t>(z+2),z[1],z[4]!=0});
    at=(size_t)(z-p)+5;
   }
   if(at!=end)return false;
  }
  at=end;
 }
 return false;
}
inline bool find(const uint8_t *file,size_t n,const char *name,Input &out) {
 if(!file || !name || !*name || n<88 || memcmp(file,"MTLB",4))return false;
 const uint64_t list=get<uint64_t>(file+24),pub=get<uint64_t>(file+40),pn=get<uint64_t>(file+48);
 const uint64_t code=get<uint64_t>(file+72),cn=get<uint64_t>(file+80);
 if(list>n-4 || pub>n || pn>n-pub || code>n || cn>n-code)return false;
 const uint32_t entries=get<uint32_t>(file+list);
 const size_t len=strlen(name);
 size_t at=list+4;
 for(uint32_t j=0;j<entries;++j) {
  if(n-at<4)return false;
  const size_t size=get<uint32_t>(file+at);
  if(size<8 || size>n-at)return false;
  const size_t end=at+size;
  uint64_t po=UINT64_MAX,co=UINT64_MAX,sz=0;
  const uint8_t *hash=nullptr;
  bool wanted=false,ended=false;
  for(size_t t=at+4;end-t>=4;) {
   const auto *tag=file+t;
   if(!memcmp(tag,"ENDT",4)){ended=true;break;}
   if(end-t<6)return false;
   size_t m=get<uint16_t>(tag+4);t+=6;
   if(m>end-t)return false;
   const auto *v=file+t;
   if(!memcmp(tag,"NAME",4))wanted=m==len+1 && !memcmp(v,name,len+1);
   else if(!memcmp(tag,"OFFT",4) && m==24){po=get<uint64_t>(v);co=get<uint64_t>(v+16);}
   else if(!memcmp(tag,"MDSZ",4) && m==8)sz=get<uint64_t>(v);
   else if(!memcmp(tag,"HASH",4) && m==32)hash=v;
   t+=m;
  }
  if(!ended)return false;
  if(wanted) {
   if(co>cn || !sz || sz>cn-co || sz>UINT32_MAX || po>pn)return false;
   Input tmp;tmp.code=file+code+co;tmp.size=(uint32_t)sz;tmp.hash=hash;
   if(pn && !metadata(file+pub+po,pn-po,tmp))return false;
   out=std::move(tmp);
   return true;
  }
  at=end;
 }
 return false;
}
inline void word(std::vector<uint8_t> &dst,uint32_t value) {
 const auto *p=(const uint8_t *)&value;dst.insert(dst.end(),p,p+4);
}
inline bool append(std::vector<uint8_t> &dst,uint32_t tag,const uint8_t *p,size_t size) {
 if(!p || !size || size>UINT32_MAX-8u || dst.size()>UINT32_MAX-8u-size)return false;
 word(dst,tag);word(dst,(uint32_t)size);dst.insert(dst.end(),p,p+size);return true;
}
} // namespace dag75