// SPDX-License-Identifier: MIT
#pragma once
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#include <string_view>
#include <unordered_map>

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
// Request-local lazy index. Each visited list entry is decoded once.
// Views refer to bytes held by the caller for the complete request.
class Directory {
 struct Row { uint64_t meta,code,size; const uint8_t *hash; };
 const uint8_t *file=nullptr;
 size_t n=0,at=0;
 uint64_t pub=0,pn=0,code=0,cn=0;
 uint32_t left=0;
 std::unordered_map<std::string_view,Row> rows;
 bool open(const uint8_t *p,size_t size) {
  if(!p||size<88||memcmp(p,"MTLB",4))return false;
  const uint64_t list=get<uint64_t>(p+24);
  pub=get<uint64_t>(p+40);pn=get<uint64_t>(p+48);
  code=get<uint64_t>(p+72);cn=get<uint64_t>(p+80);
  if(list>size-4||pub>size||pn>size-pub||code>size||cn>size-code)return false;
  left=get<uint32_t>(p+list);at=list+4;file=p;n=size;
  return true;
 }
 bool step(std::string_view &name,Row &r) {
  if(n-at<4)return false;
  const size_t size=get<uint32_t>(file+at);
  if(size<8||size>n-at)return false;
  const size_t end=at+size;
  for(size_t t=at+4;end-t>=4;) {
   const auto *tag=file+t;
   if(!memcmp(tag,"ENDT",4)){at=end;--left;return true;}
   if(end-t<6)return false;
   const size_t m=get<uint16_t>(tag+4);t+=6;
   if(m>end-t)return false;
   const auto *v=file+t;
   if(!memcmp(tag,"NAME",4))name=m>1 && !v[m-1] ? std::string_view((const char*)v,m-1) : std::string_view();
   else if(!memcmp(tag,"OFFT",4)&&m==24){r.meta=get<uint64_t>(v);r.code=get<uint64_t>(v+16);}
   else if(!memcmp(tag,"MDSZ",4)&&m==8)r.size=get<uint64_t>(v);
   else if(!memcmp(tag,"HASH",4)&&m==32)r.hash=v;
   t+=m;
  }
  return false;
 }
 bool decode(const Row &r,Input &out) const {
  if(r.code>cn||!r.size||r.size>cn-r.code||r.size>UINT32_MAX||r.meta>pn)return false;
  Input tmp;tmp.code=file+code+r.code;tmp.size=(uint32_t)r.size;tmp.hash=r.hash;
  if(pn&&!metadata(file+pub+r.meta,pn-r.meta,tmp))return false;
  out=std::move(tmp);return true;
 }
public:
 size_t indexed() const{return rows.size();}
 bool lookup(const uint8_t *p,size_t size,const char *want,Input &out) {
  if(!want||!*want)return false;
  if(!file&&!open(p,size))return false;
  if(file!=p||n!=size)return false;
  const std::string_view key(want);
  const auto it=rows.find(key);
  if(it!=rows.end())return decode(it->second,out);
  while(left) {
   Row r{UINT64_MAX,UINT64_MAX,0,nullptr};std::string_view name;
   if(!step(name,r)){left=0;return false;}
   if(name.empty())continue;
   const auto pos=rows.emplace(name,r);
   if(name==key)return decode(pos.first->second,out);
  }
  return false;
 }
};
inline bool find(const uint8_t *p,size_t size,const char *name,Input &out) {
 Directory d;return d.lookup(p,size,name,out);
}
inline void word(std::vector<uint8_t> &dst,uint32_t value) {
 const auto *p=(const uint8_t *)&value;dst.insert(dst.end(),p,p+4);
}
inline bool append(std::vector<uint8_t> &dst,uint32_t tag,const uint8_t *p,size_t size) {
 if(!p || !size || size>UINT32_MAX-8u || dst.size()>UINT32_MAX-8u-size)return false;
 word(dst,tag);word(dst,(uint32_t)size);dst.insert(dst.end(),p,p+size);return true;
}
} // namespace dag75