// Extracted request format for the local 26.5 compiler only. Portable tests use these same routines.
#pragma once
#include "DAG75.hpp"
namespace spec77 {
inline constexpr uint8_t compiler[16]={0xaa,0x2b,0x0e,0x59,0x56,0xc4,0x37,0x53,0x92,0x9a,0x38,0xf5,0xd5,0x91,0x46,0x8a};
inline bool bitcode(const uint8_t *d,size_t n) {
 if(!d||n<4)return false;
 if(!memcmp(d,"BC\xc0\xde",4))return n>=8;
 if(n<24||dag75::get<uint32_t>(d)!=0x0b17c0de)return false;
 size_t off=dag75::get<uint32_t>(d+8),size=dag75::get<uint32_t>(d+12);
 return off>=20 && off<=n && size>=4 && size<=n-off && !memcmp(d+off,"BC\xc0\xde",4);
}
template<typename Size>
inline bool packed(const uint8_t *d,size_t n,const dag75::Input &in,Size bytes) {
 if(!d||n<4)return false;
 size_t count=dag75::get<uint32_t>(d),at=4,seen=0;
 if(count>in.constants.size()||count>(n-4)/4)return false;
 std::vector<uint8_t> used(in.constants.size());
 for(size_t i=0;i<count;++i){
  if(n-at<3)return false;
  uint16_t key=dag75::get<uint16_t>(d+at);
  uint8_t type=d[at+2];at+=3;
  size_t width=bytes(type);
  if(!width||width>16||width>n-at)return false;
  at+=width;
  size_t k=0;while(k<in.constants.size()&&in.constants[k].index!=key)++k;
  if(k==in.constants.size()||used[k]||in.constants[k].type!=type)return false;
  used[k]=1;seen+=in.constants[k].required;
 }
 for(const auto &c:in.constants)if(c.required){if(!seen)return false;--seen;}
 return at==n && seen==0;
}
inline void set(std::vector<uint8_t>& dst,size_t off,uint32_t x){memcpy(dst.data()+off,&x,4);}
inline bool request(std::vector<uint8_t>& dst,const dag75::Input &in,const char *source,const char *alias,
                    const uint8_t *values,size_t n) {
 if(!source||!*source||!alias||!*alias||!values||n<4||n>UINT32_MAX||!bitcode(in.code,in.size))return false;
 const size_t sn=strlen(source)+1,an=strlen(alias)+1;
 if(sn>UINT32_MAX||an>UINT32_MAX)return false;
 const uint64_t src=0x110,other=src+sn,constants=(other+an+3)&~3ULL,air=(constants+n+15)&~15ULL;
 if(air+in.size>UINT32_MAX)return false;
 dst.assign(air+in.size,0);
 // Source name, format 0 (wrapped or raw LLVM), original AIR and optional metadata.
 set(dst,8,constants);set(dst,12,n);set(dst,0x58,src);
 set(dst,0x60,air);set(dst,0x64,in.size);
 if(in.hash)memcpy(dst.data()+0x70,in.hash,32);
 // 0xa0 = 0 selects bitcode output. No archive or sidecar request.
 if(strcmp(source,alias)!=0){set(dst,0xa8,other);set(dst,0xac,an);}
 memcpy(dst.data()+src,source,sn);memcpy(dst.data()+other,alias,an);
 memcpy(dst.data()+constants,values,n);memcpy(dst.data()+air,in.code,in.size);
 return true;
}
inline bool reply(const uint8_t *d,size_t n,size_t &off,size_t &len){
 if(!d||n<0x68||d[0]!=3||dag75::get<uint32_t>(d+8)!=0x68)return false;
 size_t a=dag75::get<uint32_t>(d+0x28),b=dag75::get<uint32_t>(d+0x2c);
 if(a<0x68||a>n||!b||b>n-a||!bitcode(d+a,b))return false;
 off=a;len=b;return true;
}
} // namespace spec77
