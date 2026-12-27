"""Apply K90's on-demand audio job setup to Dada's 23G90 system volume."""

import plistlib
from contextlib import closing
from pathlib import Path

from build_call_log_ramdisk import build_library, install_library
from ramdisk import apfs


MIXER = '/LaunchDaemons/com.apple.audiomxd.plist'
AIRPLAY = '/LaunchDaemons/com.apple.airplayd.plist'
ENDPOINT = 'com.apple.coremedia.endpointmanager.xpc'
SESSION_LIB = 'libdada-recording.dylib'


def system_plist(volume, path):
    entry = volume.lookup('/System/Library' + path)
    if not entry:
        raise ValueError(f'Missing system plist {path}')
    return plistlib.loads(volume.inode(entry[0]).contents())


def audio_services(job, flags):
    # The two Apple jobs share several service names. Select one owner using
    # the same nested flag rules as annibale/userland/mkjobs.py.
    services = {}
    for name, value in job['MachServices'].items():
        while isinstance(value, dict) and '#Then' in value:
            if '#IfFeatureFlagEnabled' in value:
                enabled = flags.get(value['#IfFeatureFlagEnabled'], False)
            else:
                enabled = not flags.get(value['#IfFeatureFlagDisabled'], False)
            value = value.get('#Then' if enabled else '#Else', False)
        if value is not False:
            services[name] = value
    return services


def install_endpoint_driver(files, volume):
    # init mounts /hal over the system HAL directory. As for the Bluetooth
    # driver, expose the system bundle and its original signature there.
    bundle = 'AirPlayHalogen.driver'
    changed = []
    for suffix in ('', '/Info.plist', '/AirPlayHalogen', '/_CodeSignature', '/_CodeSignature/CodeResources'):
        source = f'/System/Library/Audio/Plug-Ins/HAL/{bundle}{suffix}'
        entry = volume.lookup(source)
        if entry is None:
            raise ValueError(f'Missing system audio driver component {source}')
        inode = volume.inode(entry[0])
        data = None if entry[1] == 4 else inode.contents()
        target = f'/hal/{bundle}{suffix}'
        node = inode.mode, inode.owner, inode.group, data
        if files.get(target) != node:
            files[target] = node
            changed.append(target)
    return changed


def configure_audio_jobs(files, system):
    mode, uid, gid, original = files[MIXER]
    mixer = plistlib.loads(original)
    with closing(apfs.Container(Path(system))) as container:
        volume, = [v for v in container.volumes() if v.volname == 'LuckG23G90.V53OS']
        airplay = system_plist(volume, AIRPLAY)
        if airplay['Label'] != 'com.apple.airplayd' or not volume.lookup(airplay['Program']):
            raise ValueError('Expected 23G90 airplayd and its launch job')
        changed = install_endpoint_driver(files, volume)
        flags = {}
        for domain in ('AirPlay', 'CoreAudioServices', 'SoundAnalysis'):
            for key, feature in system_plist(volume, f'/FeatureFlags/Domain/{domain}.plist').items():
                if isinstance(feature, dict):
                    feature = feature.get('Enabled', feature.get('DevelopmentPhase') == 'FeatureComplete')
                flags[f'{domain}/{key}'] = feature is True
    for key in ('KeepAlive', 'LaunchEvents', 'RunAtLoad'):
        airplay.pop(key, None)
    for key in ('StandardErrorPath', 'StandardOutPath'):
        airplay[key] = mixer.get(key, '/dev/null')
    for job in (mixer, airplay):
        job['MachServices'] = audio_services(job, flags)
    if not airplay['MachServices'].get(ENDPOINT) or mixer['Label'] != 'com.apple.audiomxd':
        raise ValueError('Unexpected 23G90 audio service layout')
    conflicts = set(mixer['MachServices']) & set(airplay['MachServices'])
    if conflicts:
        raise ValueError(f'Conflicting audio service owners {sorted(conflicts)}')
    for path, job in ((MIXER, mixer), (AIRPLAY, airplay)):
        entry = mode, uid, gid, plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
        if files.get(path) != entry:
            files[path] = entry
            changed.append(path)
    return changed


def install_recording(work, files, system):
    changed = configure_audio_jobs(files, system)
    library = build_library(work, SESSION_LIB, [Path(__file__).with_name('dada_recording.c')])
    path = '/lib/' + SESSION_LIB
    if path in files:
        if files[path][-1] != library:
            files[path] = (*files[path][:3], library)
            changed.append(path)
    else:
        install_library(files, SESSION_LIB, 'VoiceMemos audiomxd', library)
        changed.extend([path, '/etc/inject.conf'])
    return changed
