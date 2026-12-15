/*
 * Resting Dynamic Island anti-aliased capsule mask, ported from Redmi K90
 * (iola1999/hackios-xnu-kernel MiniFramebufferIsland.h) and adapted for Xiaomi 15 (dada)
 * 1206x2670 (@3x iPhone 17 canvas) with write-combining-friendly zero-copy interior stores.
 *
 * Pure integer arithmetic only (zero FP instructions).
 */
#ifndef _MINI_FRAMEBUFFER_ISLAND_H
#define _MINI_FRAMEBUFFER_ISLAND_H

#include <stdint.h>
#ifndef __cplusplus
#include <stdbool.h>
#endif

#define FB_ISLAND_DISPLAY_WIDTH         1206u   /* ArtworkDeviceSubType 2622 / full-height 2670, @3x */
#define FB_ISLAND_DISPLAY_HEIGHT        2622u
#define FB_ISLAND_DISPLAY_HEIGHT_DADA   2670u
#define FB_ISLAND_PANEL_WIDTH_DADA      1200u   /* Xiaomi 15 physical panel width (center x = 600) */
/* Measured on live white screen: status bar (clock/Wi-Fi/battery) vertical center = y 97.
 * Sleek 336x92 @ top=51 -> y=51..143 (center 97.0, 0.0 px offset), x=432..768 (panel-centered). */
#define FB_ISLAND_WIDTH                 336     /* 112 pt */
#define FB_ISLAND_HEIGHT                92      /* 30.67 pt (radius 46) */
#define FB_ISLAND_TOP                   51      /* 17 pt */

#define FB_ISLAND_Q                     4096    /* fixed-point scale */
#define FB_ISLAND_SUB                   16      /* 16x16 subpixel anti-aliasing */

struct fb_island_capsule {
	int64_t         l, t, r, b, radius;
};

struct fb_island_shape {
	struct fb_island_capsule island, hole;
};

struct fb_island_mask {
	uint32_t        gw, gh;
	int32_t         x0, y0, w, h;
	uint8_t *       cover;                  /* w * h */
	uint16_t *      span;                   /* per row: nz0, nz1, f0, f1 */
};

static inline struct fb_island_capsule
fb_island_capsule_of(int64_t l, int64_t t, int64_t r, int64_t b)
{
	struct fb_island_capsule c = { l, t, r, b, (r - l < b - t ? r - l : b - t) / 2 };

	return c;
}

static inline bool
fb_island_shape_for_params(uint32_t W, uint32_t H, uint32_t panelW, int32_t top, int32_t width, int32_t height,
    struct fb_island_shape * s)
{
	int64_t centerW = (panelW > 0 && panelW <= W) ? (int64_t) panelW : (int64_t) W;
	int64_t x;

	if (W != FB_ISLAND_DISPLAY_WIDTH || (H != FB_ISLAND_DISPLAY_HEIGHT && H != FB_ISLAND_DISPLAY_HEIGHT_DADA)) {
		return false;
	}
	if (width < 64 || width > (int32_t) centerW || height < 24 || height > 240 || top < 0 || top + height > (int32_t) H) {
		return false;
	}
	x = (centerW - width) / 2;
	s->island = fb_island_capsule_of(x * FB_ISLAND_Q, (int64_t) top * FB_ISLAND_Q,
	    (x + width) * FB_ISLAND_Q, (int64_t) (top + height) * FB_ISLAND_Q);
	s->hole = fb_island_capsule_of(0, 0, 0, 0);
	return true;
}

static inline bool
fb_island_shape_for_display(uint32_t W, uint32_t H, struct fb_island_shape * s)
{
	return fb_island_shape_for_params(W, H, FB_ISLAND_PANEL_WIDTH_DADA, FB_ISLAND_TOP, FB_ISLAND_WIDTH, FB_ISLAND_HEIGHT, s);
}

static inline int64_t
fb_island_sample(int64_t i, int64_t u, int64_t in, int64_t n)
{
	return ((i * FB_ISLAND_SUB + u) * 2 + 1) * in * FB_ISLAND_Q / (2 * FB_ISLAND_SUB * n);
}

static inline bool
fb_island_in(const struct fb_island_capsule * c, int64_t x, int64_t y)
{
	int64_t dx, dy;

	if (c->r <= c->l || x < c->l || x > c->r || y < c->t || y > c->b) {
		return false;
	}
	dx = x < c->l + c->radius ? c->l + c->radius - x : (x > c->r - c->radius ? x - (c->r - c->radius) : 0);
	dy = y < c->t + c->radius ? c->t + c->radius - y : (y > c->b - c->radius ? y - (c->b - c->radius) : 0);
	return dx * dx + dy * dy <= c->radius * c->radius;
}

static inline bool
fb_island_box(const struct fb_island_shape * s, uint32_t W, uint32_t H, uint32_t gw, uint32_t gh,
    int32_t * x0, int32_t * y0, int32_t * w, int32_t * h)
{
	int64_t l = s->island.l, t = s->island.t, r = s->island.r, b = s->island.b;
	int64_t gx0, gy0, gx1, gy1;

	if (s->hole.r > s->hole.l && s->hole.b > s->hole.t) {
		l = s->hole.l < l ? s->hole.l : l;
		t = s->hole.t < t ? s->hole.t : t;
		r = s->hole.r > r ? s->hole.r : r;
		b = s->hole.b > b ? s->hole.b : b;
	}
	gx0 = l * gw / ((int64_t) W * FB_ISLAND_Q);
	gy0 = t * gh / ((int64_t) H * FB_ISLAND_Q);
	gx1 = (r * gw + (int64_t) W * FB_ISLAND_Q - 1) / ((int64_t) W * FB_ISLAND_Q);
	gy1 = (b * gh + (int64_t) H * FB_ISLAND_Q - 1) / ((int64_t) H * FB_ISLAND_Q);
	gx0 = gx0 < 0 ? 0 : gx0;
	gy0 = gy0 < 0 ? 0 : gy0;
	gx1 = gx1 > (int64_t) gw ? (int64_t) gw : gx1;
	gy1 = gy1 > (int64_t) gh ? (int64_t) gh : gy1;
	if (gx1 <= gx0 || gy1 <= gy0) {
		return false;
	}
	*x0 = (int32_t) gx0;
	*y0 = (int32_t) gy0;
	*w = (int32_t) (gx1 - gx0);
	*h = (int32_t) (gy1 - gy0);
	return true;
}

static inline uint8_t
fb_island_cover(const struct fb_island_shape * s, uint32_t W, uint32_t H, uint32_t gw, uint32_t gh, int64_t gx, int64_t gy)
{
	int64_t xl = gx * W * FB_ISLAND_Q / gw, xr = (gx + 1) * W * FB_ISLAND_Q / gw;
	int64_t yt = gy * H * FB_ISLAND_Q / gh, yb = (gy + 1) * H * FB_ISLAND_Q / gh;
	const struct fb_island_capsule * c[2] = { &s->island, &s->hole };
	unsigned inside = 0;

	for (unsigned k = 0; k < 2; k++) {
		if (fb_island_in(c[k], xl, yt) && fb_island_in(c[k], xr, yt) && fb_island_in(c[k], xl, yb) &&
		    fb_island_in(c[k], xr, yb)) {
			return 255;
		}
	}
	for (int64_t v = 0; v < FB_ISLAND_SUB; v++) {
		int64_t y = fb_island_sample(gy, v, H, gh);

		for (int64_t u = 0; u < FB_ISLAND_SUB; u++) {
			int64_t x = fb_island_sample(gx, u, W, gw);

			inside += fb_island_in(&s->island, x, y) || fb_island_in(&s->hole, x, y);
		}
	}
	return (uint8_t) ((inside * 255 + FB_ISLAND_SUB * FB_ISLAND_SUB / 2) / (FB_ISLAND_SUB * FB_ISLAND_SUB));
}

static inline uint64_t
fb_island_span_at(int32_t w, int32_t h)
{
	return ((uint64_t) w * (uint64_t) h + 7u) & ~(uint64_t) 7u;
}

static inline uint64_t
fb_island_bytes(int32_t w, int32_t h)
{
	return fb_island_span_at(w, h) + (uint64_t) h * 4u * sizeof(uint16_t);
}

static inline void
fb_island_build(struct fb_island_mask * m, const struct fb_island_shape * s, uint32_t W, uint32_t H, uint32_t gw,
    uint32_t gh, int32_t x0, int32_t y0, int32_t w, int32_t h, uint8_t * store)
{
	m->gw = gw;
	m->gh = gh;
	m->x0 = x0;
	m->y0 = y0;
	m->w = w;
	m->h = h;
	m->cover = store;
	m->span = (uint16_t *) (void *) (store + fb_island_span_at(w, h));
	for (int32_t y = 0; y < h; y++) {
		uint8_t * row = m->cover + (uint64_t) y * (uint64_t) w;
		uint16_t * span = m->span + 4 * y;
		int32_t nz0 = w, nz1 = 0, f0, f1;

		for (int32_t x = 0; x < w; x++) {
			row[x] = fb_island_cover(s, W, H, gw, gh, x0 + x, y0 + y);
			if (row[x] != 0) {
				nz0 = x < nz0 ? x : nz0;
				nz1 = x + 1;
			}
		}
		nz0 = nz0 > nz1 ? nz1 : nz0;
		for (f0 = nz0; f0 < nz1 && row[f0] != 255; f0++) {
		}
		for (f1 = f0; f1 < nz1 && row[f1] == 255; f1++) {
		}
		span[0] = (uint16_t) nz0;
		span[1] = (uint16_t) nz1;
		span[2] = (uint16_t) f0;
		span[3] = (uint16_t) f1;
	}
}

static inline uint32_t
fb_island_dim(uint32_t p, uint32_t keep, bool l10r)
{
	if (l10r) {
		uint32_t b = ((p & 0x3ffu) * keep + 127u) / 255u;
		uint32_t g = ((p >> 10 & 0x3ffu) * keep + 127u) / 255u;
		uint32_t r = ((p >> 20 & 0x3ffu) * keep + 127u) / 255u;

		return (p & 0xc0000000u) | r << 20 | g << 10 | b;
	}
	uint32_t b = ((p & 0xffu) * keep + 127u) / 255u;
	uint32_t g = ((p >> 8 & 0xffu) * keep + 127u) / 255u;
	uint32_t r = ((p >> 16 & 0xffu) * keep + 127u) / 255u;

	return (p & 0xff000000u) | r << 16 | g << 8 | b;
}

/*
 * Write-combining-friendly row stamp for zero-copy DPU splash slots:
 * pure opaque stores (0xff000000 / 0xc0000000) across the ~95% solid black interior avoid
 * WC readbacks completely; only the narrow 1-4px rounded perimeter performs AA blending.
 */
static inline void
fb_island_row_zc(const struct fb_island_mask * m, int32_t y, uint32_t * row, bool l10r)
{
	int32_t r = y - m->y0;

	if ((uint32_t) r >= (uint32_t) m->h) {
		return;
	}
	const uint8_t * cover = m->cover + (uint64_t) r * (uint64_t) m->w;
	const uint16_t * span = m->span + 4 * r;
	uint32_t * to = row + m->x0;
	uint32_t black = l10r ? 0xc0000000u : 0xff000000u;
	int32_t x;

	for (x = span[0]; x < span[2]; x++) {
		to[x] = fb_island_dim(to[x], 255u - cover[x], l10r);
	}
	for (; x < span[3]; x++) {
		to[x] = black;
	}
	for (; x < span[1]; x++) {
		to[x] = cover[x] == 255 ? black : fb_island_dim(to[x], 255u - cover[x], l10r);
	}
}

#endif /* _MINI_FRAMEBUFFER_ISLAND_H */
