"""Build fix8 kernel (xnu-dada-v97i-cell-en3f-fix8.macho + kernel-stage-cell-en3f-fix8.xnup).

Builds directly on fix7 (preserving fix7 intact as fallback) with heavy focus on
`跟手度与帧时间` (responsiveness & frame pacing):
1. Ports pandora-ios/drivers/board/frame_core.h (originates from iOS 26 23G90 Redmi K90!)
   directly into MiniIOMobileFramebuffer.cpp (0 SM8850 MMIO offsets, default ON, 0 cmdline bloat):
   - Selector 74 (kFBMethodSupportedFrameInfo) advertises 3 fields:
     Presentation_time, Requested_presentation, Last_Fence_or_Event_Time.
   - Selector 73 (kFBMethodChangeFrameInfo) registers client & stores fInfoMask.
   - clientClose() unregisters cleanly before lock teardown.
   - markSwapLatched(swapID) feeds real CTL_FLUSH latch timestamp from hakios_dada_scanout_last_latch()
     through frame_taken() -> frame_tell() (5000 us lead) to QuartzCore (kFBNotifyFrameInfo = 3,
     kIOUserNotifyOptionCanDrop) so the display heartbeat & CADisplayLink lock onto the panel refresh!
2. hakios_dada_dpu.c: records sc.last_latch_seen on CTL_FLUSH clear in await_scanout_flush() and
   exports hakios_dada_scanout_last_latch() (plus 250 us fast-poll tail for sharper latch timing).
3. hakios_dada_touch.c: halves active-finger poll interval 500 us -> 250 us (4 kHz while touching;
   still 2000 us idle & sleeps when panel is off; keeps 0-bad 50 us TAT break & touch_hold).
4. Keeps ALL fix7 wins: instant RO shutdown (goto force_reboot + 3s/8s guard), crisp 5600 mV haptics.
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
import build_fix7_kernel as f7  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix8.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix8.xnup'


def patch_dpu_fix8(s):
    s = f4.patch_dpu_fix4(s)
    # Track last real CTL_FLUSH latch completion timestamp (mach_absolute_time ticks).
    s = r1(
        s,
        '\tuint32_t ctl, pipes, flush, intf;',
        '\tuint32_t ctl, pipes, flush, intf;\n\tvolatile uint64_t last_latch_seen;',
    )
    s = r1(
        s,
        '\t__atomic_store_n(&sc.pending, false, __ATOMIC_RELEASE);',
        '''\t__atomic_store_n(&sc.last_latch_seen, mach_absolute_time(), __ATOMIC_RELEASE);
\t__atomic_store_n(&sc.pending, false, __ATOMIC_RELEASE);''',
    )
    s += '''
uint64_t hakios_dada_scanout_last_latch(void);
uint64_t
hakios_dada_scanout_last_latch(void)
{
\treturn __atomic_load_n(&sc.last_latch_seen, __ATOMIC_ACQUIRE);
}
'''
    return s


def patch_touch_fix8(s):
    s = f5.patch_touch_fix5(s)
    return r1(
        s,
        'uint32_t wait_us = any_down ? 500u : d97_touch_wait(&idle, poll_us, active, dark);',
        'uint32_t wait_us = any_down ? 250u : d97_touch_wait(&idle, poll_us, active, dark);',
    )


def patch_fb_fix8(s):
    s = f4.patch_fb_fix4(s)
    frame_hdr = (PANDORA / 'drivers/board/frame_core.h').read_text(encoding='utf-8')

    # 1. Include frame_core.h + define kFBNotifyFrameInfo = 3 + declare DPU latch accessor + boot-arg.
    s = r1(
        s,
        '#define kFBNotifyVSync          5',
        '#define kFBNotifyFrameInfo      3\n#define kFBNotifyVSync          5',
    )
    s = r1(
        s,
        'static volatile int32_t gFBSwapWaitEnabled = 1;',
        frame_hdr + '''
extern "C" uint64_t hakios_dada_scanout_last_latch(void);
static TUNABLE(uint32_t, gFBFrameInfo, "fb_frameinfo", 1);
static TUNABLE(uint32_t, gFBFrameInfoLeadUs, "fb_frameinfo_lead_us", FRAME_LEAD_US);
#define FRAME_CLIENTS 8
static volatile int32_t gFBSwapWaitEnabled = 1;''',
    )

    # 2. Add FrameInfo fields on IOMobileFramebuffer & IOMobileFramebufferUserClient.
    s = r1(
        s,
        '\tvoid markSwapLatched(uint32_t swapID);',
        '''\tIOLock *        fInfoLock;
\tclass IOMobileFramebufferUserClient * fInfoClients[FRAME_CLIENTS];
\tstruct frame_clock fInfoClock;
\tuint32_t        fStatInfoSent, fStatInfoUnsent;
\tbool frameInfoClient(class IOMobileFramebufferUserClient * client, bool wanted);
\tvoid frameInfoDone(uint32_t swapID);
\tvoid markSwapLatched(uint32_t swapID);''',
    )
    s = r1(
        s,
        '\tvoid wakeVSyncOnPanelOn(void);',
        '''\tuint32_t                fInfoMask;
\tbool frameInfoSend(uint32_t swapID, const uint64_t values[FRAME_FIELDS]);
\tvoid wakeVSyncOnPanelOn(void);''',
    )

    # 3. Initialize fInfoClock & fInfoLock in IOMobileFramebuffer::start().
    s = r1(
        s,
        '\tfRetireLock = IOLockAlloc();',
        '''\tfRetireLock = IOLockAlloc();
\tif (gFBFrameInfo != 0u) {
\t\tuint64_t oneSec = 0;
\t\tnanoseconds_to_absolutetime(NSEC_PER_SEC, &oneSec);
\t\tframe_clock_init(&fInfoClock, oneSec, refreshHz(), gFBFrameInfoLeadUs);
\t\tfInfoLock = IOLockAlloc();
\t\tIOLog("MiniIOMobileFramebuffer: fb_frameinfo: %u fields offered, lead %llu us\\n",
\t\t    fInfoLock != NULL ? FRAME_FIELDS : 0u, micros(fInfoClock.lead));
\t}''',
    )

    # 4. Call frameInfoDone(swapID) inside markSwapLatched(swapID).
    s = r1(
        s,
        '\tif (fRetireLock != NULL) {\n\t\tIOLockLock(fRetireLock);\n\t\tfb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);\n\t\tIOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);\n\t\tIOLockUnlock(fRetireLock);\n\t} else {\n\t\tfb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);\n\t}',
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
    )

    # 5. Unregister from fInfoClients in clientClose() and free().
    s = r1(
        s,
        '\t\tfClosed = true;\n\t\tIOLockUnlock(fLock);\n\t}\n\tfbUnregisterClient(this);',
        '''\t\tfClosed = true;
\t\tIOLockUnlock(fLock);
\t}
\tif (fOwner != NULL && fOwner->fInfoLock != NULL) {
\t\t(void) fOwner->frameInfoClient(this, false);
\t}
\tfbUnregisterClient(this);''',
    )
    s = r1(
        s,
        'IOMobileFramebufferUserClient::free(void)\n{\n\tfbUnregisterClient(this);',
        '''IOMobileFramebufferUserClient::free(void)
{
\tif (fOwner != NULL && fOwner->fInfoLock != NULL) {
\t\t(void) fOwner->frameInfoClient(this, false);
\t}
\tfbUnregisterClient(this);''',
    )

    # 6. Wire selectors 73 (ChangeFrameInfo) & 74 (SupportedFrameInfo).
    s = r1(
        s,
        '\tcase kFBMethodRequestPowerChange:\n\tcase kFBMethodChangeFrameInfo:\n\t\treturn kIOReturnSuccess;',
        '''\tcase kFBMethodRequestPowerChange:
\t\treturn kIOReturnSuccess;
\tcase kFBMethodChangeFrameInfo:
\t\tif (fOwner != NULL && fOwner->fInfoLock != NULL && args->scalarInputCount >= 2) {
\t\t\tuint32_t mask = (uint32_t) in[0] & FRAME_FIELDS_ALL;
\t\t\tIOLockLock(fLock);
\t\t\tfInfoMask = mask;
\t\t\tIOLockUnlock(fLock);
\t\t\tbool listed = fOwner->frameInfoClient(this, mask != 0u);
\t\t\tIOLockLock(fLock);
\t\t\tif (fClosed) {
\t\t\t\tlisted = false;
\t\t\t}
\t\t\tIOLockUnlock(fLock);
\t\t\tif (!listed) {
\t\t\t\t(void) fOwner->frameInfoClient(this, false);
\t\t\t}
\t\t\tIOLog("MiniIOMobileFramebuffer: fb_frameinfo: pid %d mask %#x (asked %#llx)%s\\n",
\t\t\t    proc_selfpid(), mask, in[1], listed ? "" : ": no room");
\t\t}
\t\treturn kIOReturnSuccess;''',
    )
    s = r1(
        s,
        '''\tcase kFBMethodSupportedFrameInfo:               /* in: type; out: how many, and their tags: none */
\t\tif (args->scalarOutputCount >= 1) {
\t\t\tout[0] = 0;
\t\t\targs->scalarOutputCount = 1;
\t\t}
\t\tif (args->structureOutput != NULL) {
\t\t\tbzero(args->structureOutput, args->structureOutputSize);
\t\t}
\t\treturn kIOReturnSuccess;''',
        '''\tcase kFBMethodSupportedFrameInfo:
\t\tif (fOwner != NULL && fOwner->fInfoLock != NULL &&
\t\t    args->scalarInputCount >= 1 && args->scalarOutputCount >= 2 &&
\t\t    args->structureOutput != NULL && args->structureOutputSize >= FRAME_NAME_BYTES) {
\t\t\tbzero(args->structureOutput, args->structureOutputSize);
\t\t\tframe_supported(in[0], out, (char *) args->structureOutput);
\t\t\targs->scalarOutputCount = 2;
\t\t\treturn kIOReturnSuccess;
\t\t}
\t\tif (args->scalarOutputCount >= 1) {
\t\t\tout[0] = 0;
\t\t\targs->scalarOutputCount = 1;
\t\t}
\t\tif (args->structureOutput != NULL) {
\t\t\tbzero(args->structureOutput, args->structureOutputSize);
\t\t}
\t\treturn kIOReturnSuccess;''',
    )

    # 7. Append method definitions cleanly at end of file.
    s += '''
bool
IOMobileFramebufferUserClient::frameInfoSend(uint32_t swapID, const uint64_t values[FRAME_FIELDS])
{
\tOSAsyncReference64 ref;
\tio_user_reference_t args[FRAME_MESSAGE_WORDS];
\tuint64_t words[FRAME_MESSAGE_WORDS];
\tunsigned count;
\tbool sent = false;

\tif (fLock == NULL) {
\t\treturn false;
\t}
\tIOLockLock(fLock);
\tif (!fClosed && fCallbacks[kFBNotifyFrameInfo] != 0 && fPorts[kFBNotifyFrameInfo] != NULL &&
\t    (count = frame_message(fInfoMask, swapID, values, words)) != 0) {
\t\tfor (unsigned i = 0; i < count; i++) {
\t\t\targs[i] = words[i];
\t\t}
\t\tsetAsyncReference64(ref, fPorts[kFBNotifyFrameInfo], fCallbacks[kFBNotifyFrameInfo], fRefcons[kFBNotifyFrameInfo], fTask);
\t\tsent = sendAsyncResult64WithOptions(ref, kIOReturnSuccess, args, count, kIOUserNotifyOptionCanDrop) == kIOReturnSuccess;
\t}
\tIOLockUnlock(fLock);
\treturn sent;
}

bool
IOMobileFramebuffer::frameInfoClient(IOMobileFramebufferUserClient * client, bool wanted)
{
\tint room = -1;

\tif (fInfoLock == NULL) {
\t\treturn false;
\t}
\tIOLockLock(fInfoLock);
\tfor (int i = 0; i < FRAME_CLIENTS; i++) {
\t\tif (fInfoClients[i] == client) {
\t\t\tfInfoClients[i] = NULL;
\t\t}
\t\tif (fInfoClients[i] == NULL && room < 0) {
\t\t\troom = i;
\t\t}
\t}
\tif (wanted && room >= 0) {
\t\tfInfoClients[room] = client;
\t}
\tIOLockUnlock(fInfoLock);
\treturn !wanted || room >= 0;
}

void
IOMobileFramebuffer::frameInfoDone(uint32_t swapID)
{
\tuint64_t values[FRAME_FIELDS], now, taken, shown;
\tuint32_t sent = 0, unsent = 0;

\tif (fInfoLock == NULL) {
\t\treturn;
\t}
\tIOLockLock(fInfoLock);
\tnow = mach_absolute_time();
\ttaken = fScan ? hakios_dada_scanout_last_latch() : 0;
\tif (taken == 0 || taken > now) {
\t\ttaken = now;
\t}
\tshown = frame_tell(&fInfoClock, taken, now);
\tvalues[FRAME_PRESENTED] = absolutetime_to_continuoustime(shown);
\tvalues[FRAME_REQUESTED] = values[FRAME_PRESENTED];
\tvalues[FRAME_FENCE] = absolutetime_to_continuoustime(now);
\tfor (unsigned i = 0; i < FRAME_CLIENTS; i++) {
\t\tif (fInfoClients[i] != NULL) {
\t\t\tif (fInfoClients[i]->frameInfoSend(swapID, values)) {
\t\t\t\tsent++;
\t\t\t} else {
\t\t\t\tunsent++;
\t\t\t}
\t\t}
\t}
\tfStatInfoSent += sent;
\tfStatInfoUnsent += unsent;
\tIOLockUnlock(fInfoLock);
}
'''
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = patch_touch_fix8
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f7.patch_haptic_fix7
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix8
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix8
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'fb_frameinfo: %u fields offered',
        b'Presentation_time',
        b'Requested_presentation',
        b'Last_Fence_or_Event_Time',
        b'shutdown_guard armed 3s',
        b'readonly-ramdisk fast path -> force_reboot',
    ):
        if m not in kb:
            raise ValueError(f'fix8 kernel missing marker {m!r}')
    print(f'FIX8 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
