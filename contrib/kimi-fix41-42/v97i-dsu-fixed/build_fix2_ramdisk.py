"""Build audio21-fix2.apfs on macOS from audio21-en3f.apfs:
- Preserves audio21's exact RedwoodAudio and libdada-statusbar-clock.dylib.
- Rebuilds libdada-widget-spotlight.dylib with FORCE_SOFTWARE_RENDERER=1 ONLY on iconservicesagent
  (NOT SpringBoard, keeping hardware-accelerated 120Hz scrolling!).
- Updates libredwood26_chrono.dylib (all 9 watchdog widgets blocked) and enables guard in chronod.plist.
- Cleans NO_* plist keys and removes colliding HomeScreenSuggestion MachService in duetexpertd.plist.
- Disables analyticsd respawn loop in com.apple.analyticsd.plist.
- Wraps com.redwood.trollstore-register.plist via /redwood/bin/fix-trollstore so it runs directly
  after trollstorehelper register-system, logs exact perms to /dev/console, and fixes 0755.
"""
from hashlib import sha256
import json
from pathlib import Path
import plistlib
import struct
from tempfile import TemporaryDirectory

from build_call_log_ramdisk import build_library
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory
from build_torch_pair import LINKER, sign_macho, verify_bridge_signature, wsl

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-en3f.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix2.apfs'
FULL_SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'

EXTRA_WATCHDOG_WIDGETS = (
    b'com.apple.Home.HomeWidget.Interactive',
    b'com.apple.mobilemail.MailWidgetExtension',
    b'com.apple.journal.widgets',
    b'com.apple.AdaptiveMusicApp.AdaptiveMusicWidget',
    b'com.apple.Health.HealthMedicationsWidgetExtension',
)
WIDGET_SPOTLIGHT_TARGETS = (
    'SpringBoard Spotlight searchd iconservicesagent '
    'WidgetRenderer_Default WidgetRenderer_Activities'
)


def build_chrono_library(work):
    source = HERE / 'inject_chrono26_dada.c'
    obj = work / 'inject_chrono26_dada.o'
    output = work / 'libredwood26_chrono.dylib'
    wsl('clang-21', '-target', 'arm64e-apple-ios16.5', '-isysroot', str(FULL_SDK), '-Os',
        '-fblocks', '-fno-omit-frame-pointer', '-c', str(source), '-o', str(obj))
    wsl(str(LINKER), '-arch', 'arm64e', '-platform_version', 'ios', '16.5', '26.0',
        '-dylib', '-install_name', '/redwood/lib/libredwood26_chrono.dylib',
        '-syslibroot', str(FULL_SDK),
        '-framework', 'CoreFoundation', '-framework', 'ImageIO', '-framework', 'VideoToolbox',
        '-lobjc', '-lSystem', str(obj), '-no_adhoc_codesign', '-o', str(output))
    sign_macho(output)
    data = output.read_bytes()
    magic, cpu, subtype, kind = struct.unpack_from('<4I', data)
    if (magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x0100000c, 2, 6):
        raise ValueError('Expected an arm64e library for libredwood26_chrono.dylib')
    verify_bridge_signature(data)
    missing = [bid.decode('ascii') for bid in EXTRA_WATCHDOG_WIDGETS if bid not in data]
    if missing:
        raise ValueError(f'Missing blocked widgets: {missing}')
    return data


def build_executable(work, name, source):
    obj = work / (source.stem + '.o')
    output = work / name
    wsl('clang-21', '-target', 'arm64e-apple-ios16.5', '-isysroot', str(FULL_SDK), '-Os',
        '-c', str(source), '-o', str(obj))
    wsl(str(LINKER), '-arch', 'arm64e', '-platform_version', 'ios', '16.5', '26.0',
        '-syslibroot', str(FULL_SDK), '-lSystem', str(obj), '-no_adhoc_codesign', '-o', str(output))
    sign_macho(output)
    data = output.read_bytes()
    magic, cpu, subtype, kind = struct.unpack_from('<4I', data)
    if (magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x0100000c, 2, 2):
        raise ValueError(f'Expected an arm64e executable for {name}')
    verify_bridge_signature(data)
    return data


def patch_plist(files, path, fn):
    mode, uid, gid, raw = files[path]
    job = plistlib.loads(raw)
    fn(job)
    files[path] = (mode, uid, gid, plistlib.dumps(job, fmt=plistlib.FMT_BINARY, sort_keys=False))


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)
    changed = []

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix2-ramdisk-') as temp:
        work = Path(temp)
        chrono_bytes = build_chrono_library(work)

        # Build widget/spotlight dylib WITHOUT forcing software rendering on SpringBoard!
        ws_src = (HERE / 'dada_widget_spotlight.c').read_text(encoding='utf-8')
        old_line = '\tif (strcmp(name, "SpringBoard") == 0 || strcmp(name, "iconservicesagent") == 0) {'
        new_line = '\tif (strcmp(name, "iconservicesagent") == 0) {'
        if ws_src.count(old_line) != 1:
            raise ValueError('Unexpected dada_widget_spotlight.c anchor')
        ws_patched = work / 'dada_widget_spotlight_hw_sb.c'
        ws_patched.write_text(ws_src.replace(old_line, new_line, 1), encoding='utf-8')
        widget_bytes = build_library(work, 'libdada-widget-spotlight.dylib',
                                     [ws_patched], ('-lobjc',))

        fix_ts_bytes = build_executable(work, 'fix-trollstore', HERE / 'dada_fix_trollstore.c')

        # 1. Update libredwood26_chrono.dylib + chronod.plist
        cmode, cuid, cgid, _ = files['/lib/libredwood26_chrono.dylib']
        files['/lib/libredwood26_chrono.dylib'] = (cmode, cuid, cgid, chrono_bytes)
        changed.append('/lib/libredwood26_chrono.dylib')

        def fix_chronod(job):
            env = job.get('EnvironmentVariables')
            if isinstance(env, dict):
                env.pop('REDWOOD_CHRONO_ALLOW_HOME_LOCKSCREEN', None)
                env.pop('REDWOOD_CHRONO_ALLOW_WATCHDOG_WIDGETS', None)
        patch_plist(files, '/LaunchDaemons/com.apple.chronod.plist', fix_chronod)
        changed.append('/LaunchDaemons/com.apple.chronod.plist')

        # 2. Add libdada-widget-spotlight.dylib + inject.conf entry
        files['/lib/libdada-widget-spotlight.dylib'] = (0o100755, 0, 0, widget_bytes)
        changed.append('/lib/libdada-widget-spotlight.dylib')
        imode, iuid, igid, raw_conf = files['/etc/inject.conf']
        entries = [e for e in raw_conf.decode('ascii').strip().rstrip(';').split(';') if e]
        entries = [e for e in entries if not e.startswith('/redwood/lib/libdada-widget-spotlight.dylib ')]
        entries.append(f'/redwood/lib/libdada-widget-spotlight.dylib {WIDGET_SPOTLIGHT_TARGETS}')
        new_conf = (';'.join(entries) + '\n').encode('ascii')
        if len(new_conf) >= 4095:
            raise ValueError('inject.conf exceeds 4095 bytes')
        files['/etc/inject.conf'] = (imode, iuid, igid, new_conf)
        changed.append('/etc/inject.conf')

        # 3. Clean iconservicesagent (FORCE_SOFTWARE_RENDERER=1 ONLY on iconservicesagent)
        def fix_iconservices(job):
            env = job.setdefault('EnvironmentVariables', {})
            env['FORCE_SOFTWARE_RENDERER'] = '1'
        patch_plist(files, '/LaunchDaemons/com.apple.iconservices.iconservicesagent.plist', fix_iconservices)
        changed.append('/LaunchDaemons/com.apple.iconservices.iconservicesagent.plist')

        # 4. Clean spotlight/searchd/searchtoold/duetexpertd plist errors & collisions
        patch_plist(files, '/LaunchDaemons/com.apple.spotlightknowledged.updater.plist',
                    lambda job: job.pop('NO_EnvironmentVariables', None))
        changed.append('/LaunchDaemons/com.apple.spotlightknowledged.updater.plist')

        for sp in ('/LaunchDaemons/com.apple.searchd.plist', '/LaunchDaemons/com.apple.searchtoold.plist'):
            def fix_search(job):
                job.pop('NO_StandardOutPath', None)
                job.pop('NO_StandardErrorPath', None)
                ms = job.get('MachServices')
                if isinstance(ms, dict):
                    ms.pop('com.apple.searchd.background', None)
            patch_plist(files, sp, fix_search)
            changed.append(sp)

        def fix_duet(job):
            ms = job.get('MachServices')
            if isinstance(ms, dict):
                ms.pop('com.apple.proactive.HomeScreenSuggestion.xpc', None)
        patch_plist(files, '/LaunchDaemons/com.apple.duetexpertd.plist', fix_duet)
        changed.append('/LaunchDaemons/com.apple.duetexpertd.plist')

        # 5. Stop analyticsd 10s respawn loop
        def fix_analytics(job):
            job['Disabled'] = True
            job.pop('KeepAlive', None)
            job.pop('RunAtLoad', None)
        patch_plist(files, '/LaunchDaemons/com.apple.analyticsd.plist', fix_analytics)
        changed.append('/LaunchDaemons/com.apple.analyticsd.plist')

        # 6. Install /bin/fix-trollstore as direct wrapper for com.redwood.trollstore-register.plist
        files['/bin/fix-trollstore'] = (0o100755, 0, 0, fix_ts_bytes)
        changed.append('/bin/fix-trollstore')

        def wrap_ts(job):
            job['ProgramArguments'] = ['/redwood/bin/fix-trollstore']
            job['ExitTimeOut'] = 10
        patch_plist(files, '/LaunchDaemons/com.redwood.trollstore-register.plist', wrap_ts)
        changed.append('/LaunchDaemons/com.redwood.trollstore-register.plist')

        print('Preserved RedwoodAudio SHA-256:', sha256(files['/lib/RedwoodAudio.driver/RedwoodAudio'][3]).hexdigest())
        print('Preserved statusbar-clock SHA-256:', sha256(files['/lib/libdada-statusbar-clock.dylib'][3]).hexdigest())

        build_ramdisk(OUTPUT, work, volume_name, files, compress=True)

    manifest = {
        'source_apfs': str(SOURCE),
        'output_apfs': str(OUTPUT),
        'output_sha256': sha256(OUTPUT.read_bytes()).hexdigest(),
        'changed_paths': changed,
        'chrono_sha256': sha256(chrono_bytes).hexdigest(),
        'widget_spotlight_sha256': sha256(widget_bytes).hexdigest(),
        'fix_trollstore_sha256': sha256(fix_ts_bytes).hexdigest(),
    }
    OUTPUT.with_suffix('.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes)')


if __name__ == '__main__':
    main()
