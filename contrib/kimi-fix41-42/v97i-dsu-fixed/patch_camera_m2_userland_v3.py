#!/usr/bin/env python3
"""Standalone Camera M2 userland patcher (v3) for Xiaomi 15 (dada, SM8750).

Builds cleanly on top of audio21-fix27h.apfs (preserving native Clock v6, page27h,
Codex Widget /etc/rc.jobs fix, InputUI Jetsam, and cloudd EnableTransactions).

Fixes latent bugs found in libdada-camera-media.dylib audit (CAMERA_MEDIA_STALL_FIX.md):
  1. Removes unconditional __DATA,__interpose on CVPixelBuffer/IOSurface lock & base-address
     functions (eliminates permanent dlsym("annibale_surface_writes_wait") storm and
     backtrace()/dladdr() re-entrancy hazard in cameracaptured/mediaserverd).
  2. Injects ONLY into `cameracaptured` (drops `mediaserverd` from /etc/inject.conf and
     skips `mediaserverd` in annibale_media_init()), shrinking inject.conf to 3937 B.
  3. Defers register_hevc_encoder() (dispatch_once on vendor lookup) and removes eager
     dlopen(CMCapture) from __attribute__((constructor)); aligns CMCapture compression
     caps lazily inside image_added() once BWFigCaptureDeviceVendor is present.
  4. Fixes leftover unrewritten K90 paths in camera_device_worker.inc:
       - /annibale/fw/camera-%s.isp -> /redwood/fw/camera-%s.isp
       - /dev/annibale-torch        -> /dev/redwood-torch (with O_CLOEXEC)
  5. Adds O_CLOEXEC to /dev/redwood-torch and /dev/dada-camera opens and caps
     annibale_camera_device_create() outer EBUSY retry loop to 2 attempts (<= ~1.2 s).
  6. Caches annibale_vt_has_hw_hevc_encoder() in media_video_caps.inc via dispatch_once.
  7. Guards BWNodeOutput emit_sample_buffer() still tracing behind (camera && emit_trace_count < 32).

Safety:
  - Never modifies --base in place and refuses to overwrite an existing --out without --force.
  - Never touches cache/ or flashes/reboots any device.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
DEFAULT_BASE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix27h.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'

INJECT_CONF = '/etc/inject.conf'
RC_JOBS = '/etc/rc.jobs'
CLOCK_DYLIB = '/lib/libdada-clock-still.dylib'
ICON_DYLIB = '/lib/libdada-icon-flat.dylib'
JETSAM_PLIST = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'
CLOUDD_PLIST = '/LaunchDaemons/com.apple.cloudd.plist'
MEDIA_DYLIB = '/lib/libdada-camera-media.dylib'
MEDIA_INSTALL_NAME = f'/redwood{MEDIA_DYLIB}'
LEGACY_TORCH_LIB = '/redwood/lib/libredwood-torch26.dylib'
# v3: cameracaptured only (on iOS 26 23G90, CMCapture runs in cameracaptured, not mediaserverd).
MEDIA_ENTRY = f'{MEDIA_INSTALL_NAME} cameracaptured'
INJECT_MAX_BYTES = 4095

CLOCK_V6_MARKER = b'v6 native iOS26 clock 10:09:30'
PAGE27H_MARKER = b'page27h'
DADA_REGISTER_APPS_LINE = b'/redwood/bin/dada-register-apps\n'
INPUTUI_MARKER = b'com.apple.InputUI'
CLOUDD_MARKER = b'EnableTransactions'

EXPECTED_PROFILE_SIZES = {
    'wide_ofilm': 20696,
    'wide_sunny': 20696,
    'front_ov32b40': 9656,
}

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
import dada_camera_m2_fix35 as cam_m2  # noqa: E402


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise ValueError(f'{label}: expected 1 match (got {count}) for anchor: {old[:110]!r}')
    return text.replace(old, new, 1)


def split_inject_entries(raw: bytes) -> list[str]:
    text = raw.decode('utf-8')
    return [part.strip() for part in text.replace('\n', ';').split(';') if part.strip()]


def patch_inject_conf(raw: bytes) -> tuple[bytes, list[str], list[str]]:
    entries = split_inject_entries(raw)
    dropped: list[str] = []
    kept: list[str] = []
    for entry in entries:
        tokens = entry.split()
        lib = tokens[0]
        targets = tokens[1:]
        if lib == LEGACY_TORCH_LIB and 'cameracaptured' in targets:
            remaining = [t for t in targets if t != 'cameracaptured']
            if remaining:
                kept.append(' '.join([lib, *remaining]))
                dropped.append(f'{lib} cameracaptured')
            else:
                dropped.append(entry)
            continue
        if lib == MEDIA_INSTALL_NAME:
            dropped.append(entry)
            continue
        kept.append(entry)

    kept.append(MEDIA_ENTRY)
    new_raw = (';'.join(kept) + '\n').encode('utf-8')

    if len(new_raw) > INJECT_MAX_BYTES:
        raise ValueError(f'inject.conf exceeds {INJECT_MAX_BYTES} B limit: {len(new_raw)} B')
    if b'\n' in new_raw[:-1] or b';;' in new_raw:
        raise ValueError('Malformed inject.conf output (embedded newline or empty entry)')
    final_entries = split_inject_entries(new_raw)
    matches = [e for e in final_entries if e.split()[0] == MEDIA_INSTALL_NAME]
    if matches != [MEDIA_ENTRY]:
        raise ValueError(f'Expected exactly [{MEDIA_ENTRY!r}], got {matches!r}')
    if any(e.split()[0] == LEGACY_TORCH_LIB and 'cameracaptured' in e.split()[1:] for e in final_entries):
        raise ValueError('Legacy libredwood-torch26.dylib cameracaptured entry was not removed')
    return new_raw, dropped, [MEDIA_ENTRY]


def verify_base_invariants(files: dict[str, tuple[int, int, int, bytes]], label: str) -> None:
    for req in (INJECT_CONF, RC_JOBS, CLOCK_DYLIB, ICON_DYLIB, JETSAM_PLIST, CLOUDD_PLIST):
        if req not in files:
            raise ValueError(f'{label}: missing required base entry {req}')
    if DADA_REGISTER_APPS_LINE in files[RC_JOBS][3]:
        raise ValueError(f'{label}: /etc/rc.jobs still invokes dada-register-apps (expected Codex Widget fix)')
    if CLOCK_V6_MARKER not in files[CLOCK_DYLIB][3]:
        raise ValueError(f'{label}: {CLOCK_DYLIB} missing Clock v6 marker')
    if PAGE27H_MARKER not in files[ICON_DYLIB][3]:
        raise ValueError(f'{label}: {ICON_DYLIB} missing page27h marker')
    if INPUTUI_MARKER not in files[JETSAM_PLIST][3]:
        raise ValueError(f'{label}: {JETSAM_PLIST} missing InputUI entry')
    if CLOUDD_MARKER not in files[CLOUDD_PLIST][3]:
        raise ValueError(f'{label}: {CLOUDD_PLIST} missing cloudd EnableTransactions')
    if len(files[INJECT_CONF][3]) > INJECT_MAX_BYTES:
        raise ValueError(f'{label}: base inject.conf already exceeds {INJECT_MAX_BYTES} B')


def apply_v3_source_fixes(stage: Path) -> None:
    """Apply all v3 fixes to staged sources produced by dada_camera_m2_fix35.stage_userland_sources()."""
    # 1. inject_media.c fixes
    inj_path = stage / 'inject_media.c'
    inj = inj_path.read_text(encoding='utf-8')

    # 1a. Disable unconditional __DATA,__interpose lock/base-address wrappers (fix #1).
    inj = replace_once(
        inj,
        '__attribute__((used)) static const struct {\n'
        '\tconst void *ours, *theirs;\n'
        '} lock_interpose[] __attribute__((section("__DATA,__interpose"))) = {\n'
        '\t{ watched_CVPixelBufferLockBaseAddress, CVPixelBufferLockBaseAddress },\n'
        '\t{ watched_CVPixelBufferGetBaseAddress, CVPixelBufferGetBaseAddress },\n'
        '\t{ watched_CVPixelBufferGetBaseAddressOfPlane, CVPixelBufferGetBaseAddressOfPlane },\n'
        '\t{ watched_IOSurfaceLock, IOSurfaceLock },\n'
        '\t{ watched_IOSurfaceGetBaseAddress, IOSurfaceGetBaseAddress },\n'
        '\t{ watched_IOSurfaceGetBaseAddressOfPlane, IOSurfaceGetBaseAddressOfPlane },\n'
        '};',
        '#ifdef ANNIBALE_ENABLE_PWRITE_INTERPOSE\n'
        '__attribute__((used)) static const struct {\n'
        '\tconst void *ours, *theirs;\n'
        '} lock_interpose[] __attribute__((section("__DATA,__interpose"))) = {\n'
        '\t{ watched_CVPixelBufferLockBaseAddress, CVPixelBufferLockBaseAddress },\n'
        '\t{ watched_CVPixelBufferGetBaseAddress, CVPixelBufferGetBaseAddress },\n'
        '\t{ watched_CVPixelBufferGetBaseAddressOfPlane, CVPixelBufferGetBaseAddressOfPlane },\n'
        '\t{ watched_IOSurfaceLock, IOSurfaceLock },\n'
        '\t{ watched_IOSurfaceGetBaseAddress, IOSurfaceGetBaseAddress },\n'
        '\t{ watched_IOSurfaceGetBaseAddressOfPlane, IOSurfaceGetBaseAddressOfPlane },\n'
        '};\n'
        '#endif',
        'inject_media.c interpose guard',
    )

    # 1b. Make register_hevc_encoder() idempotent via dispatch_once (fix #3).
    inj = replace_once(
        inj,
        'static void\n'
        'register_hevc_encoder(void)\n'
        '{\n'
        '\tconst char *missing = NULL;\n'
        '\tint status = annibale_register_vcphevc_encoder(&missing);\n'
        '\n'
        '\tif (missing != NULL) {\n'
        '\t\tsay("annibale: mediaserverd: no software HEVC encoder to register (%s)\\n", missing);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tsay("annibale: mediaserverd: the software HEVC encoder of VCPHEVC.videocodec registered for \'hvc1\' (%d)\\n", status);\n'
        '}',
        'static void\n'
        'register_hevc_encoder(void)\n'
        '{\n'
        '\tstatic dispatch_once_t once;\n'
        '\tdispatch_once(&once, ^{\n'
        '\t\tconst char *missing = NULL;\n'
        '\t\tint status = annibale_register_vcphevc_encoder(&missing);\n'
        '\t\tif (missing != NULL) {\n'
        '\t\t\tsay("dada: media: no software HEVC encoder to register (%s)\\n", missing);\n'
        '\t\t\treturn;\n'
        '\t\t}\n'
        '\t\tsay("dada: media: VCPHEVC.videocodec registered for \'hvc1\' (%d)\\n", status);\n'
        '\t});\n'
        '}',
        'inject_media.c register_hevc_encoder once',
    )

    # 1c. Forward declare register_hevc_encoder() + lazy call on camera vendor request (fix #3).
    inj = replace_once(
        inj,
        '#include <dlfcn.h>\n',
        '#include <dispatch/dispatch.h>\n#include <dlfcn.h>\n',
        'inject_media.c include dispatch.h',
    )
    inj = replace_once(
        inj,
        '/* +[BWFigCaptureDeviceVendor sharedCaptureDeviceVendorWithDefaultDeviceCreateFunction:] (iOS 26) */',
        'static void register_hevc_encoder(void);\n\n'
        '/* +[BWFigCaptureDeviceVendor sharedCaptureDeviceVendorWithDefaultDeviceCreateFunction:] (iOS 26) */',
        'inject_media.c forward decl register_hevc_encoder',
    )
    inj = replace_once(
        inj,
        '\tif (func == NULL && camera) {\n'
        '\t\tfunc = (void *)annibale_camera_device_create;\n'
        '\t\tsay("annibale: media: supplying annibale_camera_device_create to sharedCaptureDeviceVendor\\n");\n'
        '\t}',
        '\tif (func == NULL && camera) {\n'
        '\t\tregister_hevc_encoder();\n'
        '\t\tfunc = (void *)annibale_camera_device_create;\n'
        '\t\tsay("annibale: media: supplying annibale_camera_device_create to sharedCaptureDeviceVendor\\n");\n'
        '\t}',
        'inject_media.c lazy hevc in shared_vendor_with_func',
    )

    # 1d. Fast-path emit_sample_buffer() when !camera or after 32 trace frames (fix #7).
    inj = replace_once(
        inj,
        '\tid node = ((id (*)(id, SEL))objc_msgSend)(self, sel_registerName("node"));\n'
        '\tBOOL still = is_node(node, "BWStillImageCoordinatorNode") ||\n'
        '\t    is_node(node, "BWPhotonicEngineNode") || is_node(node, "BWStillImageFilterNode") ||\n'
        '\t    is_node(node, "BWStillImageTurnstileNode") || is_node(node, "BWStillImageScalerNode") ||\n'
        '\t    is_node(node, "BWPhotoEncoderNode");\n'
        '\tCVImageBufferRef img = CMSampleBufferGetImageBuffer(sample_buffer);\n'
        '\t/* The still graph\'s own contract: a node emits a buffer whose contents are complete.\n'
        '\t * On our driver the engine\'s GPU write can still be in flight here (first shot dark),\n'
        '\t * so wait for that surface\'s pending write before the handoff. */\n'
        '\tif (still && img != NULL) {\n'
        '\t\twait_pending_writes(CVPixelBufferGetIOSurface(img), "emit");\n'
        '\t}\n'
        '\tif (emit_trace_count < 32) {\n'
        '\t\tif (still) {',
        '\tif (camera && emit_trace_count < 32) {\n'
        '\t\tid node = ((id (*)(id, SEL))objc_msgSend)(self, sel_registerName("node"));\n'
        '\t\tBOOL still = is_node(node, "BWStillImageCoordinatorNode") ||\n'
        '\t\t    is_node(node, "BWPhotonicEngineNode") || is_node(node, "BWStillImageFilterNode") ||\n'
        '\t\t    is_node(node, "BWStillImageTurnstileNode") || is_node(node, "BWStillImageScalerNode") ||\n'
        '\t\t    is_node(node, "BWPhotoEncoderNode");\n'
        '\t\tCVImageBufferRef img = CMSampleBufferGetImageBuffer(sample_buffer);\n'
        '\t\tif (still) {',
        'inject_media.c emit_sample_buffer fast path',
    )

    # 1e. Align CMCapture compression caps lazily inside image_added() (fix #3).
    inj = replace_once(
        inj,
        'static void\nimage_added(__unused const struct mach_header *header, __unused intptr_t image_slide)\n{',
        'static void align_cmcapture_compression_caps(void);\n'
        'static bool caps_aligned;\n\n'
        'static void\nimage_added(__unused const struct mach_header *header, __unused intptr_t image_slide)\n{',
        'inject_media.c forward decl align_cmcapture_compression_caps',
    )
    inj = replace_once(
        inj,
        '\tif (!is_ios26) {\n\t\tkeep_metal_from_the_capture_stack();\n\t}',
        '\tif (!is_ios26) {\n\t\tkeep_metal_from_the_capture_stack();\n\t}\n'
        '\tif (is_ios26 && !caps_aligned && objc_getClass("BWFigCaptureDeviceVendor") != NULL) {\n'
        '\t\tcaps_aligned = true;\n'
        '\t\talign_cmcapture_compression_caps();\n\t}',
        'inject_media.c lazy compression caps align',
    )

    # 1f. Restrict constructor to cameracaptured (and deferredmediad); add O_CLOEXEC;
    #     remove eager dlopen(VCPHEVC) and dlopen(CMCapture) from constructor (fixes #2, #3, #5).
    inj = replace_once(
        inj,
        '\tif (name == NULL || (strcmp(name, "mediaserverd") != 0 &&\n'
        '\t    strcmp(name, "cameracaptured") != 0 &&\n'
        '\t    strcmp(name, "deferredmediad") != 0)) {\n'
        '\t\treturn;\n'
        '\t}',
        '\tif (name == NULL || (strcmp(name, "cameracaptured") != 0 &&\n'
        '\t    strcmp(name, "deferredmediad") != 0)) {\n'
        '\t\treturn;\n'
        '\t}',
        'inject_media.c cameracaptured-only ctor',
    )
    inj = replace_once(
        inj,
        '\ttorch = open("/dev/redwood-torch", O_WRONLY);',
        '\ttorch = open("/dev/redwood-torch", O_WRONLY | O_CLOEXEC);',
        'inject_media.c torch O_CLOEXEC',
    )
    inj = replace_once(
        inj,
        '\tif (camera) {\n'
        '\t\tsay("annibale: %s: the kernel has a camera (/dev/dada-camera)\\n", name);\n'
        '\t\tregister_hevc_encoder();\n'
        '\t}',
        '\tif (camera) {\n'
        '\t\tsay("annibale: %s: the kernel has a camera (/dev/dada-camera)\\n", name);\n'
        '\t}',
        'inject_media.c remove eager hevc dlopen in ctor',
    )
    inj = replace_once(
        inj,
        '\t\tCFPreferencesAppSynchronize(CFSTR("com.apple.coremedia"));\n'
        '\t\t(void)dlopen("/System/Library/PrivateFrameworks/CMCapture.framework/CMCapture", RTLD_LAZY | RTLD_GLOBAL);\n'
        '\t\talign_cmcapture_compression_caps();',
        '\t\tCFPreferencesAppSynchronize(CFSTR("com.apple.coremedia"));\n'
        '\t\t/* v3: CMCapture compression caps are aligned lazily in image_added() once loaded. */',
        'inject_media.c remove eager CMCapture dlopen in ctor',
    )
    inj_path.write_text(inj, encoding='utf-8')

    # 2. camera_device.c fixes (fix #5: O_CLOEXEC + cap outer EBUSY retry to 2 attempts)
    dev_path = stage / 'camera_device.c'
    dev = dev_path.read_text(encoding='utf-8')
    dev = replace_once(
        dev,
        '\t\tint torch_fd = cameras[i].sensor == 1 ? open("/dev/redwood-torch", O_RDWR) : -1;\n'
        '\t\tint fd = camera_native_open(cameras[i].sensor, &profile);\n'
        '\t\tfor (int attempt = 0; fd < 0 && errno == EBUSY && attempt < 10; attempt++) {',
        '\t\tint torch_fd = cameras[i].sensor == 1 ? open("/dev/redwood-torch", O_RDWR | O_CLOEXEC) : -1;\n'
        '\t\tint fd = camera_native_open(cameras[i].sensor, &profile);\n'
        '\t\tfor (int attempt = 0; fd < 0 && errno == EBUSY && attempt < 2; attempt++) {',
        'camera_device.c O_CLOEXEC and retry cap',
    )
    dev_path.write_text(dev, encoding='utf-8')

    # 3. camera_device_native.inc fixes (fix #5: O_CLOEXEC)
    nat_path = stage / 'camera_device_native.inc'
    nat = nat_path.read_text(encoding='utf-8')
    nat = replace_once(
        nat,
        'source = open(sensor == 1 ? CAMERA_BACK_PROFILE : CAMERA_FRONT_PROFILE, O_RDONLY);',
        'source = open(sensor == 1 ? CAMERA_BACK_PROFILE : CAMERA_FRONT_PROFILE, O_RDONLY | O_CLOEXEC);',
        'camera_device_native.inc profile O_CLOEXEC',
    )
    nat = replace_once(
        nat,
        'device = open(ANNIBALE_CAMERA_DEVICE, O_RDWR);',
        'device = open(ANNIBALE_CAMERA_DEVICE, O_RDWR | O_CLOEXEC);',
        'camera_device_native.inc device O_CLOEXEC',
    )
    nat_path.write_text(nat, encoding='utf-8')

    # 4. camera_device_worker.inc fixes (fix #4: leftover /annibale paths + O_CLOEXEC)
    wrk_path = stage / 'camera_device_worker.inc'
    wrk = wrk_path.read_text(encoding='utf-8')
    wrk = replace_once(
        wrk,
        'snprintf(path, sizeof(path), "/annibale/fw/camera-%s.isp", names[sensor]);',
        'snprintf(path, sizeof(path), "/redwood/fw/camera-%s.isp", names[sensor]);',
        'camera_device_worker.inc isp path',
    )
    wrk = replace_once(
        wrk,
        'ae_trace_torch = open("/dev/annibale-torch", O_RDONLY);',
        'ae_trace_torch = open("/dev/redwood-torch", O_RDONLY | O_CLOEXEC);',
        'camera_device_worker.inc torch path + O_CLOEXEC',
    )
    wrk_path.write_text(wrk, encoding='utf-8')

    # 5. media_video_caps.inc fix (fix #6: cache VTCopyVideoEncoderList result via dispatch_once)
    caps_path = stage / 'media_video_caps.inc'
    caps = caps_path.read_text(encoding='utf-8')
    caps = replace_once(
        caps,
        'static bool\n'
        'annibale_vt_has_hw_hevc_encoder(void)\n'
        '{\n'
        '\ttypedef int32_t (*copy_list_fn)(CFDictionaryRef, CFArrayRef *);',
        'static bool\n'
        'annibale_vt_has_hw_hevc_encoder_uncached(void)\n'
        '{\n'
        '\ttypedef int32_t (*copy_list_fn)(CFDictionaryRef, CFArrayRef *);',
        'media_video_caps.inc rename uncached helper',
    )
    caps = replace_once(
        caps,
        '\tCFRelease(list);\n'
        '\treturn found;\n'
        '}\n'
        '#endif /* ANNIBALE_MEDIA_VIDEO_CAPS_HOST_TEST */',
        '\tCFRelease(list);\n'
        '\treturn found;\n'
        '}\n\n'
        'static bool\n'
        'annibale_vt_has_hw_hevc_encoder(void)\n'
        '{\n'
        '\tstatic dispatch_once_t once;\n'
        '\tstatic bool cached;\n'
        '\tdispatch_once(&once, ^{\n'
        '\t\tcached = annibale_vt_has_hw_hevc_encoder_uncached();\n'
        '\t});\n'
        '\treturn cached;\n'
        '}\n'
        '#endif /* ANNIBALE_MEDIA_VIDEO_CAPS_HOST_TEST */',
        'media_video_caps.inc dispatch_once cache',
    )
    caps_path.write_text(caps, encoding='utf-8')


def build_media_dylib_macos(stage: Path, out_path: Path, enable_front: bool) -> bytes:
    if not SDK.is_dir():
        raise FileNotFoundError(f'Missing iPhoneOS SDK directory: {SDK}')

    objs: list[str] = []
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
        '-install_name', MEDIA_INSTALL_NAME,
        '-o', str(out_path), *objs,
        '-framework', 'CoreFoundation', '-framework', 'CoreMedia',
        '-framework', 'CoreVideo', '-framework', 'IOSurface',
        '-lobjc', '-lSystem', '-Wl,-undefined,dynamic_lookup',
    ], check=True)
    subprocess.run(['codesign', '-f', '-s', '-', str(out_path)], check=True)
    subprocess.run(['codesign', '--verify', '--strict', str(out_path)], check=True)
    subprocess.run(['lipo', str(out_path), '-verify_arch', 'arm64e'], check=True)

    # Verify __interpose section is gone.
    lout = subprocess.check_output(['otool', '-l', str(out_path)]).decode('utf-8', errors='replace')
    if '__interpose' in lout:
        raise ValueError(f'{MEDIA_DYLIB} must NOT contain __DATA,__interpose section!')

    data = out_path.read_bytes()
    magic, cpu, subtype, kind = struct.unpack_from('<4I', data)
    if (magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x0100000c, 2, 6):
        raise ValueError(
            f'Expected arm64e MH_DYLIB, got magic={magic:#x} cpu={cpu:#x} subtype={subtype:#x} kind={kind}'
        )

    for marker in (
        b'/dev/dada-camera',
        b'/dev/redwood-torch',
        b'/redwood/fw/camera-%s.isp',
        cam_m2.OFILM_WIDE_TAB.encode('ascii'),
        cam_m2.FRONT_TAB.encode('ascii'),
        b'ovx9100',
        b'ov32b40',
    ):
        if marker not in data:
            raise ValueError(f'Compiled {MEDIA_DYLIB} missing expected marker {marker!r}')

    for forbidden in (b'/dev/annibale-torch', b'/annibale/fw/', b'annibale_surface_writes_wait'):
        if forbidden in data:
            raise ValueError(f'Compiled {MEDIA_DYLIB} still contains forbidden marker {forbidden!r}')

    if enable_front:
        dev_txt = (stage / 'camera_device.c').read_text(encoding='utf-8')
        if 'if (cameras[i].sensor != 1)' in dev_txt:
            raise ValueError('enable_front=True requested, but rear-only filter remained')

    return data


def verify_and_collect_profiles() -> dict[str, tuple[str, bytes, bytes]]:
    profiles = cam_m2.build_profiles()
    mapping = {
        'wide_ofilm': f'/fw/{cam_m2.OFILM_WIDE_TAB}',
        'wide_sunny': f'/fw/{cam_m2.SUNNY_WIDE_TAB}',
        'front_ov32b40': f'/fw/{cam_m2.FRONT_TAB}',
    }
    out: dict[str, tuple[str, bytes, bytes]] = {}
    for key, apfs_path in mapping.items():
        raw, digest = profiles[key]
        if len(raw) != EXPECTED_PROFILE_SIZES[key]:
            raise ValueError(f'Unexpected size for {key}: {len(raw)} != {EXPECTED_PROFILE_SIZES[key]}')
        if raw[:8] != b'RWCTAB03':
            raise ValueError(f'Bad magic for {key}: {raw[:8]!r}')
        out[key] = (apfs_path, raw, digest)
    return out


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description='Camera M2 userland v3 patcher (fixes latent dylib bugs; targets cameracaptured only)'
    )
    parser.add_argument('--base', type=Path, default=DEFAULT_BASE)
    parser.add_argument('--out', type=Path, default=None)
    parser.add_argument('--enable-front', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--force', action='store_true')
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    base = args.base.resolve()
    if not base.is_file():
        raise FileNotFoundError(f'Base APFS not found: {base}')

    out_path: Path | None = None
    if not args.dry_run:
        if args.out is None:
            raise ValueError('--out is required unless --dry-run is set')
        out_path = args.out.resolve()
        if out_path == base:
            raise ValueError('Refusing to overwrite --base in place')
        if out_path.exists() and not args.force:
            raise FileExistsError(f'Output already exists (pass --force to replace): {out_path}')

    apfs.open_image = RawApfsFile
    volume_name, base_files = inventory(base)
    verify_base_invariants(base_files, base.name)

    base_inj_raw = base_files[INJECT_CONF][3]
    new_inj_raw, dropped_entries, added_entries = patch_inject_conf(base_inj_raw)
    print(f'base       : {base} ({base.stat().st_size} B, {len(base_files)} entries, vol={volume_name!r})')
    print('invariants : Clock v6 OK, page27h OK, Codex Widget rc.jobs OK, InputUI OK, cloudd OK')
    print(f'inject.conf: {len(base_inj_raw)} B -> {len(new_inj_raw)} B (limit {INJECT_MAX_BYTES} B, '
          f'delta {len(new_inj_raw) - len(base_inj_raw):+d} B)')
    print(f'  dropped  : {dropped_entries}')
    print(f'  added    : {added_entries}')

    profiles = verify_and_collect_profiles()
    for _key, (apfs_path, raw, digest) in profiles.items():
        print(f'profile    : {apfs_path} ({len(raw)} B, sha256={digest.hex()[:16]}...)')

    work_parent = out_path.parent if out_path is not None else None
    with TemporaryDirectory(dir=work_parent, prefix='cam-m2-u3-') as temp:
        tdir = Path(temp)
        stage = cam_m2.stage_userland_sources(tdir / 'cam-work', enable_front=args.enable_front)
        apply_v3_source_fixes(stage)
        media_bytes = build_media_dylib_macos(
            stage, tdir / 'libdada-camera-media.dylib', enable_front=args.enable_front
        )
        print(f'compiled   : {MEDIA_DYLIB} ({len(media_bytes)} B, arm64e, signed, no __interpose, '
              f'enable_front={args.enable_front}, sha256={sha256(media_bytes).hexdigest()[:16]}...)')

        if args.dry_run:
            print('DRY-RUN OK : no APFS written')
            return 0

        assert out_path is not None
        files = dict(base_files)
        im, iu, ig, _ = files[INJECT_CONF]
        files[INJECT_CONF] = (im, iu, ig, new_inj_raw)
        files[MEDIA_DYLIB] = (0o100755, 0, 0, media_bytes)
        for _, (apfs_path, raw, _) in profiles.items():
            files[apfs_path] = (0o100644, 0, 0, raw)

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        candidate = tdir / out_path.name
        build_ramdisk(candidate, apfs_work, volume_name, files, compress=True)

        rb_vol, rb_files = inventory(candidate)
        assert rb_vol == volume_name, f'Volume name mismatch: {rb_vol!r} != {volume_name!r}'
        assert rb_files == files, 'APFS readback mismatch!'
        verify_base_invariants(rb_files, out_path.name)

        changed = sorted(k for k in set(base_files) | set(rb_files) if base_files.get(k) != rb_files.get(k))
        expected_changed = sorted([
            INJECT_CONF,
            MEDIA_DYLIB,
            *(apfs_path for apfs_path, _, _ in profiles.values()),
        ])
        assert changed == expected_changed, f'Unexpected changed entries: {changed} != {expected_changed}'
        assert rb_files[CLOCK_DYLIB] == base_files[CLOCK_DYLIB]
        assert rb_files[ICON_DYLIB] == base_files[ICON_DYLIB]
        assert rb_files[RC_JOBS] == base_files[RC_JOBS]
        assert rb_files[JETSAM_PLIST] == base_files[JETSAM_PLIST]
        assert rb_files[CLOUDD_PLIST] == base_files[CLOUDD_PLIST]

        if out_path.exists():
            out_path.unlink()
        os.link(candidate, out_path)

    out_sha = sha256(out_path.read_bytes()).hexdigest()
    print(f'VERIFIED   : changed={changed}')
    print(f'WROTE      : {out_path} ({out_path.stat().st_size} B, {len(rb_files)} entries, sha256={out_sha})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
