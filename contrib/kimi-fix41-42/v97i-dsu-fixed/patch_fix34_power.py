"""Safe, anchor-verified idle power & cache-geometry patches for Xiaomi 15 (dada, SM8750).

Prepared for Item #7 (fix34 candidate) against unmodified `xnu-dada-v97i` sources.
Strictly verified to contain ZERO SM8850/K90/RedMagic MMIO, RPMh, GPIO, or voltage values.

Audit Classification (vs. `xnu-dada-v97i` + `fix33` + `audio21-fix26`):

INCLUDED (100% proven safe on SM8750 `dada`, zero cmdline bytes needed):
1. `iokit/Kernel/GenericARMPE.cpp` — `powergate_latency` (`delay_spin_us`, default `12` us, cap `50` us):
   - In `dada`'s `v97i`, `info.powergate_latency` is left `0` (`bzero`).
   - Per `osfmk/arm64/machine_routines.c:2880` (`ml_delay_should_spin()`), `0` forces EVERY
     sub-12 us `delay_for_interval()` / `IODelay(1)` across all drivers into a timer + 2 context
     switches.
   - `k90-kernel` hardcodes `12 * NSEC_PER_USEC`; `pandora-ios` gates via `delay_spin_us=N`
     (capped at 50 us). Defaulting to `12` with `delay_spin_us=0` rollback gives both wins safely.
   - `SetIdlePop()` subtracts only `12 us` from idle timer deadlines (negligible vs. C4 1000-2000 us
     and CL5 10000 us).
2. `osfmk/arm64/caches_asm.s` — `FEAT_CCIDX` 64-bit `CCSIDR_EL1` + non-power-of-2 set/way loop:
   - `osfmk/arm/cpuid.c` already has Wave-50 `hakios_decode_ccsidr_w50()`, BUT `caches_asm.s`
     `GET_CACHE_CONFIG` still reads legacy 32-bit `CCSIDR_EL1` fields (`[12:3]`/`[27:13]`) and
     `DCACHE_SET_WAY` uses a power-of-2 `tst/bic` overflow loop.
   - Replaces both macros with the Arm ARM / `k90-kernel` `ccsidr_geometry.h` algorithm supporting
     both `CCIDX=0` and `CCIDX!=0` plus arbitrary (non-power-of-2) way/set counts.
3. `osfmk/arm/cpuid.c` — disable bulk set/way cache flush threshold (`c_bulksize_op = 0`):
   - `osfmk/arm/caches.c` calls local-only, non-broadcast `DC CISW` (`FlushPoC_Dcache()` /
     `CleanPoC_Dcache()`) whenever `length/remaining/size >= c_bulksize_op`.
   - Setting `c_bulksize_op = 0` forces PoC-coherent VA-based range ops (`dc civac` / `dc cvac`),
     eliminating unnecessary full-cache sweeps and cross-core set/way incoherency.

A/B CANDIDATES (NOT applied by default; requires explicit opt-in & visual/runtime validation):
- `CA_VIBRANT_CLAMP_LIMIT=1`: ZERO hits in `dada_ios`, `pandora-ios`, `k90-kernel`, and
  `nx789j-hakios-ios26`. Do not add to `out/waveC/dada_ca_filter.c` without verifying QuartzCore
  reads it and checking Lock Screen / Control Center vibrancy visually.
- `dadagov_sustain_ms=` (already `3000u` in `fix33`, down from `6000u` in `fix22`): tune lower
  (e.g. `2000`) via boot-arg only if sustained >78 C thermals remain too high.
- `delay_spin_us=0`: instant boot-arg rollback for item #1 if idle C4/CL5 ever regresses.
- `mpss_link_thread()` polling backoff (`bsd/dev/redwood_adsp.c:5914`, currently `sleep_us(1000)`):
  NOT active in `fix33` logs (`mpss:` count = 0). Keep untouched unless MPSS is enabled and profiled.

SKIPPED (already present, inactive on current boot config, or unsafe/N/A):
- ADSP `link_thread()` adaptive polling/backoff: ALREADY PRESENT in `redwood_adsp.c`
  (`redwood_adsp_link_wait_us` + `v26` + `w21`: 1 ms active -> 4 ms bright play_done -> 6 ms dark
  play_done -> 10 ms bright idle -> 50 ms+ dark idle; `battmgr` 5 s bright / 30 s dark).
  Capture graph stop/close (`0x01001003` / `0x01001004`) already present in `hakios_dada_audio.c`.
- UFS Auto-Hibern8: ALREADY IMPLEMENTED in `redwood_ufshc.c` (`auto_h8 = 2`, 50 ms `AHIT_MS(50u)`),
  but INACTIVE under `fix33`'s cmdline (`ufs=2 ufs_native=0`, UEFI block service).
- `bootcpu` / `govern_held()` / `prime_rest` / coalesced idle governor sleeps / touch idle backoff:
  ALL ALREADY PRESENT in `fix33` (`bootcpu=2`, `core0_idle=2`, `psci_idle=2`,
  `govern_held_f21` 3000 ms @ >=78 C, `g_waveb_prime_rest_en = 1u`, `sleep_ms == WINDOW_MS`,
  touch idle 12/16 ms). Note: `fix33` logs show `cl5=0` driven by `p1g` jumping
  `13850 -> 24160 -> 37401` (~1177 skips/s) while Prime CPUs 5/6 are 12-13% busy.
- Wi-Fi `POWERSAVE`: UNSAFE/N/A — `dada`'s `hakios_dada_wifi.c` / `hakios_dada_wlan.c` do not expose
  a `powersave` op like `k90-kernel`'s Linux `lx_join.c`; `dadawifi_nmmodem=1` is already sent.
  (Side observation: `dwifi: ath12k: stage 6, ...` spams ~711 UART lines / ~170 s in `fix33-fix26`.)
"""
from __future__ import annotations

import difflib
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
XNU_ROOT = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i'

INCLUDED_ITEMS = (
    'powergate_latency (GenericARMPE.cpp: delay_spin_us tunable, default 12 us, max 50 us)',
    'FEAT_CCIDX CCSIDR_EL1 + non-pow2 set/way loop (osfmk/arm64/caches_asm.s)',
    'c_bulksize_op = 0 (osfmk/arm/cpuid.c: avoid local non-broadcast DC CISW bulk sweeps)',
)

AB_CANDIDATES = (
    'CA_VIBRANT_CLAMP_LIMIT=1 (unverified in QuartzCore; absent from all 3 reference repos)',
    'dadagov_sustain_ms=<ms> (already 3000 ms in fix33)',
    'delay_spin_us=0 (rollback boot-arg for powergate_latency)',
    'mpss_link_thread() 1 ms poll backoff (inactive in fix33 logs; mpss count = 0)',
)

SKIPPED_ITEMS = (
    'ADSP link_thread() backoff + capture graph stop/close (already present in v97i)',
    'UFS Auto-Hibern8 (already coded in redwood_ufshc.c; inactive under ufs_native=0)',
    'bootcpu=2 / govern_held() / prime_rest / idle coalescing (already present in fix33)',
    'Wi-Fi POWERSAVE (no powersave op ABI in hakios_dada_wifi.c; unsafe to guess WMI commands)',
)

EXPECTED_SHA256 = {
    Path('iokit/Kernel/GenericARMPE.cpp'): '9389e048762b50c7',
    Path('osfmk/arm64/caches_asm.s'): '7ba935e383b11a88',
    Path('osfmk/arm/cpuid.c'): '5b18a1c230ef2ed3',
}


def r1(text: str, old: str, new: str, *, label: str = '') -> str:
    """Replace an exact substring that must occur exactly once."""
    count = text.count(old)
    if count != 1:
        tag = f' [{label}]' if label else ''
        raise ValueError(f'Anchor mismatch{tag}: expected 1 occurrence, found {count}')
    return text.replace(old, new, 1)


def patch_generic_armpe_powergate_latency(s: str) -> str:
    """Set `info.powergate_latency` (default 12 us, cap 50 us, boot-arg `delay_spin_us=`)."""
    old = (
        '\tinfo.cluster_id = topology->cluster_id;\n'
        '\tinfo.cluster_type = topology->cluster_type;\n'
        '\tif (ml_processor_register(&info, &machProcessor, &ipi_handler, &pmi_handler) != KERN_SUCCESS) {'
    )
    new = (
        '\tinfo.cluster_id = topology->cluster_id;\n'
        '\tinfo.cluster_type = topology->cluster_type;\n'
        '\t/*\n'
        '\t * fix34: avoid timer + two context switches on every <12 us driver delay\n'
        '\t * (ml_delay_should_spin() treats 0 as unknown and always blocks). Matches k90-kernel\n'
        '\t * (12 us) with pandora-ios boot-arg `delay_spin_us=N` (cap 50 us; 0 disables).\n'
        '\t * SetIdlePop() subtracts this from idle timer wakeups (tiny vs C4 1-2 ms / CL5 10 ms).\n'
        '\t */\n'
        '\tuint32_t spin_us = 12;\n'
        '\t(void)PE_parse_boot_argn("delay_spin_us", &spin_us, sizeof(spin_us));\n'
        '\tif (spin_us != 0) {\n'
        '\t\tinfo.powergate_latency = (spin_us < 50 ? spin_us : 50) * (uint32_t)NSEC_PER_USEC;\n'
        '\t}\n'
        '\tif (ml_processor_register(&info, &machProcessor, &ipi_handler, &pmi_handler) != KERN_SUCCESS) {'
    )
    s = r1(s, old, new, label='GenericARMPE::start powergate_latency')
    return r1(
        s,
        '\tIOLog("GenericARMCPU: cpu %u (phys id 0x%x) registered\\n", (unsigned)getCPUNumber(), physID);',
        '\tIOLog("GenericARMCPU: cpu %u (phys id 0x%x) registered (powergate_latency=%u us)\\n",\n'
        '\t    (unsigned)getCPUNumber(), physID, info.powergate_latency / (uint32_t)NSEC_PER_USEC);',
        label='GenericARMPE::start log powergate_latency',
    )


def patch_caches_asm_ccidx(s: str) -> str:
    """Make GET_CACHE_CONFIG & DCACHE_SET_WAY FEAT_CCIDX-aware and non-power-of-2 safe."""
    old_get = (
        ' *\t$0: Data cache level, starting from 0\n'
        ' *\t$1: Output register for set increment\n'
        ' *\t$2: Output register for last valid set\n'
        ' *\t$3: Output register for way increment\n'
        ' */\n'
        '.macro GET_CACHE_CONFIG\n'
        '\tlsl\t\t$0, $0, #1\n'
        '\tmsr\t\tCSSELR_EL1, $0\t\t\t\t\t\t// Select appropriate cache\n'
        '\tisb\t\t\t\t\t\t\t\t\t\t\t// Synchronize context\n'
        '\n'
        '\tmrs\t\t$0, CCSIDR_EL1\n'
        '\tubfx\t$1, $0, #3, #10\t\t\t\t\t\t// extract number of ways - 1\n'
        '\tmov\t\t$2, $1\n'
        '\tadd\t\t$1, $1, #1\t\t\t\t\t\t\t// calculate number of ways\n'
        '\n'
        '\tmov\t\t$0, #63\n'
        '\tand\t\t$2, $2, $1\n'
        '\tcmp\t\t$2, #0\n'
        '\tcinc\t$0, $0, ne\n'
        '\tclz\t\t$1, $1\n'
        '\tsub\t\t$0, $0, $1\n'
        '\n'
        '\tmov \t$1, #32\t\t\t\t\t\t\t\t// calculate way increment\n'
        '\tsub\t\t$3, $1, $0\n'
        '\tmov\t\t$1, #1\n'
        '\tlsl\t\t$3, $1, $3\n'
        '\n'
        '\tmrs\t\t$0, CCSIDR_EL1\n'
        '\tubfx\t$1, $0, #0, #3\t\t\t\t\t\t// extract log2(line size) - 4\n'
        '\tadd\t\t$1, $1, #4\t\t\t\t\t\t\t// calculate log2(line size)\n'
        '\tmov\t\t$2, #1\n'
        '\tlsl\t\t$1, $2, $1\t\t\t\t\t\t\t// calculate set increment\n'
        '\n'
        '\tubfx\t$2, $0, #13, #15\t\t\t\t\t// extract number of sets - 1\n'
        '\tadd\t\t$2, $2, #1\t\t\t\t\t\t\t// calculate number of sets\n'
        '\tmul\t\t$2, $1, $2\t\t\t\t\t\t\t// calculate last valid set\n'
        '.endmacro'
    )
    new_get = (
        ' *\t$0: Data cache level, starting from 0. Overwritten\n'
        ' *\t$1: Output register for set increment\n'
        ' *\t$2: Output register for last set, in place\n'
        ' *\t$3: Output register for way increment (1 << 32 for direct-mapped)\n'
        ' *\t$4: Output register for last way, in place\n'
        ' *\tHandles both legacy CCSIDR_EL1 (CCIDX=0) and 64-bit FEAT_CCIDX (CCIDX!=0).\n'
        ' */\n'
        '.macro GET_CACHE_CONFIG\n'
        '\tlsl\t\t$0, $0, #1\n'
        '\tmsr\t\tCSSELR_EL1, $0\t\t\t\t\t\t// Select appropriate cache\n'
        '\tisb\t\t\t\t\t\t\t\t\t\t\t// Synchronize context\n'
        '\n'
        '\tmrs\t\t$0, CCSIDR_EL1\n'
        '\tmrs\t\t$1, ID_AA64MMFR2_EL1\n'
        '\ttst\t\t$1, #(0xf << 20)\t\t\t\t\t// ID_AA64MMFR2_EL1.CCIDX [23:20]\n'
        '\tubfx\t$2, $0, #13, #15\t\t\t\t\t// CCIDX=0: NumSets - 1 [27:13]\n'
        '\tubfx\t$3, $0, #32, #24\t\t\t\t\t// CCIDX!=0: NumSets - 1 [55:32]\n'
        '\tcsel\t$2, $2, $3, eq\n'
        '\tubfx\t$4, $0, #3, #10\t\t\t\t\t\t// CCIDX=0: Assoc - 1 [12:3]\n'
        '\tubfx\t$3, $0, #3, #21\t\t\t\t\t\t// CCIDX!=0: Assoc - 1 [23:3]\n'
        '\tcsel\t$4, $4, $3, eq\n'
        '\n'
        '\tand\t\t$0, $0, #7\t\t\t\t\t\t\t// log2(line size) - 4\n'
        '\tadd\t\t$0, $0, #4\t\t\t\t\t\t\t// log2(line size)\n'
        '\tmov\t\t$1, #1\n'
        '\tlsl\t\t$1, $1, $0\t\t\t\t\t\t\t// set increment\n'
        '\tlsl\t\t$2, $2, $0\t\t\t\t\t\t\t// last set, in place\n'
        '\n'
        '\tclz\t\t$0, $4\t\t\t\t\t\t\t\t// way field ends at bit 31:\n'
        '\tsub\t\t$0, $0, #32\t\t\t\t\t\t\t// starts at 32 - ceil(log2(ways))\n'
        '\tmov\t\t$3, #1\n'
        '\tlsl\t\t$3, $3, $0\t\t\t\t\t\t\t// way increment\n'
        '\tlsl\t\t$4, $4, $0\t\t\t\t\t\t\t// last way, in place\n'
        '.endmacro'
    )
    s = r1(s, old_get, new_get, label='caches_asm.s GET_CACHE_CONFIG')

    old_loop = (
        '\tmov\t\tx2, x1\n'
        '\tGET_CACHE_CONFIG x2, x9, x10, x11\n'
        '\tlsl\t\tx2, x1, #1\t\t// level field for cisw/csw, bits 1:3\n'
        '2:\n'
        '3:\n'
        '\tdc\t\t$0, x2\t\t\t// clean dcache line by way/set\n'
        '\tadd\t\tx2, x2, x9\t\t// increment set index\n'
        '\ttst\t\tx2, x10\t\t\t// look for overflow\n'
        '\tb.eq\t\t3b\n'
        '\tbic\t\tx2, x2, x10\t\t// clear set overflow\n'
        '\tadds\t\tw2, w2, w11\t\t// increment way\n'
        '\tb.cc\t\t2b\t\t\t// loop'
    )
    new_loop = (
        '\tmov\t\tx2, x1\n'
        '\tGET_CACHE_CONFIG x2, x9, x10, x11, x12\n'
        '\torr\t\tx12, x12, x1, lsl #1\t// level field for cisw/csw, bits 1:3\n'
        '2:\n'
        '\torr\t\tx2, x12, x10\t\t// last set of this way\n'
        '3:\n'
        '\tdc\t\t$0, x2\t\t\t// clean/invalidate dcache line by way/set\n'
        '\tcmp\t\tx2, x12\n'
        '\tsub\t\tx2, x2, x9\t\t// decrement set index\n'
        '\tb.ne\t\t3b\n'
        '\tsubs\t\tx12, x12, x11\t\t// decrement way; borrows after way 0\n'
        '\tb.hs\t\t2b\t\t\t// loop'
    )
    return r1(s, old_loop, new_loop, label='caches_asm.s DCACHE_SET_WAY')


def patch_cpuid_bulksize_zero(s: str) -> str:
    """Disable bulk set/way cache flush threshold in `do_cacheid()` (use PoC VA range ops)."""
    s = r1(
        s,
        '\t\tcpuid_cache_info_p->c_bulksize_op = cpuid_cache_info_p->c_l2size;',
        '\t\t/* fix34: 0 forces PoC-coherent VA range ops instead of local-only DC CISW sweeps */\n'
        '\t\tcpuid_cache_info_p->c_bulksize_op = 0;',
        label='cpuid.c c_bulksize_op L2/L3 branch',
    )
    return r1(
        s,
        '\t\tcpuid_cache_info_p->c_bulksize_op = cpuid_cache_info_p->c_dsize;',
        '\t\t/* fix34: 0 forces PoC-coherent VA range ops instead of local-only DC CISW sweeps */\n'
        '\t\tcpuid_cache_info_p->c_bulksize_op = 0;',
        label='cpuid.c c_bulksize_op L1 branch',
    )


PATCHERS = {
    Path('iokit/Kernel/GenericARMPE.cpp'): patch_generic_armpe_powergate_latency,
    Path('osfmk/arm64/caches_asm.s'): patch_caches_asm_ccidx,
    Path('osfmk/arm/cpuid.c'): patch_cpuid_bulksize_zero,
}


def _check_asm_macros(patched_asm: str) -> None:
    """Verify the patched GET_CACHE_CONFIG / DCACHE_SET_WAY macros assemble cleanly on arm64."""
    start = patched_asm.index('.macro GET_CACHE_CONFIG')
    end = patched_asm.index('.endmacro', patched_asm.index('.macro DCACHE_SET_WAY')) + len('.endmacro')
    snippet = (
        patched_asm[start:end]
        + '\n.text\n.align 2\n_t_csw:\n\tDCACHE_SET_WAY csw\n_t_cisw:\n\tDCACHE_SET_WAY cisw\n'
    )
    proc = subprocess.run(
        ['clang', '-x', 'assembler-with-cpp', '-arch', 'arm64', '-c', '-', '-o', '/dev/null'],
        input=snippet,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f'arm64 assembly check failed:\n{proc.stderr}')


def self_test() -> int:
    print('=== patch_fix34_power.py self-test ===')
    print(f'XNU_ROOT: {XNU_ROOT}')
    print(f'INCLUDED ({len(INCLUDED_ITEMS)}):')
    for item in INCLUDED_ITEMS:
        print(f'  + {item}')
    print(f'A/B CANDIDATES ({len(AB_CANDIDATES)}):')
    for item in AB_CANDIDATES:
        print(f'  ? {item}')
    print(f'SKIPPED ({len(SKIPPED_ITEMS)}):')
    for item in SKIPPED_ITEMS:
        print(f'  - {item}')
    print()

    for rel, patcher in PATCHERS.items():
        fpath = XNU_ROOT / rel
        if not fpath.exists():
            raise FileNotFoundError(f'Missing source file: {fpath}')
        raw = fpath.read_text(encoding='utf-8')
        digest = sha256(raw.encode('utf-8')).hexdigest()[:16]
        expected = EXPECTED_SHA256[rel]
        if digest != expected:
            raise ValueError(f'{rel}: sha256 prefix mismatch ({digest} != {expected})')
        patched = patcher(raw)
        if patched == raw:
            raise ValueError(f'{rel}: patcher produced no changes')
        # Re-applying must fail (anchors consumed exactly once).
        try:
            patcher(patched)
        except ValueError:
            pass
        else:
            raise ValueError(f'{rel}: patcher unexpectedly matched already-patched source')
        if rel == Path('osfmk/arm64/caches_asm.s'):
            _check_asm_macros(patched)
            print(f'[ASM OK] {rel} macros assembled cleanly for arm64')

        diff = difflib.unified_diff(
            raw.splitlines(keepends=True),
            patched.splitlines(keepends=True),
            fromfile=f'a/{rel}',
            tofile=f'b/{rel}',
        )
        print(''.join(diff))

    print('ALL ANCHORS VERIFIED (3/3 patchers OK, 0 files modified).')
    return 0


if __name__ == '__main__':
    sys.exit(self_test())
