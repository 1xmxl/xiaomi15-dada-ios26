#include <stdint.h>
#include <assert.h>
#include <stdio.h>
typedef uint32_t ppnum_t;typedef uint64_t vm_offset_t;
#define tlbi_asid(x) (((uintptr_t)(x) & TLBI_ASID_MASK) << TLBI_ASID_SHIFT)
#define ARM64_TLB_RANGE_MIN_PAGES 2
#define ARM64_TLB_RANGE_MAX_PAGES (1ULL << 21)
#define rtlbi_addr(x, shift) (((x) >> (shift)) & RTLBI_ADDR_MASK)
#define rtlbi_scale(x) ((uint64_t)(x) << RTLBI_SCALE_SHIFT)
#define rtlbi_num(x) ((uint64_t)(x) << RTLBI_NUM_SHIFT)
#define TLBI_ASID_SHIFT (48)
#define TLBI_ASID_SIZE  (16)
#define TLBI_ASID_MASK  (((1ULL << TLBI_ASID_SIZE) - 1))
#define RTLBI_ADDR_SIZE (37)
#define RTLBI_ADDR_MASK ((1ULL << RTLBI_ADDR_SIZE) - 1)
#define RTLBI_ADDR_SHIFT ARM_TT_L3_SHIFT
#define RTLBI_TG(_page_shift_) ((uint64_t)((((_page_shift_) - 12) >> 1) + 1) << 46)
#define RTLBI_SCALE_SHIFT (44)
#define RTLBI_NUM_SHIFT (39)
static inline uint64_t
generate_rtlbi_param(ppnum_t npages, uint32_t asid, vm_offset_t va, uint64_t pmap_page_shift)
{
	assert(npages > 1);
	/**
	 * Per the armv8.4 RTLBI extension spec, the range encoded in the rtlbi register operand is defined by:
	 * BaseADDR <= VA < BaseADDR+((NUM+1)*2^(5*SCALE+1) * Translation_Granule_Size)
	 */
	unsigned order = (unsigned)(sizeof(npages) * 8) - (unsigned)__builtin_clz(npages - 1) - 1;
	unsigned scale = ((order ? order : 1) - 1) / 5;
	unsigned granule = 1 << ((5 * scale) + 1);
	unsigned num = (((npages + granule - 1) & ~(granule - 1)) / granule) - 1;
	return tlbi_asid(asid) | RTLBI_TG(pmap_page_shift) | rtlbi_scale(scale) | rtlbi_num(num) | rtlbi_addr(va, pmap_page_shift);
}
int main(void){
 for(int sh=12;sh<=14;sh+=2){
  for(unsigned n=2;n<=ARM64_TLB_RANGE_MAX_PAGES;n++){
   uint32_t asid=n&65535;uint64_t p=((uint64_t)n*113+5)&RTLBI_ADDR_MASK;
   uint64_t v=generate_rtlbi_param(n,asid,p<<sh,sh);
   unsigned scale=(v>>44)&3,num=(v>>39)&31,g=2u<<(5*scale);
   assert((v>>48)==asid && (v&RTLBI_ADDR_MASK)==p && ((v>>46)&3)==(unsigned)(sh==12?1:2));
   assert((num+1)*g>=n && num*g<n);
  }
 }
 puts("PASS 4194302 TLB range encodings");
}
