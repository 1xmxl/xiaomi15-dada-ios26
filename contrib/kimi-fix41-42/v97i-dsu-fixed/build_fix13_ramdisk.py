"""Build audio21-fix13.apfs on top of audio21-fix12.apfs.

Fixes:
1. Transparent Dock / Calendar / Clock-dial / Siri-Suggestions icons:
   - Root cause verified in live logs + RedwoodMetal binary + pandora-ios
     (components/metal/plugin/plugin/HakiosMetalCA.m:2258-2261):
     * `FORCE_SOFTWARE_RENDERER` does NOT exist in RedwoodMetal.bundle.
     * `/lib/NativeAdrenoMetal.clients` still listed `iconservicesagent`, so
       RedwoodMetal handed it the Adreno GPU device (`MiniIOSurface: opened by
       iconservicesagent[74]`).
     * RenderBox / IconRendering custom effects hit unlinked visible functions
       (`custom_fn`, `custom_blend`) on GPU and output blank/partial icons;
       without a Metal device, iconservicesagent rasterizes every icon cleanly
       on the CPU.
   - Removes `iconservicesagent` from `/lib/NativeAdrenoMetal.clients`.
   - Removes GPU-only `M2V_BLOCK_MB`, `M2V_SHADER_CACHE_MB`,
     `TU_DARWIN_HOST_IMPORT`, `TU_DARWIN_HOST_SELECTIVE` from
     `/LaunchDaemons/com.apple.iconservices.iconservicesagent.plist` (keeps
     `FORCE_SOFTWARE_RENDERER=1` and `Jetsam 512/512/512`).
2. TrollStore 393x852 compatibility canvas (`trollstore上下边`):
   - Removes empty `UILaunchScreen: {}` dict from
     `/Applications/TrollStore.app/Info.plist`, which overrides
     `UILaunchStoryboardName = 'LaunchScreen'` on iOS 14+/26.
3. Keeps ALL audio21-fix12 wins intact (`libdada-widget-lsfix.dylib`,
   `fix-trollstore`, `libdada-trollstore-edge.dylib`, `libhakios-p3.dylib`,
   `libhakios-nofp.dylib`, `libdada-mg-layout.dylib`, Jetsam bumps,
   RedwoodAudio, statusbar-clock, Wi-Fi, 5G).
"""
from hashlib import sha256
from pathlib import Path
import plistlib
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix12.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix13.apfs'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    keep_keys = [
        '/lib/RedwoodAudio.driver/RedwoodAudio',
        '/lib/libdada-statusbar-clock.dylib',
        '/bin/fix-trollstore',
        '/lib/libdada-widget-lsfix.dylib',
        '/lib/libdada-trollstore-edge.dylib',
        '/lib/libhakios-p3.dylib',
        '/lib/libhakios-nofp.dylib',
    ]
    keep_hashes = {k: sha256(files[k][3]).hexdigest() for k in keep_keys}

    # 1. Remove iconservicesagent from /lib/NativeAdrenoMetal.clients
    mc_path = '/lib/NativeAdrenoMetal.clients'
    mm, mu, mg, mraw = files[mc_path]
    lines = [ln.strip() for ln in mraw.decode('utf-8').splitlines() if ln.strip()]
    assert 'iconservicesagent' in lines, 'iconservicesagent not found in NativeAdrenoMetal.clients'
    new_lines = [ln for ln in lines if ln != 'iconservicesagent']
    new_mc = ('\n'.join(new_lines) + '\n').encode('utf-8')
    assert b'iconservicesagent' not in new_mc
    files[mc_path] = (mm, mu, mg, new_mc)
    print(f'updated {mc_path}: {len(lines)} -> {len(new_lines)} clients (removed iconservicesagent)')

    # 2. Clean GPU-only env vars from com.apple.iconservices.iconservicesagent.plist
    ip = '/LaunchDaemons/com.apple.iconservices.iconservicesagent.plist'
    im, iu, ig, iraw = files[ip]
    ipl = plistlib.loads(iraw)
    env = ipl.setdefault('EnvironmentVariables', {})
    removed = []
    for k in ('M2V_BLOCK_MB', 'M2V_SHADER_CACHE_MB', 'TU_DARWIN_HOST_IMPORT', 'TU_DARWIN_HOST_SELECTIVE'):
        if k in env:
            del env[k]
            removed.append(k)
    env['FORCE_SOFTWARE_RENDERER'] = '1'
    files[ip] = (im, iu, ig, plistlib.dumps(ipl, fmt=plistlib.FMT_BINARY, sort_keys=False))
    print(f'cleaned {ip}: removed {removed}, kept env={env}')

    # 3. Remove empty UILaunchScreen dict from TrollStore Info.plist
    tp = '/Applications/TrollStore.app/Info.plist'
    tm, tu, tg, traw = files[tp]
    tpl = plistlib.loads(traw)
    if 'UILaunchScreen' in tpl and tpl['UILaunchScreen'] == {}:
        del tpl['UILaunchScreen']
        print(f'patched {tp}: removed empty UILaunchScreen dict (UILaunchStoryboardName={tpl.get("UILaunchStoryboardName")!r})')
    else:
        raise AssertionError(f'unexpected UILaunchScreen in {tp}: {tpl.get("UILaunchScreen")!r}')
    files[tp] = (tm, tu, tg, plistlib.dumps(tpl, fmt=plistlib.FMT_XML, sort_keys=True))

    # Sanity check invariants
    for k, h in keep_hashes.items():
        assert sha256(files[k][3]).hexdigest() == h, f'unexpected change in {k}'

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix13-ramdisk-') as temp:
        apfs_work = Path(temp) / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    # Verify built output
    _, out_files = inventory(OUTPUT)
    out_mc = out_files[mc_path][3].decode('utf-8').splitlines()
    assert 'iconservicesagent' not in out_mc
    out_tp = plistlib.loads(out_files[tp][3])
    assert 'UILaunchScreen' not in out_tp and out_tp.get('UILaunchStoryboardName') == 'LaunchScreen'

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
