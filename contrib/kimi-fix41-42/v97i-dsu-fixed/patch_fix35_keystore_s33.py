"""Anchor-verified fix35 patch helper upgrading dada's MiniAppleKeyStore.cpp
from a fixed no-passcode stub to the safe, hardware-independent S33 software
passcode + sls=7 bio-unlock state machine ported from k90-kernel.

Scope & safety guarantees:
- Pure software state machine only (SHA-256 / HMAC-SHA256 / PBKDF2-HMAC-SHA256,
  'HKSB' v1 keybag serialization, lock/unlock, grace period, failed-attempt
  backoff, keybagd --init handshake, and S33 sls=7 bio-unlock token gating).
- Zero hardware assumptions (no Goodix/QFS4008 sensor commands, SPI, or calibration).
- Zero impact when no passcode is set:
    * kAKSGetLockState returns 0x6 (kMiniAKSStateNoPin | kMiniAKSStateBeenUnlocked).
    * kAKSGetDeviceState/ExtendedState return sb=0, sr=0, ss=6, sls=3, sfa=0, sgpe=0.
    * kAKSGetBagUUID keeps dada's existing default UUID ("redwood\\0keybag\\0\\x01").
    * kAKSWrapKey / kAKSUnwrapKey remain identical ('HKwr' + wrapMix).
- Absent subsystems are cleanly stubbed:
    * MiniAppleCredentialManager -> local static no-op/fail-closed stubs.
    * kAKSRefKey (0x2b) -> explicit kIOReturnUnsupported.
- Exported C-linkage hooks for future Goodix (gfdada) biometric integration:
    * MiniAppleKeyStoreHasPasscode()
    * MiniAppleKeyStoreVerifyPasscode(secret, len)
    * MiniAppleKeyStoreCanUseBiometry()
    * MiniAppleKeyStoreArmBioUnlock(ttl_sec)
    * MiniAppleKeyStoreDropBioUnlock()

This helper is pure and does NOT modify any files on disk.
"""

from __future__ import annotations

from difflib import unified_diff
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

FIX35_MARKER = '/* fix35: MiniAppleKeyStore S33 software passcode + sls=7 state machine */'
EXPECTED_BASE_SHA256 = 'bc0983ba64522a1444c371cb832a373269c3c4bb5a07a85e6f3cbb34de6d70f9'

S33_CORE_HEADER = r'''/* BEGIN_MINI_AKS_S33_CORE */
enum {
	kMiniAKSReturnSuccess       = 0x00000000,
	kMiniAKSReturnError         = (int32_t)0xE00002BC, /* kIOReturnError -> MKB -1 */
	kMiniAKSReturnBadArgument   = (int32_t)0xE00002C2, /* kIOReturnBadArgument -> MKB -17 */
	kMiniAKSReturnBadPassword   = (int32_t)0xE00002CE, /* kIOReturnNotReady -> MKB -3 */
	kMiniAKSReturnBusy          = (int32_t)0xE00002D8, /* kIOReturnBusy -> MKB -13 */
	kMiniAKSReturnNoPermission  = (int32_t)0xE00002E2, /* kIOReturnNotPermitted -> MKB -2 */
	kMiniAKSReturnNotFound      = (int32_t)0xE00002F0, /* kIOReturnNotFound -> MKB -8 */
	kMiniAKSReturnNoSpace       = (int32_t)0xE00002BF, /* kIOReturnNoSpace */
};

enum {
	kMiniAKSStateLocked         = 0x0001u,
	kMiniAKSStateNoPin          = 0x0002u,
	kMiniAKSStateBeenUnlocked   = 0x0004u,
	kMiniAKSStateThreshold      = 0x0008u,
	kMiniAKSStateMesaToken      = 0x0010u,
};

enum {
	kMiniAKSLockStateEvent      = 0xe3ffd00du,
	kMiniAKSFirstUnlockEvent    = 0xe3ffd00fu,
};

enum {
	kMiniAKSLockUnlocked        = 0u,
	kMiniAKSLockLocked          = 1u,
	kMiniAKSLockLocking         = 2u,
	kMiniAKSLockDisabled        = 3u,
	kMiniAKSLockBioUnlocked     = 7u,
};

enum {
	kMiniAKSMaxBags             = 16,
	kMiniAKSMaxSecretLen        = 256,
	kMiniAKSPbkdf2Iters         = 10000u,
	kMiniAKSBagBlobSize         = 136u,
	kMiniAKSBagMagic            = 0x42534B48u, /* 'HKSB' */
	kMiniAKSBagVersion          = 1u,
};

struct MiniAKSBag {
	bool     in_use;
	bool     from_load;
	bool     has_passcode;
	bool     locked;
	bool     unlocked_since_boot;
	bool     locking_pending;
	bool     bio_unlocked;
	uint32_t generation;
	uint8_t  uuid[16];
	uint8_t  salt[16];
	uint32_t iterations;
	uint8_t  verifier[32];
	uint32_t failed_attempts;
	uint32_t max_unlock_attempts;
	uint32_t grace_period;
	uint32_t backoff_delay;
	uint64_t backoff_until;
	uint64_t lock_deadline;
	uint64_t bio_unlock_deadline;
};

struct MiniAKSState {
	bool       sys_loaded;
	bool       sys_probed_by_keybagd;
	bool       notify_state_set;
	MiniAKSBag bags[kMiniAKSMaxBags]; /* slot 0 = system bag, 1..15 = temp/loaded bags */
};

struct MiniAKSCallbacks {
	void (*fill_random)(void * ctx, uint8_t * buf, size_t len);
};

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * *
 * Pure C++ SHA-256 / HMAC-SHA256 / PBKDF2-HMAC-SHA256 (RFC 6234 / RFC 2898)
 * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

static inline void
mini_aks_zero(void * ptr, size_t len)
{
	volatile uint8_t * vp = (volatile uint8_t *)ptr;
	while (len--) {
		*vp++ = 0;
	}
}

static inline bool
mini_aks_ct_eq(const uint8_t * a, const uint8_t * b, size_t len)
{
	uint8_t diff = 0;
	for (size_t i = 0; i < len; i++) {
		diff |= (uint8_t)(a[i] ^ b[i]);
	}
	return diff == 0;
}

static inline uint32_t
mini_aks_rd32le(const uint8_t * p)
{
	uint32_t v;
	memcpy(&v, p, sizeof(v));
	return v;
}

static inline void
mini_aks_wr32le(uint8_t * p, uint32_t v)
{
	memcpy(p, &v, sizeof(v));
}

static inline uint32_t
mini_aks_rotr32(uint32_t x, unsigned n)
{
	return (x >> n) | (x << (32u - n));
}

struct MiniAKSSha256Ctx {
	uint32_t h[8];
	uint64_t total_len;
	uint8_t  buf[64];
	size_t   buf_len;
};

static inline void
mini_aks_sha256_block(uint32_t h[8], const uint8_t block[64])
{
	static const uint32_t k[64] = {
		0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u,
		0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
		0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u,
		0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
		0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
		0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
		0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u,
		0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
		0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u,
		0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
		0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u,
		0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
		0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u,
		0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
		0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
		0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u,
	};
	uint32_t w[64];
	for (size_t i = 0; i < 16; i++) {
		w[i] = ((uint32_t)block[i * 4] << 24) |
		       ((uint32_t)block[i * 4 + 1] << 16) |
		       ((uint32_t)block[i * 4 + 2] << 8) |
		       ((uint32_t)block[i * 4 + 3]);
	}
	for (size_t i = 16; i < 64; i++) {
		uint32_t s0 = mini_aks_rotr32(w[i - 15], 7) ^ mini_aks_rotr32(w[i - 15], 18) ^ (w[i - 15] >> 3);
		uint32_t s1 = mini_aks_rotr32(w[i - 2], 17) ^ mini_aks_rotr32(w[i - 2], 19) ^ (w[i - 2] >> 10);
		w[i] = w[i - 16] + s0 + w[i - 7] + s1;
	}
	uint32_t a = h[0], b = h[1], c = h[2], d = h[3];
	uint32_t e = h[4], f = h[5], g = h[6], hh = h[7];
	for (size_t i = 0; i < 64; i++) {
		uint32_t S1 = mini_aks_rotr32(e, 6) ^ mini_aks_rotr32(e, 11) ^ mini_aks_rotr32(e, 25);
		uint32_t ch = (e & f) ^ ((~e) & g);
		uint32_t temp1 = hh + S1 + ch + k[i] + w[i];
		uint32_t S0 = mini_aks_rotr32(a, 2) ^ mini_aks_rotr32(a, 13) ^ mini_aks_rotr32(a, 22);
		uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
		uint32_t temp2 = S0 + maj;
		hh = g; g = f; f = e; e = d + temp1;
		d = c; c = b; b = a; a = temp1 + temp2;
	}
	h[0] += a; h[1] += b; h[2] += c; h[3] += d;
	h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
}

static inline void
mini_aks_sha256_init(MiniAKSSha256Ctx * ctx)
{
	ctx->h[0] = 0x6a09e667u; ctx->h[1] = 0xbb67ae85u;
	ctx->h[2] = 0x3c6ef372u; ctx->h[3] = 0xa54ff53au;
	ctx->h[4] = 0x510e527fu; ctx->h[5] = 0x9b05688cu;
	ctx->h[6] = 0x1f83d9abu; ctx->h[7] = 0x5be0cd19u;
	ctx->total_len = 0;
	ctx->buf_len = 0;
}

static inline void
mini_aks_sha256_update(MiniAKSSha256Ctx * ctx, const uint8_t * data, size_t len)
{
	ctx->total_len += len;
	while (len > 0) {
		size_t take = 64u - ctx->buf_len;
		if (take > len) {
			take = len;
		}
		memcpy(ctx->buf + ctx->buf_len, data, take);
		ctx->buf_len += take;
		data += take;
		len -= take;
		if (ctx->buf_len == 64u) {
			mini_aks_sha256_block(ctx->h, ctx->buf);
			ctx->buf_len = 0;
		}
	}
}

static inline void
mini_aks_sha256_final(MiniAKSSha256Ctx * ctx, uint8_t out[32])
{
	uint64_t bit_len = ctx->total_len * 8u;
	ctx->buf[ctx->buf_len++] = 0x80u;
	if (ctx->buf_len > 56u) {
		memset(ctx->buf + ctx->buf_len, 0, 64u - ctx->buf_len);
		mini_aks_sha256_block(ctx->h, ctx->buf);
		ctx->buf_len = 0;
	}
	memset(ctx->buf + ctx->buf_len, 0, 56u - ctx->buf_len);
	for (size_t i = 0; i < 8; i++) {
		ctx->buf[56u + i] = (uint8_t)(bit_len >> (56u - 8u * i));
	}
	mini_aks_sha256_block(ctx->h, ctx->buf);
	for (size_t i = 0; i < 8; i++) {
		out[i * 4]     = (uint8_t)(ctx->h[i] >> 24);
		out[i * 4 + 1] = (uint8_t)(ctx->h[i] >> 16);
		out[i * 4 + 2] = (uint8_t)(ctx->h[i] >> 8);
		out[i * 4 + 3] = (uint8_t)(ctx->h[i]);
	}
}

static inline void
mini_aks_sha256(const uint8_t * data, size_t len, uint8_t out[32])
{
	MiniAKSSha256Ctx ctx;
	mini_aks_sha256_init(&ctx);
	if (len > 0 && data != NULL) {
		mini_aks_sha256_update(&ctx, data, len);
	}
	mini_aks_sha256_final(&ctx, out);
}

static inline void
mini_aks_hmac_sha256(const uint8_t * key, size_t key_len,
    const uint8_t * msg1, size_t msg1_len,
    const uint8_t * msg2, size_t msg2_len,
    uint8_t out[32])
{
	uint8_t kbuf[64];
	memset(kbuf, 0, sizeof(kbuf));
	if (key_len > 64u) {
		mini_aks_sha256(key, key_len, kbuf);
	} else if (key_len > 0 && key != NULL) {
		memcpy(kbuf, key, key_len);
	}
	uint8_t pad[64];
	for (size_t i = 0; i < 64u; i++) {
		pad[i] = (uint8_t)(kbuf[i] ^ 0x36u);
	}
	MiniAKSSha256Ctx ictx;
	mini_aks_sha256_init(&ictx);
	mini_aks_sha256_update(&ictx, pad, 64u);
	if (msg1_len > 0 && msg1 != NULL) {
		mini_aks_sha256_update(&ictx, msg1, msg1_len);
	}
	if (msg2_len > 0 && msg2 != NULL) {
		mini_aks_sha256_update(&ictx, msg2, msg2_len);
	}
	uint8_t inner[32];
	mini_aks_sha256_final(&ictx, inner);

	for (size_t i = 0; i < 64u; i++) {
		pad[i] = (uint8_t)(kbuf[i] ^ 0x5cu);
	}
	MiniAKSSha256Ctx octx;
	mini_aks_sha256_init(&octx);
	mini_aks_sha256_update(&octx, pad, 64u);
	mini_aks_sha256_update(&octx, inner, 32u);
	mini_aks_sha256_final(&octx, out);

	mini_aks_zero(kbuf, sizeof(kbuf));
	mini_aks_zero(pad, sizeof(pad));
	mini_aks_zero(inner, sizeof(inner));
	mini_aks_zero(&ictx, sizeof(ictx));
	mini_aks_zero(&octx, sizeof(octx));
}

static inline void
mini_aks_pbkdf2_sha256(const uint8_t * pwd, size_t pwd_len,
    const uint8_t * salt, size_t salt_len, uint32_t iters, uint8_t out[32])
{
	static const uint8_t blk1[4] = { 0, 0, 0, 1 };
	uint8_t u[32];
	uint8_t acc[32];
	if (iters == 0) {
		iters = 1;
	}
	mini_aks_hmac_sha256(pwd, pwd_len, salt, salt_len, blk1, 4u, u);
	memcpy(acc, u, 32u);
	for (uint32_t i = 1; i < iters; i++) {
		mini_aks_hmac_sha256(pwd, pwd_len, u, 32u, NULL, 0, u);
		for (size_t j = 0; j < 32u; j++) {
			acc[j] ^= u[j];
		}
	}
	memcpy(out, acc, 32u);
	mini_aks_zero(u, sizeof(u));
	mini_aks_zero(acc, sizeof(acc));
}

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * *
 * DER SET { SEQUENCE { UTF8String key, INTEGER value } } encoder and parser
 * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

static inline size_t
mini_aks_der_put_u64(uint8_t * buf, size_t cap, size_t off, const char * key, uint64_t val)
{
	size_t klen = strlen(key);
	uint8_t vbytes[9];
	size_t vlen = 0;

	if (val == 0) {
		vbytes[0] = 0;
		vlen = 1;
	} else {
		uint8_t tmp[8];
		size_t n = 0;
		uint64_t x = val;
		while (x > 0) {
			tmp[n++] = (uint8_t)(x & 0xffu);
			x >>= 8;
		}
		if (tmp[n - 1] & 0x80u) {
			vbytes[vlen++] = 0x00u;
		}
		for (size_t i = 0; i < n; i++) {
			vbytes[vlen++] = tmp[n - 1 - i];
		}
	}

	size_t seq_inner = 2u + klen + 2u + vlen;
	if (off + 2u + seq_inner > cap || klen > 127u || seq_inner > 127u) {
		return off;
	}
	buf[off++] = 0x30u;
	buf[off++] = (uint8_t)seq_inner;
	buf[off++] = 0x0cu;
	buf[off++] = (uint8_t)klen;
	memcpy(buf + off, key, klen);
	off += klen;
	buf[off++] = 0x02u;
	buf[off++] = (uint8_t)vlen;
	memcpy(buf + off, vbytes, vlen);
	off += vlen;
	return off;
}

static inline size_t
mini_aks_der_finish_set(uint8_t * buf, size_t cap, size_t body_end)
{
	/* Reserve 3 bytes at start (0..3) while building, then shift to exact header size. */
	size_t body_len = body_end - 3u;
	if (body_len < 128u) {
		memmove(buf + 2u, buf + 3u, body_len);
		buf[0] = 0x31u;
		buf[1] = (uint8_t)body_len;
		return 2u + body_len;
	}
	if (body_len < 256u && 3u + body_len <= cap) {
		buf[0] = 0x31u;
		buf[1] = 0x81u;
		buf[2] = (uint8_t)body_len;
		return 3u + body_len;
	}
	return 0;
}

static inline bool
mini_aks_der_read_len(const uint8_t * buf, size_t len, size_t * io_off, size_t * out_len)
{
	if (*io_off >= len) {
		return false;
	}
	uint8_t b = buf[(*io_off)++];
	if ((b & 0x80u) == 0) {
		*out_len = b;
		return *out_len <= len - *io_off;
	}
	size_t n = b & 0x7fu;
	if (n == 0 || n > 4 || n > len - *io_off) {
		return false;
	}
	size_t v = 0;
	for (size_t i = 0; i < n; i++) {
		v = (v << 8) | buf[(*io_off)++];
	}
	*out_len = v;
	return *out_len <= len - *io_off;
}

static inline bool
mini_aks_apply_config_der(MiniAKSBag * bag, const uint8_t * der, size_t len)
{
	if (bag == NULL || der == NULL || len < 2 || der[0] != 0x31u) {
		return false;
	}
	size_t off = 1;
	size_t set_len = 0;
	if (!mini_aks_der_read_len(der, len, &off, &set_len)) {
		return false;
	}
	size_t end = off + set_len;
	while (off < end) {
		if (der[off++] != 0x30u) {
			return false;
		}
		size_t seq_len = 0;
		if (!mini_aks_der_read_len(der, end, &off, &seq_len)) {
			return false;
		}
		size_t seq_end = off + seq_len;
		if (off >= seq_end || der[off++] != 0x0cu) {
			off = seq_end;
			continue;
		}
		size_t klen = 0;
		if (!mini_aks_der_read_len(der, seq_end, &off, &klen)) {
			return false;
		}
		const char * key = (const char *)(der + off);
		off += klen;
		if (off >= seq_end) {
			off = seq_end;
			continue;
		}
		uint8_t vtag = der[off++];
		size_t vlen = 0;
		if (!mini_aks_der_read_len(der, seq_end, &off, &vlen)) {
			return false;
		}
		if (vtag == 0x02u && vlen > 0 && vlen <= 8) {
			uint64_t val = 0;
			for (size_t i = 0; i < vlen; i++) {
				val = (val << 8) | der[off + i];
			}
			if (klen == 2 && memcmp(key, "bd", 2) == 0) {
				bag->backoff_delay = (uint32_t)val;
			} else if (klen == 2 && memcmp(key, "gp", 2) == 0) {
				bag->grace_period = (uint32_t)val;
			} else if (klen == 3 && memcmp(key, "mua", 3) == 0) {
				bag->max_unlock_attempts = (uint32_t)val;
			}
		}
		off = seq_end;
	}
	return true;
}

/* Unpack buffer used by aks_verify_password_with_opts (selector 0x2a). */
static inline bool
mini_aks_unpack_verify_buf(const uint8_t * packed, size_t packed_len,
    const uint8_t ** out_secret, size_t * out_secret_len,
    const uint8_t ** out_acm = NULL, size_t * out_acm_len = NULL)
{
	if (out_acm != NULL) {
		*out_acm = NULL;
	}
	if (out_acm_len != NULL) {
		*out_acm_len = 0;
	}
	if (packed == NULL || packed_len < 8u || out_secret == NULL || out_secret_len == NULL) {
		return false;
	}
	uint32_t count = mini_aks_rd32le(packed);
	if (count < 1u || count > 8u) {
		return false;
	}
	uint32_t len0 = mini_aks_rd32le(packed + 4u);
	if (len0 > packed_len - 8u || len0 > kMiniAKSMaxSecretLen) {
		return false;
	}
	*out_secret = packed + 8u;
	*out_secret_len = len0;
	if (count >= 2u) {
		size_t pad0 = (4u - (len0 & 3u)) & 3u;
		size_t off1 = 8u + (size_t)len0 + pad0;
		if (off1 + 4u > packed_len) {
			return false;
		}
		uint32_t len1 = mini_aks_rd32le(packed + off1);
		if (len1 > packed_len - (off1 + 4u)) {
			return false;
		}
		if (out_acm != NULL && out_acm_len != NULL) {
			*out_acm = packed + off1 + 4u;
			*out_acm_len = len1;
		}
	}
	return true;
}

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * *
 * Keybag State Machine & Serialization (default UUID kept for dada compat)
 * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

static inline void
mini_aks_default_uuid(uint8_t uuid[16])
{
	static const uint8_t kDefaultUUID[16] = {
		0x72, 0x65, 0x64, 0x77, 0x6f, 0x6f, 0x64, 0x00,
		0x6b, 0x65, 0x79, 0x62, 0x61, 0x67, 0x00, 0x01
	};
	memcpy(uuid, kDefaultUUID, 16u);
}

static inline void
mini_aks_fill_bag_default(MiniAKSBag * bag)
{
	memset(bag, 0, sizeof(*bag));
	bag->in_use = true;
	bag->from_load = false;
	bag->has_passcode = false;
	bag->locked = false;
	bag->unlocked_since_boot = true;
	bag->generation = 1u;
	bag->iterations = kMiniAKSPbkdf2Iters;
	bag->max_unlock_attempts = 10u;
	bag->grace_period = 0u;
	bag->backoff_delay = 0u;
	mini_aks_default_uuid(bag->uuid);
}

static inline void
mini_aks_init(MiniAKSState * st)
{
	memset(st, 0, sizeof(*st));
	mini_aks_fill_bag_default(&st->bags[0]);
	st->sys_loaded = false;
	st->sys_probed_by_keybagd = false;
	st->notify_state_set = false;
}

static inline void
mini_aks_refresh_timers(MiniAKSBag * bag, uint64_t now_sec)
{
	if (bag->locking_pending && now_sec >= bag->lock_deadline) {
		bag->locking_pending = false;
		if (bag->has_passcode) {
			bag->locked = true;
		}
	}
	if (bag->backoff_until != 0 && now_sec >= bag->backoff_until) {
		bag->backoff_until = 0;
	}
	if (bag->bio_unlocked &&
	    (!bag->has_passcode || !bag->locked || !bag->unlocked_since_boot ||
	     now_sec >= bag->bio_unlock_deadline ||
	     bag->backoff_until > now_sec ||
	     (bag->max_unlock_attempts > 0 && bag->failed_attempts >= bag->max_unlock_attempts))) {
		bag->bio_unlocked = false;
		bag->bio_unlock_deadline = 0;
	}
}

static inline uint64_t
mini_aks_backoff_remaining(const MiniAKSBag * bag, uint64_t now_sec)
{
	if (bag->backoff_until > now_sec) {
		return bag->backoff_until - now_sec;
	}
	return 0;
}

static inline uint32_t
mini_aks_backoff_for_attempts(const MiniAKSBag * bag, uint32_t attempts)
{
	uint32_t sec = 0;
	if (attempts >= 8u) {
		sec = 3600u;
	} else if (attempts == 7u) {
		sec = 900u;
	} else if (attempts == 6u) {
		sec = 300u;
	} else if (attempts == 5u) {
		sec = 60u;
	}
	if (attempts >= 5u && bag->backoff_delay > sec) {
		sec = bag->backoff_delay;
	}
	return sec;
}

static inline void
mini_aks_set_bag_secret(MiniAKSBag * bag, const uint8_t * secret, size_t len,
    const MiniAKSCallbacks * cb, void * cb_ctx)
{
	bag->bio_unlocked = false;
	bag->bio_unlock_deadline = 0;
	if (secret == NULL || len == 0) {
		bag->has_passcode = false;
		bag->locked = false;
		bag->locking_pending = false;
		bag->failed_attempts = 0;
		bag->backoff_until = 0;
		mini_aks_zero(bag->salt, sizeof(bag->salt));
		mini_aks_zero(bag->verifier, sizeof(bag->verifier));
		return;
	}
	if (cb != NULL && cb->fill_random != NULL) {
		cb->fill_random(cb_ctx, bag->salt, sizeof(bag->salt));
	} else {
		for (size_t i = 0; i < sizeof(bag->salt); i++) {
			bag->salt[i] = (uint8_t)(0xA5u ^ (uint8_t)(bag->generation * 17u + i * 13u));
		}
	}
	bag->iterations = kMiniAKSPbkdf2Iters;
	mini_aks_pbkdf2_sha256(secret, len, bag->salt, sizeof(bag->salt), bag->iterations, bag->verifier);
	bag->has_passcode = true;
}

static inline bool
mini_aks_check_bag_secret(const MiniAKSBag * bag, const uint8_t * secret, size_t len)
{
	if (!bag->has_passcode) {
		return len == 0;
	}
	if (secret == NULL || len == 0 || len > kMiniAKSMaxSecretLen) {
		return false;
	}
	uint8_t derived[32];
	mini_aks_pbkdf2_sha256(secret, len, bag->salt, sizeof(bag->salt),
	    bag->iterations ? bag->iterations : kMiniAKSPbkdf2Iters, derived);
	bool match = mini_aks_ct_eq(derived, bag->verifier, sizeof(derived));
	mini_aks_zero(derived, sizeof(derived));
	return match;
}

static inline MiniAKSBag *
mini_aks_get_bag(MiniAKSState * st, int32_t handle)
{
	if (handle < 0 || handle >= kMiniAKSMaxBags) {
		return NULL;
	}
	if (handle == 0) {
		return &st->bags[0];
	}
	return st->bags[handle].in_use ? &st->bags[handle] : NULL;
}

static inline int32_t
mini_aks_alloc_slot(MiniAKSState * st)
{
	for (int32_t i = 1; i < kMiniAKSMaxBags; i++) {
		if (!st->bags[i].in_use) {
			return i;
		}
	}
	return -1;
}

/* System bag lookup with keybagd --init boot handshake. */
static inline int32_t
mini_aks_get_system(MiniAKSState * st, bool is_keybagd, int32_t * out_handle)
{
	if (st == NULL) {
		return kMiniAKSReturnBadArgument;
	}
	if (!st->sys_loaded) {
		if (is_keybagd && !st->sys_probed_by_keybagd) {
			st->sys_probed_by_keybagd = true;
			return kMiniAKSReturnNotFound;
		}
		mini_aks_fill_bag_default(&st->bags[0]);
		st->sys_loaded = true;
	}
	if (out_handle != NULL) {
		*out_handle = 0;
	}
	return kMiniAKSReturnSuccess;
}

static inline int32_t
mini_aks_create_bag(MiniAKSState * st, const uint8_t * secret, size_t secret_len,
    const MiniAKSCallbacks * cb, void * cb_ctx, int32_t * out_handle)
{
	if (st == NULL || out_handle == NULL || secret_len > kMiniAKSMaxSecretLen) {
		return kMiniAKSReturnBadArgument;
	}
	int32_t slot = mini_aks_alloc_slot(st);
	if (slot < 0) {
		return kMiniAKSReturnNoSpace;
	}
	mini_aks_fill_bag_default(&st->bags[slot]);
	if (cb != NULL && cb->fill_random != NULL) {
		cb->fill_random(cb_ctx, st->bags[slot].uuid, sizeof(st->bags[slot].uuid));
	}
	mini_aks_set_bag_secret(&st->bags[slot], secret, secret_len, cb, cb_ctx);
	*out_handle = slot;
	return kMiniAKSReturnSuccess;
}

static inline int32_t
mini_aks_save_bag(MiniAKSState * st, int32_t handle, uint8_t * out_buf, size_t * io_len)
{
	MiniAKSBag * bag = mini_aks_get_bag(st, handle);
	if (bag == NULL || out_buf == NULL || io_len == NULL) {
		return kMiniAKSReturnBadArgument;
	}
	if (*io_len < kMiniAKSBagBlobSize) {
		return kMiniAKSReturnNoSpace;
	}
	uint8_t blob[kMiniAKSBagBlobSize];
	memset(blob, 0, sizeof(blob));
	mini_aks_wr32le(blob + 0, kMiniAKSBagMagic);
	mini_aks_wr32le(blob + 4, kMiniAKSBagVersion);
	mini_aks_wr32le(blob + 8, bag->has_passcode ? 1u : 0u);
	mini_aks_wr32le(blob + 12, bag->generation);
	memcpy(blob + 16, bag->uuid, 16u);
	memcpy(blob + 32, bag->salt, 16u);
	mini_aks_wr32le(blob + 48, bag->iterations);
	memcpy(blob + 52, bag->verifier, 32u);
	mini_aks_wr32le(blob + 84, bag->failed_attempts);
	mini_aks_wr32le(blob + 88, bag->max_unlock_attempts);
	mini_aks_wr32le(blob + 92, bag->grace_period);
	mini_aks_wr32le(blob + 96, bag->backoff_delay);
	mini_aks_wr32le(blob + 100, 0u);
	mini_aks_sha256(blob, 104u, blob + 104u);

	memcpy(out_buf, blob, kMiniAKSBagBlobSize);
	*io_len = kMiniAKSBagBlobSize;
	mini_aks_zero(blob, sizeof(blob));
	return kMiniAKSReturnSuccess;
}

static inline int32_t
mini_aks_load_bag(MiniAKSState * st, const uint8_t * blob, size_t len, int32_t * out_handle)
{
	if (st == NULL || blob == NULL || out_handle == NULL || len < kMiniAKSBagBlobSize) {
		return kMiniAKSReturnBadArgument;
	}
	if (mini_aks_rd32le(blob + 0) != kMiniAKSBagMagic ||
	    mini_aks_rd32le(blob + 4) != kMiniAKSBagVersion) {
		return kMiniAKSReturnBadArgument;
	}
	uint8_t digest[32];
	mini_aks_sha256(blob, 104u, digest);
	bool valid = mini_aks_ct_eq(digest, blob + 104u, 32u);
	mini_aks_zero(digest, sizeof(digest));
	if (!valid) {
		return kMiniAKSReturnBadArgument;
	}

	int32_t slot = mini_aks_alloc_slot(st);
	if (slot < 0) {
		return kMiniAKSReturnNoSpace;
	}
	MiniAKSBag * bag = &st->bags[slot];
	mini_aks_fill_bag_default(bag);
	bag->from_load = true;
	uint32_t flags = mini_aks_rd32le(blob + 8);
	bag->has_passcode = (flags & 1u) != 0;
	bag->generation = mini_aks_rd32le(blob + 12);
	memcpy(bag->uuid, blob + 16, 16u);
	memcpy(bag->salt, blob + 32, 16u);
	bag->iterations = mini_aks_rd32le(blob + 48);
	if (bag->iterations == 0 || bag->iterations > 200000u) {
		bag->iterations = kMiniAKSPbkdf2Iters;
	}
	memcpy(bag->verifier, blob + 52, 32u);
	bag->failed_attempts = mini_aks_rd32le(blob + 84);
	bag->max_unlock_attempts = mini_aks_rd32le(blob + 88);
	bag->grace_period = mini_aks_rd32le(blob + 92);
	bag->backoff_delay = mini_aks_rd32le(blob + 96);
	bag->locked = bag->has_passcode;
	bag->unlocked_since_boot = !bag->has_passcode;
	st->bags[0].bio_unlocked = false;
	st->bags[0].bio_unlock_deadline = 0;
	*out_handle = slot;
	return kMiniAKSReturnSuccess;
}

static inline int32_t
mini_aks_unload_bag(MiniAKSState * st, int32_t handle)
{
	if (st == NULL || handle < 0 || handle >= kMiniAKSMaxBags) {
		return kMiniAKSReturnBadArgument;
	}
	if (handle == 0) {
		return kMiniAKSReturnSuccess;
	}
	mini_aks_zero(&st->bags[handle], sizeof(st->bags[handle]));
	return kMiniAKSReturnSuccess;
}

static inline int32_t
mini_aks_set_system(MiniAKSState * st, int32_t src_handle, int32_t target_uid,
    const uint8_t * secret, size_t secret_len, bool * out_changed)
{
	if (out_changed != NULL) {
		*out_changed = false;
	}
	if (st == NULL || target_uid != 0) {
		return kMiniAKSReturnBadArgument;
	}
	MiniAKSBag * src = mini_aks_get_bag(st, src_handle);
	if (src == NULL) {
		return kMiniAKSReturnNotFound;
	}
	if (src_handle != 0) {
		MiniAKSBag next = *src;
		next.in_use = true;
		next.bio_unlocked = false;
		next.bio_unlock_deadline = 0;
		if (src->from_load) {
			/* Restored from disk at boot: locked before first unlock if passcode is set. */
			if (next.has_passcode && secret != NULL && secret_len > 0 &&
			    mini_aks_check_bag_secret(&next, secret, secret_len)) {
				next.locked = false;
				next.unlocked_since_boot = true;
			} else {
				next.locked = next.has_passcode;
				next.unlocked_since_boot = !next.has_passcode;
			}
		} else {
			/* Live passcode change: remain unlocked with cleared failure state. */
			next.locked = false;
			next.locking_pending = false;
			next.unlocked_since_boot = true;
			next.failed_attempts = 0;
			next.backoff_until = 0;
		}
		st->bags[0] = next;
		mini_aks_zero(&next, sizeof(next));
	} else {
		st->bags[0].bio_unlocked = false;
		st->bags[0].bio_unlock_deadline = 0;
	}
	st->sys_loaded = true;
	if (out_changed != NULL) {
		*out_changed = true;
	}
	return kMiniAKSReturnSuccess;
}

static inline uint32_t
mini_aks_compute_state_flags(MiniAKSBag * bag, uint64_t now_sec)
{
	mini_aks_refresh_timers(bag, now_sec);
	if (!bag->has_passcode) {
		return kMiniAKSStateNoPin | kMiniAKSStateBeenUnlocked;
	}
	uint32_t flags = 0;
	if (bag->locked) {
		flags |= kMiniAKSStateLocked;
	}
	if (bag->unlocked_since_boot) {
		flags |= kMiniAKSStateBeenUnlocked;
	}
	if (bag->max_unlock_attempts > 0 && bag->failed_attempts >= bag->max_unlock_attempts) {
		flags |= kMiniAKSStateThreshold;
	}
	if (bag->bio_unlocked) {
		flags |= kMiniAKSStateMesaToken;
	}
	return flags;
}

static inline uint32_t
mini_aks_compute_lock_state(MiniAKSBag * bag, uint64_t now_sec)
{
	mini_aks_refresh_timers(bag, now_sec);
	if (!bag->has_passcode) {
		return kMiniAKSLockDisabled;
	}
	if (bag->bio_unlocked) {
		return kMiniAKSLockBioUnlocked;
	}
	if (bag->locked) {
		return kMiniAKSLockLocked;
	}
	if (bag->locking_pending) {
		return kMiniAKSLockLocking;
	}
	return kMiniAKSLockUnlocked;
}

static inline bool
mini_aks_can_use_biometry(MiniAKSState * st, uint64_t now_sec)
{
	if (st == NULL) {
		return false;
	}
	MiniAKSBag * bag = &st->bags[0];
	mini_aks_refresh_timers(bag, now_sec);
	if (!bag->has_passcode || !bag->unlocked_since_boot) {
		return false;
	}
	if (mini_aks_backoff_remaining(bag, now_sec) > 0) {
		return false;
	}
	if (bag->max_unlock_attempts > 0 && bag->failed_attempts >= bag->max_unlock_attempts) {
		return false;
	}
	return true;
}

static inline bool
mini_aks_arm_bio_unlock(MiniAKSState * st, uint64_t now_sec, uint32_t ttl_sec, bool * out_changed)
{
	if (out_changed != NULL) {
		*out_changed = false;
	}
	if (st == NULL || ttl_sec == 0 || !mini_aks_can_use_biometry(st, now_sec)) {
		return false;
	}
	MiniAKSBag * bag = &st->bags[0];
	if (!bag->locked && !bag->locking_pending) {
		return false;
	}
	bag->locked = true;
	bag->locking_pending = false;
	bag->lock_deadline = 0;
	bag->bio_unlocked = true;
	bag->bio_unlock_deadline = now_sec + ttl_sec;
	if (out_changed != NULL) {
		*out_changed = true;
	}
	return true;
}

static inline void
mini_aks_drop_bio_unlock(MiniAKSState * st, bool * out_changed)
{
	if (out_changed != NULL) {
		*out_changed = false;
	}
	if (st == NULL) {
		return;
	}
	bool was_armed = st->bags[0].bio_unlocked;
	for (int32_t i = 0; i < kMiniAKSMaxBags; i++) {
		st->bags[i].bio_unlocked = false;
		st->bags[i].bio_unlock_deadline = 0;
	}
	if (out_changed != NULL) {
		*out_changed = was_armed;
	}
}

static inline int32_t
mini_aks_lock_device(MiniAKSState * st, int32_t handle, bool now, uint64_t now_sec, bool * out_changed)
{
	if (out_changed != NULL) {
		*out_changed = false;
	}
	MiniAKSBag * bag = mini_aks_get_bag(st, handle);
	if (bag == NULL) {
		return kMiniAKSReturnNotFound;
	}
	if (!bag->has_passcode) {
		return kMiniAKSReturnSuccess;
	}
	bool was_bio = bag->bio_unlocked;
	bag->bio_unlocked = false;
	bag->bio_unlock_deadline = 0;
	if (now || bag->grace_period == 0) {
		bool was_locked = bag->locked;
		bag->locked = true;
		bag->locking_pending = false;
		bag->lock_deadline = 0;
		if (out_changed != NULL) {
			*out_changed = !was_locked || was_bio;
		}
	} else if (!bag->locked) {
		bag->locking_pending = true;
		bag->lock_deadline = now_sec + bag->grace_period;
		if (out_changed != NULL) {
			*out_changed = true;
		}
	} else if (was_bio && out_changed != NULL) {
		*out_changed = true;
	}
	return kMiniAKSReturnSuccess;
}

static inline int32_t
mini_aks_unlock_device(MiniAKSState * st, int32_t handle, const uint8_t * secret, size_t len,
    uint64_t now_sec, bool * out_changed)
{
	if (out_changed != NULL) {
		*out_changed = false;
	}
	MiniAKSBag * bag = mini_aks_get_bag(st, handle);
	if (bag == NULL) {
		return kMiniAKSReturnNotFound;
	}
	mini_aks_refresh_timers(bag, now_sec);
	if (!bag->has_passcode) {
		bag->bio_unlocked = false;
		bag->bio_unlock_deadline = 0;
		bag->locked = false;
		bag->locking_pending = false;
		bag->unlocked_since_boot = true;
		return kMiniAKSReturnSuccess;
	}
	if (mini_aks_backoff_remaining(bag, now_sec) > 0) {
		return kMiniAKSReturnBusy;
	}
	if (len == 0 && bag->bio_unlocked) {
		bag->bio_unlocked = false;
		bag->bio_unlock_deadline = 0;
		bag->locked = false;
		bag->locking_pending = false;
		bag->lock_deadline = 0;
		bag->unlocked_since_boot = true;
		bag->failed_attempts = 0;
		bag->backoff_until = 0;
		if (out_changed != NULL) {
			*out_changed = true;
		}
		return kMiniAKSReturnSuccess;
	}
	if (mini_aks_check_bag_secret(bag, secret, len)) {
		bool was_locked = bag->locked || bag->locking_pending || !bag->unlocked_since_boot || bag->bio_unlocked;
		bag->bio_unlocked = false;
		bag->bio_unlock_deadline = 0;
		bag->locked = false;
		bag->locking_pending = false;
		bag->lock_deadline = 0;
		bag->unlocked_since_boot = true;
		bag->failed_attempts = 0;
		bag->backoff_until = 0;
		if (out_changed != NULL) {
			*out_changed = was_locked;
		}
		return kMiniAKSReturnSuccess;
	}
	bag->bio_unlocked = false;
	bag->bio_unlock_deadline = 0;
	bag->failed_attempts++;
	uint32_t wait_sec = mini_aks_backoff_for_attempts(bag, bag->failed_attempts);
	if (wait_sec > 0) {
		bag->backoff_until = now_sec + wait_sec;
	}
	return kMiniAKSReturnBadPassword;
}

static inline int32_t
mini_aks_verify_password(MiniAKSState * st, int32_t handle, const uint8_t * secret, size_t len,
    uint64_t now_sec)
{
	MiniAKSBag * bag = mini_aks_get_bag(st, handle);
	if (bag == NULL) {
		return kMiniAKSReturnNotFound;
	}
	mini_aks_refresh_timers(bag, now_sec);
	if (!bag->has_passcode) {
		return len == 0 ? kMiniAKSReturnSuccess : kMiniAKSReturnBadPassword;
	}
	if (mini_aks_backoff_remaining(bag, now_sec) > 0) {
		return kMiniAKSReturnBusy;
	}
	if (mini_aks_check_bag_secret(bag, secret, len)) {
		bag->failed_attempts = 0;
		bag->backoff_until = 0;
		return kMiniAKSReturnSuccess;
	}
	bag->failed_attempts++;
	uint32_t wait_sec = mini_aks_backoff_for_attempts(bag, bag->failed_attempts);
	if (wait_sec > 0) {
		bag->backoff_until = now_sec + wait_sec;
	}
	return kMiniAKSReturnBadPassword;
}

static inline int32_t
mini_aks_change_secret(MiniAKSState * st, int32_t handle,
    const uint8_t * old_secret, size_t old_len,
    const uint8_t * new_secret, size_t new_len,
    uint64_t now_sec, const MiniAKSCallbacks * cb, void * cb_ctx, int32_t * out_temp_handle)
{
	if (st == NULL || out_temp_handle == NULL ||
	    old_len > kMiniAKSMaxSecretLen || new_len > kMiniAKSMaxSecretLen) {
		return kMiniAKSReturnBadArgument;
	}
	if (handle == 0 && !st->sys_loaded) {
		mini_aks_fill_bag_default(&st->bags[0]);
		st->sys_loaded = true;
	}
	MiniAKSBag * cur = mini_aks_get_bag(st, handle);
	if (cur == NULL) {
		return kMiniAKSReturnNotFound;
	}
	mini_aks_refresh_timers(cur, now_sec);
	cur->bio_unlocked = false;
	cur->bio_unlock_deadline = 0;
	if (cur->has_passcode && mini_aks_backoff_remaining(cur, now_sec) > 0) {
		return kMiniAKSReturnBusy;
	}
	if (!mini_aks_check_bag_secret(cur, old_secret, old_len)) {
		if (cur->has_passcode) {
			cur->failed_attempts++;
			uint32_t wait_sec = mini_aks_backoff_for_attempts(cur, cur->failed_attempts);
			if (wait_sec > 0) {
				cur->backoff_until = now_sec + wait_sec;
			}
		}
		return kMiniAKSReturnBadPassword;
	}
	int32_t slot = mini_aks_alloc_slot(st);
	if (slot < 0) {
		return kMiniAKSReturnNoSpace;
	}
	MiniAKSBag * next = &st->bags[slot];
	*next = *cur;
	next->in_use = true;
	next->from_load = false;
	next->generation = cur->generation + 1u;
	next->failed_attempts = 0;
	next->backoff_until = 0;
	next->locked = false;
	next->locking_pending = false;
	next->unlocked_since_boot = true;
	mini_aks_set_bag_secret(next, new_secret, new_len, cb, cb_ctx);
	*out_temp_handle = slot;
	return kMiniAKSReturnSuccess;
}

static inline size_t
mini_aks_encode_device_state(MiniAKSBag * bag, uint64_t now_sec, uint8_t * buf, size_t cap)
{
	uint32_t ss = mini_aks_compute_state_flags(bag, now_sec);
	uint32_t sls = mini_aks_compute_lock_state(bag, now_sec);
	uint64_t sb = mini_aks_backoff_remaining(bag, now_sec);
	size_t off = 3u;

	off = mini_aks_der_put_u64(buf, cap, off, "sb", sb);
	off = mini_aks_der_put_u64(buf, cap, off, "sr", 0);
	off = mini_aks_der_put_u64(buf, cap, off, "ss", ss);
	off = mini_aks_der_put_u64(buf, cap, off, "sas", 0);
	off = mini_aks_der_put_u64(buf, cap, off, "sfa", bag->failed_attempts);
	off = mini_aks_der_put_u64(buf, cap, off, "sgs", bag->generation);
	off = mini_aks_der_put_u64(buf, cap, off, "sls", sls);
	off = mini_aks_der_put_u64(buf, cap, off, "sgpe", bag->grace_period > 0 ? 1u : 0u);
	off = mini_aks_der_put_u64(buf, cap, off, "srcd", 0);
	return mini_aks_der_finish_set(buf, cap, off);
}

static inline size_t
mini_aks_encode_configuration(const MiniAKSBag * bag, uint8_t * buf, size_t cap)
{
	size_t off = 3u;
	off = mini_aks_der_put_u64(buf, cap, off, "bd", bag->backoff_delay);
	off = mini_aks_der_put_u64(buf, cap, off, "gp", bag->grace_period);
	off = mini_aks_der_put_u64(buf, cap, off, "mua", bag->max_unlock_attempts);
	return mini_aks_der_finish_set(buf, cap, off);
}
/* END_MINI_AKS_S33_CORE */'''

PATCHED_FILE = f'''/*
 * MiniAppleKeyStore: a stand-in for Apple's AppleKeyStore (the kernel side of the keybag,
 * which on real hardware talks to the Secure Enclave), as seen by MobileKeyBag.framework
 * and libaks. Implements a software keybag with PBKDF2-HMAC-SHA256 passcode verification,
 * serialized 'HKSB' v1 keybag persistence (via keybagd -> /private/var/keybags/systembag.kb),
 * lock/unlock state machine, failed-attempt counting/backoff, and S33 sls=7 bio-unlock state.
 */
{FIX35_MARKER}

#include <IOKit/IOLib.h>
#include <IOKit/IOKitKeys.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <kern/clock.h>
#include <sys/systm.h>
#include <sys/proc.h>

#include "MiniDrivers.h"

extern "C" void read_random(void * buffer, unsigned int numBytes);

extern "C" bool MiniAppleKeyStoreHasPasscode(void);
extern "C" bool MiniAppleKeyStoreVerifyPasscode(const uint8_t * secret, size_t len);
extern "C" bool MiniAppleKeyStoreCanUseBiometry(void);
extern "C" bool MiniAppleKeyStoreArmBioUnlock(uint32_t ttl_sec);
extern "C" void MiniAppleKeyStoreDropBioUnlock(void);

{S33_CORE_HEADER}

/*
 * Stubbed ACM hooks: dada does not yet have MiniAppleCredentialManager.
 * Fail-closed when a passcode is set; no-op when no passcode is set.
 */
static inline bool
aksLookupPassphraseStub(const uint8_t handle[16] __unused, uint32_t purpose __unused,
    uint8_t * outBuf __unused, size_t * ioLen __unused)
{{
	return false;
}}

static inline bool
aksStashPassphraseStub(const uint8_t handle[16] __unused, uint32_t purpose __unused,
    const uint8_t * secret __unused, size_t len __unused)
{{
	return false;
}}

static inline void
aksClearAllBiometryStub(void)
{{
}}

enum {{
	kAKSOpenCheck           = 0x00,
	kAKSCreateBag           = 0x02,         /* in: 7 scalars; out: handle */
	kAKSSaveBag             = 0x03,         /* in: handle; out: serialized blob (<= 32 KiB) */
	kAKSUnloadBag           = 0x04,         /* in: handle */
	kAKSSetSystem           = 0x05,         /* in: handle, uid, secretPtr, secretLen, isACM */
	kAKSLoadBag             = 0x06,         /* in: serialized blob; out: handle */
	kAKSGetLockState        = 0x07,         /* in: handle; out: state flags */
	kAKSLockDevice          = 0x08,
	kAKSUnlockDevice        = 0x09,         /* in: handle, secretPtr, secretLen, isACM */
	kAKSWrapKey             = 0x0a,         /* in: handle, class; a key; out: the class, the key wrapped */
	kAKSUnwrapKey           = 0x0b,         /* in: handle, class; a wrapped key; out: the key */
	kAKSUnlockBag           = 0x0c,
	kAKSGetSystem           = 0x0e,         /* out: the handle of the system keybag */
	kAKSChangeSecretOpts    = 0x0f,         /* in: 12 scalars; out: tempHandle */
	kAKSGetDeviceState      = 0x11,         /* in: handle; out: DER */
	kAKSGetBagUUID          = 0x17,         /* out: 16 bytes */
	kAKSAssertHold          = 0x1a,
	kAKSAssertDrop          = 0x1b,
	kAKSSetConfiguration    = 0x1e,         /* in: handle, derPtr, derLen */
	kAKSGetConfiguration    = 0x1f,         /* in: handle; out: DER (a big buffer, so out of line) */
	kAKSLockDeviceNow       = 0x20,
	kAKSGetExtendedState    = 0x23,         /* as kAKSGetDeviceState */
	kAKSGeneration          = 0x28,
	kAKSVerifyPasswordOpts  = 0x2a,         /* in: handle, isMemento, packedPtr, packedLen, isACM */
	kAKSRefKey              = 0x2b,         /* stubbed: kIOReturnUnsupported */
	kAKSAssertPromote       = 0x64,
	kAKSAssertConsume       = 0x65,
	kAKSNotifyStateSet      = 0x66,         /* "the first-unlock notification has been posted" */
	kAKSNotifyStateIsSet    = 0x67,
	kAKSChangeSecretEpilogue = 0x69,        /* in: handle, newPtr, newLen, isACM */
	kAKSPrewarm             = 0x73,
}};

static IOLock *gAKSLock;
static MiniAKSState *gAKSState;
static class AppleKeyStore *gAKSService;
static uint64_t gAKSLogged[4];          /* selectors already reported */

static void
aksFillRandom(void * ctx __unused, uint8_t * buf, size_t len)
{{
	read_random(buf, (unsigned int)len);
}}

static const MiniAKSCallbacks gAKSCallbacks = {{
	.fill_random = aksFillRandom,
}};

static uint64_t
aksNowSec(void)
{{
	clock_sec_t secs = 0;
	clock_usec_t usecs = 0;
	clock_get_system_microtime(&secs, &usecs);
	return (uint64_t)secs;
}}

static bool
aksCallerIsKeybagd(void)
{{
	char procname[32] = "";
	proc_selfname(procname, sizeof(procname));
	return strcmp(procname, "keybagd") == 0;
}}

/*
 * Resolve a secret from user space (or from ACM stub when isACM != 0).
 * MUST be called WITHOUT holding gAKSLock.
 */
static IOReturn
aksResolveSecret(uint64_t userPtr, uint64_t userLen, bool isACM, uint32_t purpose,
    bool allowEmptyOnACMMiss, uint8_t * outBuf, size_t outCap, size_t * outLen)
{{
	*outLen = 0;
	if (userLen == 0) {{
		return kIOReturnSuccess;
	}}
	if (userPtr == 0) {{
		return kIOReturnBadArgument;
	}}
	if (isACM) {{
		if (userLen != 16) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		uint8_t handle[16];
		if (copyin((user_addr_t)userPtr, handle, sizeof(handle)) != 0) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		size_t sz = outCap;
		bool found = aksLookupPassphraseStub(handle, purpose, outBuf, &sz);
		mini_aks_zero(handle, sizeof(handle));
		if (!found) {{
			if (allowEmptyOnACMMiss) {{
				*outLen = 0;
				return kIOReturnSuccess;
			}}
			return (IOReturn)kMiniAKSReturnBadPassword;
		}}
		*outLen = sz;
		return kIOReturnSuccess;
	}}
	if (userLen > outCap) {{
		return (IOReturn)kMiniAKSReturnBadArgument;
	}}
	if (copyin((user_addr_t)userPtr, outBuf, (size_t)userLen) != 0) {{
		return (IOReturn)kMiniAKSReturnBadArgument;
	}}
	*outLen = (size_t)userLen;
	return kIOReturnSuccess;
}}

static void
aksPublishState(IOService * provider, bool firstUnlock = false)
{{
	if (provider == NULL) {{
		return;
	}}
	if (firstUnlock) {{
		provider->messageClients(kMiniAKSFirstUnlockEvent);
	}}
	provider->messageClients(kMiniAKSLockStateEvent);
}}

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

class AppleKeyStore : public IOService
{{
	OSDeclareDefaultStructors(AppleKeyStore);

public:
	virtual bool start(IOService * provider) APPLE_KEXT_OVERRIDE;
}};

OSDefineMetaClassAndStructors(AppleKeyStore, IOService);

bool
AppleKeyStore::start(IOService * provider)
{{
	if (!IOService::start(provider)) {{
		return false;
	}}
	setProperty(kIOUserClientClassKey, "AppleKeyStoreUserClient");
	setName("AppleKeyStore");
	gAKSService = this;
	registerService();
	return true;
}}

static bool
aksHasBioUnlock(void)
{{
	if (gAKSLock == NULL || gAKSState == NULL) {{
		return false;
	}}
	uint64_t now = aksNowSec();
	IOLockLock(gAKSLock);
	mini_aks_refresh_timers(&gAKSState->bags[0], now);
	bool armed = gAKSState->bags[0].bio_unlocked;
	IOLockUnlock(gAKSLock);
	return armed;
}}

class AppleKeyStoreUserClient : public IOUserClient
{{
	OSDeclareDefaultStructors(AppleKeyStoreUserClient);

	static IOReturn answer(IOExternalMethodArguments * args, const uint8_t * bytes, size_t length);
	static IOReturn readStructInput(IOExternalMethodArguments * args, uint8_t * dst, size_t cap, size_t * outLen);

public:
	virtual IOReturn clientClose(void) APPLE_KEXT_OVERRIDE;
	virtual IOReturn registerNotificationPort(mach_port_t port, UInt32 type, io_user_reference_t refCon) APPLE_KEXT_OVERRIDE;
	virtual IOReturn externalMethod(uint32_t selector, IOExternalMethodArguments * args,
	    IOExternalMethodDispatch * dispatch, OSObject * target, void * reference) APPLE_KEXT_OVERRIDE;
}};

OSDefineMetaClassAndStructors(AppleKeyStoreUserClient, IOUserClient);

IOReturn
AppleKeyStoreUserClient::clientClose(void)
{{
	if (!isInactive()) {{
		terminate();
	}}
	return kIOReturnSuccess;
}}

/* keybagd asks to be told about keys to back up and bags to save; there never are any. */
IOReturn
AppleKeyStoreUserClient::registerNotificationPort(mach_port_t port, UInt32 type __unused, io_user_reference_t refCon __unused)
{{
	if (port != MACH_PORT_NULL) {{
		releaseNotificationPort(port);
	}}
	return kIOReturnSuccess;
}}

/*
 * kAKSWrapKey and kAKSUnwrapKey. A wrapped key is 8 bytes longer than the key, as with AES key
 * wrap (RFC 3394), which is what callers size their buffers for: a mark, the class, and the key
 * mixed with a fixed pattern. Not encryption: there is no secret here to encrypt with.
 */
static const uint8_t kWrapMark[4] = {{ 'H', 'K', 'w', 'r' }};

static void
wrapMix(uint8_t * bytes, size_t length)
{{
	for (size_t i = 0; i < length; i++) {{
		bytes[i] ^= (uint8_t)(0x5a + 37 * i);
	}}
}}

/* A structure answer; a big buffer on the other side arrives as a memory descriptor. */
IOReturn
AppleKeyStoreUserClient::answer(IOExternalMethodArguments * args, const uint8_t * bytes, size_t length)
{{
	if (args->structureOutputDescriptor != NULL) {{
		IOMemoryDescriptor * out = args->structureOutputDescriptor;
		IOReturn ret;

		if (out->getLength() < length) {{
			return kIOReturnNoSpace;
		}}
		ret = out->prepare();
		if (ret == kIOReturnSuccess) {{
			size_t written = out->writeBytes(0, bytes, length);
			out->complete();
			if (written != length) {{
				return kIOReturnIOError;
			}}
			args->structureOutputDescriptorSize = (uint32_t) length;
		}}
		return ret;
	}}
	if (args->structureOutput == NULL || args->structureOutputSize < length) {{
		return kIOReturnNoSpace;
	}}
	memcpy(args->structureOutput, bytes, length);
	args->structureOutputSize = (uint32_t) length;
	return kIOReturnSuccess;
}}

IOReturn
AppleKeyStoreUserClient::readStructInput(IOExternalMethodArguments * args,
    uint8_t * dst, size_t cap, size_t * outLen)
{{
	*outLen = 0;
	if (args->structureInputDescriptor != NULL) {{
		IOMemoryDescriptor * desc = args->structureInputDescriptor;
		size_t len = (size_t)desc->getLength();
		if (len == 0 || len > cap) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		IOReturn ret = desc->prepare();
		if (ret != kIOReturnSuccess) {{
			return ret;
		}}
		size_t actual = desc->readBytes(0, dst, len);
		desc->complete();
		if (actual != len) {{
			return kIOReturnIOError;
		}}
		*outLen = len;
		return kIOReturnSuccess;
	}}
	if (args->structureInput == NULL || args->structureInputSize == 0 || args->structureInputSize > cap) {{
		return (IOReturn)kMiniAKSReturnBadArgument;
	}}
	memcpy(dst, args->structureInput, args->structureInputSize);
	*outLen = args->structureInputSize;
	return kIOReturnSuccess;
}}

IOReturn
AppleKeyStoreUserClient::externalMethod(uint32_t selector, IOExternalMethodArguments * args,
    IOExternalMethodDispatch * dispatch __unused, OSObject * target __unused, void * reference __unused)
{{
	if (gAKSLock == NULL || gAKSState == NULL || args == NULL) {{
		return (IOReturn)kMiniAKSReturnError;
	}}

	const uint64_t * in = args->scalarInput;
	uint64_t * out = args->scalarOutput;
	uint8_t der[256];

	switch (selector) {{
	case kAKSOpenCheck:
	case kAKSAssertHold:
	case kAKSAssertDrop:
	case kAKSAssertPromote:
	case kAKSAssertConsume:
	case kAKSPrewarm:
		return kIOReturnSuccess;

	case kAKSCreateBag: {{
		if (args->scalarOutputCount < 1) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		uint8_t secret[kMiniAKSMaxSecretLen];
		size_t secretLen = 0;
		if (args->scalarInputCount >= 4 && in[2] != 0 && in[3] != 0) {{
			IOReturn sret = aksResolveSecret(in[2], in[3], false, 0, false, secret, sizeof(secret), &secretLen);
			if (sret != kIOReturnSuccess) {{
				mini_aks_zero(secret, sizeof(secret));
				return sret;
			}}
		}}
		int32_t handle = -1;
		IOLockLock(gAKSLock);
		int32_t rc = mini_aks_create_bag(gAKSState, secret, secretLen, &gAKSCallbacks, NULL, &handle);
		IOLockUnlock(gAKSLock);
		mini_aks_zero(secret, sizeof(secret));
		if (rc == kMiniAKSReturnSuccess) {{
			out[0] = (uint64_t)(int64_t)handle;
			args->scalarOutputCount = 1;
		}}
		return (IOReturn)rc;
	}}

	case kAKSSaveBag: {{
		int32_t handle = args->scalarInputCount >= 1 ? (int32_t)in[0] : 0;
		uint8_t blob[kMiniAKSBagBlobSize];
		size_t blobLen = sizeof(blob);
		IOLockLock(gAKSLock);
		int32_t rc = mini_aks_save_bag(gAKSState, handle, blob, &blobLen);
		IOLockUnlock(gAKSLock);
		if (rc != kMiniAKSReturnSuccess) {{
			return (IOReturn)rc;
		}}
		IOReturn ret = answer(args, blob, blobLen);
		mini_aks_zero(blob, sizeof(blob));
		return ret;
	}}

	case kAKSUnloadBag: {{
		int32_t handle = args->scalarInputCount >= 1 ? (int32_t)in[0] : 0;
		IOLockLock(gAKSLock);
		int32_t rc = mini_aks_unload_bag(gAKSState, handle);
		IOLockUnlock(gAKSLock);
		return (IOReturn)rc;
	}}

	case kAKSSetSystem: {{
		if (args->scalarInputCount < 2) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		int32_t srcHandle = (int32_t)in[0];
		int32_t targetUid = (int32_t)in[1];
		uint64_t secPtr = args->scalarInputCount >= 4 ? in[2] : 0;
		uint64_t secLen = args->scalarInputCount >= 4 ? in[3] : 0;
		bool isACM = args->scalarInputCount >= 5 && in[4] != 0;
		uint8_t secret[kMiniAKSMaxSecretLen];
		size_t secretLen = 0;
		if (secPtr != 0 && secLen != 0) {{
			IOReturn sret = aksResolveSecret(secPtr, secLen, isACM, UINT32_MAX, false,
			    secret, sizeof(secret), &secretLen);
			if (sret != kIOReturnSuccess) {{
				mini_aks_zero(secret, sizeof(secret));
				return sret;
			}}
		}}
		bool changed = false;
		IOLockLock(gAKSLock);
		int32_t rc = mini_aks_set_system(gAKSState, srcHandle, targetUid, secret, secretLen, &changed);
		IOLockUnlock(gAKSLock);
		mini_aks_zero(secret, sizeof(secret));
		if (rc == kMiniAKSReturnSuccess) {{
			aksClearAllBiometryStub();
			if (changed) {{
				aksPublishState(getProvider());
			}}
		}}
		return (IOReturn)rc;
	}}

	case kAKSLoadBag: {{
		if (args->scalarOutputCount < 1) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		uint8_t blob[512];
		size_t blobLen = 0;
		IOReturn rret = readStructInput(args, blob, sizeof(blob), &blobLen);
		if (rret != kIOReturnSuccess) {{
			return rret;
		}}
		int32_t handle = -1;
		IOLockLock(gAKSLock);
		int32_t rc = mini_aks_load_bag(gAKSState, blob, blobLen, &handle);
		IOLockUnlock(gAKSLock);
		mini_aks_zero(blob, sizeof(blob));
		if (rc == kMiniAKSReturnSuccess) {{
			aksClearAllBiometryStub();
			out[0] = (uint64_t)(int64_t)handle;
			args->scalarOutputCount = 1;
		}}
		return (IOReturn)rc;
	}}

	case kAKSGetLockState: {{
		if (args->scalarOutputCount < 1) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		int32_t handle = args->scalarInputCount >= 1 ? (int32_t)in[0] : 0;
		uint64_t now = aksNowSec();
		IOLockLock(gAKSLock);
		MiniAKSBag * bag = mini_aks_get_bag(gAKSState, handle);
		uint32_t flags = bag != NULL ? mini_aks_compute_state_flags(bag, now) : 0;
		IOLockUnlock(gAKSLock);
		if (bag == NULL) {{
			return (IOReturn)kMiniAKSReturnNotFound;
		}}
		out[0] = flags;
		args->scalarOutputCount = 1;
		return kIOReturnSuccess;
	}}

	case kAKSLockDevice:
	case kAKSLockDeviceNow: {{
		int32_t handle = args->scalarInputCount >= 1 ? (int32_t)in[0] : 0;
		bool changed = false;
		uint64_t now = aksNowSec();
		IOLockLock(gAKSLock);
		int32_t rc = mini_aks_lock_device(gAKSState, handle, selector == kAKSLockDeviceNow, now, &changed);
		uint32_t state = mini_aks_compute_lock_state(&gAKSState->bags[0], now);
		IOLockUnlock(gAKSLock);
		if (rc == kMiniAKSReturnSuccess && handle == 0) {{
			aksClearAllBiometryStub();
		}}
		IOLog("MiniAppleKeyStore: lock selector=0x%x handle=%d rc=0x%x state=%u changed=%d\\n",
		    selector, handle, (unsigned int)rc, state, changed);
		if (rc == kMiniAKSReturnSuccess && changed && handle == 0) {{
			aksPublishState(getProvider());
		}}
		return (IOReturn)rc;
	}}

	case kAKSUnlockDevice:
	case kAKSUnlockBag: {{
		int32_t handle = args->scalarInputCount >= 1 ? (int32_t)in[0] : 0;
		uint64_t secPtr = args->scalarInputCount >= 3 ? in[1] : 0;
		uint64_t secLen = args->scalarInputCount >= 3 ? in[2] : 0;
		bool isACM = args->scalarInputCount >= 4 && in[3] != 0;
		bool allowEmpty = !MiniAppleKeyStoreHasPasscode() || aksHasBioUnlock();
		uint8_t secret[kMiniAKSMaxSecretLen];
		size_t secretLen = 0;
		IOReturn sret = aksResolveSecret(secPtr, secLen, isACM, 0, allowEmpty,
		    secret, sizeof(secret), &secretLen);
		if (sret != kIOReturnSuccess) {{
			mini_aks_zero(secret, sizeof(secret));
			return sret;
		}}
		bool changed = false;
		IOLockLock(gAKSLock);
		bool firstUnlock = !gAKSState->bags[0].unlocked_since_boot;
		int32_t rc = mini_aks_unlock_device(gAKSState, handle, secret, secretLen, aksNowSec(), &changed);
		IOLockUnlock(gAKSLock);
		mini_aks_zero(secret, sizeof(secret));
		if (rc == kMiniAKSReturnSuccess && changed && handle == 0) {{
			aksPublishState(getProvider(), firstUnlock);
		}}
		return (IOReturn)rc;
	}}

	case kAKSGetSystem: {{
		bool isKeybagd = aksCallerIsKeybagd();
		int32_t handle = 0;
		IOLockLock(gAKSLock);
		int32_t rc = mini_aks_get_system(gAKSState, isKeybagd, &handle);
		IOLockUnlock(gAKSLock);
		if (rc == kMiniAKSReturnSuccess && args->scalarOutputCount >= 1) {{
			out[0] = (uint64_t)(int64_t)handle;
			args->scalarOutputCount = 1;
		}}
		return (IOReturn)rc;
	}}

	case kAKSChangeSecretOpts: {{
		if (args->scalarInputCount < 7 || args->scalarOutputCount < 1) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		int32_t handle = (int32_t)in[0];
		uint64_t oldPtr = in[3];
		uint64_t oldLen = in[4];
		uint64_t newPtr = in[5];
		uint64_t newLen = in[6];
		uint32_t opts = args->scalarInputCount >= 12 ? (uint32_t)in[11] : 0;
		bool oldIsACM = (opts & 0x04u) != 0;
		bool newIsACM = (opts & 0x04u) != 0;

		uint8_t oldSecret[kMiniAKSMaxSecretLen];
		uint8_t newSecret[kMiniAKSMaxSecretLen];
		size_t oldSecretLen = 0;
		size_t newSecretLen = 0;

		bool allowOldEmpty = !MiniAppleKeyStoreHasPasscode();
		IOReturn sret = aksResolveSecret(oldPtr, oldLen, oldIsACM, 0, allowOldEmpty,
		    oldSecret, sizeof(oldSecret), &oldSecretLen);
		if (sret != kIOReturnSuccess) {{
			mini_aks_zero(oldSecret, sizeof(oldSecret));
			return sret;
		}}
		sret = aksResolveSecret(newPtr, newLen, newIsACM,
		    UINT32_MAX, false,
		    newSecret, sizeof(newSecret), &newSecretLen);
		if (sret != kIOReturnSuccess) {{
			mini_aks_zero(oldSecret, sizeof(oldSecret));
			mini_aks_zero(newSecret, sizeof(newSecret));
			return sret;
		}}

		int32_t tempHandle = -1;
		IOLockLock(gAKSLock);
		int32_t rc = mini_aks_change_secret(gAKSState, handle,
		    oldSecret, oldSecretLen, newSecret, newSecretLen,
		    aksNowSec(), &gAKSCallbacks, NULL, &tempHandle);
		IOLockUnlock(gAKSLock);
		mini_aks_zero(oldSecret, sizeof(oldSecret));
		mini_aks_zero(newSecret, sizeof(newSecret));
		if (rc == kMiniAKSReturnSuccess) {{
			aksClearAllBiometryStub();
			out[0] = (uint64_t)(int64_t)tempHandle;
			args->scalarOutputCount = 1;
		}}
		return (IOReturn)rc;
	}}

	case kAKSChangeSecretEpilogue:
		return kIOReturnSuccess;

	case kAKSVerifyPasswordOpts: {{
		if (args->scalarInputCount < 5) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		int32_t handle = (int32_t)in[0];
		uint64_t packedPtr = in[2];
		uint64_t packedLen = in[3];
		bool isACM = in[4] != 0;
		if (packedPtr == 0 || packedLen < 8 || packedLen > 1024) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		uint8_t packed[1024];
		if (copyin((user_addr_t)packedPtr, packed, (size_t)packedLen) != 0) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		const uint8_t * itemPtr = NULL;
		size_t itemLen = 0;
		const uint8_t * acmPtr = NULL;
		size_t acmLen = 0;
		if (!mini_aks_unpack_verify_buf(packed, (size_t)packedLen, &itemPtr, &itemLen, &acmPtr, &acmLen)) {{
			mini_aks_zero(packed, sizeof(packed));
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		uint8_t stashHandle[16];
		memset(stashHandle, 0, sizeof(stashHandle));
		if (acmLen != 0 && acmLen != sizeof(stashHandle)) {{
			mini_aks_zero(packed, sizeof(packed));
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		bool hasStashHandle = !isACM && acmPtr != NULL && acmLen == sizeof(stashHandle);
		if (hasStashHandle) {{
			memcpy(stashHandle, acmPtr, sizeof(stashHandle));
		}}
		uint8_t secret[kMiniAKSMaxSecretLen];
		size_t secretLen = 0;
		if (isACM) {{
			if (itemLen != sizeof(stashHandle)) {{
				mini_aks_zero(packed, sizeof(packed));
				return (IOReturn)kMiniAKSReturnBadArgument;
			}}
			size_t sz = sizeof(secret);
			bool found = aksLookupPassphraseStub(itemPtr, 0, secret, &sz);
			mini_aks_zero(packed, sizeof(packed));
			if (!found) {{
				if (!MiniAppleKeyStoreHasPasscode()) {{
					secretLen = 0;
				}} else {{
					return (IOReturn)kMiniAKSReturnBadPassword;
				}}
			}} else {{
				secretLen = sz;
			}}
		}} else {{
			if (itemLen > sizeof(secret)) {{
				mini_aks_zero(packed, sizeof(packed));
				return (IOReturn)kMiniAKSReturnBadArgument;
			}}
			if (itemLen > 0) {{
				memcpy(secret, itemPtr, itemLen);
			}}
			secretLen = itemLen;
			mini_aks_zero(packed, sizeof(packed));
		}}
		IOLockLock(gAKSLock);
		int32_t rc = mini_aks_verify_password(gAKSState, handle, secret, secretLen, aksNowSec());
		IOLockUnlock(gAKSLock);
		if (rc == kMiniAKSReturnSuccess && hasStashHandle &&
		    !aksStashPassphraseStub(stashHandle, 0, secret, secretLen)) {{
			/* ACM is stubbed on dada; do not fail plain password verification. */
		}}
		mini_aks_zero(stashHandle, sizeof(stashHandle));
		mini_aks_zero(secret, sizeof(secret));
		return (IOReturn)rc;
	}}

	case kAKSGeneration: {{
		int32_t handle = args->scalarInputCount >= 1 ? (int32_t)in[0] : 0;
		IOLockLock(gAKSLock);
		MiniAKSBag * bag = mini_aks_get_bag(gAKSState, handle);
		uint32_t gen = bag != NULL ? bag->generation : 0;
		IOLockUnlock(gAKSLock);
		if (args->scalarOutputCount >= 1) {{
			out[0] = gen;
			args->scalarOutputCount = 1;
		}}
		return kIOReturnSuccess;
	}}

	case kAKSGetDeviceState:
	case kAKSGetExtendedState: {{
		int32_t handle = args->scalarInputCount >= 1 ? (int32_t)in[0] : 0;
		uint64_t now = aksNowSec();
		size_t dlen = 0;
		IOLockLock(gAKSLock);
		MiniAKSBag * bag = mini_aks_get_bag(gAKSState, handle);
		if (bag != NULL) {{
			dlen = mini_aks_encode_device_state(bag, now, der, sizeof(der));
		}}
		IOLockUnlock(gAKSLock);
		if (dlen == 0) {{
			return (IOReturn)kMiniAKSReturnNotFound;
		}}
		return answer(args, der, dlen);
	}}

	case kAKSSetConfiguration: {{
		if (args->scalarInputCount < 3) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		int32_t handle = (int32_t)in[0];
		uint64_t derPtr = in[1];
		uint64_t derLen = in[2];
		if (derPtr == 0 || derLen == 0 || derLen > sizeof(der)) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		if (copyin((user_addr_t)derPtr, der, (size_t)derLen) != 0) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		IOLockLock(gAKSLock);
		MiniAKSBag * bag = mini_aks_get_bag(gAKSState, handle);
		bool ok = bag != NULL && mini_aks_apply_config_der(bag, der, (size_t)derLen);
		IOLockUnlock(gAKSLock);
		return ok ? kIOReturnSuccess : (IOReturn)kMiniAKSReturnBadArgument;
	}}

	case kAKSGetConfiguration: {{
		int32_t handle = args->scalarInputCount >= 1 ? (int32_t)in[0] : 0;
		size_t dlen = 0;
		IOLockLock(gAKSLock);
		MiniAKSBag * bag = mini_aks_get_bag(gAKSState, handle);
		if (bag != NULL) {{
			dlen = mini_aks_encode_configuration(bag, der, sizeof(der));
		}}
		IOLockUnlock(gAKSLock);
		if (dlen == 0) {{
			return (IOReturn)kMiniAKSReturnNotFound;
		}}
		return answer(args, der, dlen);
	}}

	case kAKSGetBagUUID: {{
		int32_t handle = args->scalarInputCount >= 1 ? (int32_t)in[0] : 0;
		uint8_t bagUUID[16];
		IOLockLock(gAKSLock);
		MiniAKSBag * bag = mini_aks_get_bag(gAKSState, handle);
		if (bag != NULL) {{
			memcpy(bagUUID, bag->uuid, sizeof(bagUUID));
		}}
		IOLockUnlock(gAKSLock);
		if (bag == NULL) {{
			return (IOReturn)kMiniAKSReturnNotFound;
		}}
		return answer(args, bagUUID, sizeof(bagUUID));
	}}

	case kAKSNotifyStateSet:
		IOLockLock(gAKSLock);
		gAKSState->notify_state_set = true;
		IOLockUnlock(gAKSLock);
		return kIOReturnSuccess;

	case kAKSRefKey:
		/* RefKey is intentionally stubbed until MiniAKSRefKey/MiniAKSRefStorage are ported. */
		return kIOReturnUnsupported;

	case kAKSWrapKey: {{
		uint8_t wrapped[8 + 64];
		size_t length = args->structureInputSize;

		if (args->structureInput == NULL || length == 0 || length > 64 || args->scalarInputCount < 2) {{
			return kIOReturnBadArgument;
		}}
		memcpy(wrapped, kWrapMark, sizeof(kWrapMark));
		wrapped[4] = (uint8_t)args->scalarInput[1];
		wrapped[5] = wrapped[6] = wrapped[7] = 0;
		memcpy(wrapped + 8, args->structureInput, length);
		wrapMix(wrapped + 8, length);
		if (args->scalarOutputCount >= 1) {{
			out[0] = args->scalarInput[1];
			args->scalarOutputCount = 1;
		}}
		return answer(args, wrapped, 8 + length);
	}}

	case kAKSUnwrapKey: {{
		uint8_t key[64];
		const uint8_t * wrapped = (const uint8_t *)args->structureInput;
		size_t length = args->structureInputSize;

		if (wrapped == NULL || length <= 8 || length > 8 + sizeof(key) || memcmp(wrapped, kWrapMark, sizeof(kWrapMark)) != 0) {{
			return kIOReturnBadArgument;
		}}
		memcpy(key, wrapped + 8, length - 8);
		wrapMix(key, length - 8);
		return answer(args, key, length - 8);
	}}

	case kAKSNotifyStateIsSet:
		if (args->scalarOutputCount < 1) {{
			return (IOReturn)kMiniAKSReturnBadArgument;
		}}
		IOLockLock(gAKSLock);
		out[0] = gAKSState->notify_state_set ? 1 : 0;
		IOLockUnlock(gAKSLock);
		args->scalarOutputCount = 1;
		return kIOReturnSuccess;

	default:
		break;
	}}

	if (selector < 256 && !(gAKSLogged[selector / 64] & (1ULL << (selector % 64)))) {{
		char procname[32] = "?";

		gAKSLogged[selector / 64] |= 1ULL << (selector % 64);
		proc_selfname(procname, sizeof(procname));
		IOLog("MiniAppleKeyStore: %s[%d] selector 0x%x not implemented (scalars %u in, %u out; structure %u in, %u out)\\n",
		    procname, proc_selfpid(), selector, args->scalarInputCount, args->scalarOutputCount, args->structureInputSize,
		    args->structureOutputSize);
	}}
	return kIOReturnUnsupported;
}}

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

extern "C" bool
MiniAppleKeyStoreHasPasscode(void)
{{
	if (gAKSLock == NULL || gAKSState == NULL) {{
		return false;
	}}
	IOLockLock(gAKSLock);
	bool has = gAKSState->bags[0].has_passcode;
	IOLockUnlock(gAKSLock);
	return has;
}}

extern "C" bool
MiniAppleKeyStoreVerifyPasscode(const uint8_t * secret, size_t len)
{{
	if (gAKSLock == NULL || gAKSState == NULL) {{
		return len == 0;
	}}
	IOLockLock(gAKSLock);
	bool ok = mini_aks_check_bag_secret(&gAKSState->bags[0], secret, len);
	IOLockUnlock(gAKSLock);
	return ok;
}}

extern "C" bool
MiniAppleKeyStoreCanUseBiometry(void)
{{
	if (gAKSLock == NULL || gAKSState == NULL) {{
		return false;
	}}
	uint64_t now = aksNowSec();
	IOLockLock(gAKSLock);
	bool ok = mini_aks_can_use_biometry(gAKSState, now);
	IOLockUnlock(gAKSLock);
	return ok;
}}

extern "C" bool
MiniAppleKeyStoreArmBioUnlock(uint32_t ttl_sec)
{{
	if (gAKSLock == NULL || gAKSState == NULL) {{
		return false;
	}}
	bool changed = false;
	uint64_t now = aksNowSec();
	IOLockLock(gAKSLock);
	bool armed = mini_aks_arm_bio_unlock(gAKSState, now, ttl_sec, &changed);
	IOLockUnlock(gAKSLock);
	if (armed && changed) {{
		aksPublishState(gAKSService, false);
	}}
	return armed;
}}

extern "C" void
MiniAppleKeyStoreDropBioUnlock(void)
{{
	if (gAKSLock == NULL || gAKSState == NULL) {{
		return;
	}}
	bool changed = false;
	IOLockLock(gAKSLock);
	mini_aks_drop_bio_unlock(gAKSState, &changed);
	IOLockUnlock(gAKSLock);
	if (changed) {{
		aksPublishState(gAKSService, false);
	}}
}}

void
MiniAppleKeyStoreStart(void)
{{
	if (gAKSLock == NULL) {{
		gAKSLock = IOLockAlloc();
	}}
	if (gAKSState == NULL) {{
		gAKSState = (MiniAKSState *)IOMallocData(sizeof(MiniAKSState));
		if (gAKSState != NULL) {{
			mini_aks_init(gAKSState);
		}}
	}}
	if (gAKSLock == NULL || gAKSState == NULL) {{
		IOLog("MiniAppleKeyStore: failed to allocate state\\n");
		return;
	}}

	/* user space looks for it by class, and by the path IOService:/IOResources/AppleKeyStore */
	IOService * resources = IOService::getResourceService();
	AppleKeyStore * store = OSTypeAlloc(AppleKeyStore);

	if (resources == NULL || store == NULL || !store->init() || !store->attach(resources)) {{
		OSSafeReleaseNULL(store);
		IOLog("MiniAppleKeyStore: cannot create the service\\n");
		return;
	}}
	if (!store->start(resources)) {{
		store->detach(resources);
	}}
	store->release();
}}
'''

REQUIRED_BASE_ANCHORS = (
    '/* state flags: bit 1 no passcode, bit 2 unlocked since boot */\n#define kAKSStateFlags          0x6',
    '/* lock state: 0 unlocked, 1 locked, 2 locking, 3 disabled (no passcode) */\n#define kAKSLockStateDisabled   3',
    'static size_t\ndeviceState(uint8_t * buf)',
    'static const uint8_t kWrapMark[4] = { \'H\', \'K\', \'w\', \'r\' };',
    'static const uint8_t bagUUID[16] = { 0x72, 0x65, 0x64, 0x77, 0x6f, 0x6f, 0x64, 0x00, 0x6b, 0x65, 0x79, 0x62, 0x61, 0x67, 0x00, 0x01 };',
    'void\nMiniAppleKeyStoreStart(void)',
    'setProperty(kIOUserClientClassKey, "AppleKeyStoreUserClient");',
    'case kAKSWrapKey: {',
    'case kAKSUnwrapKey: {',
    'case kAKSNotifyStateIsSet:',
)


def _verify_anchors(src: str) -> None:
    for anchor in REQUIRED_BASE_ANCHORS:
        count = src.count(anchor)
        if count != 1:
            raise ValueError(f'fix35 anchor {anchor!r} matched {count} times (expected 1)')


def patch_mini_aks_s33(src: str) -> str:
    """Upgrade dada's stub MiniAppleKeyStore.cpp to the S33 passcode + sls=7 state machine."""
    if FIX35_MARKER in src:
        return src
    _verify_anchors(src)
    return PATCHED_FILE


def _extract_core(patched: str) -> str:
    m = re.search(
        r'/\* BEGIN_MINI_AKS_S33_CORE \*/(.*?)/\* END_MINI_AKS_S33_CORE \*/',
        patched,
        flags=re.S,
    )
    if not m:
        raise AssertionError('failed to extract S33 core section')
    return m.group(1)


_HOST_TEST_CPP = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "mini_aks_s33_core.h"

static uint8_t gSeed = 1;
static void test_rng(void * ctx, uint8_t * buf, size_t len) {
	(void)ctx;
	for (size_t i = 0; i < len; i++) {
		buf[i] = gSeed++;
	}
}
static const MiniAKSCallbacks kCB = { .fill_random = test_rng };

static bool hex_eq(const uint8_t * buf, const char * hex) {
	size_t n = strlen(hex) / 2;
	for (size_t i = 0; i < n; i++) {
		unsigned int v = 0;
		if (sscanf(hex + i * 2, "%2x", &v) != 1) return false;
		if (buf[i] != (uint8_t)v) return false;
	}
	return true;
}

static uint64_t find_der_val(const uint8_t * der, size_t len, const char * target) {
	assert(len >= 2 && der[0] == 0x31);
	size_t off = 1, set_len = 0;
	assert(mini_aks_der_read_len(der, len, &off, &set_len));
	size_t end = off + set_len;
	size_t tlen = strlen(target);
	while (off < end) {
		assert(der[off++] == 0x30);
		size_t slen = 0;
		assert(mini_aks_der_read_len(der, end, &off, &slen));
		size_t send = off + slen;
		assert(der[off++] == 0x0c);
		size_t klen = 0;
		assert(mini_aks_der_read_len(der, send, &off, &klen));
		const char * key = (const char *)(der + off);
		off += klen;
		assert(der[off++] == 0x02);
		size_t vlen = 0;
		assert(mini_aks_der_read_len(der, send, &off, &vlen));
		uint64_t val = 0;
		for (size_t i = 0; i < vlen; i++) val = (val << 8) | der[off + i];
		if (klen == tlen && memcmp(key, target, tlen) == 0) return val;
		off = send;
	}
	assert(!"key not found");
	return 0;
}

int main(void) {
	/* 1. SHA-256 known vectors (RFC 6234) */
	uint8_t digest[32];
	mini_aks_sha256((const uint8_t *)"", 0, digest);
	assert(hex_eq(digest, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"));
	mini_aks_sha256((const uint8_t *)"abc", 3, digest);
	assert(hex_eq(digest, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"));

	/* 2. PBKDF2-HMAC-SHA256 RFC 7914 vector (password, salt, c=1) */
	uint8_t dk[32];
	mini_aks_pbkdf2_sha256((const uint8_t *)"password", 8, (const uint8_t *)"salt", 4, 1, dk);
	assert(hex_eq(dk, "120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35480805987cb70be17b"));

	/* 3. Default no-passcode state preserves dada's original contract */
	MiniAKSState st;
	mini_aks_init(&st);
	uint8_t der[256];
	size_t dlen = mini_aks_encode_device_state(&st.bags[0], 100, der, sizeof(der));
	assert(dlen > 0);
	assert(find_der_val(der, dlen, "ss") == 0x6);
	assert(find_der_val(der, dlen, "sls") == 3);
	assert(find_der_val(der, dlen, "sb") == 0);
	assert(find_der_val(der, dlen, "sfa") == 0);
	assert(find_der_val(der, dlen, "sgpe") == 0);
	assert(st.bags[0].uuid[0] == 'r' && st.bags[0].uuid[6] == 'd');
	assert(!mini_aks_can_use_biometry(&st, 100));
	bool changed = false;
	assert(!mini_aks_arm_bio_unlock(&st, 100, 10, &changed));
	assert(mini_aks_lock_device(&st, 0, true, 100, &changed) == kMiniAKSReturnSuccess);
	assert(!changed);
	assert(mini_aks_compute_lock_state(&st.bags[0], 100) == kMiniAKSLockDisabled);

	/* 4. keybagd --init one-shot NotFound handshake */
	int32_t h = -1;
	assert(mini_aks_get_system(&st, false, &h) == kMiniAKSReturnSuccess && h == 0);
	mini_aks_init(&st);
	assert(mini_aks_get_system(&st, true, &h) == kMiniAKSReturnNotFound);
	assert(mini_aks_get_system(&st, true, &h) == kMiniAKSReturnSuccess && h == 0);

	/* 5. Passcode set + HKSB save/load + tamper rejection */
	const uint8_t pin[] = "123456";
	const uint8_t bad[] = "000000";
	int32_t tmp = -1;
	assert(mini_aks_change_secret(&st, 0, NULL, 0, pin, 6, 100, &kCB, NULL, &tmp) == kMiniAKSReturnSuccess);
	assert(mini_aks_set_system(&st, tmp, 0, NULL, 0, &changed) == kMiniAKSReturnSuccess && changed);
	assert(mini_aks_unload_bag(&st, tmp) == kMiniAKSReturnSuccess);
	assert(st.bags[0].has_passcode && st.bags[0].unlocked_since_boot && !st.bags[0].locked);

	uint8_t blob[kMiniAKSBagBlobSize];
	size_t blen = sizeof(blob);
	assert(mini_aks_save_bag(&st, 0, blob, &blen) == kMiniAKSReturnSuccess && blen == kMiniAKSBagBlobSize);
	blob[20] ^= 0xff;
	assert(mini_aks_load_bag(&st, blob, blen, &h) == kMiniAKSReturnBadArgument);
	blob[20] ^= 0xff;

	/* Restore into fresh state (simulating reboot before first unlock) */
	MiniAKSState st2;
	mini_aks_init(&st2);
	assert(mini_aks_load_bag(&st2, blob, blen, &h) == kMiniAKSReturnSuccess);
	assert(mini_aks_set_system(&st2, h, 0, NULL, 0, &changed) == kMiniAKSReturnSuccess && changed);
	assert(mini_aks_unload_bag(&st2, h) == kMiniAKSReturnSuccess);
	assert(mini_aks_compute_lock_state(&st2.bags[0], 200) == kMiniAKSLockLocked);
	assert((mini_aks_compute_state_flags(&st2.bags[0], 200) & kMiniAKSStateBeenUnlocked) == 0);
	assert(!mini_aks_can_use_biometry(&st2, 200));
	assert(!mini_aks_arm_bio_unlock(&st2, 200, 15, &changed));

	/* First unlock with passcode enables biometry */
	assert(mini_aks_unlock_device(&st2, 0, bad, 6, 200, &changed) == kMiniAKSReturnBadPassword);
	assert(mini_aks_unlock_device(&st2, 0, pin, 6, 200, &changed) == kMiniAKSReturnSuccess && changed);
	assert(mini_aks_can_use_biometry(&st2, 201));

	/* 6. S33 sls=7 bio-unlock lifecycle: arm -> sls=7 -> consume -> sls=0 */
	assert(mini_aks_lock_device(&st2, 0, true, 210, &changed) == kMiniAKSReturnSuccess && changed);
	assert(mini_aks_compute_lock_state(&st2.bags[0], 210) == kMiniAKSLockLocked);
	assert(mini_aks_arm_bio_unlock(&st2, 211, 10, &changed) && changed);
	dlen = mini_aks_encode_device_state(&st2.bags[0], 215, der, sizeof(der));
	assert(find_der_val(der, dlen, "sls") == 7);
	assert((find_der_val(der, dlen, "ss") & (kMiniAKSStateLocked | kMiniAKSStateBeenUnlocked | kMiniAKSStateMesaToken)) ==
	       (kMiniAKSStateLocked | kMiniAKSStateBeenUnlocked | kMiniAKSStateMesaToken));
	assert(mini_aks_unlock_device(&st2, 0, NULL, 0, 215, &changed) == kMiniAKSReturnSuccess && changed);
	assert(mini_aks_compute_lock_state(&st2.bags[0], 215) == kMiniAKSLockUnlocked);

	/* Bio-unlock expiration & drop */
	assert(mini_aks_lock_device(&st2, 0, true, 220, &changed) == kMiniAKSReturnSuccess);
	assert(mini_aks_arm_bio_unlock(&st2, 220, 5, &changed));
	assert(mini_aks_compute_lock_state(&st2.bags[0], 225) == kMiniAKSLockLocked);
	assert(mini_aks_arm_bio_unlock(&st2, 226, 10, &changed));
	mini_aks_drop_bio_unlock(&st2, &changed);
	assert(changed && mini_aks_compute_lock_state(&st2.bags[0], 227) == kMiniAKSLockLocked);

	/* 7. Grace period: locking (sls=2) -> locked (sls=1) */
	uint8_t cfg[64];
	size_t coff = 3u;
	coff = mini_aks_der_put_u64(cfg, sizeof(cfg), coff, "gp", 30);
	coff = mini_aks_der_put_u64(cfg, sizeof(cfg), coff, "mua", 10);
	coff = mini_aks_der_put_u64(cfg, sizeof(cfg), coff, "bd", 0);
	size_t clen = mini_aks_der_finish_set(cfg, sizeof(cfg), coff);
	assert(clen > 0 && mini_aks_apply_config_der(&st2.bags[0], cfg, clen));
	assert(mini_aks_unlock_device(&st2, 0, pin, 6, 230, &changed) == kMiniAKSReturnSuccess);
	assert(mini_aks_lock_device(&st2, 0, false, 230, &changed) == kMiniAKSReturnSuccess);
	assert(mini_aks_compute_lock_state(&st2.bags[0], 240) == kMiniAKSLockLocking);
	assert(mini_aks_compute_lock_state(&st2.bags[0], 260) == kMiniAKSLockLocked);

	/* 8. Failed-attempt backoff escalation (5th failure -> 60s busy) */
	for (int i = 0; i < 4; i++) {
		assert(mini_aks_unlock_device(&st2, 0, bad, 6, 300, &changed) == kMiniAKSReturnBadPassword);
	}
	assert(mini_aks_unlock_device(&st2, 0, bad, 6, 300, &changed) == kMiniAKSReturnBadPassword);
	assert(mini_aks_backoff_remaining(&st2.bags[0], 300) == 60);
	assert(!mini_aks_can_use_biometry(&st2, 310));
	assert(mini_aks_unlock_device(&st2, 0, pin, 6, 310, &changed) == kMiniAKSReturnBusy);
	assert(mini_aks_unlock_device(&st2, 0, pin, 6, 360, &changed) == kMiniAKSReturnSuccess);
	assert(st2.bags[0].failed_attempts == 0);

	/* 9. Verify password buffer unpacker */
	uint8_t packed[32];
	memset(packed, 0, sizeof(packed));
	mini_aks_wr32le(packed, 2);
	mini_aks_wr32le(packed + 4, 6);
	memcpy(packed + 8, pin, 6);
	mini_aks_wr32le(packed + 16, 16);
	const uint8_t * sec = NULL;
	const uint8_t * acm = NULL;
	size_t slen = 0, alen = 0;
	assert(mini_aks_unpack_verify_buf(packed, 36 > sizeof(packed) ? sizeof(packed) : 36, &sec, &slen, &acm, &alen) == false);
	uint8_t packed2[36];
	memset(packed2, 0, sizeof(packed2));
	mini_aks_wr32le(packed2, 2);
	mini_aks_wr32le(packed2 + 4, 6);
	memcpy(packed2 + 8, pin, 6);
	mini_aks_wr32le(packed2 + 16, 16);
	assert(mini_aks_unpack_verify_buf(packed2, sizeof(packed2), &sec, &slen, &acm, &alen));
	assert(slen == 6 && memcmp(sec, pin, 6) == 0 && alen == 16);
	assert(mini_aks_verify_password(&st2, 0, sec, slen, 400) == kMiniAKSReturnSuccess);

	printf("HOST UNIT TESTS OK (SHA-256, PBKDF2, no-pin, keybagd handshake, HKSB, sls=7, grace, backoff, verify_buf)\n");
	return 0;
}
'''


def _run_xnu_compile_check(patched: str, xnu_root: Path) -> None:
    db_path = xnu_root / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/MiniAppleKeyStore.cpo.json'
    if not db_path.is_file():
        print(f'SKIP XNU compile check: missing {db_path}')
        return
    entry = json.loads(db_path.read_text(encoding='utf-8').strip().rstrip(','))
    orig_args = list(entry['arguments'])
    cwd = entry['directory']

    with tempfile.TemporaryDirectory(prefix='fix35_xnu_') as td:
        src_path = Path(td) / 'MiniAppleKeyStore.cpp'
        obj_path = Path(td) / 'MiniAppleKeyStore.o'
        src_path.write_text(patched, encoding='utf-8')

        cmd = []
        skip_next = False
        for a in orig_args:
            if skip_next:
                skip_next = False
                continue
            if a in ('-o', '-MF', '-MT', '-MJ'):
                skip_next = True
                continue
            if a == '-MD' or a == '-MP' or a.endswith('/MiniAppleKeyStore.cpp') or a == 'MiniAppleKeyStore.cpp':
                continue
            cmd.append(a)
        cmd.extend(['-I', str(xnu_root / 'iokit/Kernel'), '-o', str(obj_path), str(src_path)])

        res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout)
            print(res.stderr, file=sys.stderr)
            raise RuntimeError(f'XNU arm64e compile check failed (rc={res.returncode})')
        print(f'XNU COMPILE CHECK OK: {obj_path.stat().st_size} bytes arm64e object (0 errors)')


def _self_test() -> None:
    here = Path(__file__).resolve().parent
    workspace = here.parent
    xnu_root = workspace / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i'
    aks_file = xnu_root / 'iokit/Kernel/MiniAppleKeyStore.cpp'
    assert aks_file.is_file(), f'missing base file: {aks_file}'

    raw = aks_file.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    assert sha == EXPECTED_BASE_SHA256, f'unexpected MiniAppleKeyStore.cpp sha256: {sha}'

    base = raw.decode('utf-8')
    patched = patch_mini_aks_s33(base)
    patched_twice = patch_mini_aks_s33(patched)
    assert patched != base, 'fix35 produced no changes'
    assert patched_twice == patched, 'fix35 is not idempotent'

    # Reject broken/unmatched input.
    try:
        patch_mini_aks_s33('/* invalid file */')
    except ValueError:
        pass
    else:
        raise AssertionError('expected patch_mini_aks_s33 to reject unmatched input')

    # Verify host C++17 unit tests on the extracted S33 pure core.
    core_src = _extract_core(patched)
    with tempfile.TemporaryDirectory(prefix='fix35_host_') as td:
        hdr = Path(td) / 'mini_aks_s33_core.h'
        tst = Path(td) / 'test_mini_aks_s33.cpp'
        exe = Path(td) / 'test_mini_aks_s33'
        hdr.write_text(core_src, encoding='utf-8')
        tst.write_text(_HOST_TEST_CPP, encoding='utf-8')
        subprocess.run(
            ['/usr/bin/clang++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-I', td, str(tst), '-o', str(exe)],
            check=True,
        )
        run = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
        print(run.stdout, end='')

    # Verify full XNU arm64e kernel compile.
    _run_xnu_compile_check(patched, xnu_root)

    diff_lines = list(unified_diff(
        base.splitlines(keepends=True),
        patched.splitlines(keepends=True),
        fromfile='MiniAppleKeyStore.cpp (base)',
        tofile='MiniAppleKeyStore.cpp (fix35)',
    ))
    print(f'SELF-TEST OK: sha256 verified, {len(diff_lines)} diff lines, idempotent, invalid input rejected.')


if __name__ == '__main__':
    _self_test()
