// SPDX-License-Identifier: MIT
#pragma once
#include "DAG75.hpp"
namespace stitch79 {
// The caller holds the source libraries and temporary NSData until finish().
class Batch {
 struct Piece { const uint8_t *p; uint32_t n; };
 std::vector<Piece> parts;
 size_t total=0, textBytes=0;
 uint32_t expected=0;
 const char *text=nullptr;
public:
 bool begin(const char *s,size_t bytes,size_t count) {
  if(text || !s || !bytes || !count || bytes>UINT32_MAX-36 ||
     count>(UINT32_MAX-36-bytes)/9 || s[bytes-1])return false;
  text=s;textBytes=bytes;expected=(uint32_t)count;
  total=36+bytes+8*count;
  if(count<=8192)parts.reserve(count);
  return true;
 }
 bool add(const uint8_t *p,size_t n) {
  if(!p || !n || parts.size()>=expected || n>UINT32_MAX-total)return false;
  parts.push_back({p,(uint32_t)n});total+=n;return true;
 }
 bool finish(std::vector<uint8_t>& request) {
  if(!text || !request.empty() || parts.size()!=expected)return false;
  request.reserve(total);
  dag75::word(request,0x64616720);
  request.insert(request.end(),text,text+textBytes);
  dag75::word(request,0x6e756d66);dag75::word(request,expected);
  for(const auto &part:parts)
   if(!dag75::append(request,0x62697463,part.p,part.n))return false;
  // No AIRC constant scripts in the AIRS graph fields.
  for(uint32_t word:{0x6e756d73u,0u,0x7074666du,0u,0x61726964u,0u})
   dag75::word(request,word);
  return request.size()==total;
 }
};
inline bool payload(const uint8_t *p,size_t size,size_t &off,size_t &warn) {
 if(!p || size<16)return false;
 const size_t h=dag75::get<uint32_t>(p+8), w=dag75::get<uint32_t>(p+12);
 if(h<16 || h>=size || w>=size-h)return false;
 off=h+w;warn=w;return true;
}
}