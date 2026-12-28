"""Build fix16 kernel (xnu-dada-v97i-cell-en3f-fix16.macho + kernel-stage-cell-en3f-fix16.xnup).

Builds directly on fix15 (preserving fix15 intact as fallback):
1. Port 17pm (pandora-ios) CPU scheduler steering (`kernel/patches/0004-mach.patch:818-920`)
   into osfmk/kern/sched_prim.c `choose_processor()`:
   - Boot-arg `fast_pri` (default BASEPRI_USER_INITIATED = 37; 0 = off).
   - Uses SM8750's real cluster map via `hakios_cpu_cluster()` (cluster 0 = Perf 0..5,
     cluster 1 = Prime 6..7; falls back cleanly to MPIDR Aff2 if unavailable).
   - Threads with sched_pri >= fast_pri (UI, SpringBoard, backboardd, touch, frontmost app)
     grab an idle Prime core FIRST — even over their last Perf core.
   - Background threads (sched_pri < fast_pri) grab an idle Perf core FIRST, keeping Prime
     cores clean and free for 120Hz UI!
   - Respects recommended_bitmask, pending_AST_URGENT_cpu_mask, RT threads, and
     change_locked_pset() safely.
2. Optimize fix15's proven INTF1_FRAME_COUNT refresh wait (`dadascan_wait_frame=1`):
   - First 2000 us: tight 150 us fast-poll (keeps sub-150 us latch latency).
   - Tail 2000..12000 us: IOSleep(1) instead of burning 1 full CPU core spinning for 5.6 ms!
3. Enable `dadascan_zc_all3=1` NOW THAT wait_frame=1 genuinely protects every flip
   (fix15 proved CRT flicker 100% gone with timeouts=0 across 1,024+ frames!).
   - Gives backboardd all 3 splash slots (~100% 18 us zero-copy!) with real INTF1 refresh
     protection. Easily toggled off via boot-arg `dadascan_zc_all3=0` if ever needed.
4. Keeps ALL fix15/fix13/fix12/fix11 wins: swapQueue()=1, 4-core NEON fallback, fb_paths,
   swap_core.h, frame_core.h, 4200 us lead, 16 ms active governor, gov_ease=1, 4 kHz touch,
   2800 mV gentle haptics, instant RO shutdown (verified unplugged!), thermal latch, GPS 36B.
"""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'

sys.path.insert(0, str(HERE))
import build_fix4_kernel as f4  # noqa: E402
import build_fix5_kernel as f5  # noqa: E402
import build_fix6_kernel as f6  # noqa: E402
import build_fix8_kernel as f8  # noqa: E402
import build_fix9_kernel as f9  # noqa: E402
import build_fix10_kernel as f10  # noqa: E402
import build_fix11_kernel as f11  # noqa: E402
import build_fix13_kernel as f13  # noqa: E402
import build_fix15_kernel as f15  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix16.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix16.xnup'


def patch_sched_prim_fix16(s):
    helper = '''/*
 * hakios (fix16, ported from pandora-ios kernel/patches/0004-mach.patch:818-920):
 * SMP clutch scheduler treats Perf (0..5) and Prime (6..7) equally, so UI threads often
 * run on Perf while Prime sits idle. With fast_pri (default BASEPRI_USER_INITIATED=37),
 * interactive/UI threads prefer an idle Prime core first, and background threads prefer
 * an idle Perf core first. Respects recommended_bitmask & RT threads. fast_pri=0: off.
 */
extern int hakios_cpu_cluster(int cpu) __attribute__((weak));
static TUNABLE(uint32_t, hakios_fast_pri, "fast_pri", BASEPRI_USER_INITIATED);
static uint64_t hakios_fast_mask;
static uint64_t hakios_other_mask;
static bool hakios_fast_looked;

uint64_t hakios_fast_cores(void);
uint32_t hakios_fast_cores_pri(void);
uint32_t
hakios_fast_cores_pri(void)
{
\treturn hakios_fast_pri;
}

uint64_t
hakios_fast_cores(void)
{
\tif (!hakios_fast_looked) {
\t\tconst ml_topology_info_t *topology = ml_get_topology_info();
\t\tuint64_t mask = 0, all = 0;

\t\tif (topology != NULL && topology->num_cpus > 1) {
\t\t\tfor (unsigned i = 0; i < topology->num_cpus; i++) {
\t\t\t\tuint32_t cid = topology->cpus[i].cpu_id;
\t\t\t\tif (cid >= 64) {
\t\t\t\t\tcontinue;
\t\t\t\t}
\t\t\t\tall |= 1ull << cid;
\t\t\t\tif (hakios_cpu_cluster != NULL) {
\t\t\t\t\tif (hakios_cpu_cluster((int)cid) == 1) {
\t\t\t\t\t\tmask |= 1ull << cid;
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t\tif (mask == 0) {
\t\t\t\tuint32_t top = 0;
\t\t\t\tfor (unsigned i = 0; i < topology->num_cpus; i++) {
\t\t\t\t\ttop = MAX(top, (topology->cpus[i].phys_id >> 16) & 0xff);
\t\t\t\t}
\t\t\t\tfor (unsigned i = 0; i < topology->num_cpus; i++) {
\t\t\t\t\tuint32_t cid = topology->cpus[i].cpu_id;
\t\t\t\t\tif (cid < 64 && ((topology->cpus[i].phys_id >> 16) & 0xff) == top) {
\t\t\t\t\t\tmask |= 1ull << cid;
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t\tif (mask == all) {
\t\t\t\tmask = 0;
\t\t\t}
\t\t}
\t\thakios_other_mask = mask != 0 ? (all & ~mask) : 0;
\t\thakios_fast_mask = mask;
\t\thakios_fast_looked = true;
\t}
\treturn hakios_fast_mask;
}

processor_t
choose_processor('''

    s = r1(s, 'processor_t\nchoose_processor(', helper)

    steer = '''\tassert3u(thread->sched_pri, <=, MAXPRI);

\tif (hakios_fast_pri != 0 && thread->sched_pri < BASEPRI_RTQUEUES) {
\t\tuint64_t fast = hakios_fast_cores();

\t\tif (fast != 0) {
\t\t\tconst bool high = (uint32_t)thread->sched_pri >= hakios_fast_pri;
\t\t\tconst uint64_t kind = high ? fast : hakios_other_mask;
\t\t\tint first = lsb_first(kind);
\t\t\tprocessor_set_t want_pset = (first >= 0 && processor_array[first] != PROCESSOR_NULL) ?
\t\t\t    processor_array[first]->processor_set : PROCESSOR_SET_NULL;

\t\t\tif (want_pset != PROCESSOR_SET_NULL && (want_pset == pset ||
\t\t\t    (os_atomic_load(&want_pset->cpu_state_map[PROCESSOR_IDLE], relaxed) &
\t\t\t    os_atomic_load(&want_pset->recommended_bitmask, relaxed) & kind) != 0)) {
\t\t\t\tuint64_t idle;
\t\t\t\tint cpuid;

\t\t\t\tif (want_pset != pset) {
\t\t\t\t\tpset = change_locked_pset(pset, want_pset);
\t\t\t\t}
\t\t\t\tidle = pset->cpu_state_map[PROCESSOR_IDLE] & pset->recommended_bitmask &
\t\t\t\t    ~pset->pending_AST_URGENT_cpu_mask & kind;
\t\t\t\tif (idle != 0) {
\t\t\t\t\tif (processor != PROCESSOR_NULL && processor->processor_set == pset && bit_test(idle, processor->cpu_id)) {
\t\t\t\t\t\treturn processor;
\t\t\t\t\t}
\t\t\t\t\tcpuid = lsb_first(idle);
\t\t\t\t\tif (cpuid >= 0 && processor_array[cpuid] != PROCESSOR_NULL) {
\t\t\t\t\t\treturn processor_array[cpuid];
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tif (pset != starting_pset) {
\t\t\t\t\tpset = change_locked_pset(pset, starting_pset);
\t\t\t\t}
\t\t\t}
\t\t}
\t}'''

    s = r1(s, '\tassert3u(thread->sched_pri, <=, MAXPRI);', steer)
    return s


def patch_dpu_fix16(s):
    s = f15.patch_dpu_fix15(s)

    # 1. Switch wait_frame tail (> 2000 us) from delay(150) spin to IOSleep(1) to save CPU/heat.
    s = r1(
        s,
        '''\t\tif (!advanced) {
\t\t\tfor (uint32_t waited = 0u; waited < max_us; waited += 150u) {
\t\t\t\tdelay(150);
\t\t\t\tfnow = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
\t\t\t\tif (fnow != sc.kick_frame) {
\t\t\t\t\tadvanced = true;
\t\t\t\t\tbreak;
\t\t\t\t}
\t\t\t}
\t\t}''',
        '''\t\tif (!advanced) {
\t\t\tuint32_t spin_cap = max_us < 2000u ? max_us : 2000u;
\t\t\tuint32_t waited = 0u;
\t\t\tfor (; waited < spin_cap; waited += 150u) {
\t\t\t\tdelay(150);
\t\t\t\tfnow = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
\t\t\t\tif (fnow != sc.kick_frame) {
\t\t\t\t\tadvanced = true;
\t\t\t\t\tbreak;
\t\t\t\t}
\t\t\t}
\t\t\tfor (; !advanced && waited < max_us; waited += 1000u) {
\t\t\t\tIOSleep(1);
\t\t\t\tfnow = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
\t\t\t\tif (fnow != sc.kick_frame) {
\t\t\t\t\tadvanced = true;
\t\t\t\t\tbreak;
\t\t\t\t}
\t\t\t}
\t\t}''',
    )

    # 2. Re-enable 3-slot zero-copy (dadascan_zc_all3=1) now that wait_frame=1 protects every flip!
    s = r1(
        s,
        'static TUNABLE(uint32_t, scan_wait_frame, "dadascan_wait_frame", 1);',
        'static TUNABLE(uint32_t, scan_wait_frame, "dadascan_wait_frame", 1);\n'
        'static TUNABLE(uint32_t, scan_zc_all3, "dadascan_zc_all3", 1);',
    )
    s = r1(
        s,
        '''\tif (on_panel && limit > BUFFERS_COPY) {
\t\tlimit = BUFFERS_COPY;
\t}''',
        '''\tif (on_panel && limit > BUFFERS_COPY && scan_zc_all3 == 0u) {
\t\tlimit = BUFFERS_COPY;
\t}''',
    )
    s = r1(
        s,
        '''\tif (sc.zc_slots == 3u && !hakios_dada_scanout_hold_panel()) return -1;
\tsc.after_latch = sc.display_owned;''',
        '''\tif (sc.zc_slots == 3u && scan_zc_all3 == 0u && !hakios_dada_scanout_hold_panel()) return -1;
\tsc.after_latch = sc.display_owned;
\tsay("zc_all3=%u wait_frame=%u (zc_slots=%u display_owned=%#x)\\n", scan_zc_all3, scan_wait_frame, sc.zc_slots, sc.display_owned);''',
    )
    return s


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
        (Path('osfmk/kern/sched_prim.c'), 'a53b0aed86d74abe95d07d88403c441303df18f336bad391ab7a462b3e47e5a0'),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f8.patch_touch_fix8
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix16
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f13.patch_fb_fix13
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f11.patch_cpu_fix11
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = patch_sched_prim_fix16
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'fast_pri',
        b'dadascan_zc_all3',
        b'dadascan_wait_frame',
        b'wait_frame #%llu:',
        b'fb_paths: zc=%u cpu_single=%u',
        b'fb_swapwait: %u questions:',
    ):
        if m not in kb:
            raise ValueError(f'fix16 kernel missing marker {m!r}')
    print(f'FIX16 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
