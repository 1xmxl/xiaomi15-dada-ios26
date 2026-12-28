#!/usr/bin/env python3
"""Standalone XNU patch: harden osfmk/arm64/loader_return.c live log ring for USB `oem log`.

Fixes three real issues in xnu-dada-v97i/osfmk/arm64/loader_return.c:
1. Bounds-safe, release-ordered ring updates in loader_log_put_locked():
   - Never publishes loader_log_ring_at == LOADER_LOG_RING (1 MB).
   - Guards against OOB writes if two CPUs bypass loader_log_lock concurrently.
   - Publishes the character before updating ring_at/wrapped/len with release ordering
     so xnuloader's lockless Core-0 snapshot (0xa100a708) sees consistent indices.
2. Bounds-safe loader_log_linearize(): clamps ring_at < LOADER_LOG_RING before memcpy.
3. Bounded yielding spin in loader_log_putc() / loader_log_line():
   - Reduces DAIF-masked spin cap from 10,000,000 to 500,000 tries with __builtin_arm_yield().

NOTE: This does NOT fix xnuloader v3's missing AbortXfer(0x81) / dropped EP 0x01 /
t=24s DAIFSet #0xf bugs (see USB_TIMEOUT_ROOTCAUSE.md for the loader rebuild checklist).

Usage:
    python3.12 v97i-dsu-fixed/patch_usb_log_reliable.py --check
    python3.12 v97i-dsu-fixed/patch_usb_log_reliable.py --compile-check
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
DEFAULT_LOADER_RETURN = (
    WORKSPACE
    / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/osfmk/arm64/loader_return.c'
)


def _r1(src: str, old: str, new: str, label: str) -> str:
    cnt = src.count(old)
    if cnt != 1:
        raise ValueError(f'{label}: expected anchor count 1, got {cnt}')
    return src.replace(old, new, 1)


PUTC_OLD = """\tfor (uint32_t tries = 0; !locked && tries < 10000000; tries++) {
\t\tlocked = os_atomic_cmpxchg(&loader_log_lock, 0, 1, acquire);
\t}
\tloader_log_put_locked(c);"""

PUTC_NEW = """\tfor (uint32_t tries = 0; !locked && tries < 500000; tries++) {
\t\tlocked = os_atomic_cmpxchg(&loader_log_lock, 0, 1, acquire);
\t\tif (!locked) {
\t\t\t__builtin_arm_yield();
\t\t}
\t}
\tloader_log_put_locked(c);"""

LINE_OLD = """\tfor (uint32_t tries = 0; !locked && tries < 10000000; tries++) {
\t\tlocked = os_atomic_cmpxchg(&loader_log_lock, 0, 1, acquire);
\t}
\tfor (; *line != 0; line++) {"""

LINE_NEW = """\tfor (uint32_t tries = 0; !locked && tries < 500000; tries++) {
\t\tlocked = os_atomic_cmpxchg(&loader_log_lock, 0, 1, acquire);
\t\tif (!locked) {
\t\t\t__builtin_arm_yield();
\t\t}
\t}
\tfor (; *line != 0; line++) {"""

PUT_LOCKED_OLD = """\tif (loader_log_linear || loader_log_len < LOADER_LOG_HEAD) {
\t\tif (loader_log_len < LOADER_LOG_SIZE) {
\t\t\tloader_log[loader_log_len++] = c;
\t\t}
\t} else {
\t\tloader_log[LOADER_LOG_HEAD + loader_log_ring_at] = c;
\t\tif (++loader_log_ring_at == LOADER_LOG_RING) {
\t\t\tloader_log_ring_at = 0;
\t\t\tloader_log_wrapped = true;
\t\t}
\t\tif (!loader_log_wrapped) {
\t\t\tloader_log_len = LOADER_LOG_HEAD + loader_log_ring_at;
\t\t}
\t}"""

PUT_LOCKED_NEW = """\tif (loader_log_linear || loader_log_len < LOADER_LOG_HEAD) {
\t\tuint32_t len = loader_log_len;
\t\tif (len < LOADER_LOG_SIZE) {
\t\t\tloader_log[len] = c;
\t\t\t__atomic_store_n(&loader_log_len, len + 1u, __ATOMIC_RELEASE);
\t\t}
\t} else {
\t\tuint32_t at = loader_log_ring_at;
\t\tbool wrapped = loader_log_wrapped;
\t\tuint32_t next;
\t\tif (at >= LOADER_LOG_RING) {
\t\t\tat = 0u;
\t\t}
\t\tloader_log[LOADER_LOG_HEAD + at] = c;
\t\tnext = at + 1u;
\t\tif (next >= LOADER_LOG_RING) {
\t\t\tnext = 0u;
\t\t\twrapped = true;
\t\t\t__atomic_store_n(&loader_log_len, LOADER_LOG_HEAD + LOADER_LOG_RING, __ATOMIC_RELEASE);
\t\t\t__atomic_store_n(&loader_log_wrapped, true, __ATOMIC_RELEASE);
\t\t}
\t\t__atomic_store_n(&loader_log_ring_at, next, __ATOMIC_RELEASE);
\t\tif (!wrapped) {
\t\t\t__atomic_store_n(&loader_log_len, LOADER_LOG_HEAD + next, __ATOMIC_RELEASE);
\t\t}
\t}"""

LINEARIZE_OLD = """\tuint32_t older = LOADER_LOG_RING - loader_log_ring_at, n = LOADER_LOG_HEAD;"""

LINEARIZE_NEW = """\tuint32_t ring_at = loader_log_ring_at < LOADER_LOG_RING ? loader_log_ring_at : 0u;
\tuint32_t older = LOADER_LOG_RING - ring_at, n = LOADER_LOG_HEAD;"""

LINEARIZE_COPY_OLD = """\t__builtin_memcpy(loader_log_scratch, loader_log + LOADER_LOG_HEAD + loader_log_ring_at, older);
\t__builtin_memcpy(loader_log_scratch + older, loader_log + LOADER_LOG_HEAD, loader_log_ring_at);"""

LINEARIZE_COPY_NEW = """\t__builtin_memcpy(loader_log_scratch, loader_log + LOADER_LOG_HEAD + ring_at, older);
\t__builtin_memcpy(loader_log_scratch + older, loader_log + LOADER_LOG_HEAD, ring_at);"""


def patch_loader_return_reliable(src: str) -> str:
    """Apply minimal, lockless-snapshot-safe hardening to osfmk/arm64/loader_return.c."""
    src = _r1(src, PUTC_OLD, PUTC_NEW, 'loader_log_putc spin')
    src = _r1(src, LINE_OLD, LINE_NEW, 'loader_log_line spin')
    src = _r1(src, PUT_LOCKED_OLD, PUT_LOCKED_NEW, 'loader_log_put_locked')
    src = _r1(src, LINEARIZE_OLD, LINEARIZE_NEW, 'loader_log_linearize ring_at')
    src = _r1(src, LINEARIZE_COPY_OLD, LINEARIZE_COPY_NEW, 'loader_log_linearize memcpy')
    return src


def _self_test_ring_c() -> None:
    """Compile & run a tiny host unit test verifying the patched ring logic."""
    import subprocess

    harness = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#define LOADER_LOG_SIZE (128)
#define LOADER_LOG_HEAD (32)
#define LOADER_LOG_RING (64)
static char loader_log[LOADER_LOG_SIZE];
static uint32_t loader_log_len;
static uint32_t loader_log_ring_at;
static bool loader_log_wrapped;
static bool loader_log_linear;
static char loader_log_scratch[LOADER_LOG_RING];

static void put_c(char c) {
    if (loader_log_linear || loader_log_len < LOADER_LOG_HEAD) {
        uint32_t len = loader_log_len;
        if (len < LOADER_LOG_SIZE) {
            loader_log[len] = c;
            __atomic_store_n(&loader_log_len, len + 1u, __ATOMIC_RELEASE);
        }
    } else {
        uint32_t at = loader_log_ring_at;
        bool wrapped = loader_log_wrapped;
        uint32_t next;
        if (at >= LOADER_LOG_RING) {
            at = 0u;
        }
        loader_log[LOADER_LOG_HEAD + at] = c;
        next = at + 1u;
        if (next >= LOADER_LOG_RING) {
            next = 0u;
            wrapped = true;
            __atomic_store_n(&loader_log_len, LOADER_LOG_HEAD + LOADER_LOG_RING, __ATOMIC_RELEASE);
            __atomic_store_n(&loader_log_wrapped, true, __ATOMIC_RELEASE);
        }
        __atomic_store_n(&loader_log_ring_at, next, __ATOMIC_RELEASE);
        if (!wrapped) {
            __atomic_store_n(&loader_log_len, LOADER_LOG_HEAD + next, __ATOMIC_RELEASE);
        }
    }
}

int main(void) {
    /* Force out-of-bounds ring_at as if two CPUs bypassed loader_log_lock */
    loader_log_len = LOADER_LOG_HEAD;
    loader_log_ring_at = LOADER_LOG_RING + 77u;
    put_c('A');
    assert(loader_log_ring_at == 1u);
    assert(loader_log[LOADER_LOG_HEAD] == 'A');
    /* Fill ring and verify wrap never exposes ring_at == LOADER_LOG_RING */
    for (uint32_t i = 0; i < LOADER_LOG_RING * 3; i++) {
        put_c((char)('a' + (i % 26)));
        assert(loader_log_ring_at < LOADER_LOG_RING);
        assert(loader_log_len <= LOADER_LOG_SIZE);
    }
    assert(loader_log_wrapped);
    assert(loader_log_len == LOADER_LOG_HEAD + LOADER_LOG_RING);
    /* Exercise clamped linearize with corrupted ring_at */
    loader_log_ring_at = LOADER_LOG_RING + 5u;
    uint32_t ring_at = loader_log_ring_at < LOADER_LOG_RING ? loader_log_ring_at : 0u;
    uint32_t older = LOADER_LOG_RING - ring_at;
    memcpy(loader_log_scratch, loader_log + LOADER_LOG_HEAD + ring_at, older);
    memcpy(loader_log_scratch + older, loader_log + LOADER_LOG_HEAD, ring_at);
    return 0;
}
"""
    with tempfile.TemporaryDirectory() as td:
        c_file = Path(td) / 'test_ring.c'
        bin_file = Path(td) / 'test_ring'
        c_file.write_text(harness, encoding='utf-8')
        subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', str(c_file), '-o', str(bin_file)], check=True)
        subprocess.run([str(bin_file)], check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description='Verify/apply loader_return.c USB live-log hardening patch.')
    ap.add_argument('--source', type=Path, default=DEFAULT_LOADER_RETURN)
    ap.add_argument('--check', action='store_true', help='Verify all anchors match once.')
    ap.add_argument('--compile-check', action='store_true', help='Verify anchors and run host C unit test.')
    args = ap.parse_args()

    src = args.source.read_text(encoding='utf-8')
    patched = patch_loader_return_reliable(src)
    assert patched != src
    assert 'if (at >= LOADER_LOG_RING)' in patched
    assert '__builtin_arm_yield();' in patched
    assert patched.count('500000') == 2
    assert '10000000' not in patched
    print(f'ANCHORS OK: {args.source} ({len(src)} -> {len(patched)} B)')

    if args.compile_check:
        _self_test_ring_c()
        print('HOST RING UNIT TEST OK (cc -Wall -Wextra -Werror)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
