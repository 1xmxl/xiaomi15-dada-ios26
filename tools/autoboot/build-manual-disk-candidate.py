"""Build a Dada loader and its on-device payload for a manually triggered boot."""

from hashlib import file_digest, sha256
from pathlib import Path
from runpy import run_path
from struct import pack
from subprocess import run
from zlib import crc32


OUTPUT = Path(__file__).resolve().parent
WORK = OUTPUT.parent
SOURCE = Path('G:/15系统/ios26-dada/sources/hakios-arm64e-dada/base/xnuloader')
LLVM = Path('C:/Program Files/LLVM/bin')
PROFILE = Path('F:/15-ios-2/dada-dualboot-daily/dada-partition-eight-core-native-readonly.bin')
BLOCK = 4096
FIRST_LBA = 5_000_192
READ_LIMIT = 0x03f00000
VISUAL_TESTS = {
    'baseline': (),
    'cpu': ('dadacpu', 'dadacpu_dynamic', 'dadacpu_khz'),
    'gpu': ('dadagpu', 'dadagpu_dynamic', 'dadagpu_mhz'),
    'display': ('dadagpu', 'dadagpu_keep', 'metal', 'metal_procs', 'caenv', 'fbwidth', 'fbheight',
                'fb_hz', 'dadascan', 'dadascan_async', 'fb_scanout_parallel', 'fb_threads', 'dada_compositor',
                'fb_scanout_changed_rows'),
    'input': ('dadatouch', 'dadabuttons'),
    'audio': ('adsp', 'dadaadsp', 'dadaamp', 'dadaaudio', 'dadamic'),
    'bluetooth': ('dadabt', 'dadabt_fake', 'exec_env', 'exec_swap'),
    'wifi': ('dadawifi',),
    'thermal': ('dadatherm', 'dadahot', 'dadacool', 'dadatoohot'),
}


def visual_profiles():
    flags = load_profile().split()
    base = 'cpus=8 debug=0x8 rd=md0 ufs=2 ufs_native=1 dada_system=darwin loader_return_after=36'
    profiles = []
    for name, keys in VISUAL_TESTS.items():
        matches = [flag for flag in flags if flag.split('=', 1)[0] in keys]
        assert {flag.split('=', 1)[0] for flag in matches} == set(keys)
        profile = ' '.join([base, *matches])
        assert len(profile) + 90 < 1024
        profiles.append(f'\t{{ "view-{name}", "{profile}" }},')
    return '\n'.join(profiles)


def load_profile():
    manifest = PROFILE.with_name(f'SHA256-{PROFILE.stem}.txt')
    with PROFILE.open('rb') as stream:
        assert file_digest(stream, 'sha256').hexdigest() == manifest.read_text().split()[0]
    entries = run_path(str(WORK / 'build-dada-eight-core-candidate.py'))['entries']
    fields = {name.rstrip(b'\0'): data for name, _, data in entries(PROFILE.read_bytes())}
    profile = fields[b'cmdline'].rstrip(b'\0').decode('ascii')
    flags = profile.split()
    assert {'cpus=8', 'dada_system=darwin', 'ufs_native=1', 'dadacpu_dynamic=1',
            'dadagpu_dynamic=1', 'dadahot=900'} <= set(flags)
    assert not any(flag.startswith(('bootcpu=', 'loader_return_after=', 'ufs_write=')) for flag in flags)
    assert len(profile) + 90 < 1024
    return profile


def build_disk_payload():
    payload = OUTPUT / 'manual-disk-payload.bin'
    profile = load_profile()
    run(['python', str(SOURCE / 'mkpayload.py'), '-o', str(payload),
         f'kernel={WORK / "dada-native-probe-kernel"}',
         f'ramdisk={WORK / "dada-gpt-smoke.apfs"}', '--cmdline', profile], check=True)
    data = payload.read_bytes()
    assert len(data) <= READ_LIMIT
    header = pack('<8sII', b'DADABOOT', len(data), crc32(data)).ljust(BLOCK, b'\0')
    image = header + data + bytes(-len(data) % BLOCK)
    assert FIRST_LBA * BLOCK > 19_901_186_048
    assert FIRST_LBA * BLOCK + len(image) <= 20 * 1024**3
    return image


def loader_source():
    reference = (WORK / 'dada-disk-launcher.c').read_text(encoding='utf-8')
    helper_start = reference.index('static void\ndisk_boot_note(const char *note)')
    helper_end = reference.index('static int\nparse_payload(', helper_start)
    helper = reference[helper_start:helper_end]
    assert f'const uint64_t first = {FIRST_LBA};' in helper
    assert f'size > 0x{READ_LIMIT:08x}u' in helper
    source = (WORK / 'dada-native-ufs-source/xnuloader/loader.c').read_text(encoding='utf-8')
    source = source.replace('static int\nparse_payload(', helper + 'static int\nparse_payload(', 1)
    source = source.replace('static int\nrun_kernel(',
                            'static int report_disk_boot;\nstatic const char *disk_profile_override;\n\n'
                            'static const struct { const char *mode; const char *args; } visual_profiles[] = {\n'
                            + visual_profiles() + '\n};\n\n'
                            'static int\nrun_kernel(', 1)
    anchor = '\tif (!have_checkpoint) {\n\t\tcheckpoint = pi.checkpoint;'
    assert source.count(anchor) == 1
    source = source.replace(anchor, '\tif (disk_profile_override) {\n\t\tpi.cmdline = disk_profile_override;\n\t}\n'
                            + anchor, 1)
    watchdog_args = 'if (wdt_armed && PLAT != &platform_dada) {'
    assert source.count(watchdog_args) == 1
    source = source.replace(watchdog_args,
                            'if (wdt_armed && ((report_disk_boot && kernel_mpidr == this_mpidr) || PLAT != &platform_dada)) {')
    watchdog_handoff = 'if (PLAT != &platform_dada) {\n\t\twdt_set_ms(60000);'
    assert source.count(watchdog_handoff) == 1
    source = source.replace(watchdog_handoff,
                            'if ((report_disk_boot && kernel_mpidr == this_mpidr) || PLAT != &platform_dada) {\n\t\twdt_set_ms(60000);')
    jump = '\tprint("jumping to %x\\n", entry_va + slide);'
    assert source.count(jump) == 1
    source = source.replace(jump, jump + '''
\tif (report_disk_boot) {
\t\tdisk_boot_note("XNU handoff");
\t\t/* XNU checks that UEFI's last storage command was a read. */
\t\tefi_block_io *darwin = partition_named("darwin");
\t\tif (!darwin || darwin->media->block_size != 4096 ||
\t\t    EFI_ERROR(darwin->read_blocks(darwin, darwin->media->media_id, 0, 4096, block_buffer))) {
\t\t\tprint("could not prepare the UFS read handoff\\n");
\t\t\treturn 0;
\t\t}
\t}
''', 1)
    original = '\t\t} else if (starts_with(cmd, "oem run") || starts_with(cmd, "oem selftest")) {'
    replacement = '''\t\t} else if (str_eq(cmd, "oem run-disk") || starts_with(cmd, "oem run-disk ")) {
\t\t\tconst char *arg = str_eq(cmd, "oem run-disk") ? "" : cmd + sizeof("oem run-disk ") - 1;
\t\t\tuint64_t checkpoint = parse_number(arg, 10);
\t\t\tstatic char timed_profile[BOOT_LINE_LENGTH - 90];
\t\t\tlog_len = 0;
\t\t\tif (!read_dada_disk_payload()) {
\t\t\t\tdisk_boot_note("On-device payload rejected");
\t\t\t\tfb_reply("FAIL", "invalid on-device payload");
\t\t\t\treturn;
\t\t\t}
\t\t\tif (starts_with(arg, "view-")) {
\t\t\t\tfor (uint64_t i = 0; i < sizeof(visual_profiles) / sizeof(visual_profiles[0]); i++) {
\t\t\t\t\tif (str_eq(arg, visual_profiles[i].mode)) {
\t\t\t\t\t\tdisk_profile_override = visual_profiles[i].args;
\t\t\t\t\t\tbreak;
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tif (!disk_profile_override) {
\t\t\t\t\tfb_reply("FAIL", "unknown visual test mode");
\t\t\t\t\treturn;
\t\t\t\t}
\t\t\t} else if (str_eq(arg, "minimal")) {
\t\t\t\tdisk_profile_override =
\t\t\t\t    "cpus=8 debug=0x8 rd=md0 ufs=2 ufs_native=1 dada_system=darwin loader_return_after=22";
\t\t\t} else if (str_eq(arg, "timed") || str_eq(arg, "trace") ||
\t\t\t    str_eq(arg, "no-media") || str_eq(arg, "no-peripherals")) {
\t\t\t\tstruct payload_info diagnostic;
\t\t\t\tint trace = str_eq(arg, "trace");
\t\t\t\tconst char *suffix = trace ? " bootcpu=2 loader_return_after=26" : " loader_return_after=22";
\t\t\t\tif (!parse_payload(&diagnostic, 0)) {
\t\t\t\t\tfb_reply("FAIL", "cannot read the on-device boot arguments");
\t\t\t\t\treturn;
\t\t\t\t}
\t\t\t\tuint64_t len = str_len(diagnostic.cmdline);
\t\t\t\tuint64_t suffix_len = str_len(suffix) + 1;
\t\t\t\tif (len + suffix_len > sizeof(timed_profile)) {
\t\t\t\t\tfb_reply("FAIL", "no room for the diagnostic timer");
\t\t\t\t\treturn;
\t\t\t\t}
\t\t\t\tmemcpy(timed_profile, diagnostic.cmdline, len);
\t\t\t\tconst char *const media[] = {"dadagpu", "metal", "caenv=", "dadacompositor=",
\t\t\t\t    "dadascan", "fb_", "fbwidth=", "fbheight=", "dadaddr="};
\t\t\t\tconst char *const peripherals[] = {"adsp=", "dadaadsp=", "dadaaudio=", "dadaamp=",
\t\t\t\t    "dadamic=", "dadagauge=", "dadabt", "dadawifi=", "exec_env=", "exec_swap="};
\t\t\t\tconst char *const *prefixes = NULL;
\t\t\t\tuint64_t prefix_count = 0;
\t\t\t\tif (str_eq(arg, "no-media")) {
\t\t\t\t\tprefixes = media;
\t\t\t\t\tprefix_count = sizeof(media) / sizeof(media[0]);
\t\t\t\t} else if (str_eq(arg, "no-peripherals")) {
\t\t\t\t\tprefixes = peripherals;
\t\t\t\t\tprefix_count = sizeof(peripherals) / sizeof(peripherals[0]);
\t\t\t\t}
\t\t\t\tfor (uint64_t start = 0; start < len && prefix_count != 0;) {
\t\t\t\t\tuint64_t end = start;
\t\t\t\t\twhile (end < len && timed_profile[end] != ' ') {
\t\t\t\t\t\tend++;
\t\t\t\t\t}
\t\t\t\t\tfor (uint64_t i = 0; i < prefix_count; i++) {
\t\t\t\t\t\tuint64_t count = str_len(prefixes[i]);
\t\t\t\t\t\tif (end - start >= count && memcmp(timed_profile + start, prefixes[i], count) == 0) {
\t\t\t\t\t\t\tmemset(timed_profile + start, ' ', end - start);
\t\t\t\t\t\t\tbreak;
\t\t\t\t\t\t}
\t\t\t\t\t}
\t\t\t\t\tstart = end + 1;
\t\t\t\t}
\t\t\t\tif (trace) {
\t\t\t\t\tconst char native[] = "ufs_native=1";
\t\t\t\t\tfor (uint64_t i = 0; i + sizeof(native) - 1 <= len; i++) {
\t\t\t\t\t\tif ((i == 0 || timed_profile[i - 1] == ' ') &&
\t\t\t\t\t\t    memcmp(timed_profile + i, native, sizeof(native) - 1) == 0 &&
\t\t\t\t\t\t    (i + sizeof(native) - 1 == len || timed_profile[i + sizeof(native) - 1] == ' ')) {
\t\t\t\t\t\t\tmemset(timed_profile + i, ' ', sizeof(native) - 1);
\t\t\t\t\t\t\tbreak;
\t\t\t\t\t\t}
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tmemcpy(timed_profile + len, suffix, suffix_len);
\t\t\t\tdisk_profile_override = timed_profile;
\t\t\t} else if (str_eq(arg, "cpu")) {
\t\t\t\tdisk_profile_override =
\t\t\t\t    "cpus=8 debug=0x8 rd=md0 ufs=2 ufs_native=1 dada_system=darwin "
\t\t\t\t    "dadacpu=3 dadacpu_dynamic=1 dadacpu_khz=0 loader_return_after=22";
\t\t\t} else if (str_eq(arg, "gpu")) {
\t\t\t\tdisk_profile_override =
\t\t\t\t    "cpus=8 debug=0x8 rd=md0 ufs=2 ufs_native=1 dada_system=darwin "
\t\t\t\t    "dadagpu=6 dadagpu_dynamic=1 dadagpu_mhz=0 loader_return_after=22";
\t\t\t} else if (str_eq(arg, "cpu-gpu")) {
\t\t\t\tdisk_profile_override =
\t\t\t\t    "cpus=8 debug=0x8 rd=md0 ufs=2 ufs_native=1 dada_system=darwin "
\t\t\t\t    "dadacpu=3 dadacpu_dynamic=1 dadacpu_khz=0 "
\t\t\t\t    "dadagpu=6 dadagpu_dynamic=1 dadagpu_mhz=0 loader_return_after=22";
\t\t\t} else if (str_eq(arg, "performance")) {
\t\t\t\tdisk_profile_override =
\t\t\t\t    "cpus=8 rd=md0 ufs=2 ufs_native=1 dada_system=darwin "
\t\t\t\t    "dadacpu=3 dadacpu_dynamic=1 dadacpu_khz=0 "
\t\t\t\t    "dadagpu=6 dadagpu_keep=1 dadagpu_dynamic=1 dadagpu_mhz=0 dadagpu_bin=1 dadagpu_fuse=1 "
\t\t\t\t    "dadatherm=0 dadahot=900 dadacool=850 dadatoohot=950 "
\t\t\t\t    "epoch=1796309165 dadatouch=1 dadabuttons=1 loader_return_after=22";
\t\t\t}
\t\t\tdisk_boot_note("On-device payload verified");
\t\t\tset_result("running", checkpoint, 0);
\t\t\tfb_reply("OKAY", "");
\t\t\treport_disk_boot = 1;
\t\t\tint started = run_kernel(checkpoint != 0, checkpoint);
\t\t\treport_disk_boot = 0;
\t\t\tdisk_profile_override = NULL;
\t\t\tif (!started) {
\t\t\t\tdisk_boot_note("XNU not started");
\t\t\t\tset_result("not-started", 0, 0);
\t\t\t\tcompose_logs(NULL, 0);
\t\t\t} else if (checkpoint && loader_ctx[CTX_REASON] == 2 && loader_ctx[CTX_ESR] == checkpoint) {
\t\t\t\tdisk_boot_note("XNU reached requested checkpoint");
\t\t\t} else {
\t\t\t\tdisk_boot_note("XNU returned to loader");
\t\t\t}
''' + original
    assert source.count(original) == 1
    return source.replace(original, replacement)


def build_loader():
    path = OUTPUT / 'manual-disk-loader.c'
    path.write_text(loader_source(), encoding='utf-8')
    obj, efi = path.with_suffix('.obj'), path.with_suffix('.efi')
    run([str(LLVM / 'clang.exe'), '--target=aarch64-unknown-windows', '-ffreestanding',
         '-fno-builtin', '-fno-stack-protector', '-fshort-wchar', '-mgeneral-regs-only', '-O1',
         '-DPAYLOAD_BASE=0xA8000000ULL', '-DPAYLOAD_MAX_SIZE=0x10000000ULL',
         '-I', str(SOURCE), '-c', str(path), '-o', str(obj)], check=True)
    run([str(LLVM / 'lld-link.exe'), '/subsystem:efi_application', '/entry:efi_main',
         '/nodefaultlib', '/base:0xA1000000', f'/out:{efi}', str(obj)], check=True)
    payload = path.with_suffix('.bin')
    run(['python', str(SOURCE / 'mkpayload.py'), '-o', str(payload),
         f'loader.efi={efi}', '--usb'], check=True)
    rebuild = run_path(str(WORK / 'build-dada-eight-core-loader.py'))['rebuild_boot']
    return rebuild(payload.read_bytes())


def main():
    products = {'manual-disk-visual-launcher.img': build_loader(),
                'manual-disk-envelope.img': build_disk_payload()}
    for name, data in products.items():
        (OUTPUT / name).write_bytes(data)
        print(f'{name} {len(data)} bytes, SHA-256 {sha256(data).hexdigest()}')


if __name__ == '__main__':
    main()
