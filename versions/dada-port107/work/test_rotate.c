#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "dada_rotate.h"

static void check(unsigned w, unsigned h, unsigned bpp)
{
	size_t ss = w * bpp + 11, ds = h * bpp + 7;
	uint8_t *src = malloc(ss * h), *dst = malloc(ds * w);
	assert(src && dst);
	memset(dst, 0xaa, ds * w);
	for (size_t i = 0; i < ss * h; ++i) src[i] = (i ^ (i >> 8)) % 251;
	for (unsigned i = 24; i > 0; --i)
		dada_front_rows(dst, ds, src, ss, w, h, (i - 1) * h / 24, i * h / 24, bpp);
	for (unsigned y = 0; y < w; ++y) {
		for (unsigned x = 0; x < h; ++x)
			assert(!memcmp(dst + ds * y + x * bpp, src + ss * (h - 1 - x) + (w - 1 - y) * bpp, bpp));
		for (size_t i = h * bpp; i < ds; ++i) assert(dst[ds * y + i] == 0xaa);
	}
	free(src);
	free(dst);
}

int main(void)
{
	check(3, 2, 1);
	check(1206, 1206, 1);
	check(603, 603, 2);
	check(1080, 1920, 4);
	check(1836, 3264, 1);
	check(918, 1632, 2);
	puts("DADA_FRONT_FLIP_OK");
}
