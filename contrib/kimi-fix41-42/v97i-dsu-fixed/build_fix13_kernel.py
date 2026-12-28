"""Build fix13 kernel (xnu-dada-v97i-cell-en3f-fix13.macho + kernel-stage-cell-en3f-fix13.xnup).

Builds directly on fix12 (preserving fix12 intact as fallback), addressing the exact
tearing & stutter root causes proven in logs/boot-fix12-fix11-after.log:
1. Port pandora-ios MiniIOMobileFramebuffer.cpp:327 swapQueue() = 1 while scanning out
   (tunable fb_queue_scan=1): prevents backboardd from queueing 2 swaps ahead and
   exhausting the 3 splash slots / writing into a surface being scanned out.
2. Eliminate the 2.4-5.4 ms single-threaded flush + scalar memcpy() stall on sid=3 (slot=-1,
   ~80% of all frames in boot-fix12-fix11-after.log!):
   - Inlines MiniFramebufferYuv.inc and replaces the single-layer 1:1 BGRA CPU copy
     (single-threaded 12.8 MB dc civac + scalar memcpy to fBase) with the existing
     4-core parallel dc civac + NEON streaming fbScanoutStreamCopy() (runRows job).
   - Also adds exact per-5s path counters (zc_ok, cpu_single, cpu_multi, cpu_other,
     zc_miss_slot) so we can verify whether any multi-layer frames exist before
     unlocking slot 2 for 100% 3-slot zero-copy in fix14.
3. Keeps ALL fix12 wins: swap_core.h (fb_swapwait=1), frame_core.h (fb_frameinfo=1),
   4200 us lead, 150 us flush_taken(), 16 ms active governor, gov_ease=1, 4 kHz touch,
   2800 mV gentle haptics + 6 ms direct_stop(), instant RO shutdown, thermal latch,
   MHAL GPS 36B fallback.
"""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
CACHE = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1'
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'

sys.path.insert(0, str(HERE))
import build_fix4_kernel as f4  # noqa: E402
import build_fix5_kernel as f5  # noqa: E402
import build_fix6_kernel as f6  # noqa: E402
import build_fix8_kernel as f8  # noqa: E402
import build_fix9_kernel as f9  # noqa: E402
import build_fix10_kernel as f10  # noqa: E402
import build_fix11_kernel as f11  # noqa: E402
import build_fix12_kernel as f12  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix13.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix13.xnup'


def patch_yuv_inc_fix13(yuv):
    # Replace the single-threaded 12.8 MB dc civac + scalar memcpy(fBase) on 1:1 fullscreen
    # BGRA frames (e.g. sid=3 slot=-1) with the existing 4-core parallel dc civac + NEON
    # streaming fbScanoutStreamCopy() via runRows().
    return r1(
        yuv,
        '''\t\tuint32_t d = __atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE);
\t\tif (d != 0u) {
\t\t\tuint32_t d0 = __atomic_load_n(&s->drawnOn[0], __ATOMIC_ACQUIRE);
\t\t\tuint32_t d1 = __atomic_load_n(&s->drawnOn[1], __ATOMIC_ACQUIRE);
\t\t\tif (fb_should_flush_layer_w33(fFlushed[singleIdx].sid, fFlushed[singleIdx].drawn,
\t\t\t    fFlushed[singleIdx].drawnOn[0], fFlushed[singleIdx].drawnOn[1], s->sid, d, d0, d1)) {
\t\t\t\tMiniIOSurfaceFlushPixels(s);
\t\t\t\tif ((fLayerDrawnOkMask & (1u << (unsigned) singleIdx)) != 0u) {
\t\t\t\t\tfFlushed[singleIdx].sid = s->sid;
\t\t\t\t\tfFlushed[singleIdx].drawn = d;
\t\t\t\t\tfFlushed[singleIdx].drawnOn[0] = d0;
\t\t\t\t\tfFlushed[singleIdx].drawnOn[1] = d1;
\t\t\t\t}
\t\t\t}
\t\t}
\t\tif (!fGraphics) {
\t\t\tfGraphics = true;
\t\t\tPE_initialize_console(NULL, kPEGraphicsMode);
\t\t}
\t\tdrawLayer(s, src, dst);
\t\t*recordedOut = s;
\t\treturn true;''',
        '''\t\tconst bool full1to1 = (s->info.width == fPanelWidth && s->info.height == fPanelHeight &&
\t\t    s->info.bytesPerRow == fRowBytes && (fRowBytes & 63u) == 0u &&
\t\t    ((uintptr_t) s->pixels() & 63u) == 0u && ((uintptr_t) fBase & 63u) == 0u &&
\t\t    (src[2] <= 0 || (src[0] == 0 && src[1] == 0 && (uint32_t) src[2] == fPanelWidth && (uint32_t) src[3] == fPanelHeight)) &&
\t\t    (dst[2] <= 0 || (dst[0] == 0 && dst[1] == 0 && (uint32_t) dst[2] == fPanelWidth && (uint32_t) dst[3] == fPanelHeight)));
\t\tuint32_t d = __atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE);
\t\tif (!full1to1 && d != 0u) {
\t\t\tuint32_t d0 = __atomic_load_n(&s->drawnOn[0], __ATOMIC_ACQUIRE);
\t\t\tuint32_t d1 = __atomic_load_n(&s->drawnOn[1], __ATOMIC_ACQUIRE);
\t\t\tif (fb_should_flush_layer_w33(fFlushed[singleIdx].sid, fFlushed[singleIdx].drawn,
\t\t\t    fFlushed[singleIdx].drawnOn[0], fFlushed[singleIdx].drawnOn[1], s->sid, d, d0, d1)) {
\t\t\t\tMiniIOSurfaceFlushPixels(s);
\t\t\t\tif ((fLayerDrawnOkMask & (1u << (unsigned) singleIdx)) != 0u) {
\t\t\t\t\tfFlushed[singleIdx].sid = s->sid;
\t\t\t\t\tfFlushed[singleIdx].drawn = d;
\t\t\t\t\tfFlushed[singleIdx].drawnOn[0] = d0;
\t\t\t\t\tfFlushed[singleIdx].drawnOn[1] = d1;
\t\t\t\t}
\t\t\t}
\t\t}
\t\tif (!fGraphics) {
\t\t\tfGraphics = true;
\t\t\tPE_initialize_console(NULL, kPEGraphicsMode);
\t\t}
\t\tif (full1to1 && fThreads > 1 && s->splashMem == NULL) {
\t\t\tRowJob pjob = {};
\t\t\tpjob.scanout = fBase;
\t\t\tpjob.scanout_mode = (d == 0u) ? 2u : 0u;
\t\t\tpjob.pixels = s->pixels();
\t\t\tpjob.stride = fRowBytes;
\t\t\tpjob.py0 = 0;
\t\t\tpjob.py1 = (int32_t) fPanelHeight;
\t\t\trunRows(pjob);
\t\t\tfFlushed[singleIdx].sid = s->sid;
\t\t\tfFlushed[singleIdx].drawn = d;
\t\t\tfFlushed[singleIdx].drawnOn[0] = __atomic_load_n(&s->drawnOn[0], __ATOMIC_ACQUIRE);
\t\t\tfFlushed[singleIdx].drawnOn[1] = __atomic_load_n(&s->drawnOn[1], __ATOMIC_ACQUIRE);
\t\t} else {
\t\t\tdrawLayer(s, src, dst);
\t\t}
\t\t*recordedOut = s;
\t\treturn true;''',
    )


def patch_fb_fix13(s):
    s = f12.patch_fb_fix12(s)

    # 1. Port pandora-ios MiniIOMobileFramebuffer.cpp:327 swapQueue() = 1 when scanning out.
    s = r1(
        s,
        '''static TUNABLE(uint32_t, gQueue, "fb_queue", 2);
static inline unsigned
swapQueue(void)
{
\treturn gQueue >= 1 && gQueue <= SWAP_QUEUE ? gQueue : 1;
}''',
        '''static TUNABLE(uint32_t, gQueue, "fb_queue", 2);
static TUNABLE(uint32_t, gQueueScan, "fb_queue_scan", 1);
static inline unsigned
swapQueue(void)
{
\treturn gQueueScan != 0u ? 1u : (gQueue >= 1 && gQueue <= SWAP_QUEUE ? gQueue : 1);
}''',
    )

    # 2. Inline patched MiniFramebufferYuv.inc with 4-core parallel NEON streaming copy to fBase.
    yuv_orig = (CACHE / 'xnu-dada-v97i/iokit/Kernel/MiniFramebufferYuv.inc').read_text(encoding='utf-8')
    yuv_patched = patch_yuv_inc_fix13(yuv_orig)
    s = r1(s, '#include "MiniFramebufferYuv.inc"', yuv_patched)

    # 3. Add exact 5-second zero-copy vs CPU-fallback telemetry counters.
    s = r1(
        s,
        '\tuint32_t        fScanShown, fScanCopied, fScanZcShown, fScanZcPipeFlips;',
        '\tuint32_t        fScanShown, fScanCopied, fScanZcShown, fScanZcPipeFlips;\n'
        '\tuint32_t        fStatZcHit, fStatCpuSingle, fStatCpuMulti, fStatCpuNoSlot;',
    )
    s = r1(
        s,
        '''\tif (scanned) {
\t\tlayers = 1u << singleIdx;
\t\trecorded = surfaces[singleIdx];
\t\tbzero(fFlushed, sizeof(fFlushed));
\t} else {''',
        '''\tif (scanned) {
\t\tfStatZcHit++;
\t\tlayers = 1u << singleIdx;
\t\trecorded = surfaces[singleIdx];
\t\tbzero(fFlushed, sizeof(fFlushed));
\t} else {
\t\tif (singleIdx >= 0) {
\t\t\tfStatCpuSingle++;
\t\t\tif (surfaces[singleIdx] != NULL && surfaces[singleIdx]->splashSlot < 0) {
\t\t\t\tfStatCpuNoSlot++;
\t\t\t}
\t\t} else {
\t\t\tfStatCpuMulti++;
\t\t}''',
    )
    s = r1(
        s,
        '\t\tIOLog("MiniIOMobileFramebuffer: %u swaps came before the GPU work of their surface, %u of them shown without it\\n",\n\t\t    fStatStale, fStatStaleShown);',
        '\t\tIOLog("MiniIOMobileFramebuffer: %u swaps came before the GPU work of their surface, %u of them shown without it\\n",\n\t\t    fStatStale, fStatStaleShown);\n'
        '\t\tIOLog("MiniIOMobileFramebuffer: fb_paths: zc=%u cpu_single=%u (no_slot=%u) cpu_multi=%u qscan=%u\\n",\n'
        '\t\t    fStatZcHit, fStatCpuSingle, fStatCpuNoSlot, fStatCpuMulti, swapQueue());\n'
        '\t\tfStatZcHit = fStatCpuSingle = fStatCpuNoSlot = fStatCpuMulti = 0u;',
    )
    return s


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f8.patch_touch_fix8
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f10.patch_dpu_fix10
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix13
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f11.patch_cpu_fix11
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'fb_paths: zc=%u cpu_single=%u',
        b'fb_queue_scan',
        b'fb_swapwait: %u questions:',
        b'fb_frameinfo: %u fields offered',
        b'waveb_diag:',
        b'shutdown_guard armed 3s',
    ):
        if m not in kb:
            raise ValueError(f'fix13 kernel missing marker {m!r}')
    print(f'FIX13 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
