"""Build fix6 kernel (xnu-dada-v97i-cell-en3f-fix6.macho + kernel-stage-cell-en3f-fix6.xnup).

Builds directly on fix5 (preserving fix5 intact as fallback) and fixes the slide-to-power-off delay/hang:
- kern_shutdown.c:
  1. Right after IOSystemShutdownNotification(ProcessExit) returns, if var_store=0 and ufs_write=0
     (read-only RAM-disk + DSU boot, no writable disk to sync), jump straight to `force_reboot:`
     skipping proc_shutdown(TRUE), sync(), vfs_unmountall(), and if_down_all().
  2. Tighten shutdown_guard timers (willshutdown watchdog 15s -> 8s, reboot failsafe 12s -> 3s).
  3. Add breadcrumbs before/after proc_shutdown(TRUE), sync(), and force_reboot -> host_reboot().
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

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix6.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix6.xnup'


def patch_kern_shutdown_fix6(s):
    s = f5.patch_kern_shutdown_fix5(s)
    # 1. Tighten shutdown_guard watchdogs (15s -> 8s, 12s -> 3s).
    s = r1(s, 'clock_interval_to_deadline(15, NSEC_PER_SEC, &dl);', 'clock_interval_to_deadline(8, NSEC_PER_SEC, &dl);')
    s = r1(s, 'clock_interval_to_deadline(12, NSEC_PER_SEC, &dl);', 'clock_interval_to_deadline(3, NSEC_PER_SEC, &dl);')
    s = s.replace('15s willshutdown', '8s willshutdown')
    s = s.replace('12s reboot failsafe', '3s reboot failsafe')
    s = s.replace('12s failsafe', '3s failsafe')

    # 2. Fast-path read-only RAM-disk boots (var_store=0 && ufs_write=0) straight to force_reboot
    #    after IOSystemShutdownNotification(ProcessExit) returns.
    s = r1(
        s,
        '\tloader_log_line("hakios: reboot_kernel <- IOSystemShutdownNotification(ProcessExit)\\n");',
        '''\tloader_log_line("hakios: reboot_kernel <- IOSystemShutdownNotification(ProcessExit)\\n");
\tif ((howto & RB_PANIC) == 0) {
\t\textern boolean_t PE_parse_boot_argn(const char *arg_string, void *arg_ptr, int max_arg);
\t\tint hakios_vs = -1, hakios_uw = -1;
\t\t(void)PE_parse_boot_argn("var_store", &hakios_vs, sizeof(hakios_vs));
\t\t(void)PE_parse_boot_argn("ufs_write", &hakios_uw, sizeof(hakios_uw));
\t\tif (hakios_vs == 0 && hakios_uw == 0) {
\t\t\tloader_log_line("hakios: reboot_kernel readonly-ramdisk fast path -> force_reboot\\n");
\t\t\tgoto force_reboot;
\t\t}
\t}''',
    )

    # 3. Breadcrumbs for writable-disk boots (var_store=1 / ufs_write=1).
    s = r1(
        s,
        '\t\tstartTime = mach_absolute_time();\n\t\tproc_shutdown(TRUE);',
        '\t\tloader_log_line("hakios: reboot_kernel -> proc_shutdown(TRUE)\\n");\n\t\tstartTime = mach_absolute_time();\n\t\tproc_shutdown(TRUE);\n\t\tloader_log_line("hakios: reboot_kernel <- proc_shutdown(TRUE)\\n");',
    )
    s = r1(
        s,
        '\t\tstartTime = mach_absolute_time();\n\t\tsync((proc_t)NULL, (void *)NULL, (int *)NULL);',
        '\t\tloader_log_line("hakios: reboot_kernel -> sync()\\n");\n\t\tstartTime = mach_absolute_time();\n\t\tsync((proc_t)NULL, (void *)NULL, (int *)NULL);\n\t\tloader_log_line("hakios: reboot_kernel <- sync()\\n");',
    )
    s = r1(
        s,
        'force_reboot:\n',
        'force_reboot:\n\tloader_log_line("hakios: reboot_kernel at force_reboot\\n");\n',
    )
    return s


def patch_necp_fix6(s):
    return r1(
        s,
        '\t\t\t\tmaster_condition_negated_mask |= NECP_POLICY_CONDITION_LOCAL_NETWORKS;',
        '\t\t\t\t/* fix6: upstream xnu-12377 typo from pandora-ios 0008-bsd-net.patch (was 0x18). */\n\t\t\t\tmaster_condition_negated_mask |= NECP_KERNEL_CONDITION_LOCAL_NETWORKS;',
    )


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
        (Path('bsd/net/necp.c'), '6414ab599f4c60680e6c80670dab8da33af9f341e4ab4d35a3c0997b597fef06'),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f5.patch_touch_fix5
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f5.patch_haptic_fix5
    f4.PATCHERS[Path('bsd/net/necp.c')] = patch_necp_fix6
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'shutdown_guard armed 8s', b'shutdown_guard armed 3s',
        b'readonly-ramdisk fast path -> force_reboot',
        b'reboot_kernel at force_reboot',
        b'sys_reboot entry opt=',
        b'boost %s left to module/DSP',
    ):
        if m not in kb:
            raise ValueError(f'fix6 kernel missing marker {m!r}')
    print(f'FIX6 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
