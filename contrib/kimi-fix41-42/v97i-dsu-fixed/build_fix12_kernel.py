"""Build fix12 kernel (xnu-dada-v97i-cell-en3f-fix12.macho + kernel-stage-cell-en3f-fix12.xnup).

Builds directly on fix11 (preserving fix11 intact as fallback):
1. Fixes 114-119 fps horizontal tearing (`logs/fix11-fix10-after.png`):
   - Inlines pandora-ios/drivers/board/swap_core.h directly into MiniIOMobileFramebuffer.cpp
     (default fb_swapwait=1, independent of gScanZcPipe!).
   - Previously, markSwapLatched() freed swapID as soon as it latched onto the panel, so
     SwapWait(swapID, 0) returned kIOReturnSuccess while the DPU was STILL scanning swapID's
     surface -> CoreAnimation reused surface 1 on 1201/1201 frames (latch 0 us) and tore across
     multiple horizontal bands!
   - Now swap_given() records queued swaps in fBook.flight[], markSwapLatched() transitions them
     to fBook.glass (SWAP_END_READ), and swapWait() holds SWAP_WAIT_SHOWN=0 callers until the
     NEXT swap replaces it on the panel (bounded at 20 ms SWAP_OVERDUE).
   - Lost/panel-off swaps use SWAP_END_LOST so they never stick on fBook.glass.
   - Logs fb_swapwait counters (asked/busy/waited/overdue + glass/flight) at call 100 and %10000.
2. Keeps ALL fix11 wins: 16 ms active governor look, gov_ease=1, frame_core.h, 150 us flush_taken()
   latch, 4200 us lead, 4 kHz touch, 2800 mV gentle haptics + 6 ms direct_stop(), instant RO
   shutdown, thermal latch, MHAL GPS 36B fallback.
"""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
PANDORA = Path('${HOME}/.gemini/antigravity/brain/46275d26-2db8-4752-8ca5-646f6edbea0e/scratch/pandora-ios')

sys.path.insert(0, str(HERE))
import build_fix4_kernel as f4  # noqa: E402
import build_fix5_kernel as f5  # noqa: E402
import build_fix6_kernel as f6  # noqa: E402
import build_fix8_kernel as f8  # noqa: E402
import build_fix9_kernel as f9  # noqa: E402
import build_fix10_kernel as f10  # noqa: E402
import build_fix11_kernel as f11  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix12.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix12.xnup'


def patch_fb_fix12(s):
    s = f10.patch_fb_fix10(s)
    swap_hdr = (PANDORA / 'drivers/board/swap_core.h').read_text(encoding='utf-8')

    # 1. Inline swap_core.h and declare fb_swapwait tunable (default 1, independent of gScanZcPipe).
    s = r1(
        s,
        'static volatile int32_t gFBSwapWaitEnabled = 1;',
        swap_hdr + '''
static TUNABLE(uint32_t, gSwapCore, "fb_swapwait", 1);
#define SWAP_CORE_MAX_MS 20u
static volatile int32_t gFBSwapWaitEnabled = 1;''',
    )

    # 2. Add swap_book + counters + swapWait(id, flags, ms) + swapDone() on IOMobileFramebuffer.
    s = r1(
        s,
        '\tIOReturn swapWait(uint32_t swapID, uint32_t flags);',
        '''\tstruct swap_book fBook;
\tuint32_t        fStatSwapAsked, fStatSwapBusy, fStatSwapSlept, fStatSwapOverdue;
\tvoid swapDone(uint32_t swapID, enum swap_end how);
\tIOReturn swapWait(uint32_t swapID, uint32_t flags, uint64_t milliseconds);''',
    )

    # 3. Record swap_given() under fSwapLock when queuing a swap in present().
    s = r1(
        s,
        '\t\t\t\tif (swapID != 0u) {\n\t\t\t\t\tfb_swap_id_advance_atomic(&fLastPresentedSwapID, swapID);\n\t\t\t\t}\n\t\t\t\tfSwapsWaiting++;',
        '''\t\t\t\tif (swapID != 0u) {
\t\t\t\t\tfb_swap_id_advance_atomic(&fLastPresentedSwapID, swapID);
\t\t\t\t\tif (gSwapCore != 0u) {
\t\t\t\t\t\tswap_given(&fBook, swapID);
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tfSwapsWaiting++;''',
    )

    # 4. Panel-off and !queued paths mark swap SWAP_END_LOST so they never stick on fBook.glass.
    s = r1(
        s,
        '''\tif (fScan && hakios_dada_panel_is_off()) {
\t\tclearCommittedLayers();
\t\tmarkSwapLatched(swapID);
\t\treturn;
\t}''',
        '''\tif (fScan && hakios_dada_panel_is_off()) {
\t\tclearCommittedLayers();
\t\tswapDone(swapID, SWAP_END_LOST);
\t\tif (fInfoLock != NULL) {
\t\t\tframeInfoDone(swapID);
\t\t}
\t\treturn;
\t}''',
    )
    s = r1(
        s,
        '''\tif (!queued) {
\t\tmarkSwapLatched(swapID);
\t\treturn;
\t}''',
        '''\tif (!queued) {
\t\tswapDone(swapID, SWAP_END_LOST);
\t\tif (fInfoLock != NULL) {
\t\t\tframeInfoDone(swapID);
\t\t}
\t\treturn;
\t}''',
    )

    # 5. Update markSwapLatched() to call swapDone(swapID, SWAP_END_READ) (fSwapLock never nests fRetireLock).
    s = r1(
        s,
        '''\tif (fRetireLock != NULL) {
\t\tIOLockLock(fRetireLock);
\t\tfb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);
\t\tIOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);
\t\tIOLockUnlock(fRetireLock);
\t} else {
\t\tfb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);
\t}
\tif (fInfoLock != NULL) {
\t\tframeInfoDone(swapID);
\t}''',
        '''\tif (fRetireLock != NULL) {
\t\tIOLockLock(fRetireLock);
\t\tfb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);
\t\tIOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);
\t\tIOLockUnlock(fRetireLock);
\t} else {
\t\tfb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);
\t}
\tswapDone(swapID, SWAP_END_READ);
\tif (fInfoLock != NULL) {
\t\tframeInfoDone(swapID);
\t}''',
    )

    # 6. Replace swapWait() with swap_core.h bookkeeping (tracks both flight[] and glass, independent of gScanZcPipe).
    s = r1(
        s,
        '''IOReturn
IOMobileFramebuffer::swapWait(uint32_t swapID, uint32_t flags)
{
\tuint32_t zcSlots = fScan ? hakios_dada_scanout_zc_slot_count() : 0u;
\tint32_t en = __atomic_load_n(&gFBSwapWaitEnabled, __ATOMIC_RELAXED);
\tif (zcSlots == 2u && (!fRetireStarted || fRetireLock == NULL)) en = 0;
\tbool panelOff = hakios_dada_panel_is_off();
\tbool shuttingDown = false;
\tuint32_t latched = __atomic_load_n(&fLastLatchedSwapID, __ATOMIC_ACQUIRE);
\tuint32_t presented = __atomic_load_n(&fLastPresentedSwapID, __ATOMIC_ACQUIRE);

\tif (!fb_swap_wait_is_pending(swapID, latched, presented, zcSlots, en, panelOff, shuttingDown)) {
\t\treturn kIOReturnSuccess;
\t}
\tif ((flags & FB_SWAPWAIT_NONBLOCK) != 0u) {
\t\t__atomic_fetch_add(&fStatSwapWaitBusy, 1u, __ATOMIC_RELAXED);
\t\treturn kIOReturnBusy;
\t}
\tif (fRetireLock == NULL || !fRetireStarted) {
\t\treturn kIOReturnSuccess;
\t}
\t__atomic_fetch_add(&fStatSwapWaitSync, 1u, __ATOMIC_RELAXED);
\tAbsoluteTime deadline;
\tclock_interval_to_deadline(FB_SWAPWAIT_SYNC_MAX_MS, kMillisecondScale, &deadline);
\tIOLockLock(fRetireLock);
\twhile (fb_swap_wait_is_pending(swapID,
\t    __atomic_load_n(&fLastLatchedSwapID, __ATOMIC_ACQUIRE),
\t    __atomic_load_n(&fLastPresentedSwapID, __ATOMIC_ACQUIRE),
\t    zcSlots, __atomic_load_n(&gFBSwapWaitEnabled, __ATOMIC_RELAXED),
\t    hakios_dada_panel_is_off(), false)) {
\t\tif (IOLockSleepDeadline(fRetireLock, &fLastLatchedSwapID, deadline, THREAD_UNINT) == THREAD_TIMED_OUT) {
\t\t\t__atomic_fetch_add(&fStatSwapWaitSyncTimeout, 1u, __ATOMIC_RELAXED);
\t\t\tbreak;
\t\t}
\t}
\tIOLockUnlock(fRetireLock);
\treturn kIOReturnSuccess;
}''',
        '''void
IOMobileFramebuffer::swapDone(uint32_t swapID, enum swap_end how)
{
\tif (gSwapCore == 0u || fSwapLock == NULL || swapID == 0u) {
\t\treturn;
\t}
\tIOLockLock(fSwapLock);
\tswap_ended(&fBook, swapID, how);
\tIOLockWakeup(fSwapLock, &fBook, false);
\tIOLockUnlock(fSwapLock);
}

IOReturn
IOMobileFramebuffer::swapWait(uint32_t swapID, uint32_t flags, uint64_t milliseconds)
{
\tif (gSwapCore == 0u || fSwapLock == NULL || hakios_dada_panel_is_off()) {
\t\treturn kIOReturnSuccess;
\t}
\tuint64_t ms = (milliseconds != 0u && milliseconds < SWAP_CORE_MAX_MS) ? milliseconds : SWAP_CORE_MAX_MS;
\tuint64_t limit = 0;
\tnanoseconds_to_absolutetime(ms * NSEC_PER_MSEC, &limit);
\tconst uint64_t came = mach_absolute_time();
\tIOReturn result = kIOReturnSuccess;
\tenum swap_answer answer;
\tuint64_t now, until;
\tbool slept = false, first = false;

\tIOLockLock(fSwapLock);
\tfor (;;) {
\t\tnow = mach_absolute_time();
\t\tanswer = swap_ask(&fBook, swapID, flags, now, limit, &until);
\t\tif (answer != SWAP_BUSY) {
\t\t\tbreak;
\t\t}
\t\tif ((flags & SWAP_WAIT_POLL) != 0u) {
\t\t\tresult = kIOReturnBusy;
\t\t\tbreak;
\t\t}
\t\tif (now - came >= limit) {
\t\t\tanswer = SWAP_OVERDUE;
\t\t\tbreak;
\t\t}
\t\tslept = true;
\t\t(void) IOLockSleepDeadline(fSwapLock, &fBook, until, THREAD_UNINT);
\t}
\tfStatSwapAsked++;
\tif (result == kIOReturnBusy) {
\t\tfStatSwapBusy++;
\t}
\tif (slept) {
\t\tfStatSwapSlept++;
\t}
\tif (answer == SWAP_OVERDUE) {
\t\tfirst = (fStatSwapOverdue++ == 0u);
\t}
\tconst uint32_t glass = fBook.glass.swap, count = fBook.count, oldest = count != 0u ? fBook.flight[0].swap : 0u;
\tconst uint32_t asked = fStatSwapAsked, busy = fStatSwapBusy, waited = fStatSwapSlept, overdue = fStatSwapOverdue;
\tIOLockUnlock(fSwapLock);
\tif (first) {
\t\tIOLog("MiniIOMobileFramebuffer: fb_swapwait: swap %u flags %#x past %u ms (glass %u, flight %u, oldest %u)\\n",
\t\t    swapID, flags, SWAP_CORE_MAX_MS, glass, count, oldest);
\t}
\tif (asked == 100u || asked % 10000u == 0u) {
\t\tIOLog("MiniIOMobileFramebuffer: fb_swapwait: %u questions: %u busy, %u waited, %u overdue (glass %u, flight %u)\\n",
\t\t    asked, busy, waited, overdue, glass, count);
\t}
\treturn result;
}''',
    )

    # 7. Pass client timeout ms (in[2]) into swapWait().
    s = r1(
        s,
        '\t\treturn fOwner->swapWait(swapID, flags);',
        '\t\tuint64_t waitMs = args->scalarInputCount > 2 ? in[2] : 0u;\n\t\treturn fOwner->swapWait(swapID, flags, waitMs);',
    )

    # 8. Also check latchReaper(): avoid calling swapDone() under fRetireLock (only active when gScanZcPipe!=0).
    s = r1(
        s,
        '\t\tfb_swap_id_advance_atomic(&fLastLatchedSwapID, targetSwapID);\n\t\tIOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);\n\t\tfRetireDoneGen = targetGen;\n\t\tIOLockWakeup(fRetireLock, &fRetireDoneGen, false);\n\t\tIOLockUnlock(fRetireLock);',
        '\t\tfb_swap_id_advance_atomic(&fLastLatchedSwapID, targetSwapID);\n\t\tIOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);\n\t\tfRetireDoneGen = targetGen;\n\t\tIOLockWakeup(fRetireLock, &fRetireDoneGen, false);\n\t\tIOLockUnlock(fRetireLock);\n\t\tswapDone(targetSwapID, SWAP_END_READ);',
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
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix12
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f11.patch_cpu_fix11
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'fb_swapwait: %u questions:',
        b'fb_frameinfo: %u fields offered',
        b'waveb_diag:',
        b'shutdown_guard armed 3s',
        b'readonly-ramdisk fast path -> force_reboot',
    ):
        if m not in kb:
            raise ValueError(f'fix12 kernel missing marker {m!r}')
    print(f'FIX12 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
