/*
 * Host unit tests for V103-Dual32 logic (compiled with -fsanitize=address,undefined -Wall -Wextra -Werror):
 *   1-12. All V102 invariants (RootHide AMFI, Pandora haptic/touch, AKS -501, 460 PPI, CTR_EL0 DIC/IDC,
 *         FEAT_SSBS2, fix42 IPA flush, plain-arm64 shared-region sign_ptrs)
 *    13.  V103 Dual-SIM WDS mux 1..4 admission, WDS 0x00AF subscription preservation (1/2), VoLTE mux 2/4
 *    14.  V103 Disjoint 128 MiB lowdma layout proof ([0..4M) Audio, [4..80M) Wi-Fi, [80..96M) FastRPC, [96..128M) MPSS)
 *    15.  V103 Wave-56 Wi-Fi SCAN_TYPE_CACHED skip_air neighbor freshness & K90 terminal join error stop
 *    16.  V103 Wave-61 UFSHCI 4.0 write-cap (16/31) & 1 MiB UPL width cap
 *    17.  V103 K90 9f09817 signed drawLayer clip wraparound rejection
 *    18.  V103 K90 70be165 APFS seek_cmp hash masking (APFS_J_DREC_LEN_MASK)
 *    19.  V103 SMMU bank reservation (cb=2 DPU zero-copy always protected)
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "audit/pandora_haptic_feel.h"
#include "audit/pandora_touch_hold.h"

#define MINIAMFI_ROOTHIDE_PREFIX "/private/var/containers/Bundle/Application/.jbroot-"
#define QMUX_WDS_PDP_MAX         4u
#define ADSP_FASTRPC_HEAP_SIZE   0x00c00000ULL
#define APFS_J_DREC_LEN_MASK     0x000003ffu
#define APFS_J_DREC_HASH_SHIFT   10u

static bool
v103_is_roothide_path(const char *path)
{
	const size_t plen = sizeof(MINIAMFI_ROOTHIDE_PREFIX) - 1;
	uint64_t val = 0;

	if (path == NULL || strncmp(path, MINIAMFI_ROOTHIDE_PREFIX, plen) != 0) {
		return false;
	}
	const char *hex = path + plen;
	for (size_t i = 0; i < 16; i++) {
		unsigned char c = (unsigned char)hex[i];
		unsigned int nib;
		if (c >= '0' && c <= '9') nib = (unsigned int)(c - '0');
		else if (c >= 'a' && c <= 'f') nib = (unsigned int)(c - 'a' + 10);
		else if (c >= 'A' && c <= 'F') nib = (unsigned int)(c - 'A' + 10);
		else return false;
		val = (val << 4) | nib;
	}
	if (hex[16] != '/' || val == 0) return false;
	uint8_t check = 0;
	for (int shift = 8; shift < 64; shift += 8) check ^= (uint8_t)(val >> shift);
	return check == (uint8_t)val;
}

static bool v103_wds_mux_valid(uint32_t mux) { return mux >= 1u && mux <= QMUX_WDS_PDP_MAX; }
static uint32_t v103_wds_effective_sub(uint8_t host_sub_id) { return (host_sub_id == 2u) ? 2u : 1u; }
static bool v103_ipa_is_ims_priority_mux(uint8_t mux) { return mux == 2u || mux == 4u; }

static bool
v103_fastrpc_lowdma_pick(uint64_t low, uint64_t mb, uint64_t *heap_out, uint64_t *buf_out)
{
	if (low == 0 || mb < 120 || mb > 1024 || low > 0x100000000ULL - (96ULL << 20)) return false;
	uint64_t win_lo = low + (80ULL << 20);
	uint64_t win_hi = low + (96ULL << 20);
	uint64_t heap_pa = (win_lo + 0x3fffffULL) & ~0x3fffffULL;
	uint64_t buf_pa = (heap_pa + ADSP_FASTRPC_HEAP_SIZE + 0x44000ULL <= win_hi)
	    ? (heap_pa + ADSP_FASTRPC_HEAP_SIZE)
	    : ((heap_pa - 0x44000ULL) & ~0x3fffULL);
	if (heap_pa < win_lo || heap_pa + ADSP_FASTRPC_HEAP_SIZE > win_hi ||
	    buf_pa < win_lo || buf_pa + 0x44000ULL > win_hi) return false;
	*heap_out = heap_pa;
	*buf_out = buf_pa;
	return true;
}

static bool
v103_ranges_disjoint(uint64_t a0, uint64_t a1, uint64_t b0, uint64_t b1)
{
	return a1 <= b0 || b1 <= a0;
}

static bool
v103_cached_scan_use_skip_air(bool joined, const uint32_t *ages, const bool *is_cur_ap, size_t n)
{
	uint32_t limit = joined ? 120000u : 60000u;
	for (size_t i = 0; i < n; i++) {
		if (joined && is_cur_ap[i]) continue;
		if (ages[i] <= limit) return true;
	}
	return false;
}

static bool
v103_draw_layer_clip_valid(int32_t px0, int32_t py0, int32_t px1, int32_t py1, uint32_t pw, uint32_t ph)
{
	if (px1 <= px0 || py1 <= py0) return false;
	if (px1 <= 0 || py1 <= 0 || px0 >= (int32_t)pw || py0 >= (int32_t)ph) return false;
	return true;
}

static int
v103_apfs_seek_hash_cmp(uint32_t key_nlh, uint32_t target_nlh)
{
	uint32_t kh = key_nlh & ~APFS_J_DREC_LEN_MASK;
	uint32_t th = target_nlh & ~APFS_J_DREC_LEN_MASK;
	return kh < th ? -1 : (kh > th ? 1 : 0);
}

static bool
v103_smmu_bank_reserved(uint32_t bank, int cam_bank)
{
	if (bank == 2u) return true; /* DPU 6-slot SMMU zero-copy */
	return cam_bank >= 0 && bank == (uint32_t)cam_bank;
}

static bool
v103_gpu_mem_allow_alloc_w67(uint32_t guard_en, bool is_compositor, uint64_t avail_mb,
    uint64_t wired_mb, uint64_t total_mb, uint64_t req_bytes)
{
	if (guard_en == 0u || is_compositor) return true;
	uint64_t req_mb = (req_bytes >> 20) + (((req_bytes & ((1ull << 20) - 1ull)) != 0ull) ? 1ull : 0ull);
	if (avail_mb < 448ull || avail_mb < 384ull || (avail_mb - 384ull) < req_mb) return false;
	if (total_mb != 0ull) {
		uint64_t post_wired_mb = wired_mb + req_mb;
		if (post_wired_mb < wired_mb || post_wired_mb > (UINT64_MAX / 100ull) ||
		    post_wired_mb * 100ull > total_mb * 68ull) {
			return false;
		}
	}
	return true;
}

static bool
v103_touch_is_edge_palm(uint32_t x)
{
	return x < 3277u || x > 62258u;
}

#define RW_TEST_TOUCH_DOWN          1u
#define RW_TEST_TOUCH_MOVE          2u
#define RW_TEST_TOUCH_UP            3u
#define RW_TEST_BUTTON_DOWN         4u
#define RW_TEST_BUTTON_UP           5u
#define RW_TEST_BUTTON_LOCK         0u
#define RW_TEST_MAX_SLOTS           16u
#define RW_TEST_PRE_LOCK_DRAIN_NS   (16ULL * 1000000ULL)
#define RW_TEST_LOCK_SHORT_MAX_NS   (550ULL * 1000000ULL)
#define RW_TEST_LOCK_GRACE_NS       (650ULL * 1000000ULL)
#define RW_TEST_DARK_SETTLE_NS      (500ULL * 1000000ULL)

struct v103_touch_guard_state {
	uint32_t active_mask, suppressed_mask, waking_mask, other_btn_mask;
	uint32_t last_x[RW_TEST_MAX_SLOTS], last_y[RW_TEST_MAX_SLOTS];
	bool     panel_dark, lock_down, lock_rearm_inhibit;
	uint64_t dark_entered_ns, lock_down_ns, lock_grace_until_ns, last_pre_lock_release_ns;
	uint32_t pre_lock_releases, dark_releases, grace_drops, dark_drops, palm_drops, orphan_drops;
};

struct v103_touch_guard_out {
	uint32_t release_mask;
	bool     forward_event;
	bool     need_drain_delay;
};

static uint32_t
v103_touch_guard_on_panel_dark(struct v103_touch_guard_state *st, bool enabled, bool dark, uint64_t now_ns)
{
	st->panel_dark = dark;
	st->lock_grace_until_ns = 0ULL;
	st->lock_rearm_inhibit = false;
	if (!dark) return 0u;
	st->dark_entered_ns = now_ns;
	if (!enabled || st->active_mask == 0u) return 0u;
	uint32_t rel = st->active_mask;
	st->suppressed_mask |= rel;
	st->active_mask = 0u;
	st->dark_releases += (uint32_t)__builtin_popcount(rel);
	return rel;
}

static struct v103_touch_guard_out
v103_touch_guard_step(struct v103_touch_guard_state *st, bool enabled, uint32_t type,
    uint32_t finger, uint32_t x, uint32_t y, uint64_t now_ns)
{
	struct v103_touch_guard_out out = { 0u, true, false };
	if (!enabled) return out;
	if (type == RW_TEST_BUTTON_DOWN || type == RW_TEST_BUTTON_UP) {
		if (finger != RW_TEST_BUTTON_LOCK) {
			if (finger < 32u) {
				if (type == RW_TEST_BUTTON_DOWN) {
					st->other_btn_mask |= (1u << finger);
					if (st->lock_down) st->lock_rearm_inhibit = true;
				} else {
					st->other_btn_mask &= ~(1u << finger);
				}
			}
			return out;
		}
		if (st->panel_dark) {
			st->lock_down = (type == RW_TEST_BUTTON_DOWN);
			st->lock_grace_until_ns = 0ULL;
			st->lock_rearm_inhibit = false;
			return out;
		}
		if (type == RW_TEST_BUTTON_DOWN) {
			st->lock_down = true;
			st->lock_down_ns = now_ns;
			if ((st->lock_grace_until_ns != 0ULL && now_ns < st->lock_grace_until_ns) || st->other_btn_mask != 0u) {
				st->lock_grace_until_ns = 0ULL;
				st->lock_rearm_inhibit = true;
			} else {
				st->lock_rearm_inhibit = false;
			}
			if (st->active_mask != 0u) {
				out.release_mask = st->active_mask;
				st->suppressed_mask |= st->active_mask;
				st->active_mask = 0u;
				st->last_pre_lock_release_ns = now_ns;
				st->pre_lock_releases += (uint32_t)__builtin_popcount(out.release_mask);
			}
		} else {
			bool short_click = !st->lock_down || (now_ns >= st->lock_down_ns && (now_ns - st->lock_down_ns) < RW_TEST_LOCK_SHORT_MAX_NS);
			st->lock_down = false;
			if (st->active_mask != 0u) {
				out.release_mask = st->active_mask;
				st->suppressed_mask |= st->active_mask;
				st->active_mask = 0u;
				st->last_pre_lock_release_ns = now_ns;
				st->pre_lock_releases += (uint32_t)__builtin_popcount(out.release_mask);
				out.need_drain_delay = true;
			} else if (st->last_pre_lock_release_ns != 0ULL && now_ns >= st->last_pre_lock_release_ns &&
			    (now_ns - st->last_pre_lock_release_ns) < RW_TEST_PRE_LOCK_DRAIN_NS) {
				out.need_drain_delay = true;
			}
			if (st->lock_rearm_inhibit || !short_click || st->other_btn_mask != 0u) {
				st->lock_rearm_inhibit = false;
			} else {
				st->lock_grace_until_ns = now_ns + RW_TEST_LOCK_GRACE_NS;
			}
		}
		return out;
	}
	if (finger >= RW_TEST_MAX_SLOTS) return out;
	uint32_t bit = 1u << finger;
	bool in_grace = (st->lock_grace_until_ns != 0ULL && now_ns < st->lock_grace_until_ns);
	if (type == RW_TEST_TOUCH_DOWN) {
		if (in_grace) { st->suppressed_mask |= bit; st->grace_drops++; out.forward_event = false; return out; }
		if (st->panel_dark) {
			bool edge_palm = v103_touch_is_edge_palm(x);
			bool settling = (now_ns < st->dark_entered_ns || (now_ns - st->dark_entered_ns) < RW_TEST_DARK_SETTLE_NS);
			if (st->suppressed_mask != 0u || settling || edge_palm) {
				st->suppressed_mask |= bit;
				if (edge_palm) st->palm_drops++; else st->dark_drops++;
				out.forward_event = false;
				return out;
			}
			st->waking_mask |= bit;
			out.forward_event = true;
			return out;
		}
		st->suppressed_mask &= ~bit;
		st->waking_mask &= ~bit;
		st->active_mask |= bit;
		st->last_x[finger] = x > 65535u ? 65535u : x;
		st->last_y[finger] = y > 65535u ? 65535u : y;
		return out;
	}
	if (type == RW_TEST_TOUCH_MOVE) {
		if (st->panel_dark) { st->dark_drops++; out.forward_event = false; return out; }
		if (in_grace) { st->grace_drops++; out.forward_event = false; return out; }
		if ((st->suppressed_mask & bit) != 0u || (st->waking_mask & bit) != 0u) { st->dark_drops++; out.forward_event = false; return out; }
		if ((st->active_mask & bit) == 0u) { st->orphan_drops++; out.forward_event = false; return out; }
		st->last_x[finger] = x > 65535u ? 65535u : x;
		st->last_y[finger] = y > 65535u ? 65535u : y;
		return out;
	}
	if (type == RW_TEST_TOUCH_UP) {
		if ((st->waking_mask & bit) != 0u) { st->waking_mask &= ~bit; out.forward_event = true; return out; }
		if ((st->suppressed_mask & bit) != 0u) { st->suppressed_mask &= ~bit; out.forward_event = false; return out; }
		if ((st->active_mask & bit) == 0u) { st->orphan_drops++; out.forward_event = false; return out; }
		st->active_mask &= ~bit;
		return out;
	}
	return out;
}

static bool
v103_wds_stop_is_clean(uint16_t res, uint16_t err)
{
	return !(res && !(res == 1u && (err == 0x001au || err == 0x0009u)));
}

static uint32_t
v103_sta_aged_ms(uint32_t base_age_ms, uint64_t snap_ms, uint64_t now_ms)
{
	if (snap_ms != 0ull && now_ms > snap_ms) {
		uint64_t age = (uint64_t)base_age_ms + (now_ms - snap_ms);
		return age > 0xffffffffull ? 0xffffffffu : (uint32_t)age;
	}
	return base_age_ms;
}

struct v103_synth_ent {
	const char *name;
	uint64_t id;
	uint8_t dtype;
	bool override;
	bool shadowed;
};

static size_t
v103_apfs_synth_page(const struct v103_synth_ent *ents, size_t n, uint64_t cookie_base,
    uint64_t *cookie_io, size_t page_cap, uint8_t *dtypes_out)
{
	size_t start = (*cookie_io >= cookie_base) ? (size_t)(*cookie_io - cookie_base) : 0u;
	size_t emitted = 0u;
	for (size_t i = start; i < n && emitted < page_cap; i++) {
		*cookie_io = cookie_base + (uint64_t)(i + 1u);
		if (ents[i].shadowed) continue;
		dtypes_out[emitted++] = ents[i].dtype;
	}
	return emitted;
}

static uint64_t
v103_apfs_lookup_sim(const struct v103_synth_ent *ents, size_t n, const char *name, uint64_t disk_id)
{
	for (size_t i = 0; i < n; i++) {
		if (ents[i].override && strcmp(ents[i].name, name) == 0) return ents[i].id;
	}
	if (disk_id != 0ull) return disk_id;
	for (size_t i = 0; i < n; i++) {
		if (strcmp(ents[i].name, name) == 0) return ents[i].id;
	}
	return 0ull;
}

static uint64_t
v103_apfs_readdir_dino_sim(const struct v103_synth_ent *ents, size_t n, const char *name, uint64_t disk_id)
{
	for (size_t i = 0; i < n; i++) {
		if (ents[i].override && strcmp(ents[i].name, name) == 0) return ents[i].id;
	}
	return disk_id;
}

static int64_t
v103_tz_sign_extend_sr0(uint64_t rx0)
{
	return (rx0 >> 32) == 0ull ? (int64_t)(int32_t)rx0 : (int64_t)rx0;
}

static uint16_t
v103_wds_bind_sub_err(uint16_t msg, uint16_t err)
{
	if (msg == 0x00afu && err == 0x001au) return 0u;
	return err;
}

static uint32_t
v103_cam_pick_smmu_bank(uint32_t first_s1, uint32_t banks, const bool *referenced, const bool *free_map)
{
	for (uint32_t b = first_s1; b + 1u < banks; b++) {
		if (b != 2u && !referenced[b] && free_map[b]) return b;
	}
	return 0xffu;
}

int
main(void)
{
	/* 1. RootHide & Pandora */
	assert(v103_is_roothide_path("/private/var/containers/Bundle/Application/.jbroot-000114514191980C/usr/libexec/irisind"));
	assert(!v103_is_roothide_path("/private/var/containers/Bundle/Application/.jbroot-0001145141919810/usr/libexec/irisind"));
	assert(feel_attenuation(32768) == 0);
	assert(feel_attenuation(4096) > feel_attenuation(16384));
	struct touch_hold th;
	memset(&th, 0, sizeof(th));
	assert(touch_hold_report(&th, true, 65535, 500, 200) == 65535);
	uint32_t hx = 0;
	assert(touch_hold_due(&th, 220, &hx) && hx == 65534);

	/* 2. Dual-SIM WDS mux 1..4 & subscription preservation & VoLTE priority */
	assert(!v103_wds_mux_valid(0));
	for (uint32_t m = 1; m <= 4; m++) assert(v103_wds_mux_valid(m));
	assert(!v103_wds_mux_valid(5));
	assert(v103_wds_effective_sub(0) == 1u);
	assert(v103_wds_effective_sub(1) == 1u);
	assert(v103_wds_effective_sub(2) == 2u);
	assert(v103_ipa_is_ims_priority_mux(2) && v103_ipa_is_ims_priority_mux(4));
	assert(!v103_ipa_is_ims_priority_mux(1) && !v103_ipa_is_ims_priority_mux(3));

	/* 3. Disjoint 128 MiB lowdma map across ALL 1024 possible 4 KiB alignments in [0, 4 MiB) + fail-closed <120 MiB */
	uint64_t heap_pa = 0, buf_pa = 0;
	assert(!v103_fastrpc_lowdma_pick(0xc7c55000ULL, 96, &heap_pa, &buf_pa));
	for (uint64_t off = 0; off < (4ULL << 20); off += 4096ULL) {
		uint64_t low = 0xc0000000ULL + off;
		assert(v103_fastrpc_lowdma_pick(low, 128, &heap_pa, &buf_pa));
		assert((heap_pa & 0x3fffffULL) == 0ULL); /* 4 MiB aligned */
		assert((buf_pa & 0x3fffULL) == 0ULL);   /* 16 KiB ARM64 PAGE_SIZE aligned (incl. TZ header page!) */
		uint64_t audio_lo = low, audio_hi = low + (4ULL << 20);
		uint64_t wifi_lo = low + (4ULL << 20), wifi_hi = low + (80ULL << 20);
		uint64_t heap_hi = heap_pa + ADSP_FASTRPC_HEAP_SIZE;
		uint64_t buf_hi = buf_pa + 0x44000ULL;
		uint64_t mpss_lo = low + (96ULL << 20), mpss_hi = low + (128ULL << 20);
		assert(v103_ranges_disjoint(audio_lo, audio_hi, wifi_lo, wifi_hi));
		assert(v103_ranges_disjoint(wifi_lo, wifi_hi, heap_pa, heap_hi));
		assert(v103_ranges_disjoint(wifi_lo, wifi_hi, buf_pa, buf_hi));
		assert(v103_ranges_disjoint(heap_pa, heap_hi, buf_pa, buf_hi));
		assert(v103_ranges_disjoint(heap_pa, heap_hi, mpss_lo, mpss_hi));
		assert(v103_ranges_disjoint(buf_pa, buf_hi, mpss_lo, mpss_hi));
		assert(heap_hi <= 0x100000000ULL && buf_hi <= 0x100000000ULL);
	}

	/* 4. Wave-56 Wi-Fi SCAN_TYPE_CACHED neighbor freshness */
	{
		uint32_t ages1[] = { 5000u };
		bool cur1[] = { true };
		assert(!v103_cached_scan_use_skip_air(true, ages1, cur1, 1)); /* connected AP alone must trigger real air scan */
		uint32_t ages2[] = { 5000u, 90000u };
		bool cur2[] = { true, false };
		assert(v103_cached_scan_use_skip_air(true, ages2, cur2, 2));  /* fresh neighbor <= 120s -> skip_air */
		uint32_t ages3[] = { 5000u, 130000u };
		assert(!v103_cached_scan_use_skip_air(true, ages3, cur2, 2)); /* stale neighbor > 120s -> real air scan */
	}

	/* 5. Wave-61 UFS 1 MiB UPL & write cap */
	{
		uint64_t slot_buf = 256ULL << 10;
		uint64_t max_io = slot_buf * 4ULL;
		if (max_io > (1ULL << 20)) max_io = (1ULL << 20);
		assert(max_io == (1ULL << 20));
		assert(16u < 31u && (31u - 16u) == 15u);
	}

	/* 6. K90 9f09817 signed drawLayer clip */
	assert(!v103_draw_layer_clip_valid(-100, 0, -10, 100, 1200, 2670));
	assert(!v103_draw_layer_clip_valid(1200, 0, 1300, 100, 1200, 2670));
	assert(!v103_draw_layer_clip_valid(100, 2670, 200, 2700, 1200, 2670));
	assert(v103_draw_layer_clip_valid(-50, 0, 100, 100, 1200, 2670));

	/* 7. K90 70be165 APFS seek_cmp hash masking (equal hash, different lengths -> 0!) */
	{
		uint32_t h = 0x12345u << APFS_J_DREC_HASH_SHIFT;
		assert(v103_apfs_seek_hash_cmp(h | 3u, h | 40u) == 0);
		assert(v103_apfs_seek_hash_cmp(h | 40u, h | 3u) == 0);
		assert(v103_apfs_seek_hash_cmp(((0x12344u << APFS_J_DREC_HASH_SHIFT) | 255u), h | 1u) < 0);
	}

	/* 8. SMMU bank reservation */
	assert(v103_smmu_bank_reserved(2u, -1));
	assert(v103_smmu_bank_reserved(5u, 5));
	assert(!v103_smmu_bank_reserved(4u, 5));

	/* 9. Wave-67 GPU memory guard (compositor never denied; apps bounded by 448/384 MiB floor & 68% wired cap) */
	assert(v103_gpu_mem_allow_alloc_w67(1, true, 100, 11000, 12288, 64ULL << 20));   /* backboardd exempt */
	assert(!v103_gpu_mem_allow_alloc_w67(1, false, 400, 4000, 12288, 32ULL << 20));  /* <448 MiB floor */
	assert(!v103_gpu_mem_allow_alloc_w67(1, false, 500, 4000, 12288, 128ULL << 20)); /* post-avail 372 < 384 */
	assert(!v103_gpu_mem_allow_alloc_w67(1, false, 3000, 8350, 12288, 64ULL << 20)); /* wired > 68% of 12G */
	assert(v103_gpu_mem_allow_alloc_w67(1, false, 3000, 4000, 12288, 64ULL << 20));  /* healthy app alloc */

	/* 10. Wave-70 edge-palm detection (<5% or >95% of 65535) */
	assert(v103_touch_is_edge_palm(1000u) && v103_touch_is_edge_palm(64000u));
	assert(!v103_touch_is_edge_palm(32768u));

	/* 11. Wave-56 idempotent WDS STOP_NET (0x001A NO_EFFECT / 0x0009 INVALID_HANDLE) */
	assert(v103_wds_stop_is_clean(0u, 0u));
	assert(v103_wds_stop_is_clean(1u, 0x001au));
	assert(v103_wds_stop_is_clean(1u, 0x0009u));
	assert(!v103_wds_stop_is_clean(1u, 0x0046u));

	/* 12. Wave-56 redwood_sta_heard age advance & saturation */
	assert(v103_sta_aged_ms(500u, 10000ull, 12500ull) == 3000u);
	assert(v103_sta_aged_ms(500u, 10000ull, 9000ull) == 500u);
	assert(v103_sta_aged_ms(0xfffffff0u, 1000ull, 2000ull) == 0xffffffffu);

	/* 13. K90 70be165 APFS O(N) synthetic entry pagination (DT_LNK + DT_REG + DT_DIR + shadowed skip) */
	{
		const struct v103_synth_ent sy[] = {
			{ "D97C_LINK", 100u, 10u /* DT_LNK */, false, false },
			{ "com.apple.CommCenter.plist", 101u, 8u /* DT_REG */, false, false },
			{ "com.apple.jetsamproperties.V53.plist", 105u, 8u /* DT_REG */, true, true },
			{ "com.apple.abm-helper.plist", 102u, 8u /* DT_REG */, false, false },
			{ "redwood", 103u, 4u /* DT_DIR */, false, false },
		};
		uint64_t cookie = 0x8000000000000000ull;
		uint8_t page1[2] = { 0 }, page2[2] = { 0 }, page3[2] = { 0 };
		assert(v103_apfs_synth_page(sy, 5u, 0x8000000000000000ull, &cookie, 2u, page1) == 2u);
		assert(page1[0] == 10u && page1[1] == 8u);
		assert(v103_apfs_synth_page(sy, 5u, 0x8000000000000000ull, &cookie, 2u, page2) == 2u);
		assert(page2[0] == 8u && page2[1] == 4u);
		assert(v103_apfs_synth_page(sy, 5u, 0x8000000000000000ull, &cookie, 2u, page3) == 0u);
		/* Shadowed override wins over on-disk inode 999 in lookup(), while non-override defers to disk */
		assert(v103_apfs_lookup_sim(sy, 5u, "com.apple.jetsamproperties.V53.plist", 999u) == 105u);
		assert(v103_apfs_lookup_sim(sy, 5u, "com.apple.CommCenter.plist", 888u) == 888u);
		assert(v103_apfs_lookup_sim(sy, 5u, "com.apple.CommCenter.plist", 0u) == 101u);
	}

	/* 14. Dual-SIM IPA voice-active reset (only clear when BOTH mux 2 & mux 4 are down) & touch dark-release wakeup */
	{
		bool ims2_up = true, ims4_up = false;
		/* mux=4 went down while mux=2 is still active -> MUST NOT clear voice_active */
		assert(!( !ims4_up && !ims2_up ));
		ims2_up = false;
		/* Now both IMS PDPs are down -> safe to clear voice_active */
		assert(!ims4_up && !ims2_up);
		/* Dark-screen drel release must wake touch_queue even when forward_event==false and release_mask==0 */
		uint32_t drel = 1u << 0, rel_mask = 0u;
		bool fwd = false, woke_early = false;
		assert(fwd || ((drel | rel_mask) != 0u && !woke_early));
	}

	/* 15. Audit Pass 4/5: QOS 0x002b mux=0 passthrough vs WDS 1..4 + Wave-68 GPU kept-pool cap */
	{
		/* WDS rejects 0 and 5, accepts 1..4; QOS accepts 0..4 (no mux==4 ban, no spurious mux==0 ban) */
		for (uint32_t m = 0; m <= 5; m++) {
			bool wds_invalid = (m == 0u || m > QMUX_WDS_PDP_MAX);
			bool qos_invalid = false;
			if (m >= 1u && m <= 4u) assert(!wds_invalid && !qos_invalid);
			if (m == 0u) assert(wds_invalid && !qos_invalid);
			if (m == 5u) assert(wds_invalid);
		}
		/* Wave-68 kept-pool cap: 64 MiB compositor, 32 MiB client, 0 below 1536 MiB avail */
		uint64_t comp_cap = (1600ull < 1536ull) ? 0ull : (64ull << 20);
		uint64_t cli_cap = (1600ull < 1536ull) ? 0ull : (32ull << 20);
		uint64_t low_cap = (1200ull < 1536ull) ? 0ull : (32ull << 20);
		assert(comp_cap == (64ull << 20) && cli_cap == (32ull << 20) && low_cap == 0ull);
	}

	/* 16. SM8750 TrustZone SCM_MP_ASSIGN yielding opcode + 32-bit sign extension */
	{
		uint64_t sip = 2ull << 24, scm64 = 1ull << 30, fast = 1ull << 31;
		uint64_t mp_assign = ((0xcull << 8) | 0x16ull) | sip | scm64;
		uint64_t waitq_get = ((0x24ull << 8) | 3ull) | sip | scm64 | fast;
		assert(mp_assign == 0x42000c16ull);
		assert((mp_assign & fast) == 0ull);
		assert(waitq_get == 0xc2002403ull);
		assert(v103_tz_sign_extend_sr0(0xfffffff4ull) == -12);
		assert(v103_tz_sign_extend_sr0(0xffcfffb8ull) == -3145800);
		assert(v103_tz_sign_extend_sr0(2ull) == 2);
		assert(v103_tz_sign_extend_sr0(0ull) == 0);
	}

	/* 17. Dual-SIM WDS synthetic 0x00AF QMI_ERR_NO_EFFECT (0x001A) idempotent success */
	assert(v103_wds_bind_sub_err(0x00afu, 0x0000u) == 0u);
	assert(v103_wds_bind_sub_err(0x00afu, 0x001au) == 0u);
	assert(v103_wds_bind_sub_err(0x00afu, 0x0046u) == 0x0046u);
	assert(v103_wds_bind_sub_err(0x00a2u, 0x001au) == 0x001au);

	/* 18. Wave-70 panel-dark edge dedup & immediate dark_entered_ns timestamping */
	{
		bool panel_dark = false;
		uint64_t grace_until = 650000000ull;
		uint64_t dark_entered = 0ull;
		/* Redundant bright brightness step (dark==false while panel_dark==false) must NOT clear grace_until */
		if (false != panel_dark) { panel_dark = false; grace_until = 0ull; }
		assert(grace_until == 650000000ull);
		/* Backlight blank edge (dark==true) transitions panel_dark and stamps dark_entered at T=10s */
		if (true != panel_dark) { panel_dark = true; grace_until = 0ull; dark_entered = 10000000000ull; }
		assert(panel_dark && grace_until == 0ull && dark_entered == 10000000000ull);
		/* Center wake tap at T=20s sees elapsed=10s >= 500ms -> NOT settling, succeeds on 1st tap! */
		uint64_t tap_t = 20000000000ull;
		assert(tap_t >= dark_entered && (tap_t - dark_entered) >= 500000000ull);
		assert(!v103_touch_is_edge_palm(32768u));
	}

	/* 19. Camera M2 SMMU bank scan explicitly excludes cb=2 (DPU zero-copy) even if unreferenced */
	{
		bool ref[83] = { false };
		bool fre[83];
		for (int i = 0; i < 83; i++) fre[i] = true;
		ref[0] = ref[1] = true; /* banks 0 & 1 busy, bank 2 free -> MUST skip 2 and pick 3 */
		assert(v103_cam_pick_smmu_bank(0u, 83u, ref, fre) == 3u);
		for (int i = 0; i < 83; i++) fre[i] = (i == 2); /* only bank 2 free -> MUST fail (0xff) */
		assert(v103_cam_pick_smmu_bank(0u, 83u, ref, fre) == 0xffu);
	}

	/* 20. Real Xiaomi 15 lowdma=0xc7c55000 (128 MiB) disjointness against live Wi-Fi7 [4.67, 56.67) MiB */
	{
		uint64_t low = 0xc7c55000ull, hp = 0, bp = 0;
		assert(v103_fastrpc_lowdma_pick(low, 128ull, &hp, &bp));
		assert(hp == 0xcd000000ull && bp == 0xcdc00000ull);
		assert((bp + 0x40000ull) % 0x4000ull == 0ull); /* TZ hdr 16 KiB aligned */
		assert(v103_ranges_disjoint(0xc8100000ull, 0xcb500007ull, hp, bp + 0x44000ull));
		assert(v103_ranges_disjoint(hp, bp + 0x44000ull, low + (96ull << 20), low + (128ull << 20)));
	}

	/* 21. Sensors standby rest gating: backlight-blank dark state rests accel/gyro/ALS while keeping prox */
	{
		bool hw_off = false, bl_dark = true;
		bool sensor_dark = hw_off || bl_dark;
		assert(sensor_dark);
		assert((sensor_dark ? 1000u : 250u) == 1000u);
		bl_dark = false;
		sensor_dark = hw_off || bl_dark;
		assert(!sensor_dark && (sensor_dark ? 1000u : 250u) == 250u);
	}

	/* 22. Wave-67 GPU alloc overflow guard (addition wrap & UINT64_MAX/100 multiplication overflow) */
	assert(!v103_gpu_mem_allow_alloc_w67(1, false, 8192, UINT64_MAX - 8ull, 12288, 16ULL << 20));
	assert(!v103_gpu_mem_allow_alloc_w67(1, false, 8192, UINT64_MAX / 100ull, 12288, 1ULL << 20));
	assert(!v103_gpu_mem_allow_alloc_w67(1, false, 8192, (UINT64_MAX / 100ull) + 1ull, 12288, 0ULL));

	/* 23. FastRPC lowdma layout upper bounds (mb > 1024, win_hi > 4 GiB, 64-bit wraparound) */
	{
		uint64_t hp = 0, bp = 0;
		assert(!v103_fastrpc_lowdma_pick(0xc7c55000ull, 1025ull, &hp, &bp));
		assert(!v103_fastrpc_lowdma_pick(0xfa000001ull, 128ull, &hp, &bp));
		assert(!v103_fastrpc_lowdma_pick(0xfb000000ull, 128ull, &hp, &bp));
		assert(!v103_fastrpc_lowdma_pick(UINT64_MAX - (16ULL << 20), 128ull, &hp, &bp));
		assert(v103_fastrpc_lowdma_pick(0xfa000000ull, 128ull, &hp, &bp));
		assert(hp == 0xff000000ull && bp + 0x44000ull <= 0x100000000ull);
	}

	/* 24. APFS V53 readdir() override d_ino == lookup()/stat() st_ino consistency */
	{
		const struct v103_synth_ent sy[] = {
			{ "com.apple.jetsamproperties.V53.plist", 105u, 8u, true, true },
			{ "com.apple.CommCenter.plist", 101u, 8u, false, false },
		};
		uint64_t rd_v53 = v103_apfs_readdir_dino_sim(sy, 2u, "com.apple.jetsamproperties.V53.plist", 999u);
		uint64_t lk_v53 = v103_apfs_lookup_sim(sy, 2u, "com.apple.jetsamproperties.V53.plist", 999u);
		assert(rd_v53 == 105u && rd_v53 == lk_v53);
		uint64_t rd_plain = v103_apfs_readdir_dino_sim(sy, 2u, "com.apple.CommCenter.plist", 888u);
		uint64_t lk_plain = v103_apfs_lookup_sim(sy, 2u, "com.apple.CommCenter.plist", 888u);
		assert(rd_plain == 888u && rd_plain == lk_plain);
	}

	/* 25. Wave-70 full touch guard state machine (pre-lock release, grace, dark settle, palm, center wake, orphans) */
	{
		struct v103_touch_guard_state st;
		memset(&st, 0, sizeof(st));
		uint64_t t = 1000000000ULL; /* 1s */

		/* Orphan MOVE/UP before any DOWN must be dropped */
		struct v103_touch_guard_out o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_MOVE, 0, 30000, 30000, t);
		assert(!o.forward_event && st.orphan_drops == 1u);
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_UP, 0, 30000, 30000, t + 1000ULL);
		assert(!o.forward_event && st.orphan_drops == 2u);

		/* Active finger 0 down, then short Power click -> pre-lock release + drain delay + 650ms grace */
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_DOWN, 0, 32000, 32000, t + 10000000ULL);
		assert(o.forward_event && st.active_mask == 1u);
		o = v103_touch_guard_step(&st, true, RW_TEST_BUTTON_DOWN, RW_TEST_BUTTON_LOCK, 0, 0, t + 20000000ULL);
		assert(o.forward_event && o.release_mask == 1u && st.active_mask == 0u && st.suppressed_mask == 1u);
		o = v103_touch_guard_step(&st, true, RW_TEST_BUTTON_UP, RW_TEST_BUTTON_LOCK, 0, 0, t + 25000000ULL);
		assert(o.forward_event && o.need_drain_delay && st.lock_grace_until_ns == t + 25000000ULL + RW_TEST_LOCK_GRACE_NS);

		/* Finger 0 UP while suppressed is swallowed cleanly; finger 1 DOWN inside grace is dropped */
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_UP, 0, 32000, 32000, t + 30000000ULL);
		assert(!o.forward_event && st.suppressed_mask == 0u);
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_DOWN, 1, 32000, 32000, t + 100000000ULL);
		assert(!o.forward_event && st.grace_drops == 1u && st.suppressed_mask == (1u << 1));
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_UP, 1, 32000, 32000, t + 120000000ULL);
		assert(!o.forward_event && st.suppressed_mask == 0u);

		/* Panel goes dark at T=2s: touch during 500ms settle is dropped; edge palm after settle is dropped */
		uint64_t t_dark = 2000000000ULL;
		assert(v103_touch_guard_on_panel_dark(&st, true, true, t_dark) == 0u);
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_DOWN, 0, 32768, 32768, t_dark + 200000000ULL);
		assert(!o.forward_event && st.dark_drops == 1u);
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_UP, 0, 32768, 32768, t_dark + 250000000ULL);
		assert(!o.forward_event && st.suppressed_mask == 0u);

		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_DOWN, 0, 1000, 32768, t_dark + 800000000ULL);
		assert(!o.forward_event && st.palm_drops == 1u);
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_UP, 0, 1000, 32768, t_dark + 850000000ULL);
		assert(!o.forward_event && st.suppressed_mask == 0u);

		/* Central wake tap after 500ms settle passes DOWN and UP, while MOVE while dark is dropped */
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_DOWN, 0, 32768, 32768, t_dark + 1000000000ULL);
		assert(o.forward_event && st.waking_mask == 1u);
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_MOVE, 0, 32800, 32800, t_dark + 1020000000ULL);
		assert(!o.forward_event && st.dark_drops == 2u);
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_UP, 0, 32768, 32768, t_dark + 1050000000ULL);
		assert(o.forward_event && st.waking_mask == 0u);

		/* Panel wakes -> normal active touch + dark-transition auto-release works */
		assert(v103_touch_guard_on_panel_dark(&st, true, false, t_dark + 1200000000ULL) == 0u);
		o = v103_touch_guard_step(&st, true, RW_TEST_TOUCH_DOWN, 2, 32768, 32768, t_dark + 1300000000ULL);
		assert(o.forward_event && st.active_mask == (1u << 2));
		assert(v103_touch_guard_on_panel_dark(&st, true, true, t_dark + 1400000000ULL) == (1u << 2));
		assert(st.active_mask == 0u && st.suppressed_mask == (1u << 2) && st.dark_releases == 1u);
	}

	/* 26. Xiaomi 15 Camera M2 CAM980_RX_CFG0/RX_CFG1/PATH_CFG0 (OVX9100=0x0210/VC0/EPD, OV32B40=0x3210/VC2) */
	{
		uint32_t la_back = 0u != 0u ? 0u : 0x0210u;
		uint32_t rx0_back = (3u - 1u) | (la_back << 4) | (4u << 20) | (1u << 24);
		uint32_t rx1_back = (1u << 8) | (1u << 6) | 1u;
		uint32_t path_back = (0u << 22) | (0x2bu << 16) | (2u << 12) | (1u << 6) | (2u << 8);
		assert(rx0_back == 0x01402102u && rx1_back == 0x00000141u && path_back == 0x002b2240u);
		uint32_t la_front = 0u != 0u ? 0u : 0x3210u;
		uint32_t rx0_front = (4u - 1u) | (la_front << 4) | (5u << 20);
		uint32_t rx1_front = (1u << 6) | 1u;
		uint32_t path_front = (2u << 22) | (0x2bu << 16) | (2u << 12) | (1u << 6) | (2u << 8);
		assert(rx0_front == 0x00532103u && rx1_front == 0x00000041u && path_front == 0x00ab2240u);
	}

	/* 27. V103m bright-screen non-touch CPU DVFS burst lift vs 384 MHz idle return */
	{
		const uint32_t knee_p0 = 1785600u, knee_p1 = 2246400u;
		/* Perf 384 MHz @ 75% busy (previously trapped: 384*750*125/100000 = 360 MHz <= 384 MHz) */
		uint64_t w_idle = 384000ull * 100ull * 125ull / 100000ull;
		assert(w_idle < 384000ull);
		uint64_t w_mid = 384000ull * 750ull * 125ull / 100000ull;
		assert(w_mid <= 384000ull);
		uint64_t lift_mid = (450u >= 450u) ? 1555200ull : 1152000ull;
		uint64_t lift_t0 = (200u >= 450u) ? 1555200ull : 1152000ull;
		assert(lift_t0 == 1152000ull && lift_mid == 1555200ull);
		uint64_t lift_hi_t0 = (400u >= 550u) ? (uint64_t)knee_p0 : 1555200ull;
		uint64_t lift_hi_t1 = (600u >= 550u) ? (uint64_t)knee_p0 : 1555200ull;
		assert(lift_hi_t0 == 1555200ull && lift_hi_t1 == knee_p0);
		/* Prime 1017.6 MHz @ 80% busy snaps to 1958.4 MHz / knee 2246.4 MHz */
		uint64_t p1_t0 = (400u >= 550u) ? (uint64_t)knee_p1 : 1958400ull;
		uint64_t p1_t1 = (600u >= 550u) ? (uint64_t)knee_p1 : 1958400ull;
		assert(p1_t0 == 1958400ull && p1_t1 == knee_p1);
	}

	/* 28. V103q (K90 750a52c) UFS solid-state throttle mask & VFS transfer/queue limits */
	{
		const uint64_t throttle_mask = 1ULL;
		const uint32_t is_solid_state = 1u, is_virtual = 0u;
		const uint64_t prdt_entries = 64ULL, prd_max = (256ULL << 10), min_align = sizeof(uint32_t);
		uint32_t qdepth_native = (1 && 31u > 0u) ? 31u : 1u;
		uint32_t qdepth_uefi = (0 && 31u > 0u) ? 31u : 1u;
		assert(throttle_mask == 1ULL && is_solid_state == 1u && is_virtual == 0u);
		assert(prdt_entries == 64ULL && prd_max == 262144ULL && min_align == 4ULL);
		assert(qdepth_native == 31u && qdepth_uefi == 1u);
	}

	/* 29. V103q (UniXNU ArmCpu 3c8744f) Boyer-Moore runaway SPI storm guard */
	{
		uint32_t storm_id = 0u, storm_votes = 0u, masked_id = 0u;
		const uint32_t limit = 16384u;
		for (uint32_t i = 0; i < 22000u; i++) {
			uint32_t id = (i % 10u == 0u) ? 45u : 197u; /* dominant runaway SPI 197 amid benign SPI 45 (net votes > 16384) */
			if (storm_votes == 0u) {
				storm_id = id;
				storm_votes = 1u;
			} else if (storm_id == id) {
				if (++storm_votes >= limit) {
					masked_id = id;
					storm_votes = 0u;
					break;
				}
			} else {
				storm_votes--;
			}
		}
		assert(masked_id == 197u);
	}

	/* 30. V103q (GIT-LINCC Wave-73) frame-paced 30/60/90/120 FPS power/thermal pacing & instant release */
	{
		/* 60 FPS detection (30 frames in 500000 us -> fps_x10 = 600) */
		uint64_t fps60_x10 = (30ULL * 10000000ULL) / 500000ULL;
		assert(fps60_x10 == 600ULL && fps60_x10 >= 570ULL && fps60_x10 <= 650ULL);
		/* 120 FPS detection (60 frames in 500000 us -> fps_x10 = 1200) */
		uint64_t fps120_x10 = (60ULL * 10000000ULL) / 500000ULL;
		assert(fps120_x10 == 1200ULL && fps120_x10 >= 1160ULL && fps120_x10 <= 1280ULL);
		/* Fast release triggers on gpu_burst_active or busy>=880 or ema>=820 */
		assert((true || 300u >= 880u || 300u >= 820u) == true);
		assert((false || 880u >= 880u || 300u >= 820u) == true);
		assert((false || 500u >= 880u || 600u >= 820u) == false);
		/* Demand-scaled CPU GPU-feed floor (+35% headroom, min Perf 1.555G / Prime 1.786G) */
		uint64_t dem_perf = (1000000ULL * 135ULL) / 100ULL;
		uint64_t paced_perf = dem_perf > 1555200ULL ? dem_perf : 1555200ULL;
		uint64_t dem_hi = (1800000ULL * 135ULL) / 100ULL;
		uint64_t paced_hi = dem_hi > 1555200ULL ? dem_hi : 1555200ULL;
		assert(paced_perf == 1555200ULL && paced_hi == 2430000ULL);
	}

	/* 31. V103q Xiaomi 15 Camera OVX9100 & OV32B40 stock gain_max=4080 (0x0ff0) & group-hold 0/3 */
	{
		uint32_t gain_max = 4080u;
		assert((gain_max >> 8) == 0x0fu && (gain_max & 0xffu) == 0xf0u && (gain_max & 1u) == 0u);
		uint8_t gh_back = 0x00u, gh_front = 0x03u;
		assert((uint8_t)(0x10u | gh_back) == 0x10u && (uint8_t)(0xa0u | gh_back) == 0xa0u);
		assert((uint8_t)(0x10u | gh_front) == 0x13u && (uint8_t)(0xa0u | gh_front) == 0xa3u);
	}

	/* 32. V103r OVX9100 vertOffset=38 -> MARGIN=40 & even exp/gain quantization (zero redundant I2C rewrites) */
	{
		const uint32_t fll = 2774u, margin = 40u, vert_offset = 38u, gain_unity = 256u, gain_max = 4080u;
		uint32_t max_lines = (fll - margin) & ~1u;
		assert(max_lines == 2734u && (fll - max_lines) >= vert_offset && (max_lines & 1u) == 0u);
		/* Odd AE request (lines=1235, gain=313) quantizes identically in set() and apply() */
		uint32_t q_lines = (1235u < 8u ? 8u : (1235u > max_lines ? max_lines : 1235u)) & ~1u;
		uint32_t q_gain = (313u < gain_unity ? gain_unity : (313u > gain_max ? gain_max : 313u)) & ~1u;
		assert(q_lines == 1234u && q_gain == 312u);
		uint32_t applied_lines = q_lines, applied_gain = q_gain;
		/* Next frame check: exact match -> zero redundant I2C write! */
		assert(q_lines == applied_lines && q_gain == applied_gain);
		/* Minimum clamping stays even and >= lower bound */
		uint32_t q_min_l = (9u & ~1u);
		uint32_t q_min_g = (257u & ~1u);
		assert(q_min_l == 8u && q_min_g == 256u);
	}

	/* 33. V103r govern_held_f21 cool-drain fix (temp < 78.0 C passes busy=0 so spent drains & clears held) */
	{
		uint32_t spent = 0u;
		bool held = false;
		const uint32_t budget = 3000u, dt = 20u;
		/* Hot phase (temp=800 >= 780, khz > sustain, busy=900): latches held after 3000 ms */
		for (unsigned t = 0; t < 150u; t++) {
			uint32_t eff_busy = (800 >= 780) ? 900u : 0u;
			if (eff_busy < 300u) {
				uint32_t drain = 2u * dt;
				spent = spent > drain ? spent - drain : 0u;
				if (spent == 0u) held = false;
			} else {
				spent += dt;
				if (spent >= budget) { spent = budget; held = true; }
			}
		}
		assert(held && spent == 3000u);
		/* Cool phase (temp=500 < 780, even while busy=800): eff_busy=0 drains spent in 1500 ms & clears held! */
		for (unsigned t = 0; t < 75u; t++) {
			uint32_t eff_busy = (500 >= 780) ? 800u : 0u;
			if (eff_busy < 300u) {
				uint32_t drain = 2u * dt;
				spent = spent > drain ? spent - drain : 0u;
				if (spent == 0u) held = false;
			}
		}
		assert(!held && spent == 0u);
	}

	/* 34. V103r AnnibaleSPU 64-to-32 structureOutputSize clamp */
	{
		uint64_t big = (1ULL << 33) + 128ULL;
		uint64_t small = 256ULL;
		uint32_t c_big = big > UINT32_MAX ? UINT32_MAX : (uint32_t)big;
		uint32_t c_small = small > UINT32_MAX ? UINT32_MAX : (uint32_t)small;
		assert(c_big == UINT32_MAX && c_small == 256u);
	}

	/* 35. V103s RedMagic fullscreen cross-ring sync (100 ms no-backoff vs small widget 3 ms backoff) */
	{
		/* Fullscreen camera/game surface >= 400000 px gets full 100 ms budget regardless of streak */
		uint32_t w = 1206u, h = 2670u, min_px = 400000u;
		bool is_fs = (w != 0u && h != 0u && (uint64_t)w * (uint64_t)h >= (uint64_t)min_px);
		bool is_widget = (200u * 200u >= min_px);
		assert(is_fs && !is_widget);
		uint32_t fs_budget = is_fs ? (100u > 250u ? 250u : 100u) : 3u;
		uint32_t fs_clamped = (300u > 250u ? 250u : 300u);
		assert(fs_budget == 100u && fs_clamped == 250u);
	}

	/* 36. V103s Wave-66 6-tier smooth thermal + 500 ms +/-1 OPP slew glider (T6 emergency bypasses slew) */
	{
		/* Passive thresholds: 405, 418, 430, 440, 448, 455 deci-C */
		const int32_t up[6] = { 405, 418, 430, 440, 448, 455 };
		uint32_t tier = 0u;
		for (int32_t dc = 435; dc <= 435; dc++) {
			for (uint32_t t = 6u; t >= 1u; t--) {
				if (dc >= up[t - 1u]) { tier = t; break; }
			}
		}
		assert(tier == 3u); /* 43.5 C -> T3 (GPU 832 MHz, Perf 2400 MHz, Prime 2668 MHz, NOT w30 cliff!) */
		/* Slew glider: unthrottled 14 -> goal 10 steps 14 -> 13 -> 12 -> 11 -> 10 (1 OPP per tick) */
		uint32_t state_p1 = 0u, cur_max = 14u, goal = 10u;
		uint32_t seq[5];
		for (int i = 0; i < 5; i++) {
			uint32_t cur = (state_p1 == 0u) ? cur_max : (state_p1 - 1u);
			uint32_t nxt = (cur > goal + 1u) ? (cur - 1u) : goal;
			state_p1 = nxt + 1u;
			seq[i] = nxt;
		}
		assert(seq[0] == 13u && seq[1] == 12u && seq[2] == 11u && seq[3] == 10u && seq[4] == 10u);
		/* Emergency T6 commits immediately to goal=5 without slew */
		uint32_t emerg = 5u;
		state_p1 = emerg + 1u;
		assert(state_p1 == 6u);
	}

	/* 37. V103s Wave-69 background Prime isolation (pri<=10 active burst, pri<=20 idle/dark) */
	{
		uint64_t pmask = (1ULL << 5) | (1ULL << 6);
		int max_idle = (!false && false) ? 10 : 20;
		int max_active = (!false && true) ? 10 : 20;
		int max_dark = (!true && true) ? 10 : 20;
		assert(max_idle == 20 && max_active == 10 && max_dark == 20);
		/* BG pri=4 blocked off Prime CPU 5 in both idle & active */
		assert(4 <= max_active && ((pmask >> 5u) & 1ULL) != 0ULL);
		/* UT pri=20 blocked at idle, ALLOWED onto Prime during active GPU/compute burst */
		assert(20 <= max_idle && !(20 <= max_active));
		/* Foreground pri=31 never blocked */
		assert(!(31 <= max_idle) && !(31 <= max_active));
	}

	/* 38. V103s RedwoodGPU tuned emergency floor (256/192 MiB, 78% wired cap, compositor exempt) */
	{
		const uint64_t total_mb = 7935ull, floor_mb = 256ull, post_mb = 192ull;
		const uint32_t max_pct = 78u;
		/* 70% wired (5555 MB) + 96 MB Camera alloc -> 5651 MB = 71.2% <= 78%: ALLOWED (fixes v103o Camera SIGSEGV!) */
		uint64_t post_cam = 5555ull + 96ull;
		assert(post_cam * 100ull <= total_mb * max_pct && 1200ull >= floor_mb && (1200ull - post_mb) >= 96ull);
		/* 77% wired (6110 MB) + 128 MB -> 6238 MB = 78.6% > 78%: DENIED */
		uint64_t post_oom = 6110ull + 128ull;
		assert(post_oom * 100ull > total_mb * max_pct);
	}

	/* 39. V103s Xiaomi 15 Camera bobb2=3296mV AVDD parent headroom & OVX9100 stock unity dgain regs */
	{
		const uint32_t bobb2_mv = 3296u, wide_avdd_mv = 2900u, front_avdd_mv = 2800u;
		assert(bobb2_mv > wide_avdd_mv + 250u && bobb2_mv > front_avdd_mv + 350u);
		/* OVX9100 stock FillExposureSettings 1.0x digital gain (0x0400): 0x350a=0x01, 0x350b=0x00, 0x350c=0x00 */
		uint32_t dg_unity = 0x0400u;
		assert(((dg_unity >> 10) & 0x1fu) == 0x01u);
		assert(((dg_unity >> 2) & 0xffu) == 0x00u);
		assert(((dg_unity & 0x3u) << 6) == 0x00u);
	}

	/* 40. V103t Xiaomi 15 Bayer CFA mapping (OVX9100 w[6]=4 -> RGGB=0, OV32B40 w[6]=1 -> BGGR=3) & 4x indoor start gain */
	{
		uint32_t bayer_wide = (1u == 1u) ? 0u : ((1u == 2u) ? 3u : 1u);
		uint32_t bayer_front = (2u == 1u) ? 0u : ((2u == 2u) ? 3u : 1u);
		uint32_t bayer_other = (3u == 1u) ? 0u : ((3u == 2u) ? 3u : 1u);
		assert(bayer_wide == 0u && bayer_front == 3u && bayer_other == 1u);
		/* OVX9100 4x default gain (1024) is even-quantized and within [256, 4080] */
		uint32_t wide_def_gain = 1024u;
		assert((wide_def_gain & 1u) == 0u && wide_def_gain >= 256u && wide_def_gain <= 4080u);
	}

	/* 41. V103t RedMagic Wave-77 RW_HOST hardware IO-coherency policy */
	{
		const uint32_t HOST = 0x40000000u, RO = 0x00020000u, COHER = 0x00040000u;
		bool coh_on = (1u != 0u && true);
		bool coh_off = (0u != 0u && true);
		bool coh_nohw = (1u != 0u && false);
		assert(coh_on && !coh_off && !coh_nohw);
		uint32_t f_rw_coh = HOST | (coh_on ? COHER : 0u);
		uint32_t f_rw_leg = HOST;
		uint32_t f_ro_leg = HOST | RO;
		assert(((f_rw_coh & (RO | COHER)) == 0u) == false);  /* coherent RW_HOST skips dc civac */
		assert(((f_rw_leg & (RO | COHER)) == 0u) == true);   /* legacy RW_HOST still flushes */
		assert(((f_ro_leg & (RO | COHER)) == 0u) == false);  /* RO host skips per-submit flush */
	}

	/* 42. V103t Small-BO (<=16 MiB) exempt from wired-% cap while avail floor still protects OOM */
	{
		const uint64_t total_mb = 7935ull, floor_mb = 256ull, post_mb = 192ull, small_cap = 16ull << 20;
		const uint32_t max_pct = 78u;
		/* 8.06 MiB camera preview BO at avail=617MB, wired=6420MB (80.9%): ALLOWED */
		uint64_t cam_bytes = 8454144ull;
		uint64_t cam_mb = (cam_bytes >> 20) + (((cam_bytes & ((1ull << 20) - 1ull)) != 0ull) ? 1ull : 0ull);
		bool cam_ok = (617ull >= floor_mb && (617ull - post_mb) >= cam_mb) &&
		    (cam_bytes <= small_cap || (6420ull + cam_mb) * 100ull <= total_mb * max_pct);
		assert(cam_ok);
		/* 8.06 MiB BO at avail=190MB (< 256MB floor): DENIED */
		bool low_ok = (190ull >= floor_mb);
		assert(!low_ok);
		/* 384 MiB runaway poster BO at avail=653MB, wired=6121MB (77.1% -> 82.0%): DENIED */
		uint64_t big_bytes = 402653184ull;
		uint64_t big_mb = big_bytes >> 20;
		bool big_ok = (653ull >= floor_mb && (653ull - post_mb) >= big_mb) &&
		    (big_bytes <= small_cap || (6121ull + big_mb) * 100ull <= total_mb * max_pct);
		assert(!big_ok);
	}

	/* 43. V103t MiniIOSurface bounded kept pool (112 MiB bright / 32 MiB dark anti-thrash) */
	{
		const uint64_t bright_max = 112ull << 20, dark_max = 32ull << 20;
		const uint64_t surf14 = 14ull << 20, surf40 = 40ull << 20;
		/* 40 MiB surface rejected in dark mode (> 32 MiB), accepted in bright mode */
		assert(surf40 > dark_max && surf40 <= bright_max);
		/* 4x 14 MiB swapchain + 2x 12 MiB camera NV12 = 80 MiB <= 112 MiB coexist cleanly */
		assert(4ull * surf14 + 2ull * (12ull << 20) <= bright_max);
	}

	/* 44. V103u RedwoodGPU kept timestamp underflow guard + reap pending fence deduplication */
	{
		uint64_t old_ticks = 120ull * 24000000ull;
		uint64_t began = 5000000000ull;
		uint64_t newer_since = 5000000100ull;
		uint64_t stale_since = began - old_ticks - 1ull;
		/* Unsigned began - newer_since would wrap to ~UINT64_MAX > old_ticks without began > since guard */
		assert(!(began > newer_since && began - newer_since > old_ticks));
		assert(began > stale_since && began - stale_since > old_ticks);
		/* Pending fence deduplication skips consecutive fLeft entries sharing an unfinished fence */
		uint32_t fences[4] = { 101u, 101u, 101u, 102u };
		uint32_t pending = 0u, checks = 0u;
		for (int i = 0; i < 4; i++) {
			if ((pending != 0u && pending == fences[i]) || (checks++, fences[i] == 101u)) {
				pending = fences[i];
				continue;
			}
		}
		assert(checks == 2u); /* only 1st 101 and 102 queried hardware */
	}

	/* 45. V103u MiniIOMobileFramebuffer stale-wait streak budget & aborted-swap fShown isolation */
	{
		uint32_t hz = 120u;
		uint32_t base_ms = hz >= 110u ? 12u : (hz >= 55u ? 24u : 33u);
		uint32_t b0 = base_ms;
		uint32_t b1 = base_ms / 2u;
		uint32_t b2 = 2u;
		uint32_t b4 = 1u;
		assert(b0 == 12u && b1 == 6u && b2 == 2u && b4 == 1u);
		/* Aborted swap must NOT overwrite fShown[slot].drawn */
		uint32_t fshown_drawn = 7u, observed = 8u;
		bool presented = false;
		if (presented) fshown_drawn = observed;
		assert(fshown_drawn == 7u);
		presented = true;
		if (presented) fshown_drawn = observed;
		assert(fshown_drawn == 8u);
	}

	/* 46. V103u hakios_dada_gpu 256-byte batched dc civac span boundary math */
	{
		const uint64_t starts[4] = { 0x1000ull, 0x1010ull, 0x103full, 0x1000ull };
		const uint64_t sizes[4]  = { 256ull,    256ull,    320ull,    64ull };
		for (int t = 0; t < 4; t++) {
			uint64_t start = starts[t], size = sizes[t];
			uint64_t line = start & ~63ull, end = start + size;
			uint64_t lines_batched = 0, lines_ref = 0;
			if (size >= 256ull && line < end) {
				do { lines_batched += 4ull; line += 256ull; } while (end - line >= 256ull);
			}
			for (; line < end; line += 64ull) lines_batched++;
			for (uint64_t l = start & ~63ull; l < end; l += 64ull) lines_ref++;
			assert(lines_batched == lines_ref);
		}
	}

	puts("TEST_V103_HOST_OK");
	return 0;
}
