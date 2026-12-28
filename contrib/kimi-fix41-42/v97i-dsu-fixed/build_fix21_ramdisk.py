"""Build audio21-fix21.apfs on top of audio21-fix20.apfs.

Merges safe SM8750/iOS 26.6.2 (23G90) userland wins from GIT-LINCC/nx789j-hakios-ios26:
1. `/bin/redwood-metal-primer` + `/LaunchDaemons/com.redwood.metal-primer.plist`:
   - Out-of-process crash-isolated Metal2Vulkan shader cache prewarmer
     (verified `dada`'s RedwoodMetal exports `redwood_metal_prime_worker_run`).
   - Runs as `mobile`, `ProcessType=Background`, `JetsamMemoryLimit=512`, `Priority=10`,
     default 90 s delay; opt-out via `gpu-prime=0`.
2. `/lib/libdada-ca-filter.dylib` (injected into `backboardd SpringBoard PosterBoard`):
   - Sets `CA_DISABLE_FILTER_MERGING=1` with 0 cmdline bytes (fixes Liquid Glass /
     blur 448 px Turnip GMEM bin-seam black bands & artifacts).
3. Keeps ALL audio21-fix20 wins intact (AegirPoster XR10->BGRA8 fix, libdada-anim-ease.dylib,
   ARC-safe lsfix, mobile-owned m2v cache dirs, FAKE_MEDIA_TOKEN=0/REAL_GET=0,
   SBRendererService 400/400/192 prio=120, _rw_schedule_samples ret, libhakios-mad.dylib,
   +14 nofp targets, 5 plist cleanups, 9-axis compass + auto-rotation + level).
"""
from hashlib import sha256
from pathlib import Path
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix20.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix21.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'
NX789J_USERLAND = Path(
    '${HOME}/.gemini/antigravity/brain/93f8da31-5906-4f7b-bf46-dd9a6ca0fce0'
    '/scratch/nx789j-hakios-ios26/userland'
)

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix21-ramdisk-') as temp:
        tdir = Path(temp)

        # 1. Build libdada-ca-filter.dylib (0 cmdline bytes for CA_DISABLE_FILTER_MERGING=1)
        ca_out = tdir / 'libdada-ca-filter.dylib'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-Wall',
            '-dynamiclib', '-install_name', '/redwood/lib/libdada-ca-filter.dylib',
            '-o', str(ca_out), str(WAVEC / 'dada_ca_filter.c'),
            '-lSystem',
        ], check=True)
        subprocess.run(['codesign', '-f', '-s', '-', str(ca_out)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(ca_out)], check=True)
        ca_bytes = ca_out.read_bytes()
        assert ca_bytes[:4] == b'\xcf\xfa\xed\xfe' and b'CA_DISABLE_FILTER_MERGING' in ca_bytes
        files['/lib/libdada-ca-filter.dylib'] = (0o100755, 0, 0, ca_bytes)
        (WAVEC / 'libdada-ca-filter.dylib').write_bytes(ca_bytes)
        print(f'compiled /lib/libdada-ca-filter.dylib ({len(ca_bytes)} B)')

        ic_path = '/etc/inject.conf'
        im, iu, ig, iraw = files[ic_path]
        ic_text = iraw.decode('utf-8').rstrip('\n')
        if '/redwood/lib/libdada-ca-filter.dylib' not in ic_text:
            ic_text = f'{ic_text};/redwood/lib/libdada-ca-filter.dylib backboardd SpringBoard PosterBoard'
        ic_out = (ic_text + '\n').encode('utf-8')
        assert len(ic_out) < 16384
        files[ic_path] = (im, iu, ig, ic_out)
        print(f'updated {ic_path}: {len(iraw)} -> {len(ic_out)} B (+libdada-ca-filter.dylib)')

        # 2. Build redwood-metal-primer + LaunchDaemon plist
        primer_out = tdir / 'redwood-metal-primer'
        subprocess.run([
            'clang++', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-Wall', '-fobjc-arc',
            '-o', str(primer_out), str(NX789J_USERLAND / 'redwood_metal_primer.mm'),
            '-framework', 'Foundation', '-framework', 'Metal', '-lobjc', '-lSystem',
        ], check=True)
        subprocess.run(['codesign', '-f', '-s', '-', str(primer_out)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(primer_out)], check=True)
        primer_bytes = primer_out.read_bytes()
        assert primer_bytes[:4] == b'\xcf\xfa\xed\xfe' and b'redwood_metal_prime_worker_run' in primer_bytes
        files['/bin/redwood-metal-primer'] = (0o100755, 0, 0, primer_bytes)
        (WAVEC / 'redwood-metal-primer').write_bytes(primer_bytes)
        print(f'compiled /bin/redwood-metal-primer ({len(primer_bytes)} B)')

        plist_xml = (NX789J_USERLAND / 'com.redwood.metal-primer.plist').read_bytes()
        pl = plistlib.loads(plist_xml)
        pl_bin = plistlib.dumps(pl, fmt=plistlib.FMT_BINARY, sort_keys=False)
        files['/LaunchDaemons/com.redwood.metal-primer.plist'] = (0o100644, 0, 0, pl_bin)
        print('staged /LaunchDaemons/com.redwood.metal-primer.plist')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert '/bin/redwood-metal-primer' in out_files
    assert '/LaunchDaemons/com.redwood.metal-primer.plist' in out_files
    assert '/lib/libdada-ca-filter.dylib' in out_files
    assert 'libdada-ca-filter.dylib' in out_files[ic_path][3].decode('utf-8')

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
