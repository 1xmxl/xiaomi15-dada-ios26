"""Build offline Wi-Fi diagnostics using the Dada iOS 26 kernel and firmware."""

import os
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from struct import pack, unpack_from
from subprocess import check_output, run
from tempfile import TemporaryDirectory
from types import FunctionType
from zlib import crc32


OUTPUT = Path(__file__).resolve().parent
WORK = OUTPUT.parent
PROJECT = Path('G:/15系统/ios26-dada')
FIRMWARE = PROJECT / 'firmware/dada-daily-reference/wifi'
BLOCK = 4096
FIRST_LBA = 5_016_576
LOG_LBA = 5_015_808
READ_LIMIT = 80 * 1024**2
BASE_ARGS = 'cpus=8 debug=0x8 rd=md0 ufs=2 ufs_native=1 dada_system=darwin loader_return_after=52'
MODES = {'off': 0, 'probe': 1, 'on': 4}
EXPECTED_FIRMWARE = {
    'amss.bin', 'amss20.bin', 'aux_ucode.elf', 'aux_ucode20.elf', 'bd_o3.elf',
    'phy_ucode.elf', 'phy_ucode20.elf', 'qdss_trace_config_v2.cfg', 'regdb_xiaomi.bin',
}


def build_ramdisk(stage, firmware_dirs):
    previous_dir = Path.cwd()
    os.chdir(PROJECT)
    try:
        packer = run_path('F:/15-ios-2/metal-encode-20261204/pack.py')
        inventory = packer['ctx']['read_inventory']
        read = lambda path, name: inventory(path.read_bytes(), stage / name)
        smoke, props, label = read(WORK / 'dada-gpt-smoke.apfs', 'smoke.apfs')
        daily, _, _ = read(WORK / 'dada-gpt-daily-ramdisk.apfs', 'daily.apfs')
        if '/fw' not in smoke:
            smoke['/fw'] = daily['/fw']
        for firmware_dir, expected in firmware_dirs:
            manifest = json.loads((firmware_dir / 'SHA256SUMS.json').read_text())
            assert set(manifest) == expected
            for name, digest in manifest.items():
                path = f'/fw/{name}'
                assert path not in smoke
                assert sha256(daily[path][3]).hexdigest() == digest
                assert daily[path][3] == (firmware_dir / name).read_bytes()
                smoke[path] = daily[path]
            print(f'{firmware_dir.name}: verified {len(manifest)} firmware files')
        ramdisk = packer['make_ram'](smoke, props, label, stage)
        assert read(ramdisk, 'wifi-verify.apfs')[0] == smoke
        return ramdisk.read_bytes()
    finally:
        os.chdir(previous_dir)


def loader_source(builder, first_lba, log_lba, read_limit, profiles):
    source = builder['loader_source']()
    assert source.count('const uint64_t first = 5000192;') == 1
    assert source.count('size > 0x03f00000u') == 1
    source = source.replace('const uint64_t first = 5000192;', f'const uint64_t first = {first_lba};')
    source = source.replace('size > 0x03f00000u', f'size > 0x{read_limit:08x}u')
    profiles = '\n'.join(
        f'\t{{ "view-{name}", "{args}" }},'
        for name, args in profiles.items()
    )
    profile_start = source.index('visual_profiles[] = {\n') + len('visual_profiles[] = {\n')
    profile_end = source.index('\n};', profile_start)
    source = source[:profile_start] + profiles + source[profile_end:]
    helper = f'''
static void
save_wifi_test_log(void)
{{
    efi_block_io *bio = partition_named("darwin");
    if (!bio || bio->media->block_size != 4096 || bio->media->last_block != 5242879 ||
        bio->media->read_only || !hc_list_is_uefis() || staged_len >= sizeof(out_buf)) {{
        return;
    }}
    uint64_t size = (staged_len + 1 + 4095) & ~4095ULL;
    memset(block_buffer, 0, size);
    memcpy(block_buffer, out_buf, staged_len);
    if (!EFI_ERROR(bio->write_blocks(bio, bio->media->media_id, {log_lba}, size, block_buffer))) {{
        bio->flush_blocks(bio);
    }}
}}

'''
    anchor = 'static int\nread_dada_disk_payload(void)'
    assert source.count(anchor) == 1
    source = source.replace(anchor, helper + anchor, 1)
    anchor = '\t\t\t\tdisk_boot_note("XNU returned to loader");'
    assert source.count(anchor) == 1
    source = source.replace(anchor, '\t\t\t\tsave_wifi_test_log();\n' + anchor, 1)
    return source


def build_launcher(builder, stage, first_lba, log_lba, read_limit, profiles):
    build = builder['build_loader']
    scope = build.__globals__ | {
        'OUTPUT': stage,
        'loader_source': lambda: loader_source(builder, first_lba, log_lba, read_limit, profiles),
    }
    boot = FunctionType(build.__code__, scope)()
    assert boot[:8] == b'ANDROID!' and unpack_from('<I', boot, 40)[0] == 4
    return boot


def build_images(builder, label, firmware_dirs, modes, first_lba, log_lba, read_limit,
                 *, kernel=WORK / 'dada-native-probe-kernel', boot_args=BASE_ARGS,
                 profiles=None):
    symbols = check_output([str(builder['LLVM'] / 'llvm-nm.exe'), str(kernel)])
    assert b' S _nw_wifi_start\n' in symbols and b' S _hakios_dada_wifi_init\n' in symbols
    if profiles is None:
        profiles = {name: f'{boot_args} {args}' for name, args in modes.items()}
    assert all(len(args) + 91 < 1024 for args in profiles.values())
    with TemporaryDirectory(dir=OUTPUT, prefix=f'{label}-build-') as tmp:
        stage = Path(tmp)
        ramdisk = stage / 'drivers.apfs'
        ramdisk.write_bytes(build_ramdisk(stage, firmware_dirs))
        payload = stage / 'drivers.bin'
        run(['python', str(builder['SOURCE'] / 'mkpayload.py'), '-o', str(payload),
             f'kernel={kernel}', f'ramdisk={ramdisk}', '--cmdline', boot_args + ' dadawifi=0'],
            check=True)
        data = payload.read_bytes()
        unpack = run_path(str(WORK / 'build-dada-eight-core-candidate.py'))['entries']
        entries = {name.rstrip(b'\0'): blob for name, _, blob in unpack(data)}
        assert entries[b'kernel'] == kernel.read_bytes() and entries[b'ramdisk'] == ramdisk.read_bytes()
        assert 4096 <= len(data) <= read_limit
        envelope = pack('<8sII', b'DADABOOT', len(data), crc32(data)).ljust(BLOCK, b'\0')
        envelope += data + bytes(-len(data) % BLOCK)
        existing = (OUTPUT / 'manual-disk-envelope.img').stat().st_size
        assert builder['FIRST_LBA'] * BLOCK + existing <= log_lba * BLOCK
        assert log_lba * BLOCK + 2 * 1024**2 <= first_lba * BLOCK
        assert first_lba * BLOCK + len(envelope) <= 20 * 1024**3
        boot = build_launcher(builder, stage, first_lba, log_lba, read_limit, profiles)

    for name, blob in [(f'ios26-{label}-boot-b-test.img', boot), (f'ios26-{label}-darwin-test.img', envelope)]:
        (OUTPUT / name).write_bytes(blob)
        print(f'{name}: {len(blob)} bytes SHA-256 {sha256(blob).hexdigest()}')
    print(f'Darwin payload LBA {first_lba}, return log LBA {log_lba}, 4096-byte blocks')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('target', nargs='?',
                        choices=('wifi', 'audio-bluetooth', 'merged', 'merged-sta-ps', 'wifi-recovery'),
                        default='wifi')
    parser.add_argument('--launcher-only', action='store_true')
    args = parser.parse_args()
    target = args.target
    if args.launcher_only and target not in ('merged', 'merged-sta-ps', 'wifi-recovery'):
        parser.error('--launcher-only requires a merged kernel target')
    builder = run_path(str(OUTPUT / 'build-manual-disk-candidate.py'))
    if target == 'wifi':
        modes = {f'wifi-{name}': f'dadawifi={mode}' for name, mode in MODES.items()}
        build_images(builder, target, [(FIRMWARE, EXPECTED_FIRMWARE)], modes,
                     FIRST_LBA, LOG_LBA, READ_LIMIT)
        return

    audio = FIRMWARE.with_name('audio')
    bluetooth = FIRMWARE.with_name('bluetooth')
    audio_files = {path.name for path in audio.glob('adsp*') if path.is_file()}
    bluetooth_files = {path.name for path in bluetooth.glob('gngbt*') if path.is_file()}
    assert len(audio_files) == 56 and len(bluetooth_files) == 65
    assert {'adsp.mdt', 'adsp_dtb.mdt'} <= audio_files and 'gngbtfw20.mbn' in bluetooth_files
    profile = builder['load_profile']().split()
    if target in ('merged', 'merged-sta-ps', 'wifi-recovery'):
        build_merged(builder, profile, [(FIRMWARE, EXPECTED_FIRMWARE), (audio, audio_files),
                                        (bluetooth, bluetooth_files)], args.launcher_only, target)
        return
    modes = {'peripherals-off': 'dadawifi=0'}
    for name in ('audio', 'bluetooth'):
        names = set(builder['VISUAL_TESTS'][name])
        args = [flag for flag in profile if flag.split('=', 1)[0] in names]
        assert {flag.split('=', 1)[0] for flag in args} == names
        args.insert(0, 'dadawifi=1' if name == 'bluetooth' else 'dadawifi=0')
        modes[f'{name}-on'] = ' '.join(args)
    first_lba, log_lba = 5_034_496, 5_033_984
    wifi_image = OUTPUT / 'ios26-wifi-darwin-test.img'
    assert FIRST_LBA * BLOCK + wifi_image.stat().st_size <= log_lba * BLOCK
    build_images(builder, target, [(audio, audio_files), (bluetooth, bluetooth_files)], modes,
                 first_lba, log_lba, 96 * 1024**2)


def build_merged(builder, profile, firmware, launcher_only=False, label='merged'):
    first_lba, log_lba = 5_061_120, 5_060_608
    previous = OUTPUT / 'ios26-audio-bluetooth-darwin-test.img'
    assert 5_034_496 * BLOCK + previous.stat().st_size <= log_lba * BLOCK
    boot = BASE_ARGS + ' ufs_native_only=1'
    profiles = {'baseline': f'{boot} dadawifi=0'}
    for name in ('display', 'bluetooth', 'wifi'):
        names = set(builder['VISUAL_TESTS'][name]) | set(builder['VISUAL_TESTS']['input'])
        flags = [flag for flag in profile if flag.split('=', 1)[0] in names]
        assert {flag.split('=', 1)[0] for flag in flags} == names
        if name == 'bluetooth':
            flags.insert(0, 'dadawifi=1')
        profiles[name] = ' '.join([boot, *flags])
    input_flags = set(builder['VISUAL_TESTS']['input'])
    input_args = [flag for flag in profile if flag.split('=', 1)[0] in input_flags]
    radio_probe = ' '.join([boot, 'dadawifi=1', *input_args])
    profiles['radio-probe'] = radio_probe
    profiles['wifi-link'] = ' '.join([boot, 'dadawifi=2', *input_args])
    profiles['wifi-link-rpmh'] = f"{profiles['wifi-link']} dada_rpmh=1"
    profiles['wifi-rpmh'] = f"{profiles['wifi']} dada_rpmh=1"
    profiles['wifi-noidleps'] = f"{profiles['wifi-rpmh']} dadawifi_noidleps=1"
    if label in ('merged-sta-ps', 'wifi-recovery'):
        profiles['wifi-skip-staps'] = f"{profiles['wifi-noidleps']} dadawifi_skip_staps=1"
    if label == 'wifi-recovery':
        profiles['wifi-credit-one'] = f"{profiles['wifi-skip-staps']} dadawifi_credits=1"
    profiles['wifi-display'] = f"{profiles['display']} dadawifi=4"
    for name, stage in (('bluetooth-power', 1), ('bluetooth-hci', 2), ('bluetooth-firmware', 3)):
        profiles[name] = f'{radio_probe} dadabt={stage}'
    integrated_flags = [
        flag for flag in profile
        if flag.split('=', 1)[0] not in {'dadabt', 'dadabt_fake'}
        and not flag.startswith(('exec_env=bluetoothd:', 'exec_swap=BlueTool:'))
    ]
    profiles['integrated'] = ' '.join([*integrated_flags, 'dadabt=0', 'ufs_native_only=1'])
    offline_flags = [flag for flag in integrated_flags if not flag.startswith('dadawifi=')]
    profiles['integrated-offline'] = ' '.join(
        [*offline_flags, 'dadawifi=0', 'dadabt=0', 'ufs_native_only=1', 'loader_return_after=52']
    )
    if launcher_only:
        assert all(len(args) + 91 < 1024 for args in profiles.values())
        with TemporaryDirectory(dir=OUTPUT, prefix='merged-loader-') as temp:
            image = build_launcher(builder, Path(temp), first_lba, log_lba, 128 * 1024**2, profiles)
        path = OUTPUT / f'ios26-{label}-boot-b-test.img'
        path.write_bytes(image)
        print(f'{path.name}: {len(image)} bytes SHA-256 {sha256(image).hexdigest()}')
        return
    kernel_name = {
        'merged': 'dada-merged-baseline-kernel-signed',
        'merged-sta-ps': 'dada-merged-wifi-sta-ps-kernel-signed',
        'wifi-recovery': 'dada-wifi-recovery-kernel-signed',
    }[label]
    kernel = WORK / 'github-driver-review' / kernel_name
    build_images(builder, label, firmware, {}, first_lba, log_lba, 128 * 1024**2,
                 kernel=kernel, boot_args=boot, profiles=profiles)


if __name__ == '__main__':
    main()
