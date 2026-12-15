#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#define kBLValueMin 25u
#define kBLValueMax 2731u
#define kBLValueDefault 307u
#define kBLMilliNitsMin         5000u
#define kBLMilliNitsMid         140000u
#define kBLMilliNitsMax         400000u
#define DCS_PANEL_MIN 25u
#define DCS_PANEL_MAX 2731u
static uint64_t
dbv_to_millinits(uint64_t v)
{
	const uint64_t dbv_span = kBLValueMax - kBLValueMin;

	if (v <= kBLValueMin) {
		return kBLMilliNitsMin;
	}
	if (v >= kBLValueMax) {
		return kBLMilliNitsMax;
	}
	return kBLMilliNitsMin +
	    ((v - kBLValueMin) * (kBLMilliNitsMax - kBLMilliNitsMin) + dbv_span / 2ULL) / dbv_span;
}
static uint64_t
millinits_to_dbv(uint64_t mn)
{
	const uint64_t mn_span = kBLMilliNitsMax - kBLMilliNitsMin;

	if (mn <= kBLMilliNitsMin) {
		return kBLValueMin;
	}
	if (mn >= kBLMilliNitsMax) {
		return kBLValueMax;
	}
	return kBLValueMin +
	    ((mn - kBLMilliNitsMin) * (kBLValueMax - kBLValueMin) + mn_span / 2ULL) / mn_span;
}
static uint32_t word(uint32_t value){uint32_t words[2];
value = value < DCS_PANEL_MIN ? DCS_PANEL_MIN : value > DCS_PANEL_MAX ? DCS_PANEL_MAX : value;
	words[0] = 0xc0390003u;                         /* last, long packet; 0x39; 3 bytes */
	words[1] = 0xff000000u | (value & 0xff) << 16 | (value >> 8 & 0xff) << 8 | 0x51u;
	
assert(words[0]==0xc0390003u);
return words[1];}
int main(void) {
 uint32_t prev=0;
 for(uint32_t v=0;v<=8191;v++){
 uint32_t u=v<25?25:v>2731?2731:v;
 uint32_t m=dbv_to_millinits(v); assert(m>=prev && m>=5000 && m<=400000);prev=m;
 assert(millinits_to_dbv(m)==u);
 uint32_t b=word(v);assert((b&255)==0x51 && ((b>>8)&255)==(u>>8) && ((b>>16)&255)==(u&255));}
 assert(word(UINT32_MAX)==word(2731));
 puts("PASS O3 8192 clamp/roundtrip/packet cases + overflow bound");
}