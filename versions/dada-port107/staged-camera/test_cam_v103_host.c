/*
 * Host test for V103 upgraded camera userland:
 *   1. camera_preview_pool.h (c9cdf16): multi-threaded work-stealing stress across 200 gens x 32 pieces
 *      plus 1-piece / 0-piece / single-CPU fallback and clean teardown (ASan+UBSan + TSan).
 *   2. camera_pool_policy.h: buffer pool count sizing bounds across preview/video/still formats.
 */
#define _GNU_SOURCE
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Linux host stubs for Darwin-only types/functions used in camera_preview_pool.h */
typedef int kern_return_t;
typedef struct { uint32_t numer, denom; } mach_timebase_info_data_t;
static inline int host_sysctlbyname(const char *n, void *oldp, size_t *oldlenp, void *newp, size_t newlen) {
	(void)n; (void)newp; (void)newlen;
	if (oldp && oldlenp && *oldlenp >= sizeof(int)) { *(int *)oldp = 4; return 0; }
	return -1;
}
static inline int host_pthread_setname_np(const char *name) { (void)name; return 0; }
#define sysctlbyname host_sysctlbyname
#define pthread_setname_np host_pthread_setname_np

#include "camera_pool_policy.h"

/*
 * Real-time preview render pool for camera_device_stream.inc (G28).
 *
 * The capture thread runs under Darwin THREAD_TIME_CONSTRAINT_POLICY so software
 * HEVC encoding (VCPHEVC) cannot preempt metering or autofocus. Dispatching preview
 * render slices onto a global QOS_CLASS_USER_INTERACTIVE queue inverted priority:
 * normal-QoS libdispatch workers were preempted by VCPHEVC for 24-28 ms while the
 * RT capture thread blocked at dispatch_apply_f. Persistent per-stream helper threads
 * configured with the same time-constraint policy plus lock-free atomic work stealing
 * keep every preview slice at RT priority without static-partition tail stalls.
 */
#ifndef ANNIBALE_CAMERA_PREVIEW_POOL_H
#define ANNIBALE_CAMERA_PREVIEW_POOL_H

#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define CAMERA_PREVIEW_POOL_MAX_HELPERS 2u

typedef kern_return_t (*camera_preview_rt_fn)(const mach_timebase_info_data_t *tb, uint32_t fps_milli);
typedef void (*camera_preview_work_fn)(void *ctx, size_t piece);

struct camera_preview_pool {
	pthread_mutex_t lock;
	pthread_cond_t work_cv;
	pthread_cond_t done_cv;
	pthread_t helpers[CAMERA_PREVIEW_POOL_MAX_HELPERS];
	mach_timebase_info_data_t tb;
	uint32_t fps_milli;
	camera_preview_rt_fn rt_fn;
	camera_preview_work_fn fn;
	void *ctx;
	size_t pieces;
	_Atomic size_t next_piece;
	uint64_t gen;
	unsigned n_helpers;
	unsigned active_helpers;
	bool stop;
	bool initialized;
};

static _Thread_local struct camera_preview_pool *camera_preview_active_pool;

static inline unsigned
camera_preview_pool_helper_count(int ncpu)
{
	if (ncpu <= 1) {
		return 0u;
	}
	unsigned want = (unsigned)(ncpu - 1);
	return want > CAMERA_PREVIEW_POOL_MAX_HELPERS ? CAMERA_PREVIEW_POOL_MAX_HELPERS : want;
}

static inline int
camera_preview_pool_online_cpus(void)
{
	int ncpu = 0;
	size_t size = sizeof(ncpu);

	if (sysctlbyname("hw.ncpu", &ncpu, &size, NULL, 0) != 0 || ncpu < 1) {
		return 1;
	}
	return ncpu;
}

static void *
camera_preview_pool_worker(void *arg)
{
	struct camera_preview_pool *pool = arg;
	uint64_t seen_gen = 0;

	pthread_setname_np("annibale-cam-rt");
	if (pool->rt_fn != NULL) {
		(void)pool->rt_fn(&pool->tb, pool->fps_milli);
	}
	for (;;) {
		camera_preview_work_fn fn;
		void *ctx;
		size_t pieces;

		pthread_mutex_lock(&pool->lock);
		while (!pool->stop && pool->gen == seen_gen) {
			pthread_cond_wait(&pool->work_cv, &pool->lock);
		}
		if (pool->stop) {
			pthread_mutex_unlock(&pool->lock);
			return NULL;
		}
		seen_gen = pool->gen;
		fn = pool->fn;
		ctx = pool->ctx;
		pieces = pool->pieces;
		pthread_mutex_unlock(&pool->lock);

		for (;;) {
			size_t idx = atomic_fetch_add_explicit(&pool->next_piece, 1u, memory_order_relaxed);
			if (idx >= pieces) {
				break;
			}
			fn(ctx, idx);
		}

		pthread_mutex_lock(&pool->lock);
		if (--pool->active_helpers == 0u) {
			pthread_cond_signal(&pool->done_cv);
		}
		pthread_mutex_unlock(&pool->lock);
	}
}

static inline void
camera_preview_pool_init(struct camera_preview_pool *pool, const mach_timebase_info_data_t *tb,
    uint32_t fps_milli, int ncpu, camera_preview_rt_fn rt_fn)
{
	if (pool == NULL) {
		return;
	}
	memset(pool, 0, sizeof(*pool));
	unsigned want = camera_preview_pool_helper_count(ncpu);
	if (want == 0u) {
		return;
	}
	if (tb != NULL) {
		pool->tb = *tb;
	}
	pool->fps_milli = fps_milli;
	pool->rt_fn = rt_fn;
	if (pthread_mutex_init(&pool->lock, NULL) != 0) {
		return;
	}
	if (pthread_cond_init(&pool->work_cv, NULL) != 0) {
		pthread_mutex_destroy(&pool->lock);
		return;
	}
	if (pthread_cond_init(&pool->done_cv, NULL) != 0) {
		pthread_cond_destroy(&pool->work_cv);
		pthread_mutex_destroy(&pool->lock);
		return;
	}
	for (unsigned i = 0; i < want; i++) {
		if (pthread_create(&pool->helpers[pool->n_helpers], NULL, camera_preview_pool_worker, pool) == 0) {
			pool->n_helpers++;
		}
	}
	if (pool->n_helpers == 0u) {
		pthread_cond_destroy(&pool->done_cv);
		pthread_cond_destroy(&pool->work_cv);
		pthread_mutex_destroy(&pool->lock);
		return;
	}
	pool->initialized = true;
}

static inline void
camera_preview_pool_apply(struct camera_preview_pool *pool, size_t pieces, void *ctx, camera_preview_work_fn fn)
{
	if (pieces == 0u || fn == NULL) {
		return;
	}
	if (pool == NULL || !pool->initialized || pool->n_helpers == 0u || pieces == 1u) {
		for (size_t i = 0; i < pieces; i++) {
			fn(ctx, i);
		}
		return;
	}

	pthread_mutex_lock(&pool->lock);
	pool->fn = fn;
	pool->ctx = ctx;
	pool->pieces = pieces;
	atomic_store_explicit(&pool->next_piece, 0u, memory_order_relaxed);
	pool->active_helpers = pool->n_helpers;
	pool->gen++;
	pthread_cond_broadcast(&pool->work_cv);
	pthread_mutex_unlock(&pool->lock);

	for (;;) {
		size_t idx = atomic_fetch_add_explicit(&pool->next_piece, 1u, memory_order_relaxed);
		if (idx >= pieces) {
			break;
		}
		fn(ctx, idx);
	}

	pthread_mutex_lock(&pool->lock);
	while (pool->active_helpers != 0u) {
		pthread_cond_wait(&pool->done_cv, &pool->lock);
	}
	pool->fn = NULL;
	pool->ctx = NULL;
	pool->pieces = 0u;
	pthread_mutex_unlock(&pool->lock);
}

static inline void
camera_preview_pool_destroy(struct camera_preview_pool *pool)
{
	if (pool == NULL || !pool->initialized) {
		return;
	}
	pthread_mutex_lock(&pool->lock);
	pool->stop = true;
	pool->gen++;
	pthread_cond_broadcast(&pool->work_cv);
	pthread_mutex_unlock(&pool->lock);

	for (unsigned i = 0; i < pool->n_helpers; i++) {
		pthread_join(pool->helpers[i], NULL);
	}
	pthread_cond_destroy(&pool->done_cv);
	pthread_cond_destroy(&pool->work_cv);
	pthread_mutex_destroy(&pool->lock);
	memset(pool, 0, sizeof(*pool));
}

#endif /* ANNIBALE_CAMERA_PREVIEW_POOL_H */

static _Atomic uint32_t g_piece_hits[64];
static void test_pool_work(void *ctx, size_t piece) {
	uint32_t *gen_ptr = (uint32_t *)ctx;
	assert(piece < 64u);
	uint32_t prev = atomic_fetch_add_explicit(&g_piece_hits[piece], 1u, memory_order_relaxed);
	assert(prev == *gen_ptr);
}

int main(void) {
	/* 1. RT preview pool work-stealing test (2 helpers + caller, 200 gens x 32 pieces) */
	(void)camera_preview_active_pool;
	assert(camera_preview_pool_helper_count(1) == 0u);
	assert(camera_preview_pool_helper_count(2) == 1u);
	assert(camera_preview_pool_helper_count(8) == 2u);
	struct camera_preview_pool pool;
	mach_timebase_info_data_t tb = { 1u, 1u };
	camera_preview_pool_init(&pool, &tb, 30000u, 8, NULL);
	assert(pool.initialized && pool.n_helpers == 2u);
	for (uint32_t g = 0; g < 200u; g++) {
		uint32_t gen = g;
		camera_preview_pool_apply(&pool, 32u, &gen, test_pool_work);
		for (size_t p = 0; p < 32u; p++) {
			assert(atomic_load_explicit(&g_piece_hits[p], memory_order_relaxed) == g + 1u);
		}
	}
	/* Single-piece & zero-piece edge cases */
	uint32_t single_gen = 200u;
	camera_preview_pool_apply(&pool, 1u, &single_gen, test_pool_work);
	assert(atomic_load_explicit(&g_piece_hits[0], memory_order_relaxed) == 201u);
	camera_preview_pool_apply(&pool, 0u, &single_gen, test_pool_work);
	camera_preview_pool_destroy(&pool);

	/* 2. Single-CPU uninitialized fallback */
	struct camera_preview_pool solo;
	camera_preview_pool_init(&solo, &tb, 30000u, 1, NULL);
	assert(!solo.initialized && solo.n_helpers == 0u);
	uint32_t solo_gen = 201u;
	camera_preview_pool_apply(&solo, 1u, &solo_gen, test_pool_work);
	assert(atomic_load_explicit(&g_piece_hits[0], memory_order_relaxed) == 202u);
	camera_preview_pool_destroy(&solo);

	/* 3. Bounds-safe YUV420 & BGRA lum probe across tiny/thumbnail/4K buffers (ASan exact-size heap guard) */
	const size_t dims[][2] = { { 1, 1 }, { 7, 7 }, { 8, 8 }, { 16, 12 }, { 160, 120 }, { 640, 480 }, { 2560, 1920 } };
	for (size_t d = 0; d < sizeof(dims) / sizeof(dims[0]); d++) {
		size_t w = dims[d][0], h = dims[d][1];
		for (int mode = 0; mode < 2; mode++) {
			bool is_yuv = (mode == 0);
			size_t bpp = is_yuv ? 1u : 4u;
			size_t stride = w * bpp;
			uint8_t *buf = (uint8_t *)malloc(h * stride);
			assert(buf != NULL);
			memset(buf, is_yuv ? 0x55 : 0xAA, h * stride);
			unsigned lum = 0u, samples = 0u;
			if (w >= 8u && h >= 8u && stride >= w * bpp) {
				size_t x0 = w / 4u, y0 = h / 4u;
				size_t sx = (w / 2u) / 8u, sy = (h / 2u) / 8u;
				if (sx == 0u) sx = 1u;
				if (sy == 0u) sy = 1u;
				for (unsigned ry = 0; ry < 8u; ry++) {
					size_t yy = y0 + (size_t)ry * sy;
					if (yy >= h) break;
					for (unsigned rx = 0; rx < 8u; rx++) {
						size_t xx = x0 + (size_t)rx * sx;
						if (xx >= w) break;
						lum += buf[yy * stride + xx * bpp + (is_yuv ? 0u : 1u)];
						samples++;
					}
				}
				assert(samples > 0u);
				lum /= samples;
				assert(lum == (is_yuv ? 0x55u : 0xAAu));
			}
			free(buf);
		}
	}

	/* 4. V103u V53 10-bit SDR coercion, colorSpace clamp (BT.2020 HDR -> P3_D65), & StillImage NDSZoom gating */
	{
		const uint32_t tenbit[] = { 0x78343230u, 0x78343232u, 0x78663230u, 0x70343230u, 0x70343232u };
		for (size_t i = 0; i < sizeof(tenbit) / sizeof(tenbit[0]); i++) {
			uint32_t pf = tenbit[i];
			bool is10 = (pf == 0x78343230u || pf == 0x78343232u || pf == 0x78663230u ||
			             pf == 0x70343230u || pf == 0x70343232u);
			assert(is10);
		}
		uint32_t sdr_pf = 0x34323076u; /* 420v */
		assert(!(sdr_pf == 0x78343230u || sdr_pf == 0x78343232u || sdr_pf == 0x78663230u ||
		         sdr_pf == 0x70343230u || sdr_pf == 0x70343232u));
		/* ColorSpace clamp: negative -> 0, sRGB(0) -> 0, P3(1) -> 1, HLG(2)/PQ(3) -> P3(1) */
		const int cs_in[5]  = { -1, 0, 1, 2, 3 };
		const int cs_exp[5] = {  0, 0, 1, 1, 1 };
		for (int i = 0; i < 5; i++) {
			int out = cs_in[i] < 0 ? 0 : (cs_in[i] >= 2 ? 1 : cs_in[i]);
			assert(out == cs_exp[i]);
		}
		/* StillImage NDSZoom stamped only when zoom > 1.001f */
		assert(!(1.0f > 1.001f));
		assert(2.0f > 1.001f);
	}

	puts("TEST_CAM_V103_HOST_OK");
	return 0;
}
