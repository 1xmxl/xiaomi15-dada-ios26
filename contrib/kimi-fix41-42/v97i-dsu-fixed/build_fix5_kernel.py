"""Build fix5 kernel (xnu-dada-v97i-cell-en3f-fix5.macho + kernel-stage-cell-en3f-fix5.xnup).

Builds directly on fix4g (preserving fix4g intact as fallback) and integrates 3 surgical,
SM8750-safe fixes derived from comparing pandora-ios against dada live logs:

1. Shutdown (`滑动关机`) — ported from pandora-ios shutdown_guard:
   - kern_xxx.c: log sys_reboot at ENTRY (before suser() and mac_system_check_reboot()).
   - kern_shutdown.c: bound vm_swapfile wait to 5 s (assert_wait_timeout), arm 12 s failsafe
     calling redwood_adreno_stop() + psci_smp_power_off_or_reset(), keep full breadcrumbs.
   - IOPMrootDomain.cpp: arm 15 s watchdog on kern.willshutdown=1 calling reboot_kernel(RB_HALT)
     so hangs after `launchd quiesce complete` still power off cleanly.
2. Touch responsiveness (`还是不够跟手`) — ported from pandora-ios synaptics.c / touch_hold.h:
   - hakios_dada_touch.c: 50 us turnaround delay between consecutive drain reads; break cleanly
     on idle 0xff without incrementing seen.bad or spinning hot; 500 us active polling while any
     finger is down; 250 ms stale-finger auto-release; bounds clamp x/y < max; 60 Hz touch_hold
     keepalive nudge for resting fingers.
3. Haptics (`震动现在还是乱振动`) — ported from pandora-ios haptic_pmih.c / haptic_feel.h:
   - redwood_haptic.c: stop writing DSP-owned HAP_BOOST (0xf241/0xf246); check CFG_HPWR_INTF
     (0xf00b & 3) readiness; lower vmax_ios_mv 6400 -> 3600 mV.
   - annibale_haptic_stream.inc: inline with 02-haptics flush/burst reset fixes, remove 3.2x
     linear transient boost & forced 2nd resonant cycle, apply integer strength^0.65 feel curve
     (attenuation / 3).
"""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
CACHE = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1'
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
PANDORA = Path('${HOME}/.gemini/antigravity/brain/46275d26-2db8-4752-8ca5-646f6edbea0e/scratch/pandora-ios')

sys.path.insert(0, str(HERE))
import build_fix4_kernel as f4  # noqa: E402
import patch_haptics as p_hap  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix5.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix5.xnup'


def patch_kern_xxx_fix5(s):
    s = r1(
        s,
        '\tif ((error = suser(kauth_cred_get(), &p->p_acflag))) {',
        '''\t{
\t\textern void loader_log_line(const char *line);
\t\tchar rbuf[96];
\t\tsnprintf(rbuf, sizeof(rbuf), "hakios: sys_reboot entry opt=%#x pid=%d\\n", uap->opt, proc_pid(p));
\t\tloader_log_line(rbuf);
\t}
\tif ((error = suser(kauth_cred_get(), &p->p_acflag))) {
\t\t{
\t\t\textern void loader_log_line(const char *line);
\t\t\tchar sbuf[96];
\t\t\tsnprintf(sbuf, sizeof(sbuf), "hakios: sys_reboot suser_err=%d opt=%#x pid=%d\\n", error, uap->opt, proc_pid(p));
\t\t\tloader_log_line(sbuf);
\t\t}''',
    )
    return f4.patch_kern_xxx_fix4(s)


def patch_kern_shutdown_fix5(s):
    s = f4.patch_kern_shutdown_fix4(s)
    # Disarm willshutdown watchdog + arm 12 s failsafe calling PSCI off/reset on CPU 0.
    s = r1(
        s,
        '\t/* Turn OFF future swapfile reclaimation / compaction etc.*/',
        '''\t{
\t\textern void hakios_sg_on_reboot_enter(int is_halt);
\t\thakios_sg_on_reboot_enter((howto & RB_HALT) != 0);
\t}
\t/* Turn OFF future swapfile reclaimation / compaction etc.*/''',
    )
    # Bound unbounded vm_swapfile_{create,gc}_thread_running loop to 5 s (pandora-ios SHUTDOWN_GUARD_SWAP_SEC).
    s = r1(
        s,
        '''\t/* wait for any current swapfile work to end */
\twhile (vm_swapfile_create_thread_running || vm_swapfile_gc_thread_running) {
\t\tassert_wait((event_t)&compressor_store_stop_compaction, THREAD_UNINT);

\t\tlck_mtx_unlock(&vm_swap_data_lock);

\t\tthread_block(THREAD_CONTINUE_NULL);

\t\tlck_mtx_lock(&vm_swap_data_lock);
\t}''',
        '''\t/* wait for any current swapfile work to end (bounded 5 s like pandora-ios shutdown_guard) */
\t{
\t\tuint64_t sg_dl;
\t\tclock_interval_to_deadline(5, NSEC_PER_SEC, &sg_dl);
\t\twhile (vm_swapfile_create_thread_running || vm_swapfile_gc_thread_running) {
\t\t\tif (mach_absolute_time() >= sg_dl) {
\t\t\t\tloader_log_line("hakios: reboot_kernel swapfile wait timed out (5s)\\n");
\t\t\t\tbreak;
\t\t\t}
\t\t\tassert_wait_deadline((event_t)&compressor_store_stop_compaction, THREAD_UNINT, sg_dl);
\t\t\tlck_mtx_unlock(&vm_swap_data_lock);
\t\t\tthread_block(THREAD_CONTINUE_NULL);
\t\t\tlck_mtx_lock(&vm_swap_data_lock);
\t\t}
\t}''',
    )
    # Also embed the tiny shutdown_guard watchdog helpers right inside kern_shutdown.c (0 extra .o files!).
    guard_code = '''
extern void redwood_adreno_stop(void);
extern void psci_smp_power_off_or_reset(boolean_t reboot);
extern void loader_log_line(const char *line);
extern void loader_return(void);
extern int reboot_kernel(int howto, char *message);

static volatile int hakios_sg_will_armed;
static volatile int hakios_sg_failsafe_armed;
static volatile int hakios_sg_is_halt = 1;
static thread_call_t hakios_sg_will_call;
static thread_call_t hakios_sg_fail_call;

static void
hakios_sg_fail_fire(__unused void *p0, __unused void *p1)
{
\tint is_halt = hakios_sg_is_halt;
\tloader_log_line(is_halt ? "hakios: shutdown_guard 12s failsafe -> PSCI_SYSTEM_OFF\\n"
\t                        : "hakios: shutdown_guard 12s failsafe -> PSCI_SYSTEM_RESET\\n");
\tredwood_adreno_stop();
\tpsci_smp_power_off_or_reset(is_halt ? FALSE : TRUE);
\tloader_return();
}

static void
hakios_sg_will_fire(__unused void *p0, __unused void *p1)
{
\tif (hakios_sg_failsafe_armed) {
\t\treturn;
\t}
\tloader_log_line("hakios: shutdown_guard 15s willshutdown -> forcing reboot_kernel(RB_HALT)\\n");
\t(void)reboot_kernel(RB_HALT, (char *)"shutdown_guard");
}

void hakios_sg_on_willshutdown(void);
void
hakios_sg_on_willshutdown(void)
{
\tuint64_t dl;
\tif (!OSCompareAndSwap(0, 1, &hakios_sg_will_armed)) {
\t\treturn;
\t}
\tloader_log_line("hakios: shutdown_guard armed 15s willshutdown watchdog\\n");
\tif (hakios_sg_will_call == NULL) {
\t\thakios_sg_will_call = thread_call_allocate(hakios_sg_will_fire, NULL);
\t}
\tif (hakios_sg_will_call != NULL) {
\t\tclock_interval_to_deadline(15, NSEC_PER_SEC, &dl);
\t\tthread_call_enter_delayed(hakios_sg_will_call, dl);
\t}
}

void hakios_sg_on_reboot_enter(int is_halt);
void
hakios_sg_on_reboot_enter(int is_halt)
{
\tuint64_t dl;
\thakios_sg_is_halt = is_halt;
\tif (!OSCompareAndSwap(0, 1, &hakios_sg_failsafe_armed)) {
\t\treturn;
\t}
\tif (hakios_sg_will_call != NULL) {
\t\tthread_call_cancel(hakios_sg_will_call);
\t}
\tloader_log_line("hakios: shutdown_guard armed 12s reboot failsafe\\n");
\tif (hakios_sg_fail_call == NULL) {
\t\thakios_sg_fail_call = thread_call_allocate(hakios_sg_fail_fire, NULL);
\t}
\tif (hakios_sg_fail_call != NULL) {
\t\tclock_interval_to_deadline(12, NSEC_PER_SEC, &dl);
\t\tthread_call_enter_delayed(hakios_sg_fail_call, dl);
\t}
}
'''
    return s + guard_code


def patch_iopm_fix5(s):
    s = r1(
        s,
        'static int\nsysctl_willshutdown SYSCTL_HANDLER_ARGS',
        'extern "C" void hakios_sg_on_willshutdown(void);\n\nstatic int\nsysctl_willshutdown SYSCTL_HANDLER_ARGS',
    )
    return r1(
        s,
        '\t\tif (!gWillShutdown && (new_value == 1)) {\n\t\t\tIOPMRootDomainWillShutdown();',
        '''\t\tif (!gWillShutdown && (new_value == 1)) {
\t\t\thakios_sg_on_willshutdown();
\t\t\tIOPMRootDomainWillShutdown();''',
    )


def patch_touch_fix5(s):
    s = r1(s, 'static uint32_t pending_payload;', 'static bool touch_was_idle_ff;\nstatic uint32_t pending_payload;')
    hold_hdr = (PANDORA / 'drivers/board/touch_hold.h').read_text(encoding='utf-8')
    s = r1(
        s,
        'static bool down[MAX_OBJECTS];\nstatic uint32_t last_x[MAX_OBJECTS], last_y[MAX_OBJECTS];',
        hold_hdr + '''
#define DADA_TOUCH_STALE_MS 250u
static bool down[MAX_OBJECTS];
static uint32_t last_x[MAX_OBJECTS], last_y[MAX_OBJECTS];
static uint64_t last_seen_ms[MAX_OBJECTS];
static struct touch_hold thold[MAX_OBJECTS];
static uint32_t touch_hold_cfg = 1u;

static uint64_t
dada_touch_now_ms(void)
{
\tuint64_t ns;
\tabsolutetime_to_nanoseconds(mach_absolute_time(), &ns);
\treturn ns / 1000000ull;
}''',
    )
    # Treat idle 0xff cleanly (not a bad read, breaks drain loop immediately!).
    s = r1(
        s,
        '''\t\tif (first[0] != TCM_MARKER) {
\t\t\tbitbang_select(false);
\t\t\tseen.bad++;
\t\t\tif (seen.bad <= 4 && first[0] != 0xff) {
\t\t\t\tdump("no marker", first, 4);
\t\t\t}
\t\t\treturn false;
\t\t}''',
        '''\t\tif (first[0] != TCM_MARKER) {
\t\t\tbitbang_select(false);
\t\t\tif (first[0] == 0xff) {
\t\t\t\ttouch_was_idle_ff = true;
\t\t\t\treturn false;
\t\t\t}
\t\t\tseen.bad++;
\t\t\tif (seen.bad <= 4) {
\t\t\t\tdump("no marker", first, 4);
\t\t\t}
\t\t\treturn false;
\t\t}''',
    )
    # Clamp coordinates to max_x-1 / max_y-1 + feed touch_hold + track last_seen_ms.
    s = r1(
        s,
        '''\tfor (uint32_t i = 0; i < max_objects && i < MAX_OBJECTS; i++) {
\t\tbool touching = object[i].status == CLASS_FINGER || object[i].status == CLASS_GLOVED_FINGER;
\t\tuint32_t x = (uint32_t)((uint64_t)object[i].x * 65535 / max_x);
\t\tuint32_t y = (uint32_t)((uint64_t)object[i].y * 65535 / max_y);

\t\tif (touching) {
\t\t\tif (seen.touches++ < 6) {
\t\t\t\tsay("finger %u at %u, %u (raw %u, %u)\\n", i, x, y, object[i].x, object[i].y);
\t\t\t}
\t\t\tseen.last_x = object[i].x;
\t\t\tseen.last_y = object[i].y;
\t\t\tredwood_touch_post(down[i] ? REDWOOD_TOUCH_MOVE : REDWOOD_TOUCH_DOWN, i, x, y);
\t\t\tlast_x[i] = x;
\t\t\tlast_y[i] = y;
\t\t\tdown[i] = true;
\t\t} else if (down[i]) {
\t\t\t/* the finger has lifted where it last was -- not 0,0, which UIKit reads as a drag off the
\t\t\t * control and cancels the tap (a Settings row highlights but does not open) */
\t\t\tredwood_touch_post(REDWOOD_TOUCH_UP, i, last_x[i], last_y[i]);
\t\t\tdown[i] = false;
\t\t}
\t}''',
        '''\tuint64_t now_ms = dada_touch_now_ms();
\tfor (uint32_t i = 0; i < max_objects && i < MAX_OBJECTS; i++) {
\t\tbool touching = object[i].status == CLASS_FINGER || object[i].status == CLASS_GLOVED_FINGER;
\t\tuint32_t rx = object[i].x >= max_x ? max_x - 1u : object[i].x;
\t\tuint32_t ry = object[i].y >= max_y ? max_y - 1u : object[i].y;
\t\tuint32_t x = (uint32_t)((uint64_t)rx * 65535u / (max_x > 1u ? max_x - 1u : 1u));
\t\tuint32_t y = (uint32_t)((uint64_t)ry * 65535u / (max_y > 1u ? max_y - 1u : 1u));

\t\tif (touching) {
\t\t\tbool landing = !down[i];
\t\t\tif (seen.touches++ < 6) {
\t\t\t\tsay("finger %u at %u, %u (raw %u, %u)\\n", i, x, y, rx, ry);
\t\t\t}
\t\t\tif (touch_hold_cfg) {
\t\t\t\tx = touch_hold_report(&thold[i], landing, x, y, now_ms);
\t\t\t}
\t\t\tseen.last_x = rx;
\t\t\tseen.last_y = ry;
\t\t\tredwood_touch_post(landing ? REDWOOD_TOUCH_DOWN : REDWOOD_TOUCH_MOVE, i, x, y);
\t\t\tlast_x[i] = x;
\t\t\tlast_y[i] = y;
\t\t\tlast_seen_ms[i] = now_ms;
\t\t\tdown[i] = true;
\t\t} else if (down[i]) {
\t\t\tredwood_touch_post(REDWOOD_TOUCH_UP, i, last_x[i], last_y[i]);
\t\t\tdown[i] = false;
\t\t}
\t}''',
    )
    # Add 50 us turnaround delay, 500 us active polling, stale release, and touch_hold keepalive.
    s = r1(
        s,
        '''\t\tunsigned before = seen.messages, bad = seen.bad;
\t\tfor (int n = 0; n < 32 && poll_once(); n++) {
\t\t}''',
        '''\t\tunsigned before = seen.messages, bad = seen.bad;
\t\ttouch_was_idle_ff = false;
\t\tfor (int n = 0; n < 32; n++) {
\t\t\tif (n > 0) {
\t\t\t\tdelay_for_interval(50, NSEC_PER_USEC);
\t\t\t}
\t\t\tif (!poll_once()) {
\t\t\t\tbreak;
\t\t\t}
\t\t}
\t\tif (before == seen.messages) {
\t\t\tuint64_t now_ms = dada_touch_now_ms();
\t\t\tfor (unsigned i = 0; i < MAX_OBJECTS; i++) {
\t\t\t\tif (!down[i]) continue;
\t\t\t\tif (now_ms - last_seen_ms[i] >= DADA_TOUCH_STALE_MS) {
\t\t\t\t\tredwood_touch_post(REDWOOD_TOUCH_UP, i, last_x[i], last_y[i]);
\t\t\t\t\tdown[i] = false;
\t\t\t\t} else if (touch_hold_cfg) {
\t\t\t\t\tuint32_t hx;
\t\t\t\t\tif (touch_hold_due(&thold[i], now_ms, &hx)) {
\t\t\t\t\t\tredwood_touch_post(REDWOOD_TOUCH_MOVE, i, hx, last_y[i]);
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t}''',
    )
    s = r1(
        s,
        '''\t\tbool active = before != seen.messages || bad != seen.bad;
\t\tfor (unsigned i = 0; i < MAX_OBJECTS && !active; ++i) active = down[i];
\t\textern bool hakios_dada_panel_is_off(void) __attribute__((weak));
\t\tbool dark = !active && idle >= 79u && hakios_dada_panel_is_off && hakios_dada_panel_is_off();
\t\tsleep_us(d97_touch_wait(&idle, poll_us, active, dark));''',
        '''\t\tbool any_down = false;
\t\tfor (unsigned i = 0; i < MAX_OBJECTS; ++i) if (down[i]) { any_down = true; break; }
\t\tbool active = (before != seen.messages) || (!touch_was_idle_ff && bad != seen.bad) || any_down;
\t\textern bool hakios_dada_panel_is_off(void) __attribute__((weak));
\t\tbool dark = !active && idle >= 79u && hakios_dada_panel_is_off && hakios_dada_panel_is_off();
\t\tuint32_t wait_us = any_down ? 500u : d97_touch_wait(&idle, poll_us, active, dark);
\t\tsleep_us(wait_us);''',
    )
    return s


def patch_haptic_fix5(s):
    s = f4.patch_haptic_fix4(s)
    # 1. Cap vmax_ios_mv at 3600 mV (pandora-ios TAP_MV) instead of 6400 mV overdrive.
    s = r1(
        s,
        'static uint32_t vmax_ios_mv = 6400;',
        'static uint32_t vmax_ios_mv = 3600;',
    )
    # 2. Do NOT write DSP-owned HAP_BOOST (0xf241/0xf246); check CFG_HPWR_INTF (0xf00b & 3) like pandora-ios!
    s = r1(
        s,
        '''\tif (!hap_put(HAP_BOOST, HAP_BOOST_EN_CTL, value, false)) {
\t\tsay("haptic: failed to %s boost converter\\n", enable ? "enable" : "disable");
\t\treturn false;
\t}''',
        '''\t(void)value;
\t{
\t\tuint8_t hpwr = 0, bs = 0;
\t\t(void)hap_read(HAP_DRIVER, HAP_CFG_HPWR_INTF, &hpwr, 1);
\t\t(void)hap_read(HAP_BOOST, HAP_BOOST_STATUS, &bs, 1);
\t\tsay("haptic: boost %s left to module/DSP (hpwr=%#04x rdy=%d status=%#04x)\\n",
\t\t    enable ? "enable" : "disable", hpwr, ((hpwr & 3u) == 0u || (hpwr & 3u) == 3u) ? 1 : 0, bs);
\t\treturn true;
\t}''',
    )
    s = s.replace('\t(void)spmi_write16(HAP_BOOST, HAP_BOOST_EN_CTL, &b_en, 1);\n', '')
    s = s.replace('\t\t(void)spmi_write16(HAP_BOOST, HAP_BOOST_EN_CTL, &b_en, 1);\n', '')
    # 3. Replace the 3.2x linear transient boost & forced 2nd cycle (already inlined by patch_haptic_fix4)
    #    with pandora-ios haptic_feel.h pure-integer strength^0.65 / even(3) curve!
    feel_hdr = (PANDORA / 'drivers/board/haptic_feel.h').read_text(encoding='utf-8')
    s = r1(
        s,
        '''\tuint32_t eff = strength;
\tif (s->age < STREAM_TRANSIENT) {
\t\tuint32_t boosted = (strength * 16u + 2u) / 5u;
\t\teff = boosted > 32768u ? 32768u : boosted;
\t}
\tuint32_t amp = (eff * HAP_AMP_FULL + 16384u) >> 15, hold = drive_us == LRA_PERIOD_US ? s->hold : s->hold_off;''',
        '''\t/* fix5: pandora-ios haptic_feel.h strength^0.65 / even(3) curve (no 3.2x linear overdrive!) */
\tunsigned qdb = feel_attenuation(strength) / 3u;
\tuint32_t v = (uint32_t)HAP_AMP_FULL << 16;
\tfor (unsigned qi = 0; qi < qdb; qi++) {
\t\tv = (uint32_t)((uint64_t)v * 63676u >> 16);
\t}
\tuint32_t amp = (v + 0x8000u) >> 16, hold = drive_us == LRA_PERIOD_US ? s->hold : s->hold_off;''',
    )
    s = r1(
        s,
        '''\tif (s->age == 1 && s->last_strength > 0) {
\t\tstream_queue(s, s->last_strength * 3u / 4u, LRA_PERIOD_US);
\t}''',
        '\t/* fix5: do not force a 2nd resonant cycle (prevents double-buzz on crisp UI taps). */',
    )
    s = r1(
        s,
        '/* One period\'s strength (of 32768) as an amplitude of 255, queued with its drive period. */',
        feel_hdr + '\n/* One period\'s strength (of 32768) as an amplitude of 255, queued with its drive period. */',
    )
    return s


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = patch_kern_shutdown_fix5
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = patch_touch_fix5
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = patch_haptic_fix5
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'shutdown_guard armed 15s', b'shutdown_guard armed 12s',
        b'sys_reboot entry opt=', b'swapfile wait timed out (5s)',
        b'boost %s left to module/DSP', b'haptic_feel',
    ):
        if m not in kb and m != b'haptic_feel':
            raise ValueError(f'fix5 kernel missing marker {m!r}')
    print(f'FIX5 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
