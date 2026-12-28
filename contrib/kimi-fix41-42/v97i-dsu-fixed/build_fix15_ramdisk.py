"""Build audio21-fix15.apfs on top of audio21-fix14.apfs.

Fixes remaining black/blank widgets (`其他小组件是永远都加载不出来的`):
1. Exact same root cause as iconservicesagent (verified in fix21 logs + screenshot!):
   - In fix21-fix14-after.png, the two widgets that rendered (`ShortcutsWidget` &
     `BatteryWidget`) are NOT in `/lib/NativeAdrenoMetal.clients`!
   - Meanwhile `SBRendererService`, `WidgetRenderer_Default`,
     `WidgetRenderer_Activities`, `WeatherWidget`, `CalendarWidgetExtension`,
     `WorldClockWidget`, and `chronod` WERE all in `/lib/NativeAdrenoMetal.clients`.
   - `SBRendererService[273]` was even Jetsam-killed (`JETSAM_REASON_MEMORY_PERPROCESSLIMIT`)
     after 19.9 s from RedwoodMetal GPU heap overhead!
   - Removes those 7 widget-rendering processes from `/lib/NativeAdrenoMetal.clients`
     so all widgets render cleanly on CPU (zero RenderBox `custom_fn`/`custom_blend`
     black tiles, zero SBRendererService GPU Jetsam kills). Full apps (SpringBoard,
     backboardd, PosterBoard, Safari, Weather, MobileCal, MobileTimer, etc.) remain
     100% GPU-accelerated.
2. Adds `MusicWidgets` to `/redwood/lib/libhakios-nofp.dylib` in `/etc/inject.conf`
   (eliminates `com.apple.fairplayd` lookup failures seen on `MusicWidgets[334]`).
3. Adds `MusicWidgets` and `news.tag` to `/redwood/lib/libdada-widget-lsfix.dylib`
   in `/etc/inject.conf`.
4. Keeps ALL audio21-fix14 wins intact (iconservicesagent CPU icons,
   libredwood26_chrono v3, libdada-clock-still, libhakios-p3, RedwoodAudio, Wi-Fi, 5G).
"""
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix14.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix15.apfs'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

REMOVE_METAL_CLIENTS = {
    'chronod',
    'SBRendererService',
    'WidgetRenderer_Default',
    'WidgetRenderer_Activities',
    'WeatherWidget',
    'CalendarWidgetExtension',
    'WorldClockWidget',
}


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    keep_keys = [
        '/lib/RedwoodAudio.driver/RedwoodAudio',
        '/lib/libdada-statusbar-clock.dylib',
        '/lib/libdada-widget-lsfix.dylib',
        '/lib/libredwood26_chrono.dylib',
        '/lib/libdada-clock-still.dylib',
        '/lib/libhakios-p3.dylib',
        '/lib/libhakios-nofp.dylib',
    ]
    keep_hashes = {k: sha256(files[k][3]).hexdigest() for k in keep_keys}

    # 1. Remove widget renderers & widget extensions from /lib/NativeAdrenoMetal.clients
    mc_path = '/lib/NativeAdrenoMetal.clients'
    mm, mu, mg, mraw = files[mc_path]
    lines = [ln.strip() for ln in mraw.decode('utf-8').splitlines() if ln.strip()]
    removed = [ln for ln in lines if ln in REMOVE_METAL_CLIENTS]
    new_lines = [ln for ln in lines if ln not in REMOVE_METAL_CLIENTS]
    assert len(removed) == len(REMOVE_METAL_CLIENTS), f'expected {REMOVE_METAL_CLIENTS}, removed {removed}'
    new_mc = ('\n'.join(new_lines) + '\n').encode('utf-8')
    files[mc_path] = (mm, mu, mg, new_mc)
    print(f'updated {mc_path}: {len(lines)} -> {len(new_lines)} clients (removed {removed})')

    # 2. Update /etc/inject.conf: add MusicWidgets to nofp; add MusicWidgets & news.tag to lsfix
    im, iu, ig, iraw = files['/etc/inject.conf']
    entries = [e.strip() for e in iraw.decode('utf-8').strip().rstrip(';').split(';') if e.strip()]
    new_entries = []
    nofp_updated = False
    lsfix_updated = False
    for e in entries:
        if e.startswith('/redwood/lib/libhakios-nofp.dylib '):
            if 'MusicWidgets' not in e.split():
                e = e + ' MusicWidgets'
            nofp_updated = True
        elif e.startswith('/redwood/lib/libdada-widget-lsfix.dylib '):
            toks = e.split()
            for extra in ('MusicWidgets', 'news.tag'):
                if extra not in toks:
                    toks.append(extra)
            e = ' '.join(toks)
            lsfix_updated = True
        new_entries.append(e)
    assert nofp_updated and lsfix_updated, f'nofp={nofp_updated} lsfix={lsfix_updated}'
    new_inject = (';'.join(new_entries) + '\n').encode('utf-8')
    assert len(new_inject) < 16384
    files['/etc/inject.conf'] = (im, iu, ig, new_inject)
    print(f'updated /etc/inject.conf ({len(iraw)} -> {len(new_inject)} / 16384 B)')

    for k, h in keep_hashes.items():
        assert sha256(files[k][3]).hexdigest() == h, f'unexpected change in {k}'

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix15-ramdisk-') as temp:
        apfs_work = Path(temp) / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    # Verify built output
    _, out_files = inventory(OUTPUT)
    out_mc = set(out_files[mc_path][3].decode('utf-8').splitlines())
    assert out_mc.isdisjoint(REMOVE_METAL_CLIENTS)
    assert 'iconservicesagent' not in out_mc
    assert 'SpringBoard' in out_mc and 'backboardd' in out_mc
    out_inj = out_files['/etc/inject.conf'][3].decode('utf-8')
    assert 'MusicWidgets' in out_inj and 'news.tag' in out_inj

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
