"""Build audio21-fix29.apfs on top of audio21-fix28b.apfs.

Keeps ALL audio21-fix28b wins intact (static 10:09:30 Apple Clock, InputUI Jetsam fix,
fix27 Page 1 cache hooks, lsfix 1.5 s + CA_DISABLE_FILTER_MERGING=1, early timed,
chronod/lsd/deviceaccessd/nehelper/ctcategories Jetsam, cloudd EnableTransactions=False,
GMEM 55.3%, flat icons).

Adds Camera M2 userland:
- Compiles /lib/libdada-camera-media.dylib natively on macOS arm64e (rear wide OVX9100
  first, enable_front=False) from dada_camera_m2_fix35.stage_userland_sources().
- Installs firmware mode tables:
  * /fw/camera-ovx9100-ofilm-mode24.tab (20,696 B)
  * /fw/camera-ovx9100-sunny-mode24.tab (20,696 B)
  * /fw/camera-ov32b40-front-mode5.tab (9,656 B)
- Updates /etc/inject.conf to inject libdada-camera-media.dylib into mediaserverd cameracaptured.
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix28b.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix29.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
import dada_camera_m2_fix35 as cam_m2  # noqa: E402


def build_media_dylib_macos(stage: Path, out_path: Path) -> bytes:
    objs = []
    for src_name in ('inject_media.c', 'camera_device.c', 'camera_isp.c'):
        obj = stage / f'{Path(src_name).stem}.o'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-fblocks',
            '-Wno-deprecated-declarations', '-Wno-format',
            '-I', str(stage), '-c', str(stage / src_name), '-o', str(obj),
        ], check=True)
        objs.append(str(obj))
    subprocess.run([
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-dynamiclib',
        '-install_name', '/redwood/lib/libdada-camera-media.dylib',
        '-o', str(out_path), *objs,
        '-framework', 'CoreFoundation', '-framework', 'CoreMedia',
        '-framework', 'CoreVideo', '-framework', 'IOSurface',
        '-lobjc', '-lSystem', '-Wl,-undefined,dynamic_lookup',
    ], check=True)
    subprocess.run(['codesign', '-f', '-s', '-', str(out_path)], check=True)
    subprocess.run(['codesign', '--verify', '--strict', str(out_path)], check=True)
    data = out_path.read_bytes()
    assert data[:4] == b'\xcf\xfa\xed\xfe'
    return data


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix29-ramdisk-') as temp:
        tdir = Path(temp)
        stage = cam_m2.stage_userland_sources(tdir / 'cam-work', enable_front=False)
        media_bytes = build_media_dylib_macos(stage, tdir / 'libdada-camera-media.dylib')
        files['/lib/libdada-camera-media.dylib'] = (0o100755, 0, 0, media_bytes)
        print(f'built /lib/libdada-camera-media.dylib ({len(media_bytes)} B, rear wide OVX9100)')

        profiles = cam_m2.build_profiles()
        for prof_key, fw_name in (
            ('wide_ofilm', cam_m2.OFILM_WIDE_TAB),
            ('wide_sunny', cam_m2.SUNNY_WIDE_TAB),
            ('front_ov32b40', cam_m2.FRONT_TAB),
        ):
            raw, _ = profiles[prof_key]
            files[f'/fw/{fw_name}'] = (0o100644, 0, 0, raw)
            print(f'installed /fw/{fw_name} ({len(raw)} B)')

        im, iu, ig, iraw = files['/etc/inject.conf']
        lines = [ln for ln in iraw.decode('utf-8').splitlines() if ln.strip()]
        new_lines = []
        for ln in lines:
            if ln.startswith('/redwood/lib/libredwood-torch26.dylib '):
                print('inject.conf: dropped legacy', ln)
                continue
            if ln.startswith('/redwood/lib/libdada-camera-media.dylib '):
                continue
            new_lines.append(ln)
        new_lines.append('/redwood/lib/libdada-camera-media.dylib mediaserverd cameracaptured')
        new_inj = ('\n'.join(new_lines) + '\n').encode('utf-8')
        print(f'inject.conf size: {len(iraw)} -> {len(new_inj)} B (limit 4095 B)')
        assert len(new_inj) <= 4095, f'inject.conf too large: {len(new_inj)} B'
        files['/etc/inject.conf'] = (im, iu, ig, new_inj)

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert '/lib/libdada-camera-media.dylib' in out_files
    assert f'/fw/{cam_m2.OFILM_WIDE_TAB}' in out_files
    assert b'libdada-camera-media.dylib' in out_files['/etc/inject.conf'][3]
    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
