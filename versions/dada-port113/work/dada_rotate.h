#ifndef DADA_ROTATE_H
#define DADA_ROTATE_H
#include <stdint.h>
#include <string.h>

/* Rotate clockwise, then flip the resulting image vertically in the same pass.
 * One worker owns [first,end) input rows and the corresponding output columns.
 * Treat interleaved Cb/Cr as a pair. Both strides are in bytes. */
static inline void
dada_front_rows(uint8_t *dst, size_t ds, const uint8_t *src, size_t ss, uint32_t w,
    uint32_t h, uint32_t first, uint32_t end, unsigned bpp)
{
	for (uint32_t y0 = first; y0 < end; y0 += 16) {
		uint32_t y1 = y0 + 16 < end ? y0 + 16 : end;
		for (uint32_t x = 0; x < w; ++x) {
			uint8_t *d = dst + (size_t)(w - 1 - x) * ds + (size_t)(h - y1) * bpp;
			for (uint32_t y = y1; y > y0; --y, d += bpp)
				memcpy(d, src + (size_t)(y - 1) * ss + (size_t)x * bpp, bpp);
		}
	}
}
#endif
