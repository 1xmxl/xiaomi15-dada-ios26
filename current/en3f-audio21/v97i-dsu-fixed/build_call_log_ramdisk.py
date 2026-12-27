"""Audio21 library building and optional K90 AP media support."""
from pathlib import Path
import struct
import subprocess

from audio_tools import LINKER, SIGNER, TOOLS, verify_bridge_signature, wsl, wsl_path
from rebuild_display_kernel import replace_once

K90 = Path(__file__).resolve().parents[1] / 'annibale'


def build_library(work, name, sources, link_flags=()):
    objects = []
    for source in sources:
        obj = work / (source.stem + '.o')
        flags = ['-fno-exceptions', '-fno-rtti'] if source.suffix == '.cpp' else []
        wsl('clang-21', '-target', 'arm64e-apple-ios16.5', '-isysroot', wsl_path(TOOLS / 'iPhoneOS16.5.sdk'), '-Os',
            '-fblocks', *flags, '-c', wsl_path(source), '-o', wsl_path(obj))
        objects.append(wsl_path(obj))
    output = work / name
    install = f'/lib/{name}'
    wsl(wsl_path(LINKER), '-arch', 'arm64e', '-platform_version', 'ios', '16.5', '26.0',
        '-dylib', '-install_name', f'/redwood{install}', '-syslibroot', SDK, '-lSystem',
        *link_flags, *objects, '-no_adhoc_codesign', '-o', wsl_path(output))
    subprocess.run([SIGNER, 'sign', output], check=True, timeout=45)
    data = output.read_bytes()
    magic, cpu, subtype, kind = struct.unpack_from('<4I', data)
    if (magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x0100000c, 2, 6):
        raise ValueError(f'Expected an arm64e library for {name}')
    verify_bridge_signature(data)
    return data


def install_library(files, name, targets, data):
    install = f'/lib/{name}'
    mode, uid, gid, config = files['/etc/inject.conf']
    config = config.rstrip(b'; \n') + f';/redwood{install} {targets}'.encode('ascii')
    if install in files or len(config) >= 4095:
        raise ValueError(f'Unexpected RAM disk configuration for {install}')
    files['/etc/inject.conf'] = mode, uid, gid, config
    files[install] = 0o100755, 0, 0, data


def build_ap_media(work):
    # Use the release's default scalar settings. Limit the changes to voice.
    source = (K90 / 'inject_bb.c').read_text(encoding='utf-8')
    source = replace_once(source,
        'bool patch_sms = orig_sms != NULL && CFGetTypeID(orig_sms) == CFDictionaryGetTypeID();',
        'bool patch_sms = false;')
    # The K90 serial sysctl does not exist on Dada. Only send fixed events to D100.
    source = replace_once(source,
        '\t(void)sysctlbyname("kern.annibale.say", NULL, NULL, line, (size_t)(n < (int)sizeof(line) ? n : (int)sizeof(line) - 1) + 1);',
        r'''	const char *event = NULL;
	if (strstr(line, "constructor done")) event = "IMS media interface enabled\n";
	else if (strstr(line, "patched IMSConfig")) event = "IMS media configuration enabled\n";
	else if (strstr(line, "shouldUseAPMediaStack(")) event = "IMS media selected\n";
	else if (strstr(line, "aliased RTPManager")) event = "IMS RTP AP controller selected\n";
	else if (strstr(line, "ipt rtp guard armed")) event = "IMS RTP controller check enabled\n";
	else if (strstr(line, "RTPManager layout mismatch")) event = "IMS RTP layout mismatch\n";
	else if (strstr(line, "alias off")) event = "IMS RTP interface unavailable\n";
	if (event) (void)write(STDERR_FILENO, event, strlen(event));''')
    # PKR110 bb_compat_p1.inc. Use the socket media path only for AP voice
    # in CommCenter. The PDP interfaces still carry Skywalk data traffic.
    source += r'''
extern bool dada_original_feature(const char *, const char *)
    __asm__("__os_feature_enabled_impl");

static bool
dada_voice_feature(const char *domain, const char *feature)
{
    if (domain && feature && __atomic_load_n(&bb_active, __ATOMIC_ACQUIRE) &&
        !strcmp(domain, "ipTelephony") && !strcmp(feature, "PSVoiceOnApUseSkywalk")) {
        static unsigned reported;
        if (!__atomic_exchange_n(&reported, 1U, __ATOMIC_RELAXED)) {
            static const char event[] = "IMS voice socket path selected\n";
            (void)write(STDERR_FILENO, event, sizeof(event) - 1);
        }
        return false;
    }
    return dada_original_feature(domain, feature);
}
DYLD_INTERPOSE(dada_voice_feature, dada_original_feature)
'''
    adapted = work / 'dada_ap_media.c'
    adapted.write_text(source, encoding='utf-8')
    return build_library(work, 'libdada-ap-media.dylib', [adapted, K90 / 'inject_bb_cxx.cpp'],
                         ['-framework', 'CoreFoundation', '-undefined', 'dynamic_lookup'])
