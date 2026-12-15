// SPDX-License-Identifier: MIT
#pragma once
#include "DAG75.hpp"
#include <mutex>
#include <memory>
#include <cstdint>
#include <string_view>

namespace metal78 {
// One per NBLibrary. The owner's retained, immutable dispatch mapping or NSData
// outlives the index. No pointers or function-constant values cross libraries.
class LibraryIndex {
 std::mutex lock;
 std::unique_ptr<dag75::Directory> cached;
public:
 bool lookup(const uint8_t *file,size_t length,const char *name,dag75::Input &out) {
  if(!file || length<88 || !name || !name[0])return false;
  const uint64_t offset=dag75::get<uint64_t>(file+24);
  if(offset>length-4)return false;
  // Keep the old single-call lifetime for unusually large inputs.
  if(dag75::get<uint32_t>(file+offset)>8192)
   return dag75::find(file,length,name,out);
  std::lock_guard<std::mutex> guard(lock);
  if(!cached)cached=std::make_unique<dag75::Directory>();
  return cached->lookup(file,length,name,out);
 }
};
inline void writeHex(char *dst,const uint8_t *data,size_t count) {
 static constexpr char digits[]="0123456789abcdef";
 for(size_t i=0;i<count;i++) {
  dst[2*i]=digits[data[i]>>4];dst[2*i+1]=digits[data[i]&15];
 }
}
// Reject undersized replies and non-contiguous sections. This is the private
// version-3 specialization header produced only by the qualified compiler.
inline bool replyLayout(const uint8_t *d,size_t n) {
 if(!d || n<104 || n>UINT32_MAX || d[0]!=3 || dag75::get<uint32_t>(d+8)!=104)return false;
 const size_t notes=dag75::get<uint32_t>(d+12);
 const size_t at=dag75::get<uint32_t>(d+40),len=dag75::get<uint32_t>(d+44);
 const size_t side=dag75::get<uint32_t>(d+48),extra=dag75::get<uint32_t>(d+52);
 if(notes>n-104 || at!=104+notes || !len || len>n-at)return false;
 return extra ? side==at+len && extra==n-side : !side && at+len==n;
}
} // namespace metal78
