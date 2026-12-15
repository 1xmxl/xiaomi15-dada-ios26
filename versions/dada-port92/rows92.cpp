#include <cstdint>
#include <cassert>
#include <cstring>
#include <cstdio>
#include <vector>
static struct {int y0,h;} fIsland={30,110};
static size_t invalidates;
static constexpr uint32_t kScanoutRowLimit = 2688;
struct ScanoutRowFingerprint {
	uint64_t low, high;
};
struct ScanoutRowHistory {
	uint8_t *buffer;
	uint32_t stride, height, format;
	ScanoutRowFingerprint rows[kScanoutRowLimit];
};
static ScanoutRowHistory gScanoutRows[2];

static ScanoutRowFingerprint
scanoutRowFingerprint(const uint8_t *bytes, size_t length)
{
	constexpr uint64_t prime = 0x100000001b3ULL;
	uint64_t lanes[4] = {0xcbf29ce484222325ULL, 1, 2, 3};
	// The opt-in path only handles rows aligned to a 64-byte cache line.
	for (size_t offset = 0; offset < length; offset += 64) {
		uint64_t words[8];
		__builtin_memcpy(words, bytes + offset, sizeof(words));
		for (unsigned lane = 0; lane < 4; ++lane) {
			lanes[lane] = ((lanes[lane] ^ words[lane]) * prime ^ words[lane + 4]) * prime;
		}
	}
	return {lanes[0] ^ lanes[1] * 3, lanes[2] ^ lanes[3] * 5};
}

static inline void
fbScanoutStreamCopy(uint8_t * dst, const uint8_t * src, size_t len)
{
#if defined(__aarch64__)
	if (len >= 64u && ((((uintptr_t) dst) | ((uintptr_t) src)) & 15u) == 0u) {
		size_t n = len & ~(size_t) 63u;
		const uint8_t * s = src;
		uint8_t * d = dst;

		while (n != 0u) {
			uint64_t r0, r1, r2, r3, r4, r5, r6, r7;
			__asm__ volatile (
				"ldnp %0, %1, [%8]\n\t"
				"ldnp %2, %3, [%8, #16]\n\t"
				"ldnp %4, %5, [%8, #32]\n\t"
				"ldnp %6, %7, [%8, #48]\n\t"
				"stnp %0, %1, [%9]\n\t"
				"stnp %2, %3, [%9, #16]\n\t"
				"stnp %4, %5, [%9, #32]\n\t"
				"stnp %6, %7, [%9, #48]"
				: "=&r" (r0), "=&r" (r1), "=&r" (r2), "=&r" (r3),
				  "=&r" (r4), "=&r" (r5), "=&r" (r6), "=&r" (r7)
				: "r" (s), "r" (d)
				: "memory"
			);
			s += 64;
			d += 64;
			n -= 64;
		}
		size_t rem = len & 63u;
		if (rem != 0u) {
			memcpy(d, s, rem);
		}
		return;
	}
#endif
	memcpy(dst, src, len);
}

struct RowJob {
	uint8_t scanout_mode;
	const struct fb_comp_layer *comp_layers;
	uint32_t comp_count;
	uint8_t *      scanout;
	ScanoutRowHistory *scanoutHistory;
	uint32_t *scanoutCopiedRows;
	bool scanoutRowsKnown;
	const uint8_t * pixels;
	uint32_t        stride;
	int32_t         sx, sy, sw, sh, px0, py0, px1, py1, cx0, cx1;
	bool            filter, unscaled;
};

void draw(const RowJob*job,int y0,int y1) {
const uint8_t*pixels=job->pixels;uint32_t stride=job->stride;
	if (job->scanout != NULL || job->scanout_mode == 1u) {
		const size_t offset = (size_t)y0 * stride;
		const size_t length = (size_t)(y1 - y0) * stride;
		const uint8_t *from = pixels + offset;

		if (job->scanout_mode != 2u) {
			/* Scanout slices start on cache lines. Flush this slice on its copying CPU. */
			for (uintptr_t line = (uintptr_t)from; line < (uintptr_t)from + length; line += 64) {
				++invalidates;
			}
			
		}
		if (job->scanout_mode == 1u) return;
		if (ScanoutRowHistory *history = job->scanoutHistory) {
			uint32_t copied = 0;
			int32_t first = y0;
			for (int32_t row = y0; row < y1; ++row) {
				const size_t at = (size_t)row * stride;
				const ScanoutRowFingerprint next = scanoutRowFingerprint(pixels + at, stride);
				const ScanoutRowFingerprint previous = history->rows[row];
				history->rows[row] = next;
				if ((row >= fIsland.y0 && row < fIsland.y0 + fIsland.h) || !job->scanoutRowsKnown || previous.low != next.low || previous.high != next.high) {
					continue;
				}
				const uint32_t dirty = (uint32_t)(row - first);
				if (dirty) {
					const size_t start = (size_t)first * stride;
					fbScanoutStreamCopy(job->scanout + start, pixels + start, (size_t)dirty * stride);
					copied += dirty;
				}
				first = row + 1;
			}
			if (first < y1) {
				const size_t start = (size_t)first * stride;
				fbScanoutStreamCopy(job->scanout + start, pixels + start, (size_t)(y1 - first) * stride);
				copied += (uint32_t)(y1 - first);
			}
			__atomic_fetch_add(job->scanoutCopiedRows, copied, __ATOMIC_RELAXED);
		} else {
			fbScanoutStreamCopy(job->scanout + offset, from, length);
		}
		/* Each CPU must finish its writes to the write-combining DPU buffer. */
		
		return;
	}

}
int main(){
 constexpr int W=4864,H=2670,L=W*H;
 std::vector<uint8_t> src(L),buf(L),blank(L);
 for(int i=0;i<L;i++) src[i]=(i*31+i/71)%256;
 for(int slot=0;slot<2;++slot){
 RowJob j={};uint32_t n=0;
 j.pixels=src.data();j.stride=W;j.scanoutHistory=&gScanoutRows[slot];j.scanoutCopiedRows=&n;
 auto run=[&](int mode){j.scanout_mode=mode;j.scanout=(mode==1)?nullptr:buf.data();
 for(int k=0;k<4;k++)draw(&j,k*H/4,(k+1)*H/4);};
 buf=blank;invalidates=0;
 if(slot){run(1);assert(n==0 && buf==blank);run(2);}else run(0);
 assert(n==H && buf==src && invalidates==L/64);
 j.scanoutRowsKnown=true;
 for(int i=0;i<5;i++){
 memset(buf.data()+30*W,0,110*W);
 if(i)src[(i==1?0:i==2?H-1:i==3?H/4:H/2)*W+7]^=127;
 invalidates=0;n=0;
 if(slot){run(1);run(2);}else run(0);
 assert(n==110+(i>0) && buf==src && invalidates==L/64);
 }
 j.scanoutHistory=nullptr;buf=blank;run(0);assert(buf==src);
 }
 puts("PASS ordinary/split scanout, two histories, 2670 rows, 4 slices, island refresh, edge changes, one cache pass");
}
