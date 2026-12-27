"""Update the telephony libraries of an existing Dada AP-IMS RAM disk."""

import argparse
import json
import plistlib
import struct
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from ramdisk import RawApfsFile, apfs, build_ramdisk, inventory
from build_call_log_ramdisk import build_ap_media, build_library
from audio_tools import SIGNER, verify_bridge_signature, wsl, wsl_path


HERE = Path(__file__).resolve().parent
OUTPUT_DIR = HERE.parent / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUTPUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio16-en2x.apfs'
OUTPUT = OUTPUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-en3f.apfs'
CALL_LOG = '/lib/libdada-call-log.dylib'
AP_MEDIA = '/lib/libdada-ap-media.dylib'
AUDIO = '/lib/RedwoodAudio.driver/RedwoodAudio'
INPUT = '/lib/libredwood26.dylib'
CLOCK = '/lib/libdada-statusbar-clock.dylib'
AVC_JOB = '/LaunchDaemons/com.apple.avconferenced.plist'
VOICE_FEATURE = 'ipTelephony/PSVoiceOnApUseSkywalk'


def configure_voice_transport(entry):
    mode, uid, gid, original = entry
    job = plistlib.loads(original)
    if job.get('Label') != 'com.apple.CommCenter':
        raise ValueError('Unexpected CommCenter launch job')
    env = job.setdefault('EnvironmentVariables', {})
    flags = env.get('FEATUREFLAGS_DISABLED', '')
    if VOICE_FEATURE in flags.split(':'):
        return entry
    env['FEATUREFLAGS_DISABLED'] = flags + (':' if flags and not flags.endswith(':') else '') + VOICE_FEATURE
    return mode, uid, gid, plistlib.dumps(job, fmt=plistlib.FMT_BINARY, sort_keys=False)


def normalize_avconference(entry):
    # PKR110 build_ramdisk_pkr110.py, 23G90. Keep Dada's executable and user.
    mode, uid, gid, original = entry
    job = plistlib.loads(original)
    if job.get('Label') != 'com.apple.avconferenced':
        raise ValueError('Unexpected AVConference launch job')
    services = job['MachServices']
    for name in ('avconference', 'camera', 'speechtranslation'):
        services['com.apple.videoconference.' + name] = True
    job.update(EnableTransactions=True, EnablePressuredExit=True, ProcessType='Interactive')
    job.pop('KeepAlive', None)
    job.pop('_ExponentialThrottling', None)
    return mode, uid, gid, plistlib.dumps(job, fmt=plistlib.FMT_BINARY, sort_keys=False)


def build_call_log_library(work):
    return build_library(work, Path(CALL_LOG).name, [HERE / 'dada_call_stderr.c'],
                         ['-undefined', 'dynamic_lookup'])


def build_audio_plugin(work):
    output = work / 'RedwoodAudio'
    wsl('bash', wsl_path(HERE / 'build_audio_plugin.sh'), wsl_path(output))
    subprocess.run([SIGNER, 'sign', output], check=True, timeout=45)
    data = output.read_bytes()
    magic, cpu, subtype, kind = struct.unpack_from('<4I', data)
    if (magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x0100000c, 2, 8):
        raise ValueError('Expected an arm64e RedwoodAudio bundle')
    verify_bridge_signature(data)
    return data


def build_input_library(work):
    output = work / Path(INPUT).name
    wsl('bash', wsl_path(HERE / 'build_rw26.sh'), wsl_path(output))
    subprocess.run([SIGNER, 'sign', output], check=True, timeout=45)
    data = output.read_bytes()
    magic, cpu, subtype, kind = struct.unpack_from('<4I', data)
    if (magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x0100000c, 2, 6):
        raise ValueError('Expected an arm64e Redwood input library')
    if b'D123 double tap wake' not in data:
        raise ValueError('Missing double tap handler')
    verify_bridge_signature(data)
    return data


def build_status_library(work):
    return build_library(work, Path(CLOCK).name, [HERE / 'dada_statusbar_clock.c'], ['-lobjc'])


def build(source=SOURCE, output=OUTPUT, *, ap_media=False, avconference=False, audio=False, recording_os=None,
          double_tap=False, local_playback=False, status_layout=False):
    source = Path(source)
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    if not source.is_file():
        raise FileNotFoundError(source)

    apfs.open_image = RawApfsFile
    volume_name, files = inventory(source)
    update_only = avconference or recording_os or double_tap or local_playback or status_layout
    builders = {} if update_only and not ap_media else {CALL_LOG: build_call_log_library}
    if status_layout:
        builders[CLOCK] = build_status_library
    if double_tap:
        builders[INPUT] = build_input_library
    if ap_media:
        builders[AP_MEDIA] = build_ap_media
    if audio:
        builders[AUDIO] = build_audio_plugin
    changed = []
    if ap_media:
        for suffix in ('', '-noncellular'):
            path = f'/LaunchDaemons/com.apple.CommCenter{suffix}.plist'
            if path in files:
                updated = configure_voice_transport(files[path])
                if updated != files[path]:
                    files[path] = updated
                    changed.append(path)
    if avconference:
        normalized = normalize_avconference(files[AVC_JOB])
        if normalized != files[AVC_JOB]:
            files[AVC_JOB] = normalized
            changed.append(AVC_JOB)
    with TemporaryDirectory(dir=output.parent, prefix='telephony-ramdisk-') as temporary:
        work = Path(temporary)
        if recording_os:
            from dada_recording import install_recording
            changed.extend(install_recording(work, files, recording_os))
        if local_playback:
            # en2v routes system sounds through RedwoodAudio. Keep the recording
            # service endpoints and remove just the optional AirPlay HAL overlay.
            bundle = '/hal/AirPlayHalogen.driver'
            for path in list(files):
                if path == bundle or path.startswith(bundle + '/'):
                    del files[path]
                    changed.append(path)
        for path, builder in builders.items():
            mode, uid, gid, original = files[path]
            data = builder(work)
            if original != data:
                changed.append(path)
                files[path] = mode, uid, gid, data
        if not changed:
            raise ValueError('Telephony files already match this build')
        print('Repacking', len(files), 'nodes, updated', changed, flush=True)
        image = work / output.name
        build_ramdisk(image, work, volume_name, files, compress=True)
        if inventory(image) != (volume_name, files):
            raise ValueError('Telephony APFS contents did not round trip')
        proof = {
            'source_apfs': source.name,
            'source_sha256': sha256(source.read_bytes()).hexdigest(),
            'output_sha256': sha256(image.read_bytes()).hexdigest(),
            'call_log_sha256': sha256(files[CALL_LOG][3]).hexdigest(),
            'changed_paths': changed,
            'volume_name': volume_name,
            'node_count': len(files),
        }
        if AP_MEDIA in files:
            proof['ap_media_sha256'] = sha256(files[AP_MEDIA][3]).hexdigest()
        if audio:
            proof['redwood_audio_sha256'] = sha256(files[AUDIO][3]).hexdigest()
        if double_tap:
            proof['redwood_input_sha256'] = sha256(files[INPUT][3]).hexdigest()
        image.rename(output)

    output.with_suffix('.json').write_text(json.dumps(proof, indent=2) + '\n', encoding='utf-8')
    print(output, output.stat().st_size, 'bytes', proof['output_sha256'], flush=True)
    print(json.dumps(proof, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--ap-media', action='store_true')
    parser.add_argument('--audio', action='store_true', help='Rebuild the Dada RedwoodAudio HAL plug-in')
    parser.add_argument('--local-playback', action='store_true', help='Restore the local en2v audio HAL layout')
    parser.add_argument('--status-layout', action='store_true', help='Rebuild the SpringBoard clock and portrait layout')
    parser.add_argument('--double-tap', action='store_true', help='Rebuild the iOS 26 input service for double tap wake')
    parser.add_argument('--recording-os', type=Path, help='Use 23G90 OS volume for the recording and audio services')
    parser.add_argument('--avconference', action='store_true',
                        help='Normalize AVConference services, reusing installed libraries by default')
    args = parser.parse_args()
    build(args.source, args.output, ap_media=args.ap_media, avconference=args.avconference, audio=args.audio,
          recording_os=args.recording_os, double_tap=args.double_tap,
          local_playback=args.local_playback, status_layout=args.status_layout)
