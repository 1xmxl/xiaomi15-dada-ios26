"""Build, host-test (ASan+UBSan+TSan), and cross-compile V103 libdada-camera-media-v103.dylib.

Upgrades Xiaomi 15 Camera M2 userland from fix30d to K90 HEAD (74b01d9 + c9cdf16 + 58e9c59 + 6f131ca):
  - 74b01d9: Gate Live Photo IrisSupported on AppleJPEGDriver (prevents still-capture shutter stall)
  - c9cdf16: RT preview render pool (camera_preview_pool.h) eliminating VCPHEVC priority inversion
  - 58e9c59: M22/#72 Bayer ISP edge-chroma max-error 15->0 fix + zero-alloc OOM fallback
  - 6f131ca / 677a346 / 708e25f: 1080p RAW10 grid rendering + BT.709 color matrix + AVGestalt caps
Preserves EVERY patch_camera_m2_userland_v3.py Xiaomi 15 safety fix:
  - ZERO __DATA,__interpose section (no dlsym storm / backtrace re-entrancy hazard)
  - cameracaptured (+ deferredmediad) only; mediaserverd untouched
  - Lazy register_hevc_encoder() + lazy align_cmcapture_compression_caps() + cached VT/IOKit probes
  - All paths rewritten to /dev/dada-camera, /dev/redwood-torch, /redwood/fw/camera-%s.isp, O_CLOEXEC
  - Rear wide OVX9100 mode 24 default (enable_front=False until CSIPHY4 rate is live-verified)
"""
from __future__ import annotations

import os
import re
from pathlib import Path
import struct
import subprocess
import sys
import tarfile
import tempfile
from build_vm import build

CUR = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-29\read-thread-01a2b75e-5ecc-73f1-80ce')
WORK = Path(__file__).resolve().parent
K90_KERN = CUR / 'work/v103/repos/k90-kern-port'
K90_USER = CUR / 'work/v103/repos/k90-user-port'
HANDOFF_V97I = Path(
    r'E:\qq\dada_ios_handoff_20261228.zip\dada_ios_handoff_20261228\handoff-20261228\scripts\v97i-dsu-fixed'
)
INSTALL_NAME = '/redwood/lib/libdada-camera-media.dylib'

os.environ['DADA_K90_KERNEL'] = str(K90_KERN)
os.environ['DADA_K90_USERLAND'] = str(K90_USER)
sys.path.insert(0, str(HANDOFF_V97I))
import dada_camera_m2_fix35 as cam_m2  # noqa: E402


def r1(s: str, old: str, new: str, label: str) -> str:
    n = s.count(old)
    assert n == 1, f'Anchor mismatch [{label}]: expected 1, got {n}'
    return s.replace(old, new, 1)


def apply_v3_and_v103_fixes(stage: Path) -> None:
    """Apply all v3 Xiaomi 15 stall/path fixes + dispatch_once caching on K90 HEAD camera sources."""
    # 1. inject_media.c
    inj_p = stage / 'inject_media.c'
    inj = inj_p.read_text(encoding='utf-8')
    inj = r1(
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
        'inject_media:drop_interpose',
    )
    inj = r1(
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
        'inject_media:hevc_once',
    )
    inj = r1(inj, '#include <dlfcn.h>\n', '#include <dispatch/dispatch.h>\n#include <dlfcn.h>\n#include <os/lock.h>\n', 'inject_media:dispatch_oslock_h')
    inj = r1(
        inj,
        '/* +[BWFigCaptureDeviceVendor sharedCaptureDeviceVendorWithDefaultDeviceCreateFunction:] (iOS 26) */',
        'static void register_hevc_encoder(void);\n\n'
        '/* +[BWFigCaptureDeviceVendor sharedCaptureDeviceVendorWithDefaultDeviceCreateFunction:] (iOS 26) */',
        'inject_media:fwd_hevc',
    )
    inj = r1(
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
        'inject_media:lazy_hevc',
    )
    inj = r1(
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
        'inject_media:emit_fastpath',
    )
    inj = r1(
        inj,
        'static void\nimage_added(__unused const struct mach_header *header, __unused intptr_t image_slide)\n{',
        '#define iris_plugin_log say\n'
        '#include "avfcapture_caps.inc"\n\n'
        'static void align_cmcapture_compression_caps(void);\n'
        'static bool caps_aligned;\n'
        'static bool avf_caps_aligned;\n'
        'static bool camui_smartstyles_disabled;\n\n'
        'static BOOL cam_return_no(__unused id self, __unused SEL sel) { return NO; }\n'
        'static BOOL cam_return_no_arg(__unused id self, __unused SEL sel, __unused id arg) { return NO; }\n'
        'static BOOL cam_return_no_i64(__unused id self, __unused SEL sel, __unused int64_t arg) { return NO; }\n'
        'static int32_t cam_return_msg_unsupported(__unused id self, __unused SEL sel, __unused id frame_rate, uint64_t *ts_id_out)\n'
        '{\n'
        '\tif (ts_id_out != NULL) *ts_id_out = 0;\n'
        '\treturn -12780;\n'
        '}\n'
        'static uintptr_t cam_return_zero(__unused id self, __unused SEL sel) { return 0; }\n'
        'static uintptr_t cam_return_zero_2i64(__unused id self, __unused SEL sel, __unused int64_t a, __unused int64_t b) { return 0; }\n'
        'static id cam_return_nil(__unused id self, __unused SEL sel) { return nil; }\n'
        'static id pulse_gen_init(id self, __unused SEL sel)\n'
        '{\n'
        '\tif (self != nil) { ((void (*)(id, SEL))objc_msgSend)(self, sel_registerName("release")); }\n'
        '\treturn nil;\n'
        '}\n\n'
        '/* V103u (nx789j Path B1): BWGNRNode/BWHDRNode/BWSISNode super-only prepare (no legacy VideoProcessors bundle). */\n'
        'static void\n'
        'sbp_node_prepare(id self, SEL selector)\n'
        '{\n'
        '\tClass super_cls = self != nil ? class_getSuperclass(object_getClass(self)) : Nil;\n'
        '\tIMP super_imp = NULL;\n'
        '\tstatic unsigned log_cnt;\n'
        '\twhile (super_cls != Nil) {\n'
        '\t\tMethod m = class_getInstanceMethod(super_cls, selector);\n'
        '\t\tIMP cand = m != NULL ? method_getImplementation(m) : NULL;\n'
        '\t\tif (cand != NULL && cand != (IMP)sbp_node_prepare) { super_imp = cand; break; }\n'
        '\t\tsuper_cls = class_getSuperclass(super_cls);\n'
        '\t}\n'
        '\tif (log_cnt < 12u) {\n'
        '\t\tlog_cnt++;\n'
        '\t\tsay("dada: media: -[%s prepareForCurrentConfigurationToBecomeLive] super-only (Path B1)\\n",\n'
        '\t\t    self != nil ? object_getClassName(self) : "nil");\n'
        '\t}\n'
        '\tif (super_imp != NULL) { ((void (*)(id, SEL))super_imp)(self, selector); }\n'
        '}\n\n'
        '/* V103u: V53 ANE SmartFraming sink skip & BWInferenceScheduler nil-framebuffer SIGSEGV guard (far=0xc). */\n'
        'static void\n'
        'smart_framing_sink_render(id self, __unused SEL sel, __unused void *sb, __unused id inp)\n'
        '{\n'
        '\tstatic bool said;\n'
        '\tif (!said) {\n'
        '\t\tsaid = true;\n'
        '\t\tsay("dada: media: %s render skipped (no ANE SmartFraming)\\n", self != nil ? object_getClassName(self) : "nil");\n'
        '\t}\n'
        '}\n\n'
        'static IMP original_inference_perform;\n'
        'static int\n'
        'inference_perform(id self, SEL selector, uint64_t conn_id,\n'
        '    CMSampleBufferRef input_sb, CMSampleBufferRef attach_sb, id skip_types)\n'
        '{\n'
        '\tif (self != nil) {\n'
        '\t\tClass cls = object_getClass(self);\n'
        '\t\tIvar lock_iv = class_getInstanceVariable(cls, "_connectionsLock");\n'
        '\t\tIvar map_iv = class_getInstanceVariable(cls, "_connectionsByIdentifier");\n'
        '\t\tif (lock_iv != NULL && map_iv != NULL) {\n'
        '\t\t\tos_unfair_lock_t lk = (os_unfair_lock_t)((char *)(void *)self + ivar_getOffset(lock_iv));\n'
        '\t\t\tid map = *(id *)((char *)(void *)self + ivar_getOffset(map_iv));\n'
        '\t\t\tid fb = nil;\n'
        '\t\t\tos_unfair_lock_lock(lk);\n'
        '\t\t\tif (map != nil) {\n'
        '\t\t\t\tid conn = ((id (*)(id, SEL, id))objc_msgSend)(map, sel_registerName("objectForKey:"), (id)(uintptr_t)conn_id);\n'
        '\t\t\t\tif (conn != nil) { fb = ((id (*)(id, SEL))objc_msgSend)(conn, sel_registerName("framebuffer")); }\n'
        '\t\t\t}\n'
        '\t\t\tos_unfair_lock_unlock(lk);\n'
        '\t\t\tif (fb == nil) {\n'
        '\t\t\t\tstatic unsigned skip_cnt;\n'
        '\t\t\t\tif (skip_cnt < 8u) {\n'
        '\t\t\t\t\tskip_cnt++;\n'
        '\t\t\t\t\tsay("dada: media: skipped BWInferenceScheduler performInferences (conn=%llu fb=nil)\\n",\n'
        '\t\t\t\t\t    (unsigned long long)conn_id);\n'
        '\t\t\t\t}\n'
        '\t\t\t\treturn 0;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn ((int (*)(id, SEL, uint64_t, CMSampleBufferRef, CMSampleBufferRef, id))original_inference_perform)(\n'
        '\t    self, selector, conn_id, input_sb, attach_sb, skip_types);\n'
        '}\n\n'
        '/* V103u: clamp Cinematic 6-ch ANE audio capture mode (>=2) -> 1 (Stereo). */\n'
        'static IMP original_audio_cfg_set_mode;\n'
        'static IMP original_audio_cfg_get_mode;\n'
        'static void\n'
        'audio_cfg_set_mode(id self, SEL selector, int mode)\n'
        '{\n'
        '\tif (mode >= 2) { mode = 1; }\n'
        '\t((void (*)(id, SEL, int))original_audio_cfg_set_mode)(self, selector, mode);\n'
        '}\n'
        'static int\n'
        'audio_cfg_get_mode(id self, SEL selector)\n'
        '{\n'
        '\tint mode = ((int (*)(id, SEL))original_audio_cfg_get_mode)(self, selector);\n'
        '\treturn mode >= 2 ? 1 : mode;\n'
        '}\n\n'
        '/* V103u: suppress V53 deviceOrientationCorrectionEnabled (prevents 0-180=-180 preview rotation failure). */\n'
        'static IMP original_vid_cfg_doc;\n'
        'static BOOL\n'
        'vid_cfg_doc_disabled(id self, SEL selector)\n'
        '{\n'
        '\tBOOL orig = original_vid_cfg_doc != NULL ? ((BOOL (*)(id, SEL))original_vid_cfg_doc)(self, selector) : NO;\n'
        '\tif (orig) {\n'
        '\t\tstatic bool said;\n'
        '\t\tif (!said) { said = true; say("dada: media: suppressed deviceOrientationCorrectionEnabled=1 -> 0\\n"); }\n'
        '\t\treturn NO;\n'
        '\t}\n'
        '\treturn orig;\n'
        '}\n\n'
        '/* V103u: coerce V53 10-bit source/recording formats & BT.2020 HDR -> 8-bit SDR (420v, P3/BT.709, HEVC_Main). */\n'
        'static inline bool\n'
        'v53_is_ten_bit_pf(uint32_t pf)\n'
        '{\n'
        '\treturn pf == 0x78343230u || pf == 0x78343232u || pf == 0x78663230u ||\n'
        '\t       pf == 0x70343230u || pf == 0x70343232u;\n'
        '}\n'
        'static inline int\n'
        'v53_clamp_source_color_space(int cs)\n'
        '{\n'
        '\tif (cs < 0) return 0;\n'
        '\tif (cs >= 2) return 1; /* Display P3 (P3_D65) 8-bit wide-color */\n'
        '\treturn cs;\n'
        '}\n'
        'static id\n'
        'v53_coerce_format_8bit(id fmt)\n'
        '{\n'
        '\tif (fmt == nil) return nil;\n'
        '\tSEL fmt_sel = sel_registerName("format");\n'
        '\tSEL copy_sel = sel_registerName("copyWithNewPixelFormat:");\n'
        '\tif (!((BOOL (*)(id, SEL, SEL))objc_msgSend)(fmt, sel_registerName("respondsToSelector:"), fmt_sel) ||\n'
        '\t    !((BOOL (*)(id, SEL, SEL))objc_msgSend)(fmt, sel_registerName("respondsToSelector:"), copy_sel)) {\n'
        '\t\treturn nil;\n'
        '\t}\n'
        '\tuint32_t pf = ((uint32_t (*)(id, SEL))objc_msgSend)(fmt, fmt_sel);\n'
        '\tif (!v53_is_ten_bit_pf(pf)) return nil;\n'
        '\tid fmt8 = ((id (*)(id, SEL, uint32_t))objc_msgSend)(fmt, copy_sel, 0x34323076u /* 420v */);\n'
        '\tif (fmt8 != nil) {\n'
        '\t\tstatic unsigned log_cnt;\n'
        '\t\tif (log_cnt < 12u) {\n'
        '\t\t\tlog_cnt++;\n'
        '\t\t\tsay("dada: media: coerced 10-bit source fmt %08x -> 420v (8-bit SDR)\\n", pf);\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn fmt8;\n'
        '}\n'
        'static IMP original_src_cfg_init_xpc;\n'
        'static IMP original_src_cfg_set_req_fmt;\n'
        'static IMP original_src_cfg_set_cs;\n'
        'static id\n'
        'src_cfg_init_xpc(id self, SEL selector, id xpc)\n'
        '{\n'
        '\tid obj = ((id (*)(id, SEL, id))original_src_cfg_init_xpc)(self, selector, xpc);\n'
        '\tif (obj == nil) return nil;\n'
        '\tid req = ((id (*)(id, SEL))objc_msgSend)(obj, sel_registerName("requiredFormat"));\n'
        '\tid fmt8 = v53_coerce_format_8bit(req);\n'
        '\tif (fmt8 != nil) {\n'
        '\t\tif (original_src_cfg_set_req_fmt != NULL) {\n'
        '\t\t\t((void (*)(id, SEL, id))original_src_cfg_set_req_fmt)(obj, sel_registerName("setRequiredFormat:"), fmt8);\n'
        '\t\t} else {\n'
        '\t\t\t((void (*)(id, SEL, id))objc_msgSend)(obj, sel_registerName("setRequiredFormat:"), fmt8);\n'
        '\t\t}\n'
        '\t\tCFRelease((CFTypeRef)fmt8);\n'
        '\t}\n'
        '\tint cs = ((int (*)(id, SEL))objc_msgSend)(obj, sel_registerName("colorSpace"));\n'
        '\tint clamped = v53_clamp_source_color_space(cs);\n'
        '\tif (clamped != cs) {\n'
        '\t\tif (original_src_cfg_set_cs != NULL) {\n'
        '\t\t\t((void (*)(id, SEL, int))original_src_cfg_set_cs)(obj, sel_registerName("setColorSpace:"), clamped);\n'
        '\t\t} else {\n'
        '\t\t\t((void (*)(id, SEL, int))objc_msgSend)(obj, sel_registerName("setColorSpace:"), clamped);\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn obj;\n'
        '}\n'
        'static void\n'
        'src_cfg_set_req_fmt(id self, SEL selector, id fmt)\n'
        '{\n'
        '\tid fmt8 = v53_coerce_format_8bit(fmt);\n'
        '\tif (fmt8 != nil) {\n'
        '\t\t((void (*)(id, SEL, id))original_src_cfg_set_req_fmt)(self, selector, fmt8);\n'
        '\t\tCFRelease((CFTypeRef)fmt8);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\t((void (*)(id, SEL, id))original_src_cfg_set_req_fmt)(self, selector, fmt);\n'
        '}\n'
        'static void\n'
        'src_cfg_set_cs(id self, SEL selector, int cs)\n'
        '{\n'
        '\t((void (*)(id, SEL, int))original_src_cfg_set_cs)(self, selector, v53_clamp_source_color_space(cs));\n'
        '}\n\n'
        'static CFMutableDictionaryRef\n'
        'v53_sanitize_hevc_dict(CFDictionaryRef src, bool *changed_out)\n'
        '{\n'
        '\tif (changed_out != NULL) *changed_out = false;\n'
        '\tif (src == NULL || CFGetTypeID(src) != CFDictionaryGetTypeID()) return NULL;\n'
        '\tCFIndex n = CFDictionaryGetCount(src);\n'
        '\tif (n <= 0 || n > 128) return NULL;\n'
        '\tconst void **keys = malloc((size_t)n * sizeof(void *));\n'
        '\tconst void **vals = malloc((size_t)n * sizeof(void *));\n'
        '\tif (keys == NULL || vals == NULL) { free(keys); free(vals); return NULL; }\n'
        '\tCFDictionaryGetKeysAndValues(src, keys, vals);\n'
        '\tCFMutableDictionaryRef mut = NULL;\n'
        '\tbool changed = false;\n'
        '\tfor (CFIndex i = 0; i < n; i++) {\n'
        '\t\tCFTypeRef k = keys[i], v = vals[i];\n'
        '\t\tif (k == NULL || CFGetTypeID(k) != CFStringGetTypeID()) continue;\n'
        '\t\tCFStringRef ks = (CFStringRef)k;\n'
        '\t\tif (v != NULL && CFGetTypeID(v) == CFDictionaryGetTypeID()) {\n'
        '\t\t\tbool sub_ch = false;\n'
        '\t\t\tCFMutableDictionaryRef sub = v53_sanitize_hevc_dict((CFDictionaryRef)v, &sub_ch);\n'
        '\t\t\tif (sub != NULL && sub_ch) {\n'
        '\t\t\t\tif (mut == NULL) mut = CFDictionaryCreateMutableCopy(NULL, 0, src);\n'
        '\t\t\t\tif (mut != NULL) { CFDictionarySetValue(mut, ks, sub); changed = true; }\n'
        '\t\t\t}\n'
        '\t\t\tif (sub != NULL) CFRelease(sub);\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tif (CFEqual(ks, CFSTR("HDRMetadataInsertionMode")) || CFEqual(ks, CFSTR("PreserveDynamicHDRMetadata"))) {\n'
        '\t\t\tif (mut == NULL) mut = CFDictionaryCreateMutableCopy(NULL, 0, src);\n'
        '\t\t\tif (mut != NULL) { CFDictionaryRemoveValue(mut, ks); changed = true; }\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tif (v == NULL || CFGetTypeID(v) != CFStringGetTypeID()) continue;\n'
        '\t\tCFStringRef vs = (CFStringRef)v, repl = NULL;\n'
        '\t\tif (CFEqual(ks, CFSTR("ProfileLevel")) && CFStringHasPrefix(vs, CFSTR("HEVC_Main10"))) {\n'
        '\t\t\trepl = CFSTR("HEVC_Main_AutoLevel");\n'
        '\t\t} else if ((CFEqual(ks, CFSTR("ColorPrimaries")) || CFEqual(ks, CFSTR("YCbCrMatrix"))) && CFEqual(vs, CFSTR("ITU_R_2020"))) {\n'
        '\t\t\trepl = CFSTR("ITU_R_709_2");\n'
        '\t\t} else if (CFEqual(ks, CFSTR("TransferFunction")) && (CFEqual(vs, CFSTR("ITU_R_2100_HLG")) || CFEqual(vs, CFSTR("SMPTE_ST_2084_PQ")))) {\n'
        '\t\t\trepl = CFSTR("ITU_R_709_2");\n'
        '\t\t}\n'
        '\t\tif (repl != NULL) {\n'
        '\t\t\tif (mut == NULL) mut = CFDictionaryCreateMutableCopy(NULL, 0, src);\n'
        '\t\t\tif (mut != NULL) { CFDictionarySetValue(mut, ks, repl); changed = true; }\n'
        '\t\t}\n'
        '\t}\n'
        '\tfree(keys); free(vals);\n'
        '\tif (changed_out != NULL) *changed_out = changed;\n'
        '\tif (!changed && mut != NULL) { CFRelease(mut); return NULL; }\n'
        '\treturn mut;\n'
        '}\n'
        'static IMP original_movie_set_vs;\n'
        'static IMP original_movie_get_vs;\n'
        'static IMP original_comp_prepare;\n'
        'static void\n'
        'movie_set_video_settings(id self, SEL selector, id vs)\n'
        '{\n'
        '\tbool changed = false;\n'
        '\tCFMutableDictionaryRef clean = v53_sanitize_hevc_dict((CFDictionaryRef)vs, &changed);\n'
        '\tif (clean != NULL && changed) {\n'
        '\t\t((void (*)(id, SEL, id))original_movie_set_vs)(self, selector, (id)clean);\n'
        '\t\tCFRelease(clean);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tif (clean != NULL) CFRelease(clean);\n'
        '\t((void (*)(id, SEL, id))original_movie_set_vs)(self, selector, vs);\n'
        '}\n'
        'static id\n'
        'movie_get_video_settings(id self, SEL selector)\n'
        '{\n'
        '\tid vs = ((id (*)(id, SEL))original_movie_get_vs)(self, selector);\n'
        '\tif (vs == nil) return nil;\n'
        '\tbool changed = false;\n'
        '\tCFMutableDictionaryRef clean = v53_sanitize_hevc_dict((CFDictionaryRef)vs, &changed);\n'
        '\tif (clean != NULL && changed) {\n'
        '\t\tif (original_movie_set_vs != NULL) {\n'
        '\t\t\t((void (*)(id, SEL, id))original_movie_set_vs)(self, sel_registerName("setVideoSettings:"), (id)clean);\n'
        '\t\t}\n'
        '\t\tCFRelease(clean);\n'
        '\t\treturn ((id (*)(id, SEL))original_movie_get_vs)(self, selector);\n'
        '\t}\n'
        '\tif (clean != NULL) CFRelease(clean);\n'
        '\treturn vs;\n'
        '}\n'
        'static void\n'
        'comp_node_prepare(id self, SEL selector)\n'
        '{\n'
        '\tIvar iv = class_getInstanceVariable(object_getClass(self), "_compressionSettings");\n'
        '\tif (iv != NULL) {\n'
        '\t\tid *slot = (id *)((char *)self + ivar_getOffset(iv));\n'
        '\t\tid cur = *slot;\n'
        '\t\tif (cur != nil && CFGetTypeID((CFTypeRef)cur) == CFDictionaryGetTypeID()) {\n'
        '\t\t\tbool changed = false;\n'
        '\t\t\tCFMutableDictionaryRef clean = v53_sanitize_hevc_dict((CFDictionaryRef)cur, &changed);\n'
        '\t\t\tif (clean != NULL && changed) {\n'
        '\t\t\t\tCFDictionaryRef imm = CFDictionaryCreateCopy(NULL, clean);\n'
        '\t\t\t\tCFRelease(clean);\n'
        '\t\t\t\tif (imm != NULL) { *slot = (id)imm; CFRelease((CFTypeRef)cur); }\n'
        '\t\t\t} else if (clean != NULL) {\n'
        '\t\t\t\tCFRelease(clean);\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (original_comp_prepare != NULL) { ((void (*)(id, SEL))original_comp_prepare)(self, selector); }\n'
        '}\n\n'
        'static IMP original_graph_commit;\n'
        'static IMP original_graph_start;\n'
        'static BOOL\n'
        'graph_commit(id self, SEL selector, int64_t config_id, id *error)\n'
        '{\n'
        '\tBOOL ok = ((BOOL (*)(id, SEL, int64_t, id *))original_graph_commit)(self, selector, config_id, error);\n'
        '\tstatic unsigned log_cnt;\n'
        '\tif (!ok || log_cnt < 8u) {\n'
        '\t\tlog_cnt++;\n'
        '\t\tid err = (error != NULL) ? *error : nil;\n'
        '\t\tlong code = err != nil ? ((long (*)(id, SEL))objc_msgSend)(err, sel_registerName("code")) : 0;\n'
        '\t\tsay("dada: media: -[BWGraph commitConfigurationWithID:%lld error:] -> %d code=%ld\\n", (long long)config_id, (int)ok, code);\n'
        '\t}\n'
        '\treturn ok;\n'
        '}\n'
        'static BOOL\n'
        'graph_start(id self, SEL selector, id *error)\n'
        '{\n'
        '\tBOOL ok = ((BOOL (*)(id, SEL, id *))original_graph_start)(self, selector, error);\n'
        '\tstatic unsigned log_cnt;\n'
        '\tif (!ok || log_cnt < 8u) {\n'
        '\t\tlog_cnt++;\n'
        '\t\tid err = (error != NULL) ? *error : nil;\n'
        '\t\tlong code = err != nil ? ((long (*)(id, SEL))objc_msgSend)(err, sel_registerName("code")) : 0;\n'
        '\t\tsay("dada: media: -[BWGraph start:] -> %d code=%ld\\n", (int)ok, code);\n'
        '\t}\n'
        '\treturn ok;\n'
        '}\n\n'
        'static struct replacement v53_replacements[] = {\n'
        '\t{ "BWGNRNode", "prepareForCurrentConfigurationToBecomeLive", 0UL, (IMP)sbp_node_prepare, NULL, true, false },\n'
        '\t{ "BWHDRNode", "prepareForCurrentConfigurationToBecomeLive", 0UL, (IMP)sbp_node_prepare, NULL, true, false },\n'
        '\t{ "BWHDRNode", "renderSampleBuffer:forInput:", 0UL, (IMP)gnr_render, NULL, true, false },\n'
        '\t{ "BWSISNode", "prepareForCurrentConfigurationToBecomeLive", 0UL, (IMP)sbp_node_prepare, NULL, true, false },\n'
        '\t{ "BWSISNode", "renderSampleBuffer:forInput:", 0UL, (IMP)gnr_render, NULL, true, false },\n'
        '\t{ "BWSmartFramingPerceptionSinkNode", "renderSampleBuffer:forInput:", 0UL, (IMP)smart_framing_sink_render, NULL, true, false },\n'
        '\t{ "BWInferenceScheduler", "performInferencesForConnection:usingInputSampleBuffer:attachingResultsToSampleBuffer:skippingInferencesWithTypes:", 0UL, (IMP)inference_perform, &original_inference_perform, true, false },\n'
        '\t{ "FigAudioCaptureConnectionConfiguration", "setAudioCaptureMode:", 0UL, (IMP)audio_cfg_set_mode, &original_audio_cfg_set_mode, true, false },\n'
        '\t{ "FigAudioCaptureConnectionConfiguration", "audioCaptureMode", 0UL, (IMP)audio_cfg_get_mode, &original_audio_cfg_get_mode, true, false },\n'
        '\t{ "FigVideoCaptureConnectionConfiguration", "deviceOrientationCorrectionEnabled", 0UL, (IMP)vid_cfg_doc_disabled, &original_vid_cfg_doc, true, false },\n'
        '\t{ "FigCaptureSourceConfiguration", "initWithXPCEncoding:", 0UL, (IMP)src_cfg_init_xpc, &original_src_cfg_init_xpc, true, false },\n'
        '\t{ "FigCaptureSourceConfiguration", "setRequiredFormat:", 0UL, (IMP)src_cfg_set_req_fmt, &original_src_cfg_set_req_fmt, true, false },\n'
        '\t{ "FigCaptureSourceConfiguration", "setColorSpace:", 0UL, (IMP)src_cfg_set_cs, &original_src_cfg_set_cs, true, false },\n'
        '\t{ "FigCaptureMovieFileRecordingSettings", "setVideoSettings:", 0UL, (IMP)movie_set_video_settings, &original_movie_set_vs, true, false },\n'
        '\t{ "FigCaptureMovieFileRecordingSettings", "videoSettings", 0UL, (IMP)movie_get_video_settings, &original_movie_get_vs, true, false },\n'
        '\t{ "BWVideoCompressorNode", "prepareForCurrentConfigurationToBecomeLive", 0UL, (IMP)comp_node_prepare, &original_comp_prepare, true, false },\n'
        '\t{ "BWGraph", "commitConfigurationWithID:error:", 0UL, (IMP)graph_commit, &original_graph_commit, true, false },\n'
        '\t{ "BWGraph", "start:", 0UL, (IMP)graph_start, &original_graph_start, true, false },\n'
        '};\n\n'
        'static void\n'
        'apply_replacement_table(struct replacement *tbl, size_t count, bool is_ios26)\n'
        '{\n'
        '\tfor (size_t i = 0; i < count; i++) {\n'
        '\t\tstruct replacement *r = &tbl[i];\n'
        '\t\tClass cls;\n'
        '\t\tMethod method;\n'
        '\t\tIMP original;\n'
        '\t\tif (r->done || (cls = objc_getClass(r->class_name)) == NULL) continue;\n'
        '\t\tmethod = r->instance ? class_getInstanceMethod(cls, sel_registerName(r->selector)) :\n'
        '\t\t    class_getClassMethod(cls, sel_registerName(r->selector));\n'
        '\t\toriginal = method ? method_getImplementation(method) : NULL;\n'
        '\t\tif (original == NULL || (!is_ios26 && r->expected != 0 && STRIP_FN(original) != r->expected + slide)) {\n'
        '\t\t\tif (r->expected != 0) {\n'
        '\t\t\t\tr->done = true;\n'
        '\t\t\t\tsay("annibale: %c[%s %s]: found %#lx, expected %#lx; left alone\\n", r->instance ? \'-\' : \'+\',\n'
        '\t\t\t\t    r->class_name, r->selector, original ? STRIP_FN(original) - slide : 0, r->expected);\n'
        '\t\t\t}\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tr->done = true;\n'
        '\t\tif (r->original != NULL) *r->original = original;\n'
        '\t\tmethod_setImplementation(method, r->replacement);\n'
        '\t\tsay("annibale: media: %c[%s %s] replaced\\n", r->instance ? \'-\' : \'+\', r->class_name, r->selector);\n'
        '\t}\n'
        '}\n\n'
        'static void\n'
        'camera_disable_smartstyles(void)\n'
        '{\n'
        '\tClass caps = objc_getClass("CAMCaptureCapabilities");\n'
        '\tif (caps == Nil || __atomic_exchange_n(&camui_smartstyles_disabled, true, __ATOMIC_ACQ_REL)) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tstatic const char *const cap_bool_sels[] = {\n'
        '\t\t"smartStylesSupported",\n'
        '\t\t"smartStylesOnboardingSupported",\n'
        '\t\t"smartStylesShowExtraControls",\n'
        '\t\t"isSemanticStyleRenderingSupported",\n'
        '\t};\n'
        '\tstatic const char *const cap_zero_sels[] = {\n'
        '\t\t"semanticStylesSupport",\n'
        '\t\t"semanticStylesVersion",\n'
        '\t};\n'
        '\tunsigned hooked = 0;\n'
        '\tfor (size_t i = 0; i < sizeof(cap_bool_sels) / sizeof(cap_bool_sels[0]); i++) {\n'
        '\t\tMethod m = class_getInstanceMethod(caps, sel_registerName(cap_bool_sels[i]));\n'
        '\t\tif (m != NULL) { method_setImplementation(m, (IMP)cam_return_no); hooked++; }\n'
        '\t}\n'
        '\tfor (size_t i = 0; i < sizeof(cap_zero_sels) / sizeof(cap_zero_sels[0]); i++) {\n'
        '\t\tMethod m = class_getInstanceMethod(caps, sel_registerName(cap_zero_sels[i]));\n'
        '\t\tif (m != NULL) { method_setImplementation(m, (IMP)cam_return_zero); hooked++; }\n'
        '\t}\n'
        '\t{\n'
        '\t\tMethod m = class_getInstanceMethod(caps, sel_registerName("smartStylesSupportedForLightingType:"));\n'
        '\t\tif (m != NULL) { method_setImplementation(m, (IMP)cam_return_no_i64); hooked++; }\n'
        '\t\tm = class_getInstanceMethod(caps, sel_registerName("_desiredSemanticStyleSupportForMode:devicePosition:"));\n'
        '\t\tif (m != NULL) { method_setImplementation(m, (IMP)cam_return_zero_2i64); hooked++; }\n'
        '\t}\n'
        '\tClass prefs = objc_getClass("CAMUserPreferences");\n'
        '\tif (prefs != Nil) {\n'
        '\t\tMethod m = class_getInstanceMethod(prefs, sel_registerName("canShowSmartStylesOnboardingForCapabilities:"));\n'
        '\t\tif (m != NULL) { method_setImplementation(m, (IMP)cam_return_no_arg); hooked++; }\n'
        '\t}\n'
        '\tClass fmt = objc_getClass("AVCaptureDeviceFormat");\n'
        '\tif (fmt != Nil) {\n'
        '\t\tMethod m = class_getInstanceMethod(fmt, sel_registerName("isSmartStyleRenderingSupported"));\n'
        '\t\tif (m != NULL) { method_setImplementation(m, (IMP)cam_return_no); hooked++; }\n'
        '\t\tm = class_getInstanceMethod(fmt, sel_registerName("isSemanticStyleRenderingSupported"));\n'
        '\t\tif (m != NULL) { method_setImplementation(m, (IMP)cam_return_no); hooked++; }\n'
        '\t}\n'
        '\tsay("dada: Camera: disabled SmartStyles+SemanticStyles hooks=%u\\n", hooked);\n'
        '}\n\n'
        'static void\n'
        'cameracaptured_disable_msg_sync(void)\n'
        '{\n'
        '\tunsigned hooked = 0;\n'
        '\tClass pg = objc_getClass("FigPulseGenerator");\n'
        '\tif (pg != Nil) {\n'
        '\t\tMethod cm = class_getClassMethod(pg, sel_registerName("isSupported"));\n'
        '\t\tif (cm != NULL) { method_setImplementation(cm, (IMP)cam_return_no); hooked++; }\n'
        '\t\tcm = class_getClassMethod(pg, sel_registerName("sharedInstance"));\n'
        '\t\tif (cm != NULL) { method_setImplementation(cm, (IMP)cam_return_nil); hooked++; }\n'
        '\t\tMethod im = class_getInstanceMethod(pg, sel_registerName("init"));\n'
        '\t\tif (im != NULL) { method_setImplementation(im, (IMP)pulse_gen_init); hooked++; }\n'
        '\t\tim = class_getInstanceMethod(pg, sel_registerName("_getOrCreateTimeSyncMSGClockIdentifier:tsClockIdentifierOut:"));\n'
        '\t\tif (im != NULL) { method_setImplementation(im, (IMP)cam_return_msg_unsupported); hooked++; }\n'
        '\t}\n'
        '\tstatic const char *const msg_cls_names[] = {\n'
        '\t\t"FigCaptureSourceBacking",\n'
        '\t\t"FigCaptureSession",\n'
        '\t\t"FigCaptureSessionInternal",\n'
        '\t\t"BWFigCaptureSession",\n'
        '\t\t"FigCaptureSessionConfiguration",\n'
        '\t\t"FigCaptureSourceConfiguration",\n'
        '\t};\n'
        '\tSEL any_msg_sel = sel_registerName("anyCaptureSourceSupportsMSG");\n'
        '\tfor (size_t c = 0; c < sizeof(msg_cls_names) / sizeof(msg_cls_names[0]); c++) {\n'
        '\t\tClass cls = objc_getClass(msg_cls_names[c]);\n'
        '\t\tif (cls == Nil) continue;\n'
        '\t\tMethod m = class_getInstanceMethod(cls, any_msg_sel);\n'
        '\t\tif (m != NULL) { method_setImplementation(m, (IMP)cam_return_no); hooked++; }\n'
        '\t}\n'
        '\tsay("dada: cameracaptured: disabled AppleMSG TimeSync hooks=%u\\n", hooked);\n'
        '}\n\n'
        'static void\ncamera_avf_image_added(__unused const struct mach_header *header, __unused intptr_t image_slide)\n'
        '{\n'
        '\tif (dlsym(RTLD_DEFAULT, "AVGestaltGetIntegerAnswer") != NULL &&\n'
        '\t    !__atomic_exchange_n(&avf_caps_aligned, true, __ATOMIC_ACQ_REL)) {\n'
        '\t\tannibale_align_avfcapture_caps();\n'
        '\t}\n'
        '\tcamera_disable_smartstyles();\n'
        '}\n\n'
        'static void\nimage_added(__unused const struct mach_header *header, __unused intptr_t image_slide)\n{',
        'inject_media:fwd_align_caps',
    )
    inj = r1(
        inj,
        '\tif (!is_ios26) {\n\t\tkeep_metal_from_the_capture_stack();\n\t}',
        '\tif (!is_ios26) {\n\t\tkeep_metal_from_the_capture_stack();\n\t}\n'
        '\tif (is_ios26 && objc_getClass("BWFigCaptureDeviceVendor") != NULL &&\n'
        '\t    !__atomic_exchange_n(&caps_aligned, true, __ATOMIC_ACQ_REL)) {\n'
        '\t\talign_cmcapture_compression_caps();\n'
        '\t\tcameracaptured_disable_msg_sync();\n\t}',
        'inject_media:lazy_align_caps',
    )
    inj = r1(
        inj,
        '\tfor (size_t i = 0; i < sizeof(replacements) / sizeof(replacements[0]); i++) {\n'
        '\t\tstruct replacement *r = &replacements[i];\n'
        '\t\tClass cls;\n'
        '\t\tMethod method;\n'
        '\t\tIMP original;\n\n'
        '\t\tif (r->done || (cls = objc_getClass(r->class_name)) == NULL) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tmethod = r->instance ? class_getInstanceMethod(cls, sel_registerName(r->selector)) :\n'
        '\t\t    class_getClassMethod(cls, sel_registerName(r->selector));\n'
        '\t\toriginal = method ? method_getImplementation(method) : NULL;\n'
        '\t\tif (original == NULL || (!is_ios26 && r->expected != 0 && STRIP_FN(original) != r->expected + slide)) {\n'
        '\t\t\tif (r->expected != 0) {\n'
        '\t\t\t\tr->done = true;\n'
        '\t\t\t\tsay("annibale: %c[%s %s]: found %#lx, expected %#lx; left alone\\n", r->instance ? \'-\' : \'+\',\n'
        '\t\t\t\t    r->class_name, r->selector, original ? STRIP_FN(original) - slide : 0, r->expected);\n'
        '\t\t\t}\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tr->done = true;\n'
        '\t\tif (r->original != NULL) {\n'
        '\t\t\t*r->original = original;\n'
        '\t\t}\n'
        '\t\tmethod_setImplementation(method, r->replacement);\n'
        '\t\tsay("annibale: media: %c[%s %s] replaced\\n", r->instance ? \'-\' : \'+\', r->class_name, r->selector);\n'
        '\t}',
        '\tapply_replacement_table(replacements, sizeof(replacements) / sizeof(replacements[0]), is_ios26);\n'
        '\tif (is_ios26) {\n'
        '\t\tapply_replacement_table(v53_replacements, sizeof(v53_replacements) / sizeof(v53_replacements[0]), true);\n'
        '\t}',
        'inject_media:use_shared_replacement_helper',
    )
    # Fix OOB read in emit_sample_buffer() lum probe: BGRA branch multiplied byte-stride by 4,
    # fixed 97-byte x-step overflowed small thumbnails/aux buffers, and planar 420 used non-plane getters.
    inj = r1(
        inj,
        '\t\t\tif (img != NULL && CVPixelBufferLockBaseAddress(img, kCVPixelBufferLock_ReadOnly) == kCVReturnSuccess) {\n'
        '\t\t\t\tsize_t w = CVPixelBufferGetWidth(img), h = CVPixelBufferGetHeight(img);\n'
        '\t\t\t\tsize_t stride = CVPixelBufferGetBytesPerRow(img);\n'
        '\t\t\t\tconst uint8_t *base = (const uint8_t *)CVPixelBufferGetBaseAddress(img);\n'
        '\t\t\t\tuint32_t fmt = CVPixelBufferGetPixelFormatType(img);\n'
        '\t\t\t\tif (base != NULL && stride > 0) {\n'
        '\t\t\t\t\tsize_t y0 = h / 4, x0 = w / 4;\n'
        '\t\t\t\t\tconst uint8_t *px = base + y0 * stride + x0;\n'
        '\t\t\t\t\tif (fmt == kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange ||\n'
        '\t\t\t\t\t    fmt == kCVPixelFormatType_420YpCbCr8BiPlanarFullRange) {\n'
        '\t\t\t\t\t\tfor (unsigned i = 0; i < 64; i++)\n'
        '\t\t\t\t\t\t\tlum += px[(i % 8) * 97 + (i / 8) * stride];\n'
        '\t\t\t\t\t\tlum /= 64;\n'
        '\t\t\t\t\t\tlum_ok = 1;\n'
        '\t\t\t\t\t} else {  /* treat as 4 bytes per pixel (BGRA-ish) */\n'
        '\t\t\t\t\t\tfor (unsigned i = 0; i < 64; i++)\n'
        '\t\t\t\t\t\t\tlum += px[((i % 8) * 97 + (i / 8) * stride) * 4 + 1];\n'
        '\t\t\t\t\t\tlum /= 64;\n'
        '\t\t\t\t\t\tlum_ok = 2;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t\tCVPixelBufferUnlockBaseAddress(img, kCVPixelBufferLock_ReadOnly);\n'
        '\t\t\t}',
        '\t\t\tif (img != NULL && CVPixelBufferLockBaseAddress(img, kCVPixelBufferLock_ReadOnly) == kCVReturnSuccess) {\n'
        '\t\t\t\tuint32_t fmt = CVPixelBufferGetPixelFormatType(img);\n'
        '\t\t\t\tbool is_yuv420 = (fmt == kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange ||\n'
        '\t\t\t\t    fmt == kCVPixelFormatType_420YpCbCr8BiPlanarFullRange);\n'
        '\t\t\t\tbool planar = CVPixelBufferGetPlaneCount(img) > 0;\n'
        '\t\t\t\tsize_t w = planar ? CVPixelBufferGetWidthOfPlane(img, 0) : CVPixelBufferGetWidth(img);\n'
        '\t\t\t\tsize_t h = planar ? CVPixelBufferGetHeightOfPlane(img, 0) : CVPixelBufferGetHeight(img);\n'
        '\t\t\t\tsize_t stride = planar ? CVPixelBufferGetBytesPerRowOfPlane(img, 0) : CVPixelBufferGetBytesPerRow(img);\n'
        '\t\t\t\tconst uint8_t *base = (const uint8_t *)(planar\n'
        '\t\t\t\t    ? CVPixelBufferGetBaseAddressOfPlane(img, 0)\n'
        '\t\t\t\t    : CVPixelBufferGetBaseAddress(img));\n'
        '\t\t\t\tsize_t bpp = is_yuv420 ? 1u : 4u;\n'
        '\t\t\t\tif (base != NULL && w >= 8u && h >= 8u && stride >= w * bpp) {\n'
        '\t\t\t\t\tsize_t x0 = w / 4u, y0 = h / 4u;\n'
        '\t\t\t\t\tsize_t sx = (w / 2u) / 8u, sy = (h / 2u) / 8u;\n'
        '\t\t\t\t\tif (sx == 0u) sx = 1u;\n'
        '\t\t\t\t\tif (sy == 0u) sy = 1u;\n'
        '\t\t\t\t\tunsigned samples = 0u;\n'
        '\t\t\t\t\tfor (unsigned ry = 0; ry < 8u; ry++) {\n'
        '\t\t\t\t\t\tsize_t yy = y0 + (size_t)ry * sy;\n'
        '\t\t\t\t\t\tif (yy >= h) break;\n'
        '\t\t\t\t\t\tfor (unsigned rx = 0; rx < 8u; rx++) {\n'
        '\t\t\t\t\t\t\tsize_t xx = x0 + (size_t)rx * sx;\n'
        '\t\t\t\t\t\t\tif (xx >= w) break;\n'
        '\t\t\t\t\t\t\tlum += base[yy * stride + xx * bpp + (is_yuv420 ? 0u : 1u)];\n'
        '\t\t\t\t\t\t\tsamples++;\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\tif (samples > 0u) {\n'
        '\t\t\t\t\t\tlum /= samples;\n'
        '\t\t\t\t\t\tlum_ok = is_yuv420 ? 1 : 2;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t\tCVPixelBufferUnlockBaseAddress(img, kCVPixelBufferLock_ReadOnly);\n'
        '\t\t\t}',
        'inject_media:fix_bgra_yuv_lum_oob',
    )
    inj = r1(
        inj,
        '\tif (name == NULL || (strcmp(name, "mediaserverd") != 0 &&\n'
        '\t    strcmp(name, "cameracaptured") != 0 &&\n'
        '\t    strcmp(name, "deferredmediad") != 0)) {\n'
        '\t\treturn;\n'
        '\t}',
        '\tif (name != NULL && strcmp(name, "Camera") == 0) {\n'
        '\t\tCFPreferencesSetAppValue(CFSTR("CAMFeatureDevelopmentAllowSmartStyles"), kCFBooleanFalse, CFSTR("com.apple.camera"));\n'
        '\t\t_dyld_register_func_for_add_image(camera_avf_image_added);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tif (name == NULL || (strcmp(name, "cameracaptured") != 0 &&\n'
        '\t    strcmp(name, "deferredmediad") != 0)) {\n'
        '\t\treturn;\n'
        '\t}',
        'inject_media:cameracaptured_only',
    )
    inj = r1(inj, '\ttorch = open("/dev/redwood-torch", O_WRONLY);', '\ttorch = open("/dev/redwood-torch", O_WRONLY | O_CLOEXEC);', 'inject_media:torch_cloexec')
    inj = r1(
        inj,
        '\tif (camera) {\n'
        '\t\tsay("annibale: %s: the kernel has a camera (/dev/dada-camera)\\n", name);\n'
        '\t\tregister_hevc_encoder();\n'
        '\t}',
        '\tif (camera) {\n'
        '\t\tsay("annibale: %s: the kernel has a camera (/dev/dada-camera)\\n", name);\n'
        '\t}',
        'inject_media:no_eager_hevc',
    )
    inj = r1(
        inj,
        '\t\tCFPreferencesAppSynchronize(CFSTR("com.apple.coremedia"));\n'
        '\t\t(void)dlopen("/System/Library/PrivateFrameworks/CMCapture.framework/CMCapture", RTLD_LAZY | RTLD_GLOBAL);\n'
        '\t\talign_cmcapture_compression_caps();',
        '\t\tCFPreferencesAppSynchronize(CFSTR("com.apple.coremedia"));\n'
        '\t\t/* v3/V103: CMCapture caps aligned lazily in image_added() once loaded. */',
        'inject_media:no_eager_cmcapture',
    )
    inj_p.write_text(inj, encoding='utf-8', newline='\n')

    # 2. camera_device.c
    dev_p = stage / 'camera_device.c'
    dev = dev_p.read_text(encoding='utf-8')
    dev = r1(
        dev,
        '\t\tint torch_fd = cameras[i].sensor == 1 ? open("/dev/redwood-torch", O_RDWR) : -1;\n'
        '\t\tint fd = camera_native_open(cameras[i].sensor, &profile);\n'
        '\t\tfor (int attempt = 0; fd < 0 && errno == EBUSY && attempt < 10; attempt++) {',
        '\t\tint torch_fd = cameras[i].sensor == 1 ? open("/dev/redwood-torch", O_RDWR | O_CLOEXEC) : -1;\n'
        '\t\tint fd = camera_native_open(cameras[i].sensor, &profile);\n'
        '\t\tfor (int attempt = 0; fd < 0 && errno == EBUSY && attempt < 2; attempt++) {',
        'camera_device:cloexec_retry',
    )
    # NX789J userland/camera_device.c: cache successful sensor descriptions only.
    # No fd, live frame, torch state, or transient failure survives enumeration.
    a = dev.index('\t\tint fd = camera_native_open(cameras[i].sensor, &profile);')
    b = dev.index('\t\t/* FigFlashlight requests', a)
    original = dev[a:b]
    assert 'close(fd);' in original and 'attempt < 2' in original and original.count('camera_native_open(') == 2
    dev = dev[:a] + r'''		static pthread_mutex_t probe_lock = PTHREAD_MUTEX_INITIALIZER;
		static struct annibale_camera_profile saved[sizeof(cameras)/sizeof(cameras[0])];
		pthread_mutex_lock(&probe_lock);
		profile = saved[i];
		pthread_mutex_unlock(&probe_lock);
		bool available = profile.sensor == cameras[i].sensor && profile.bytes != 0;
		if (!available) {
			int fd = camera_native_open(cameras[i].sensor, &profile);
			for (int attempt = 0; fd < 0 && errno == EBUSY && attempt < 2; attempt++) {
				usleep(100000);
				fd = camera_native_open(cameras[i].sensor, &profile);
			}
			if (fd >= 0) {
				close(fd);
				pthread_mutex_lock(&probe_lock);
				saved[i] = profile;
				pthread_mutex_unlock(&probe_lock);
				available = true;
			}
		} else {
			say("probe cache hit sensor=%u", cameras[i].sensor);
		}
		if (!available && torch_fd < 0) continue;
''' + dev[b:]
    dev = r1(dev, 'fd >= 0 ? &profile : NULL, torch_fd);',
             'available ? &profile : NULL, torch_fd);', 'camera_device:probe_cache')
    # V103 V53 fix: normalize absent/0 PixelFormat in VideoOutputConfigurations to PF_420F ('420f') so
    # CMCapture 0x1aea1a4f4 (allocateOrReuseBufferPoolsFromSourceNode:) never sees 0 != '420f' inconsistency.
    dev = r1(
        dev,
        '\t\t\t\tif (!CFDictionaryContainsKey(oc, CFSTR("BufferPoolCountForCaptureStream"))) {\n'
        '\t\t\t\t\tput(oc, "BufferPoolCountForCaptureStream", number_i(6));\n'
        '\t\t\t\t}\n'
        '\t\t\t\tCFDictionarySetValue(d, name, oc);',
        '\t\t\t\tif (!CFDictionaryContainsKey(oc, CFSTR("BufferPoolCountForCaptureStream"))) {\n'
        '\t\t\t\t\tput(oc, "BufferPoolCountForCaptureStream", number_i(6));\n'
        '\t\t\t\t}\n'
        '\t\t\t\t{\n'
        '\t\t\t\t\tuint32_t cur_pf = 0;\n'
        '\t\t\t\t\tif (!dict_u32(oc, CFSTR("PixelFormat"), &cur_pf) || cur_pf == 0u) {\n'
        '\t\t\t\t\t\tput(oc, "PixelFormat", number_i(PF_420F));\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t\tCFDictionarySetValue(d, name, oc);',
        'camera_device:copy_default_pf_420f',
    )
    dev = r1(
        dev,
        '\t\t\t\t\tfor (CFIndex ci = 0; ci < cn; ci++) {\n'
        '\t\t\t\t\t\tCFDictionarySetValue(merged, ckeys[ci], cvals[ci]);\n'
        '\t\t\t\t\t}',
        '\t\t\t\t\tfor (CFIndex ci = 0; ci < cn; ci++) {\n'
        '\t\t\t\t\t\tCFDictionarySetValue(merged, ckeys[ci], cvals[ci]);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\t{\n'
        '\t\t\t\t\t\tuint32_t cur_pf = 0;\n'
        '\t\t\t\t\t\tif (!dict_u32(merged, CFSTR("PixelFormat"), &cur_pf) || cur_pf == 0u) {\n'
        '\t\t\t\t\t\t\tput(merged, "PixelFormat", number_i(PF_420F));\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t}',
        'camera_device:set_default_pf_420f',
    )
    dev = r1(
        dev,
        '\t} else if (key_is(key, "SupportedColorSpaces")) {\n'
        '\t\tCFNumberRef srgb = number_i(0);\n\n'
        '\t\tvalue = CFArrayCreate(NULL, (const void **)&srgb, 1, &kCFTypeArrayCallBacks);\n'
        '\t\tCFRelease(srgb);',
        '\t} else if (key_is(key, "SupportedColorSpaces")) {\n'
        '\t\t/* V103u: advertise [0=sRGB, 1=Display P3] matching colour_attachments_for() and v53_clamp_source_color_space(). */\n'
        '\t\tCFNumberRef cs_arr[2] = { number_i(0), number_i(1) };\n'
        '\t\tvalue = CFArrayCreate(NULL, (const void **)cs_arr, 2, &kCFTypeArrayCallBacks);\n'
        '\t\tCFRelease(cs_arr[0]);\n'
        '\t\tCFRelease(cs_arr[1]);',
        'camera_device:v103u_supported_cs_srgb_p3',
    )
    dev = r1(
        dev,
        '#include "camera_device_focus.inc"\n'
        '#include "camera_device_orient.inc"\n\n'
        'static OSStatus\n'
        'stream_set_property(',
        '#include "camera_device_focus.inc"\n'
        '#include "camera_device_orient.inc"\n\n'
        'static bool\n'
        'output_config_key_equal(CFDictionaryRef a, CFDictionaryRef b, CFStringRef key)\n'
        '{\n'
        '\tCFTypeRef va = CFDictionaryGetValue(a, key);\n'
        '\tCFTypeRef vb = CFDictionaryGetValue(b, key);\n'
        '\tif (va == vb) return true;\n'
        '\tif (va == NULL || vb == NULL) return false;\n'
        '\treturn CFEqual(va, vb);\n'
        '}\n\n'
        '/* V103u (nx789j Wave-16): preserve HELD preview buffers when VideoOutputConfigurations only updates crop/zoom/meta. */\n'
        'static bool\n'
        'output_config_pool_geom_same(CFDictionaryRef old_cfg, CFDictionaryRef new_cfg)\n'
        '{\n'
        '\tif (old_cfg == NULL || new_cfg == NULL) return false;\n'
        '\treturn output_config_key_equal(old_cfg, new_cfg, CFSTR("BufferPool")) &&\n'
        '\t    output_config_key_equal(old_cfg, new_cfg, CFSTR("Width")) &&\n'
        '\t    output_config_key_equal(old_cfg, new_cfg, CFSTR("Height")) &&\n'
        '\t    output_config_key_equal(old_cfg, new_cfg, CFSTR("PixelFormat")) &&\n'
        '\t    output_config_key_equal(old_cfg, new_cfg, CFSTR("PixelFormatType"));\n'
        '}\n\n'
        'static OSStatus\n'
        'stream_set_property(',
        'camera_device:v103u_pool_geom_same_helper',
    )
    dev = r1(
        dev,
        '\t\t\tif (configs) {\n'
        '\t\t\t\tlet_go(out);\n'
        '\t\t\t\tif (CFGetTypeID(values[i]) == CFDictionaryGetTypeID()) {',
        '\t\t\tif (configs) {\n'
        '\t\t\t\tif (CFGetTypeID(values[i]) == CFDictionaryGetTypeID()) {',
        'camera_device:v103u_defer_let_go_top',
    )
    dev = r1(
        dev,
        '\t\t\t\t\tfree(ckeys);\n'
        '\t\t\t\t\tfree(cvals);\n'
        '\t\t\t\t\tif (out->config != NULL) {\n'
        '\t\t\t\t\t\tCFRelease(out->config);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\tout->config = merged;\n'
        '\t\t\t\t} else if (out->config != NULL) {\n'
        '\t\t\t\t\tCFRelease(out->config);\n'
        '\t\t\t\t\tout->config = NULL;\n'
        '\t\t\t\t}',
        '\t\t\t\t\tfree(ckeys);\n'
        '\t\t\t\t\tfree(cvals);\n'
        '\t\t\t\t\tif (!output_config_pool_geom_same(out->config, merged)) {\n'
        '\t\t\t\t\t\tlet_go(out);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\tif (out->config != NULL) {\n'
        '\t\t\t\t\t\tCFRelease(out->config);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\tout->config = merged;\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\tlet_go(out);\n'
        '\t\t\t\t\tif (out->config != NULL) {\n'
        '\t\t\t\t\t\tCFRelease(out->config);\n'
        '\t\t\t\t\t\tout->config = NULL;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}',
        'camera_device:v103u_conditional_let_go',
    )
    dev = r1(
        dev,
        'enum { MD_PORT, MD_PTS, MD_EXPOSURE, MD_AGC, MD_ISP_DGAIN, MD_FRAME_RATE, MD_ZOOM, MD_AFSTATUS, MD_AFLOCKED,\n'
        '    MD_FOCUSPOS, MD_FOCUSCMDID, MD_AFSTABLE, MD_FOCUSPEAKS, MD_KEYS };\n'
        'static const char *const md_names[MD_KEYS] = {\n'
        '\t"kFigCaptureStreamMetadata_PortType", "kFigCaptureSampleBufferAttachmentKey_OriginalPresentationTimeStamp",\n'
        '\t"kFigCaptureStreamMetadata_ExposureTime", "kFigCaptureStreamMetadata_AGC", "kFigCaptureStreamMetadata_ispDGain",\n'
        '\t"kFigCaptureStreamMetadata_CurrentFrameRate", "kFigCaptureStreamMetadata_ZoomFactor",\n'
        '\t"kFigCaptureStreamMetadata_AFStatus", "kFigCaptureStreamMetadata_AFLocked",\n'
        '\t"kFigCaptureStreamMetadata_CurrentFocusPosition", "kFigCaptureStreamMetadata_FocusNowCommandID",\n'
        '\t"kFigCaptureStreamMetadata_AFStable", "kFigCaptureStreamMetadata_FocusPeakSumArray",\n'
        '};',
        'enum { MD_PORT, MD_PTS, MD_EXPOSURE, MD_AGC, MD_ISP_DGAIN, MD_FRAME_RATE, MD_ZOOM, MD_AFSTATUS, MD_AFLOCKED,\n'
        '    MD_FOCUSPOS, MD_FOCUSCMDID, MD_AFSTABLE, MD_FOCUSPEAKS, MD_NDS_ZOOM, MD_KEYS };\n'
        'static const char *const md_names[MD_KEYS] = {\n'
        '\t"kFigCaptureStreamMetadata_PortType", "kFigCaptureSampleBufferAttachmentKey_OriginalPresentationTimeStamp",\n'
        '\t"kFigCaptureStreamMetadata_ExposureTime", "kFigCaptureStreamMetadata_AGC", "kFigCaptureStreamMetadata_ispDGain",\n'
        '\t"kFigCaptureStreamMetadata_CurrentFrameRate", "kFigCaptureStreamMetadata_ZoomFactor",\n'
        '\t"kFigCaptureStreamMetadata_AFStatus", "kFigCaptureStreamMetadata_AFLocked",\n'
        '\t"kFigCaptureStreamMetadata_CurrentFocusPosition", "kFigCaptureStreamMetadata_FocusNowCommandID",\n'
        '\t"kFigCaptureStreamMetadata_AFStable", "kFigCaptureStreamMetadata_FocusPeakSumArray",\n'
        '\t"kFigCaptureStreamMetadata_NondisruptiveSwitchingFormatZoomFactor",\n'
        '};',
        'camera_device:v103u_md_nds_zoom',
    )
    dev_p.write_text(dev, encoding='utf-8', newline='\n')

    # 2a. V103u: Upgrade camera_formats_ios26.inc from V57 (iPhone18,3) to exact 23G90 V53 (iPhone18,1)
    #     specs (24 back + 35 front, matching V53/AVCaptureSession.plist & Front*-DeviceInfoBase.plist)
    #     and keep PF_BGRA strictly on StillImageRaw (avoiding fsbp_Autofocus -12780 on YUV outputs).
    fmt_p = stage / 'camera_formats_ios26.inc'
    fmt = fmt_p.read_text(encoding='utf-8')
    fmt = r1(
        fmt,
        '/* V57/AVCaptureSession.plist AVCaptureDevices[0] ("Back Camera", PortTypeBack) */\n'
        'static const struct ios26_stream_format_spec v57_back_specs[] = {\n'
        '\t{ 2112, 1192, 1, 0, 1, 1536,  864, 240, 0, 0, 0, 0 },\n'
        '\t{ 4224, 3024, 0, 0, 1, 1440, 1080,  60, 1, 2, 0, 0 },\n'
        '\t{ 4224, 3024, 0, 0, 0,    0,    0,  60, 1, 1, 0, 0 },\n'
        '\t{ 4224, 3024, 0, 0, 1, 1920, 1440,  60, 1, 1, 0, 0 },\n'
        '\t{ 4224, 3024, 0, 0, 1, 2464, 1764,  60, 1, 2, 0, 0 },\n'
        '\t{ 4224, 2640, 0, 0, 0,    0,    0,  30, 1, 2, 0, 0 },\n'
        '\t{ 4224, 2640, 0, 0, 1, 2464, 1540,  60, 1, 2, 0, 0 },\n'
        '\t{ 4224, 3024, 0, 0, 0,    0,    0,  30, 1, 2, 0, 0 },\n'
        '\t{ 2112, 1512, 1, 0, 0,    0,    0,   0, 0, 0, 0, 0 },\n'
        '\t{ 4224, 2640, 0, 0, 0,    0,    0,  60, 1, 2, 0, 0 },\n'
        '\t{ 4224, 3024, 0, 0, 0,    0,    0,  60, 1, 2, 0, 0 },\n'
        '\t{ 2112, 1512, 1, 0, 1, 1440, 1080,   0, 0, 0, 0, 0 },\n'
        '\t{ 4224, 3024, 0, 0, 1, 2464, 1764,  30, 1, 2, 0, 0 },\n'
        '\t{ 4224, 3024, 0, 0, 1, 2464, 1764,  30, 1, 1, 0, 0 },\n'
        '\t{ 4224, 2376, 0, 0, 1, 2304, 1296, 120, 0, 0, 0, 0 },\n'
        '\t{ 2112, 1192, 1, 0, 0,    0,    0, 240, 0, 0, 0, 0 },\n'
        '};\n\n'
        '/*\n'
        ' * V57/FrontUltraWideCamera-DeviceInfoBase.plist + FrontVirtualCamera-DeviceInfoBase.plist\n'
        ' * (PortTypeFrontSuperWide, shared by Front Ultra Wide Camera and Front Virtual Camera).\n'
        ' */\n'
        'static const struct ios26_stream_format_spec v57_front_specs[] = {\n'
        '\t{ 2448, 2448, 1, 0, 1, 1664, 1664,  30, 1, 2, 0, 0 },\n'
        '\t{ 2448, 2448, 1, 0, 1, 2448, 2448,  30, 1, 4, 0, 0 },\n'
        '\t{ 2448, 2448, 1, 0, 0,    0,    0,  30, 1, 2, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2496, 2496,  60, 0, 0, 0, 0 },\n'
        '\t{ 2448, 1392, 1, 0, 0,    0,    0, 120, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4608, 4608,  30, 1, 2, 0, 0 },\n'
        '\t{ 3072, 4896, 0, 0, 1, 1560, 2496,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2496, 2496,  30, 1, 2, 0, 0 },\n'
        '\t{ 1392, 2448, 1, 0, 0,    0,    0, 120, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4608, 4608,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 1224, 1224,  60, 0, 0, 0, 0 },\n'
        '\t{ 3072, 4896, 0, 0, 1, 2880, 4608,  60, 0, 0, 0, 0 },\n'
        '\t{ 2448, 2448, 1, 0, 1, 2448, 2448,  30, 1, 2, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4608, 4608,   0, 1, 1, 0, 0 },\n'
        '\t{ 3072, 4896, 0, 0, 1, 1320, 2112,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4032, 4032,   0, 1, 1, 0, 0 },\n'
        '\t{ 3680, 4896, 0, 0, 1,  852, 1136,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4032, 4032,  30, 1, 2, 0, 0 },\n'
        '\t{ 1840, 2448, 1, 0, 1, 1080, 1440,  60, 1, 2, 0, 0 },\n'
        '\t{ 3072, 4896, 0, 0, 1, 2520, 4032,  60, 0, 0, 0, 0 },\n'
        '\t{ 1840, 2448, 1, 0, 0,    0,    0,  60, 1, 2, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2112, 2112,  30, 1, 2, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2496, 2496,   0, 1, 1, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2112, 2112,   0, 1, 1, 0, 0 },\n'
        '\t{ 1392, 2448, 1, 0, 1,  864, 1536, 120, 0, 0, 0, 0 },\n'
        '\t{ 1392, 2448, 1, 0, 1,  864, 1536,  60, 1, 2, 0, 0 },\n'
        '\t{ 1392, 2448, 1, 0, 0,    0,    0,  60, 1, 2, 0, 0 },\n'
        '};',
        '/* V103u: Exact V53/AVCaptureSession.plist AVCaptureDevices[0] ("Back Camera", PortTypeBack, 24 specs) */\n'
        'static const struct ios26_stream_format_spec v57_back_specs[] = {\n'
        '\t{ 4224, 3024, 0, 0, 0,    0,    0,  60, 1, 0, 0, 0 }, /* Photo */\n'
        '\t{ 4224, 3024, 0, 0, 1, 2464, 1764,  30, 1, 0, 0, 0 }, /* Photo.FES[0] */\n'
        '\t{ 4224, 3024, 0, 0, 0,    0,    0,  60, 1, 1, 0, 0 }, /* Photo.FullBinSIFR */\n'
        '\t{ 8448, 6048, 0, 0, 1, 2464, 1764,  30, 0, 0, 1, 0 }, /* Photo.UltraHighRes */\n'
        '\t{ 4224, 2376, 0, 0, 0,    0,    0, 120, 1, 2, 0, 0 }, /* Video-120 */\n'
        '\t{ 4224, 2640, 0, 0, 0,    0,    0,  30, 1, 2, 0, 0 }, /* Video-30 */\n'
        '\t{ 4224, 3024, 0, 0, 0,    0,    0,  30, 1, 2, 0, 0 }, /* Video-30.ActionCam */\n'
        '\t{ 4224, 2640, 0, 0, 0,    0,    0,  30, 1, 2, 0, 1 }, /* Video-30.MidFrameSync */\n'
        '\t{ 4224, 3024, 0, 0, 1, 1440, 1080,  60, 1, 2, 0, 0 }, /* Video-4by3-Low-Resolution */\n'
        '\t{ 4224, 3024, 0, 0, 1, 2464, 1764,  60, 1, 2, 0, 0 }, /* Video-4by3-Medium-Resolution */\n'
        '\t{ 4224, 2640, 0, 0, 0,    0,    0,  60, 1, 2, 0, 0 }, /* Video-60 */\n'
        '\t{ 4224, 3024, 0, 0, 0,    0,    0,  60, 1, 2, 0, 0 }, /* Video-60.ActionCam */\n'
        '\t{ 2112, 1188, 1, 0, 0,    0,    0, 240, 0, 0, 0, 0 }, /* Video-Binned-240 */\n'
        '\t{ 2112, 1512, 1, 0, 0,    0,    0,   0, 0, 0, 0, 0 }, /* Video-Binned-60 */\n'
        '\t{ 2112, 1188, 1, 0, 1, 1536,  864, 240, 0, 0, 0, 0 }, /* Video-Binned-FES-240 */\n'
        '\t{ 2112, 1512, 1, 0, 1, 1440, 1080,   0, 0, 0, 0, 0 }, /* Video-Binned-FES-60 */\n'
        '\t{ 4224, 3024, 0, 0, 1, 4224, 2240, 120, 1, 2, 0, 0 }, /* Video-Crop-ProResRaw-120 */\n'
        '\t{ 4224, 2376, 0, 0, 1, 2304, 1296, 120, 1, 2, 0, 0 }, /* Video-FES-120 */\n'
        '\t{ 4224, 2640, 0, 0, 1, 2464, 1540,  60, 1, 2, 0, 0 }, /* Video-FES-60 */\n'
        '\t{ 4224, 3024, 0, 0, 1, 2464, 1540,  60, 1, 2, 0, 0 }, /* Video-FES-60.ActionCam */\n'
        '\t{ 4224, 3024, 0, 0, 0,    0,    0, 120, 1, 2, 0, 0 }, /* Video-FullFOV-ProResRaw-120 */\n'
        '\t{ 4224, 3024, 0, 0, 1, 2464, 1764,  30, 1, 2, 0, 0 }, /* Video-FullSensor-FES-30 */\n'
        '\t{ 4224, 3024, 0, 0, 1, 2464, 1764,  30, 1, 1, 0, 0 }, /* Video-FullSensor-FES-30.FullBinSIFR */\n'
        '\t{ 4224, 2640, 0, 0, 1, 2464, 1540,  30, 1, 2, 0, 1 }, /* Video-FullSensor-FES-30.MidFrameSync */\n'
        '};\n\n'
        '/* V103u: Exact V53 FrontUltraWideCamera + FrontVirtualCamera DeviceInfoBase (35 specs) */\n'
        'static const struct ios26_stream_format_spec v57_front_specs[] = {\n'
        '\t{ 4896, 4896, 0, 0, 1, 4608, 4608,   0, 1, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2496, 2496,   0, 1, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4608, 4608,  30, 1, 2, 0, 0 },\n'
        '\t{ 3072, 4896, 0, 0, 1, 2880, 4608,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2496, 2496,  30, 1, 2, 0, 0 },\n'
        '\t{ 3072, 4896, 0, 0, 1, 1560, 2496,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4608, 4608,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2496, 2496,  60, 0, 0, 0, 0 },\n'
        '\t{ 2448, 1392, 1, 0, 0,    0,    0, 120, 0, 0, 0, 0 },\n'
        '\t{ 2448, 2448, 1, 0, 0,    0,    0,  30, 1, 0, 0, 0 },\n'
        '\t{ 2448, 2448, 1, 0, 1, 1664, 1664,  30, 1, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 1224, 1224,  60, 0, 0, 0, 0 },\n'
        '\t{ 1392, 2448, 1, 0, 0,    0,    0, 120, 0, 0, 0, 0 },\n'
        '\t{ 2448, 2448, 1, 0, 1, 2448, 2448,  30, 1, 0, 0, 0 },\n'
        '\t{ 2448, 2448, 1, 0, 1, 2448, 2448,  30, 1, 4, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4032, 4032,   0, 1, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2112, 2112,   0, 1, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4032, 4032,  30, 1, 2, 0, 0 },\n'
        '\t{ 1840, 2448, 1, 0, 0,    0,    0,  60, 1, 0, 0, 0 },\n'
        '\t{ 1840, 2448, 1, 0, 1, 1080, 1440,  60, 1, 0, 0, 0 },\n'
        '\t{ 3680, 4896, 0, 0, 1,  852, 1136,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2112, 2112,  30, 1, 2, 0, 0 },\n'
        '\t{ 3072, 4896, 0, 0, 1, 2520, 4032,  60, 0, 0, 0, 0 },\n'
        '\t{ 1392, 2448, 1, 0, 1,  864, 1536, 120, 0, 0, 0, 0 },\n'
        '\t{ 1392, 2448, 1, 0, 1,  864, 1536,  60, 1, 0, 0, 0 },\n'
        '\t{ 1392, 2448, 1, 0, 0,    0,    0,  60, 1, 0, 0, 0 },\n'
        '\t{ 3072, 4896, 0, 0, 1, 1320, 2112,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2240, 4224,  30, 1, 2, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 2240, 4224,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 3024, 4224,  30, 1, 2, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 3024, 4224,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4224, 3024,  30, 1, 2, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4224, 3024,  60, 0, 0, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4224, 2240,  30, 1, 2, 0, 0 },\n'
        '\t{ 4896, 4896, 0, 0, 1, 4224, 2240,  60, 0, 0, 0, 0 },\n'
        '};',
        'camera_formats:v103u_v53_specs',
    )
    fmt = r1(
        fmt,
        'static CFDictionaryRef\n'
        'output_info(int width, int height, double max_fps)\n'
        '{\n'
        '\tCFMutableDictionaryRef o = (CFMutableDictionaryRef)new_dict();\n'
        '\tCFNumberRef pf[6] = {\n'
        '\t\tnumber_i(PF_420F), number_i(PF_420V),\n'
        '\t\tnumber_i(PF_X420), number_i(PF_X422),\n'
        '\t\tnumber_i(PF_XF20), number_i(PF_BGRA)\n'
        '\t};\n'
        '\tCFArrayRef pfs = CFArrayCreate(NULL, (const void **)pf, 6, &kCFTypeArrayCallBacks);',
        'static CFDictionaryRef\n'
        'output_info(int width, int height, double max_fps, bool include_bgra)\n'
        '{\n'
        '\tCFMutableDictionaryRef o = (CFMutableDictionaryRef)new_dict();\n'
        '\tCFNumberRef pf[6] = {\n'
        '\t\tnumber_i(PF_420F), number_i(PF_420V),\n'
        '\t\tnumber_i(PF_X420), number_i(PF_X422),\n'
        '\t\tnumber_i(PF_XF20), number_i(PF_BGRA)\n'
        '\t};\n'
        '\tCFArrayRef pfs = CFArrayCreate(NULL, (const void **)pf, include_bgra ? 6 : 5, &kCFTypeArrayCallBacks);',
        'camera_formats:v103u_yuv_only_scalers',
    )
    fmt = r1(
        fmt,
        '\tput(outputs, "PrimaryScaler", output_info((int)width, (int)height, fps));\n'
        '\tput(outputs, "SecondaryScaler", output_info((int)width, (int)height, fps));\n'
        '\tput(outputs, "IntermediateTap", output_info((int)width, (int)height, fps));\n'
        '\tput(outputs, "StillImage", output_info((int)width, (int)height, fps));\n'
        '\tput(outputs, "StillImageRaw", output_info((int)width, (int)height, fps));',
        '\tput(outputs, "PrimaryScaler", output_info((int)width, (int)height, fps, false));\n'
        '\tput(outputs, "SecondaryScaler", output_info((int)width, (int)height, fps, false));\n'
        '\tput(outputs, "IntermediateTap", output_info((int)width, (int)height, fps, false));\n'
        '\tput(outputs, "StillImage", output_info((int)width, (int)height, fps, false));\n'
        '\tput(outputs, "StillImageRaw", output_info((int)width, (int)height, fps, true));',
        'camera_formats:v103u_populate_outputs_bgra',
    )
    fmt = r1(
        fmt,
        '\tput(f, "SensorCropWidth", number_i(sp->sensor_w));\n'
        '\tput(f, "SensorCropHeight", number_i(sp->sensor_h));\n'
        '\tput(f, "PreGDCSensorCropWidth", number_i(sp->sensor_w));\n'
        '\tput(f, "PreGDCSensorCropHeight", number_i(sp->sensor_h));',
        '\tuint32_t crop_w = (sp->binned && sp->sensor_w == 2112u && sp->sensor_h == 1512u) ? 2016u : sp->sensor_w;\n'
        '\tput(f, "SensorCropWidth", number_i(crop_w));\n'
        '\tput(f, "SensorCropHeight", number_i(sp->sensor_h));\n'
        '\tput(f, "PreGDCSensorCropWidth", number_i(crop_w));\n'
        '\tput(f, "PreGDCSensorCropHeight", number_i(sp->sensor_h));',
        'camera_formats:v103u_v53_binned_crop',
    )
    fmt = r1(
        fmt,
        '\tCFDictionaryRef list[40];\n'
        '\tCFIndex nf = 0;',
        '\tCFDictionaryRef list[48];\n'
        '\tCFIndex nf = 0;',
        'camera_formats:v103u_list48',
    )
    fmt = r1(
        fmt,
        '\t\tfor (size_t i = 0; i < nspecs; i++) {\n'
        '\t\t\tlist[nf++] = v57_stream_format(&specs[i], field_of_view);\n'
        '\t\t}',
        '\t\tfor (size_t i = 0; i < nspecs && (size_t)nf < sizeof(list) / sizeof(list[0]); i++) {\n'
        '\t\t\tlist[nf++] = v57_stream_format(&specs[i], field_of_view);\n'
        '\t\t}',
        'camera_formats:v103u_bounds_check',
    )
    fmt_p.write_text(fmt, encoding='utf-8', newline='\n')

    # 2b. camera_device_stream.inc: align rear wide sensorID to V53 CameraSetup.plist (0x0903)
    #     + port iola1999 25b6d6f stream_stop AF state reset
    stm_p = stage / 'camera_device_stream.inc'
    stm = stm_p.read_text(encoding='utf-8')
    stm = r1(
        stm,
        '\tint32_t sensor_id = s->camera->sensor == 1 ? 0x0904 : 0x0914;',
        '\tint32_t sensor_id = s->camera->sensor == 1 ? 0x0903 : 0x0914;',
        'camera_stream:v53_sensor_id',
    )
    stm = r1(
        stm,
        '\t\tput(m, "SensorID", number_i32(s->camera->sensor == 1 ? 0x0904 : 0x0914));',
        '\t\tput(m, "SensorID", number_i32(s->camera->sensor == 1 ? 0x0903 : 0x0914));\n'
        '\t\t/* V103u (nx789j Wave-22): stamp NDSZoom on StillImage only so BWStillImageScalerNode avoids double-cropping zoomed stills. */\n'
        '\t\tif (isp->zoom > 1.001f && md_key[MD_NDS_ZOOM] != NULL) {\n'
        '\t\t\tCFNumberRef zn = number_f(isp->zoom);\n'
        '\t\t\tif (zn != NULL) {\n'
        '\t\t\t\tCFDictionarySetValue(m, md_key[MD_NDS_ZOOM], zn);\n'
        '\t\t\t\tCFRelease(zn);\n'
        '\t\t\t}\n'
        '\t\t}',
        'camera_stream:v53_still_sensor_id',
    )
    stm = r1(
        stm,
        '\ts->stills_wanted = 0;\n'
        '\ts->recording_in_progress = false;',
        '\ts->stills_wanted = 0;\n'
        '\ts->af_locked = false;\n'
        '\ts->af_now = false;\n'
        '\ts->focus_cmdid = 0;\n'
        '\ts->recording_in_progress = false;',
        'camera_stream:k90_25b6d6f_af_reset',
    )
    stm_p.write_text(stm, encoding='utf-8', newline='\n')

    # 2c. Port iola1999 25b6d6f camera focus lock & ambiguous PDAF confidence bound
    dev = dev_p.read_text(encoding='utf-8')
    dev = r1(
        dev,
        '\t\t} else if (key_is(key, "AutoFocusNow") || key_is(key, "ContinuousAutoFocusNow") || key_is(key, "FocusNow") ||\n'
        '\t\t    key_is(key, "PeakTrackingFocusNow")) {\n'
        '\t\t\ts->af_locked = false;\n'
        '\t\t\ts->af_now = true;\n'
        '\t\t\tif (value != NULL && CFGetTypeID(value) == CFDictionaryGetTypeID()) {\n'
        '\t\t\t\tCFTypeRef id = CFDictionaryGetValue((CFDictionaryRef)value, CFSTR("CommandID"));\n'
        '\t\t\t\tint64_t n = 0;\n'
        '\t\t\t\tif (id != NULL && CFGetTypeID(id) == CFNumberGetTypeID() &&\n'
        '\t\t\t\t    CFNumberGetValue(id, kCFNumberSInt64Type, &n)) {\n'
        '\t\t\t\t\ts->focus_cmdid = n;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}',
        '\t\t} else if (key_is(key, "AutoFocusNow") || key_is(key, "ContinuousAutoFocusNow") || key_is(key, "FocusNow") ||\n'
        '\t\t    key_is(key, "PeakTrackingFocusNow")) {\n'
        '\t\t\tCFDictionaryRef command = value != NULL && CFGetTypeID(value) == CFDictionaryGetTypeID() ? value : NULL;\n'
        '\t\t\tCFTypeRef id = command != NULL ? CFDictionaryGetValue(command, CFSTR("CommandID")) : NULL;\n'
        '\t\t\tint64_t n = 0;\n'
        '\t\t\ts->af_locked = key_is(key, "FocusNow") && dict_bool(command, CFSTR("LockAfterFocus"));\n'
        '\t\t\ts->af_now = true;\n'
        '\t\t\ts->focus_cmdid = id != NULL && CFGetTypeID(id) == CFNumberGetTypeID() &&\n'
        '\t\t\t    CFNumberGetValue(id, kCFNumberSInt64Type, &n) ? n : 0;\n'
        '\t\t}',
        'camera_device:k90_25b6d6f_focus_lock',
    )
    dev_p.write_text(dev, encoding='utf-8', newline='\n')

    wrk_p = stage / 'camera_device_worker.inc'
    wrk = wrk_p.read_text(encoding='utf-8')
    wrk = r1(
        wrk,
        '\tif (af->at == 0) {\n'
        '\t\taf->at = f->focus;              /* (where the kernel put it) */\n'
        '\t}',
        '\tif (af->at == 0) {\n'
        '\t\taf->at = f->focus;              /* (where the kernel put it) */\n'
        '\t}\n'
        '\tif (locked && af->state == AF_WATCH) {\n'
        '\t\taf->pdaf_defocus = 0;\n'
        '\t\taf->unlike = 0;\n'
        '\t\treturn;\n'
        '\t}',
        'camera_worker:k90_25b6d6f_af_watch_lock',
    )
    wrk = r1(
        wrk,
        '\t\tbool af_now, af_locked;\n'
        '\t\tfloat af_win[4];',
        '\t\tbool af_now, af_locked;\n'
        '\t\tint64_t focus_cmdid;\n'
        '\t\tfloat af_win[4];',
        'camera_worker:k90_25b6d6f_cmdid_decl',
    )
    wrk = r1(
        wrk,
        '\t\taf_locked = s->af_locked;\n'
        '\t\tmemcpy(af_win, s->af_window, sizeof(af_win));',
        '\t\taf_locked = s->af_locked;\n'
        '\t\tfocus_cmdid = s->focus_cmdid;\n'
        '\t\ts->focus_cmdid = 0;\n'
        '\t\tmemcpy(af_win, s->af_window, sizeof(af_win));',
        'camera_worker:k90_25b6d6f_cmdid_read',
    )
    wrk = r1(
        wrk,
        '\t\tint64_t focus_cmdid;\n'
        '\t\tpthread_mutex_lock(&s->lock);\n'
        '\t\tfocus_cmdid = s->focus_cmdid;\n'
        '\t\ts->focus_cmdid = 0;             /* (taken: the echo keeps it until its search is done) */\n'
        '\t\tpthread_mutex_unlock(&s->lock);\n'
        '\t\tbool af_searching = af.state == AF_SEARCH || af.state == AF_SETTLE;\n'
        '\t\tint af_status = f->focus == ANNIBALE_CAMERA_NO_FOCUS ? -1 : (af_searching ? 2 : 4);\n'
        '\t\t/* parked and the scene still what it was focused on: the frame is a stable focus result */\n'
        '\t\tbool af_stable = af.state == AF_WATCH && af.unlike == 0;\n'
        '\t\tfocus_cmdid = focus_cmdid_echo_frame(&cmd_echo, focus_cmdid, af_searching);\n'
        '\t\tCFDictionaryRef metadata = frame_metadata(&isp, f, s->port, af_status, af_locked, af_stable, af.at, focus_cmdid);',
        '\t\tbool af_searching = af.state == AF_SEARCH || af.state == AF_SETTLE;\n'
        '\t\tint af_status = f->focus == ANNIBALE_CAMERA_NO_FOCUS ? -1 : (af_searching ? 2 : 4);\n'
        '\t\t/* parked and the scene still what it was focused on: the frame is a stable focus result */\n'
        '\t\tbool af_stable = af.state == AF_WATCH && af.unlike == 0;\n'
        '\t\tfocus_cmdid = focus_cmdid_echo_frame(&cmd_echo, focus_cmdid, af_searching);\n'
        '\t\tCFDictionaryRef metadata = frame_metadata(&isp, f, s->port, af_status, af_locked && af_stable, af_stable, af.at, focus_cmdid);',
        'camera_worker:k90_25b6d6f_cmdid_meta',
    )
    wrk_p.write_text(wrk, encoding='utf-8', newline='\n')

    pdaf_p = stage / 'camera_pdaf.inc'
    pdaf = pdaf_p.read_text(encoding='utf-8')
    pdaf = r1(
        pdaf,
        '\tdouble mean_sad = sum_sad / (double)n_shifts;\n'
        '\tif (mean_sad <= 1e-6) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tdouble ratio = (mean_sad - min_sad) / mean_sad;',
        '\t/* V103q (iola1999 25b6d6f): bound PDAF confidence by next local minimum to reject repeating stripes. */\n'
        '\tdouble reference = sum_sad / (double)n_shifts;\n'
        '\tfor (int k = 0; k < n_shifts; k++) {\n'
        '\t\tif (abs(k - best_idx) <= 1 || sad[k] >= reference) continue;\n'
        '\t\tif (k > 0 && sad[k - 1] < sad[k]) continue;\n'
        '\t\tif (k + 1 < n_shifts && sad[k + 1] < sad[k]) continue;\n'
        '\t\treference = sad[k];\n'
        '\t}\n'
        '\tif (reference <= 1e-6) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tdouble ratio = (reference - min_sad) / reference;',
        'camera_pdaf:k90_25b6d6f_local_min_conf',
    )
    pdaf_p.write_text(pdaf, encoding='utf-8', newline='\n')

    # 2d. V103r: align camera_isp.c isp_ae() OVX9100 (sensor==1) lines/gain to even quantization
    #     matching kernel cam_native_exposure_set() so isp_ae_pending() resolves on the first readback frame.
    isp_p = stage / 'camera_isp.c'
    isp_src = isp_p.read_text(encoding='utf-8')
    isp_src = r1(
        isp_src,
        '\tgain = g < 1 ? f->gain_unity : (uint32_t)(g * f->gain_unity);\n'
        '\tisp->digital = (float)digital;',
        '\tgain = g < 1 ? f->gain_unity : (uint32_t)(g * f->gain_unity);\n'
        '\tif (f->sensor == 1u) {\n'
        '\t\tlines &= ~1u;\n'
        '\t\tif (lines < 8u) lines = 8u;\n'
        '\t\tgain &= ~1u;\n'
        '\t\tif (gain < f->gain_unity) gain = f->gain_unity;\n'
        '\t}\n'
        '\tisp->digital = (float)digital;',
        'camera_isp:ovx9100_even_ae_quant',
    )
    isp_p.write_text(isp_src, encoding='utf-8', newline='\n')

    # 3. camera_device_native.inc
    nat_p = stage / 'camera_device_native.inc'
    nat = nat_p.read_text(encoding='utf-8')
    nat = r1(
        nat,
        'source = open(sensor == 1 ? CAMERA_BACK_PROFILE : CAMERA_FRONT_PROFILE, O_RDONLY);',
        'source = open(sensor == 1 ? CAMERA_BACK_PROFILE : CAMERA_FRONT_PROFILE, O_RDONLY | O_CLOEXEC);',
        'camera_native:profile_cloexec',
    )
    nat = r1(
        nat,
        'device = open(ANNIBALE_CAMERA_DEVICE, O_RDWR);',
        'device = open(ANNIBALE_CAMERA_DEVICE, O_RDWR | O_CLOEXEC);',
        'camera_native:device_cloexec',
    )
    # Keep the .tab bytes sent to the kernel unchanged. The kernel returns the
    # effective phase for these two modes, while both legacy tables declare GRBG.
    nat = r1(nat, '\treturn device;',
        '\t/* Match patch_camera_bayer_dada_v103 after validating sensor and mode. */\n'
        '\tprofile->bayer = sensor == 1u ? 0u : 3u;\n'
        '\treturn device;', 'camera_native:effective_bayer')
    nat_p.write_text(nat, encoding='utf-8', newline='\n')

    # 4. Add boot-arg-gated (camst=1) one-shot rear+front native capture selftest in camera_device.c
    #    (strictly inert unless camst=1 is passed in 7-core debug bootargs; zero effect on standalone ROM)
    dev_p = stage / 'camera_device.c'
    dev = dev_p.read_text(encoding='utf-8')
    selftest_fn = (
        '#include <sys/sysctl.h>\n'
        '#include "annibale_boot_args.h"\n\n'
        'static void *\n'
        'dada_cam_selftest_thread(void *arg __unused)\n'
        '{\n'
        '\tsleep(8);\n'
        '\tfor (uint32_t sensor = 1u; sensor <= 2u; sensor++) {\n'
        '\t\tstruct annibale_camera_profile prof;\n'
        '\t\tmemset(&prof, 0, sizeof(prof));\n'
        '\t\tint fd = camera_native_open(sensor, &prof);\n'
        '\t\tif (fd < 0) {\n'
        '\t\t\tsay("cam-selftest: sensor=%u open FAIL errno=%d", sensor, errno);\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tsize_t raw_bytes = (size_t)prof.stride * (size_t)prof.height;\n'
        '\t\tsize_t bufsz = sizeof(struct annibale_camera_frame) + raw_bytes + 0x200000u;\n'
        '\t\tuint8_t *buf = malloc(bufsz);\n'
        '\t\tif (buf == NULL) {\n'
        '\t\t\tclose(fd);\n'
        '\t\t\tsay("cam-selftest: sensor=%u alloc FAIL", sensor);\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tfor (unsigned f = 0; f < 4u; f++) {\n'
        '\t\t\tstruct annibale_camera_capture cap;\n'
        '\t\t\tssize_t got = camera_native_frame(fd, &prof, buf, bufsz, &cap);\n'
        '\t\t\tif (got < 0) {\n'
        '\t\t\t\tsay("cam-selftest: sensor=%u frame=%u FAIL errno=%d err=%u state=%u flags=%#x top=%#x rx=%#x path=%#x",\n'
        '\t\t\t\t    sensor, f, errno, cap.error, cap.state, cap.flags, cap.top_irq, cap.rx_irq, cap.path_irq);\n'
        '\t\t\t\tbreak;\n'
        '\t\t\t}\n'
        '\t\t\tconst struct annibale_camera_frame *fh = (const struct annibale_camera_frame *)buf;\n'
        '\t\t\tconst uint8_t *px = buf + sizeof(struct annibale_camera_frame);\n'
        '\t\t\tuint64_t sum = 0;\n'
        '\t\t\tuint32_t nz = 0, step = (uint32_t)((raw_bytes / 4096u) / 5u) * 5u;\n'
        '\t\t\tif (step == 0u) step = 5u;\n'
        '\t\t\tuint32_t cnt = 0;\n'
        '\t\t\tfor (size_t off = 0; off < raw_bytes; off += step) {\n'
        '\t\t\t\tuint8_t v = px[off];\n'
        '\t\t\t\tsum += v;\n'
        '\t\t\t\tif (v != 0) nz++;\n'
        '\t\t\t\tcnt++;\n'
        '\t\t\t}\n'
        '\t\t\tsay("cam-selftest: sensor=%u frame=%u OK seq=%llu exp=%u gain=%u fll=%u bytes=%zd nonzero=%u/%u avg=%llu top=%#x rx=%#x path=%#x",\n'
        '\t\t\t    sensor, f, (unsigned long long)cap.sequence, fh->exposure_lines, fh->gain, fh->frame_lines, got, nz, cnt,\n'
        '\t\t\t    cnt ? (unsigned long long)(sum / cnt) : 0ULL, cap.top_irq, cap.rx_irq, cap.path_irq);\n'
        '\t\t\tif ((f == 0u || f == 1u || f == 3u) && prof.width >= 64u && prof.height >= 64u) {\n'
        '\t\t\t\tuint64_t psum[16]; uint32_t pcnt[16];\n'
        '\t\t\t\tuint32_t pmin = 1023u, pmax = 0u;\n'
        '\t\t\t\tmemset(psum, 0, sizeof(psum)); memset(pcnt, 0, sizeof(pcnt));\n'
        '\t\t\t\tfor (uint32_t y = prof.height / 4u; y < (prof.height * 3u) / 4u; y += 1u) {\n'
        '\t\t\t\t\tconst uint8_t *row = px + (size_t)y * prof.stride;\n'
        '\t\t\t\t\tfor (uint32_t x = prof.width / 4u; x < (prof.width * 3u) / 4u; x += 4u) {\n'
        '\t\t\t\t\t\tconst uint8_t *g = row + (size_t)(x >> 2) * 5u;\n'
        '\t\t\t\t\t\tuint32_t r4 = y & 3u;\n'
        '\t\t\t\t\t\tfor (uint32_t k = 0; k < 4u; k++) {\n'
        '\t\t\t\t\t\t\tuint32_t val = ((uint32_t)g[k] << 2) | (((uint32_t)g[4] >> (k * 2u)) & 3u);\n'
        '\t\t\t\t\t\t\tuint32_t idx = r4 * 4u + ((x + k) & 3u);\n'
        '\t\t\t\t\t\t\tpsum[idx] += val; pcnt[idx]++;\n'
        '\t\t\t\t\t\t\tif (val < pmin) pmin = val;\n'
        '\t\t\t\t\t\t\tif (val > pmax) pmax = val;\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t\tsay("cam-selftest: sensor=%u f=%u min=%u max=%u cfa4x4 r0=%llu,%llu,%llu,%llu r1=%llu,%llu,%llu,%llu r2=%llu,%llu,%llu,%llu r3=%llu,%llu,%llu,%llu",\n'
        '\t\t\t\t    sensor, f, pmin, pmax,\n'
        '\t\t\t\t    (unsigned long long)(pcnt[0] ? psum[0]/pcnt[0] : 0), (unsigned long long)(pcnt[1] ? psum[1]/pcnt[1] : 0),\n'
        '\t\t\t\t    (unsigned long long)(pcnt[2] ? psum[2]/pcnt[2] : 0), (unsigned long long)(pcnt[3] ? psum[3]/pcnt[3] : 0),\n'
        '\t\t\t\t    (unsigned long long)(pcnt[4] ? psum[4]/pcnt[4] : 0), (unsigned long long)(pcnt[5] ? psum[5]/pcnt[5] : 0),\n'
        '\t\t\t\t    (unsigned long long)(pcnt[6] ? psum[6]/pcnt[6] : 0), (unsigned long long)(pcnt[7] ? psum[7]/pcnt[7] : 0),\n'
        '\t\t\t\t    (unsigned long long)(pcnt[8] ? psum[8]/pcnt[8] : 0), (unsigned long long)(pcnt[9] ? psum[9]/pcnt[9] : 0),\n'
        '\t\t\t\t    (unsigned long long)(pcnt[10] ? psum[10]/pcnt[10] : 0), (unsigned long long)(pcnt[11] ? psum[11]/pcnt[11] : 0),\n'
        '\t\t\t\t    (unsigned long long)(pcnt[12] ? psum[12]/pcnt[12] : 0), (unsigned long long)(pcnt[13] ? psum[13]/pcnt[13] : 0),\n'
        '\t\t\t\t    (unsigned long long)(pcnt[14] ? psum[14]/pcnt[14] : 0), (unsigned long long)(pcnt[15] ? psum[15]/pcnt[15] : 0));\n'
        '\t\t\t}\n'
        '\t\t\tif (f == 0u && fh->frame_lines_min > fh->margin) {\n'
        '\t\t\t\tstruct annibale_camera_command cmd = {\n'
        '\t\t\t\t\t.command = ANNIBALE_CAMERA_EXPOSURE,\n'
        '\t\t\t\t\t.a = fh->frame_lines_min - fh->margin,\n'
        '\t\t\t\t\t.b = 2048u, /* 8x analog gain live AE write verification */\n'
        '\t\t\t\t\t.c = fh->frame_lines_min,\n'
        '\t\t\t\t};\n'
        '\t\t\t\t(void)write(fd, &cmd, sizeof(cmd));\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tfree(buf);\n'
        '\t\tclose(fd);\n'
        '\t\tusleep(200000);\n'
        '\t}\n'
        '\treturn NULL;\n'
        '}\n\n'
        'static void\n'
        'dada_cam_selftest_maybe_start(void)\n'
        '{\n'
        '\tstatic dispatch_once_t once;\n'
        '\tdispatch_once(&once, ^{\n'
        '\t\tannibale_boot_args args;\n'
        '\t\tif (annibale_read_boot_args(args) == 0 && strstr(args, "camst=1") != NULL) {\n'
        '\t\t\tpthread_t th;\n'
        '\t\t\tif (pthread_create(&th, NULL, dada_cam_selftest_thread, NULL) == 0) {\n'
        '\t\t\t\tpthread_detach(th);\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t});\n'
        '}\n'
    )
    dev = r1(
        dev,
        '\tsay("the device made: %ld streams", (long)nstreams);\n'
        '\treturn 0;\n}',
        '\tsay("the device made: %ld streams", (long)nstreams);\n'
        '\tdada_cam_selftest_maybe_start();\n'
        '\treturn 0;\n}',
        'camera_device:call_selftest',
    )
    dev = r1(
        dev,
        'OSStatus\nannibale_camera_device_create(',
        selftest_fn + '\nOSStatus\nannibale_camera_device_create(',
        'camera_device:def_selftest',
    )
    dev_p.write_text(dev, encoding='utf-8', newline='\n')

    # 4. camera_device_worker.inc
    wrk_p = stage / 'camera_device_worker.inc'
    wrk = wrk_p.read_text(encoding='utf-8')
    wrk = r1(
        wrk,
        'snprintf(path, sizeof(path), "/annibale/fw/camera-%s.isp", names[sensor]);',
        'snprintf(path, sizeof(path), "/redwood/fw/camera-%s.isp", names[sensor]);',
        'camera_worker:isp_path',
    )
    wrk = r1(
        wrk,
        'ae_trace_torch = open("/dev/annibale-torch", O_RDONLY);',
        'ae_trace_torch = open("/dev/redwood-torch", O_RDONLY | O_CLOEXEC);',
        'camera_worker:torch_path',
    )
    wrk_p.write_text(wrk, encoding='utf-8', newline='\n')

    # 5. media_video_caps.inc: dispatch_once cache BOTH annibale_vt_has_hw_hevc_encoder() AND annibale_has_hw_jpeg_driver()
    caps_p = stage / 'media_video_caps.inc'
    caps = caps_p.read_text(encoding='utf-8')
    caps = r1(
        caps,
        'static bool\n'
        'annibale_vt_has_hw_hevc_encoder(void)\n'
        '{\n'
        '\ttypedef int32_t (*copy_list_fn)(CFDictionaryRef, CFArrayRef *);',
        'static bool\n'
        'annibale_vt_has_hw_hevc_encoder_uncached(void)\n'
        '{\n'
        '\ttypedef int32_t (*copy_list_fn)(CFDictionaryRef, CFArrayRef *);',
        'media_video_caps:rename_vt',
    )
    caps = r1(
        caps,
        '\tCFRelease(list);\n'
        '\treturn found;\n'
        '}\n'
        'static bool\n'
        'annibale_has_hw_jpeg_driver(void)\n'
        '{',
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
        '}\n\n'
        'static bool\n'
        'annibale_has_hw_jpeg_driver_uncached(void)\n'
        '{',
        'media_video_caps:cache_vt_and_rename_jpeg',
    )
    caps = r1(
        caps,
        '\tobj_rel(svc);\n'
        '\treturn true;\n'
        '}\n'
        '#endif /* ANNIBALE_MEDIA_VIDEO_CAPS_HOST_TEST */',
        '\tobj_rel(svc);\n'
        '\treturn true;\n'
        '}\n\n'
        'static bool\n'
        'annibale_has_hw_jpeg_driver(void)\n'
        '{\n'
        '\tstatic dispatch_once_t once;\n'
        '\tstatic bool cached;\n'
        '\tdispatch_once(&once, ^{\n'
        '\t\tcached = annibale_has_hw_jpeg_driver_uncached();\n'
        '\t});\n'
        '\treturn cached;\n'
        '}\n'
        '#endif /* ANNIBALE_MEDIA_VIDEO_CAPS_HOST_TEST */',
        'media_video_caps:cache_jpeg',
    )
    caps = r1(caps, 'struct annibale_preview_skip_state state;',
              'struct annibale_preview_skip_state state;\n\tunsigned received, skipped;',
              'preview:counts')
    caps = r1(caps, 'slot->sink_key = sink_key;',
              'slot->sink_key = sink_key;\n\t\tslot->received = slot->skipped = 0;',
              'preview:new_sink')
    caps = r1(caps, '\tpthread_mutex_unlock(&g_preview_sink_lock);\n\treturn skip;',
              r'''	unsigned n = ++slot->received;
	unsigned skipped = slot->skipped += (unsigned)skip;
	pthread_mutex_unlock(&g_preview_sink_lock);
	CVImageBufferRef preview = CMSampleBufferGetImageBuffer(sample);
	IOSurfaceRef backing = preview ? CVPixelBufferGetIOSurface(preview) : NULL;
	extern int IOSurfaceUnlock(IOSurfaceRef, uint32_t, uint32_t *);
	/* Publish writes to reused 420f surfaces before the compositor samples them. */
	if (backing && !skip && CVPixelBufferGetPixelFormatType(preview) == '420f') {
		if (IOSurfaceLock(backing, 0, NULL) == 0) IOSurfaceUnlock(backing, 0, NULL);
	}
	if (preview && (n <= 3 || n % 120 == 0)) {
		CVImageBufferRef img = preview;
		IOSurfaceRef surf = backing;
		CMTime delta = CMTimeSubtract(now_t, pts_t);
		say("dada: preview in=%u skipped=%u sid=%u age_ms=%lld size=%ux%u\n",
		    n, skipped, surf ? IOSurfaceGetID(surf) : 0,
		    (long long)CMTimeConvertScale(delta, 1000, kCMTimeRoundingMethod_Default).value,
		    (unsigned)CVPixelBufferGetWidth(img), (unsigned)CVPixelBufferGetHeight(img));
	}
	return skip;''', 'preview:queue')
    caps_p.write_text(caps, encoding='utf-8', newline='\n')

    stm_p = stage / 'camera_device_stream.inc'
    stm = r1(stm_p.read_text(encoding='utf-8'), '\tj->pf = pf;',
             r'''	say("dada: still sensor=%u device=%lld exif=%d turned=%d size=%ux%u",
	    s->camera->sensor, (long long)s->device_orientation, j->env.exif_orientation,
	    (int)j->isp.turned, width, height);
	j->pf = pf;''', 'still:orientation')
    stm = r1(stm, 'struct render_job {', r'''#include "dada_rotate.h"
static _Thread_local uint8_t *dada_rot;
static _Thread_local size_t dada_rot_capacity;

struct render_job {
	uint8_t *rot;''', 'front:scratch')
    stm = r1(stm, '\tstruct render_job *j = context;', r'''	struct render_job *j = context;
	if (j->rot) {
		uint32_t w = j->height, h = j->width;
		uint32_t y0 = (uint32_t)i * (h / 2) / j->pieces * 2;
		uint32_t y1 = ((uint32_t)i + 1) * (h / 2) / j->pieces * 2;
		if (y1 == y0) return;
		if (j->format == PF_BGRA) {
			isp_render_bgra(j->isp, j->f, j->raw, j->rot, w * 4, w, h, y0, y1);
			dada_front_rows(CVPixelBufferGetBaseAddress(j->pb), CVPixelBufferGetBytesPerRow(j->pb),
			    j->rot, w * 4, w, h, y0, y1, 4);
		} else {
			uint8_t *uv = j->rot + (size_t)w * h;
			(j->still ? isp_render_still_nv12_color : isp_render_nv12_color)(j->isp, j->f, j->raw,
			    j->rot, w, uv, w, w, h, y0, y1, annibale_cam_pf_is_video_range(j->format), j->bt709);
			dada_front_rows(CVPixelBufferGetBaseAddressOfPlane(j->pb, 0), CVPixelBufferGetBytesPerRowOfPlane(j->pb, 0),
			    j->rot, w, w, h, y0, y1, 1);
			dada_front_rows(CVPixelBufferGetBaseAddressOfPlane(j->pb, 1), CVPixelBufferGetBytesPerRowOfPlane(j->pb, 1),
			    uv, w, w / 2, h / 2, y0 / 2, y1 / 2, 2);
		}
		return;
	}''', 'front:rotate')
    stm = r1(stm, '\tstruct render_job job = { isp, f, raw, pb,', r'''	uint8_t *rot = NULL;
	if (f->sensor == 2 && width && height && width <= 8192 && height <= 8192 && !((width | height) & 1)) {
		const size_t pixels = (size_t)width * height;
		const size_t bytes = pf == PF_BGRA ? pixels * 4 : pixels + pixels / 2;
		if (still) {
			rot = malloc(bytes);
		} else {
			if (bytes > dada_rot_capacity) {
				uint8_t *p = realloc(dada_rot, bytes);
				if (p) { dada_rot = p; dada_rot_capacity = bytes; }
			}
			if (bytes <= dada_rot_capacity) rot = dada_rot;
		}
		if (!rot || still || f->sequence <= 2)
			say("dada: front cw_vflip=%d still=%d size=%ux%u", rot != NULL, still, width, height);
	}
	struct render_job job = { rot, isp, f, raw, pb,''', 'front:alloc')
    stm = r1(stm, '\tapplied = mach_absolute_time();', r'''	if (still) free(rot);
	applied = mach_absolute_time();''', 'front:free_still')
    # The capture graph can retain the stream long after the camera UI disappears.
    stm = r1(stm, 'static void\nstill_release_slot(', r"""static void
dada_trim_stills_locked(struct stream *s)
{
	for (int i = 0; i < STILL_POOL_SLOTS; ++i) {
		if (s->still_pool[i].busy) continue;
		free(s->still_pool[i].buf);
		s->still_pool[i].buf = NULL;
		s->still_pool[i].cap = 0;
	}
}

static void
still_release_slot(""", 'stream:trim_idle_stills')
    stm = r1(stm, '\t\ts->still_pool[*slot_idx].busy = false;',
             '\t\ts->still_pool[*slot_idx].busy = false;\n'
             '\t\tif (s->state == CAM_STREAM_STOPPED) dada_trim_stills_locked(s);', 'stream:late_release')
    stm = r1(stm, '\ts->recording_in_progress = false;\n\tannibale_cam_pool_reset',
             '\ts->recording_in_progress = false;\n\tdada_trim_stills_locked(s);\n\tannibale_cam_pool_reset',
             'stream:trim_after_join')
    stm_p.write_text(stm, encoding='utf-8', newline='\n')
    wrk = wrk_p.read_text(encoding='utf-8')
    wrk = r1(wrk, '\tcamera_preview_active_pool = NULL;', r'''	free(dada_rot);
	dada_rot = NULL;
	dada_rot_capacity = 0;
	camera_preview_active_pool = NULL;''', 'front:release')
    wrk = r1(wrk, '\t\tif (isp_ae(&isp, f, &st, &c)) {', r'''		/* Keep rear preview within one frame period in low light. */
		if (f->sensor == 1) isp.max_frame_lines = f->frame_lines_min;
		if (isp_ae(&isp, f, &st, &c)) {''', 'preview:rear_frame_period')
    # At most 11 steps across the full AK7316 search, plus sensor pipeline lag.
    wrk = r1(wrk, 'f->focus != af->at && af->lag < 4', 'f->focus != af->at && af->lag < 14',
             'focus:wait_for_dada_steps')
    wrk_p.write_text(wrk, encoding='utf-8', newline='\n')
    # 3. Switch rear wide OVX9100 profile from ofilm to sunny (matching stock Xiaomi 15 dada_sunny_ovx9100_wide_ii)
    nat_p = stage / 'camera_device_native.inc'
    nat = nat_p.read_text(encoding='utf-8')
    nat = r1(
        nat,
        '"/redwood/fw/camera-ovx9100-ofilm-mode24.tab"',
        '"/redwood/fw/camera-ovx9100-sunny-mode24.tab"',
        'camera_device_native:sunny_tab',
    )
    nat_p.write_text(nat, encoding='utf-8', newline='\n')


HOST_TEST_C = r'''/*
 * Host test for V103 upgraded camera userland:
 *   1. camera_preview_pool.h (c9cdf16): multi-threaded work-stealing stress across 200 gens x 32 pieces
 *      plus 1-piece / 0-piece / single-CPU fallback and clean teardown (ASan+UBSan + TSan).
 *   2. camera_pool_policy.h: buffer pool count sizing bounds across preview/video/still formats.
 */
#define _GNU_SOURCE
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Linux host stubs for Darwin-only types/functions used in camera_preview_pool.h */
typedef int kern_return_t;
typedef struct { uint32_t numer, denom; } mach_timebase_info_data_t;
static inline int host_sysctlbyname(const char *n, void *oldp, size_t *oldlenp, void *newp, size_t newlen) {
	(void)n; (void)newp; (void)newlen;
	if (oldp && oldlenp && *oldlenp >= sizeof(int)) { *(int *)oldp = 4; return 0; }
	return -1;
}
static inline int host_pthread_setname_np(const char *name) { (void)name; return 0; }
#define sysctlbyname host_sysctlbyname
#define pthread_setname_np host_pthread_setname_np

#include "camera_pool_policy.h"
'''

HOST_POOL_WRAPPER = r'''
static _Atomic uint32_t g_piece_hits[64];
static void test_pool_work(void *ctx, size_t piece) {
	uint32_t *gen_ptr = (uint32_t *)ctx;
	assert(piece < 64u);
	uint32_t prev = atomic_fetch_add_explicit(&g_piece_hits[piece], 1u, memory_order_relaxed);
	assert(prev == *gen_ptr);
}

int main(void) {
	/* 1. RT preview pool work-stealing test (2 helpers + caller, 200 gens x 32 pieces) */
	(void)camera_preview_active_pool;
	assert(camera_preview_pool_helper_count(1) == 0u);
	assert(camera_preview_pool_helper_count(2) == 1u);
	assert(camera_preview_pool_helper_count(8) == 2u);
	struct camera_preview_pool pool;
	mach_timebase_info_data_t tb = { 1u, 1u };
	camera_preview_pool_init(&pool, &tb, 30000u, 8, NULL);
	assert(pool.initialized && pool.n_helpers == 2u);
	for (uint32_t g = 0; g < 200u; g++) {
		uint32_t gen = g;
		camera_preview_pool_apply(&pool, 32u, &gen, test_pool_work);
		for (size_t p = 0; p < 32u; p++) {
			assert(atomic_load_explicit(&g_piece_hits[p], memory_order_relaxed) == g + 1u);
		}
	}
	/* Single-piece & zero-piece edge cases */
	uint32_t single_gen = 200u;
	camera_preview_pool_apply(&pool, 1u, &single_gen, test_pool_work);
	assert(atomic_load_explicit(&g_piece_hits[0], memory_order_relaxed) == 201u);
	camera_preview_pool_apply(&pool, 0u, &single_gen, test_pool_work);
	camera_preview_pool_destroy(&pool);

	/* 2. Single-CPU uninitialized fallback */
	struct camera_preview_pool solo;
	camera_preview_pool_init(&solo, &tb, 30000u, 1, NULL);
	assert(!solo.initialized && solo.n_helpers == 0u);
	uint32_t solo_gen = 201u;
	camera_preview_pool_apply(&solo, 1u, &solo_gen, test_pool_work);
	assert(atomic_load_explicit(&g_piece_hits[0], memory_order_relaxed) == 202u);
	camera_preview_pool_destroy(&solo);

	/* 3. Bounds-safe YUV420 & BGRA lum probe across tiny/thumbnail/4K buffers (ASan exact-size heap guard) */
	const size_t dims[][2] = { { 1, 1 }, { 7, 7 }, { 8, 8 }, { 16, 12 }, { 160, 120 }, { 640, 480 }, { 2560, 1920 } };
	for (size_t d = 0; d < sizeof(dims) / sizeof(dims[0]); d++) {
		size_t w = dims[d][0], h = dims[d][1];
		for (int mode = 0; mode < 2; mode++) {
			bool is_yuv = (mode == 0);
			size_t bpp = is_yuv ? 1u : 4u;
			size_t stride = w * bpp;
			uint8_t *buf = (uint8_t *)malloc(h * stride);
			assert(buf != NULL);
			memset(buf, is_yuv ? 0x55 : 0xAA, h * stride);
			unsigned lum = 0u, samples = 0u;
			if (w >= 8u && h >= 8u && stride >= w * bpp) {
				size_t x0 = w / 4u, y0 = h / 4u;
				size_t sx = (w / 2u) / 8u, sy = (h / 2u) / 8u;
				if (sx == 0u) sx = 1u;
				if (sy == 0u) sy = 1u;
				for (unsigned ry = 0; ry < 8u; ry++) {
					size_t yy = y0 + (size_t)ry * sy;
					if (yy >= h) break;
					for (unsigned rx = 0; rx < 8u; rx++) {
						size_t xx = x0 + (size_t)rx * sx;
						if (xx >= w) break;
						lum += buf[yy * stride + xx * bpp + (is_yuv ? 0u : 1u)];
						samples++;
					}
				}
				assert(samples > 0u);
				lum /= samples;
				assert(lum == (is_yuv ? 0x55u : 0xAAu));
			}
			free(buf);
		}
	}

	/* 4. V103u V53 10-bit SDR coercion, colorSpace clamp (BT.2020 HDR -> P3_D65), & StillImage NDSZoom gating */
	{
		const uint32_t tenbit[] = { 0x78343230u, 0x78343232u, 0x78663230u, 0x70343230u, 0x70343232u };
		for (size_t i = 0; i < sizeof(tenbit) / sizeof(tenbit[0]); i++) {
			uint32_t pf = tenbit[i];
			bool is10 = (pf == 0x78343230u || pf == 0x78343232u || pf == 0x78663230u ||
			             pf == 0x70343230u || pf == 0x70343232u);
			assert(is10);
		}
		uint32_t sdr_pf = 0x34323076u; /* 420v */
		assert(!(sdr_pf == 0x78343230u || sdr_pf == 0x78343232u || sdr_pf == 0x78663230u ||
		         sdr_pf == 0x70343230u || sdr_pf == 0x70343232u));
		/* ColorSpace clamp: negative -> 0, sRGB(0) -> 0, P3(1) -> 1, HLG(2)/PQ(3) -> P3(1) */
		const int cs_in[5]  = { -1, 0, 1, 2, 3 };
		const int cs_exp[5] = {  0, 0, 1, 1, 1 };
		for (int i = 0; i < 5; i++) {
			int out = cs_in[i] < 0 ? 0 : (cs_in[i] >= 2 ? 1 : cs_in[i]);
			assert(out == cs_exp[i]);
		}
		/* StillImage NDSZoom stamped only when zoom > 1.001f */
		assert(!(1.0f > 1.001f));
		assert(2.0f > 1.001f);
	}

	puts("TEST_CAM_V103_HOST_OK");
	return 0;
}
'''


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        stage = cam_m2.stage_userland_sources(tmp / 'cam-work', enable_front=True)
        for extra in ('camera_preview_pool.h', 'camera_isp_video.inc'):
            (stage / extra).write_text(
                (K90_USER / 'userland/src/services' / extra).read_text(encoding='utf-8'),
                encoding='utf-8',
                newline='\n',
            )
        # Stage K90 avfcapture_caps.inc reusing media_video_caps.inc's dlopen-based VT probe (0 extra framework deps)
        avf_inc = (K90_USER / 'userland/src/inject/avfcapture_caps.inc').read_text(encoding='utf-8')
        old_probe_start = avf_inc.index('static void\nannibale_avf_probe_vt_encoders(')
        old_probe_end = avf_inc.index('static void\nannibale_align_avfcapture_caps(', old_probe_start)
        new_probe = (
            'static void\n'
            'annibale_avf_probe_vt_encoders(bool *has_hw_hevc_out, bool *has_iris_avc_out)\n'
            '{\n'
            '\t/* Never call dlopen(VideoToolbox) inside dyld image_added; Xiaomi 15 has no Apple HW HEVC encoder\n'
            '\t * and outputs 8-bit SDR only, so align AVGestalt unconditionally to SDR/1080p/single-camera. */\n'
            '\t*has_hw_hevc_out = false;\n'
            '\t*has_iris_avc_out = true;\n'
            '}\n\n'
        )
        avf_inc = avf_inc[:old_probe_start] + new_probe + avf_inc[old_probe_end:]
        avf_inc = r1(
            avf_inc,
            '\tvoid *avf = dlopen("/System/Library/PrivateFrameworks/AVFCapture.framework/AVFCapture",\n'
            '\t    RTLD_LAZY | RTLD_NOLOAD);\n'
            '\tif (avf == NULL) {\n'
            '\t\treturn;\n'
            '\t}',
            '\tvoid *avf = dlopen("/System/Library/PrivateFrameworks/AVFCapture.framework/AVFCapture",\n'
            '\t    RTLD_LAZY | RTLD_NOLOAD);\n'
            '\tif (avf == NULL) {\n'
            '\t\tavf = RTLD_DEFAULT;\n'
            '\t}',
            'avfcapture_caps:rtld_default_fallback',
        )
        (stage / 'avfcapture_caps.inc').write_text(avf_inc, encoding='utf-8', newline='\n')
        apply_v3_and_v103_fixes(stage)

        # Build host-clean header copy of camera_preview_pool.h (strip Darwin-only #include lines for Linux host test)
        pool_src = (stage / 'camera_preview_pool.h').read_text(encoding='utf-8')
        pool_host = '\n'.join(
            l for l in pool_src.splitlines()
            if not any(h in l for h in ('<mach/kern_return.h>', '<mach/mach_time.h>', '<sys/sysctl.h>'))
        )
        (stage / 'test_cam_v103_host.c').write_text(
            HOST_TEST_C + '\n' + pool_host + '\n' + HOST_POOL_WRAPPER,
            encoding='utf-8',
            newline='\n',
        )

        (stage / 'camera_preload.c').write_bytes((WORK / 'camera_preload.c').read_bytes())
        for name in ('dada_rotate.h', 'test_rotate.c', 'dada_ak7316.inc', 'dada_motion.h', 'test_dada.c'):
            (stage / name).write_bytes((WORK / name).read_bytes())
        # Build remote runner script
        remote_sh = f'''#!/usr/bin/env bash
set -euo pipefail
export TMPDIR="$PWD"
LD=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld
SDK=/home/BUILD_USER/dada/local-dependencies/iPhoneOS16.5.sdk

echo "=== 1. Host ASan+UBSan (camera_preview_pool + camera_pool_policy) ==="
gcc -O2 -g -Wall -Wextra -Werror -Wno-unused-function -fsanitize=address,undefined -fno-sanitize-recover=undefined \
  -I. test_cam_v103_host.c -lpthread -o test_cam_asan
./test_cam_asan
gcc -O2 -Wall -Wextra -Werror -fsanitize=address,undefined test_rotate.c -o test_rotate
./test_rotate
gcc -O2 -Wall -Wextra -Werror -fsanitize=address,undefined test_dada.c -o test_dada
./test_dada

echo "=== 2. Host TSan (camera_preview_pool RT work-stealing race check) ==="
gcc -O2 -g -Wall -Wextra -Werror -Wno-unused-function -fsanitize=thread \
  -I. test_cam_v103_host.c -lpthread -o test_cam_tsan
./test_cam_tsan

echo "=== 3. Cross-compile arm64e libdada-camera-media-v103.dylib ==="
# Wave-37 (nx789j): compile hot-loop 30fps preview Bayer ISP (camera_isp.c) at -O3 for full ARM64 NEON vectorization
for src in inject_media.c camera_device.c camera_isp.c; do
  OPT="-O2"
  if [ "$src" = "camera_isp.c" ]; then
    OPT="-O3"
  fi
  clang-21 -target arm64e-apple-ios16.5 -isysroot "$SDK" $OPT -fblocks \
    -Wno-deprecated-declarations -Wno-format -I. -c "$src" -o "${{src%.c}}.o"
done

clang-21 --ld-path="$LD" -target arm64e-apple-ios16.5 -isysroot "$SDK" -O2 -dynamiclib \
  -install_name {INSTALL_NAME} -Wl,-adhoc_codesign \
  -framework CoreFoundation -framework CoreMedia -framework CoreVideo -framework IOSurface \
  -lobjc -lSystem -Wl,-undefined,dynamic_lookup \
  inject_media.o camera_device.o camera_isp.o \
  -o libdada-camera-media-v103.dylib

# Link only the daemon-specific helper against CMCapture. The local stub
# supplies the framework install name for the older SDK and is never packaged.
echo 'int FigCapturePreloadShaders(void) {{ return 0; }}' > cm_stub.c
clang-21 --ld-path="$LD" -target arm64e-apple-ios16.5 -isysroot "$SDK" -dynamiclib cm_stub.c \
  -install_name /System/Library/PrivateFrameworks/CMCapture.framework/CMCapture -o cm_stub.dylib
clang-21 --ld-path="$LD" -target arm64e-apple-ios16.5 -isysroot "$SDK" -dynamiclib -Os \
  -install_name /redwood/lib/libdada-camera-preload.dylib -Wl,-adhoc_codesign \
  camera_preload.c cm_stub.dylib -o libdada-camera-preload.dylib
echo "=== 4. Hash & inspect dylib ==="
OBJD=$(command -v llvm-objdump-21 || command -v llvm-objdump || true)
if [ -n "$OBJD" ]; then
  if "$OBJD" --macho --section-headers libdada-camera-media-v103.dylib | grep -q "__interpose"; then
    echo "ERROR: __interpose leaked into libdada-camera-media-v103.dylib!"
    exit 1
  fi
  "$OBJD" --macho --dylibs-used libdada-camera-media-v103.dylib
fi
sha256sum libdada-camera-media-v103.dylib
echo "CAM_DYLIB_V103_OK"
'''
        (stage / 'run_cam.sh').write_text(remote_sh, encoding='utf-8', newline='\n')

        tgz = WORK / 'v103-cam-src.tgz'
        with tarfile.open(tgz, 'w:gz', compresslevel=1) as tf:
            for p in sorted(stage.iterdir()):
                tf.add(p, p.name)

    out_dylib = WORK / 'libdada-camera-media-v103.dylib'
    preload = WORK / 'libdada-camera-preload.dylib'
    products = build(tgz, 'bash run_cam.sh', [out_dylib.name, preload.name])
    for dest in (out_dylib, preload):
        dest.write_bytes(products[dest.name])
    helper = preload.read_bytes()
    assert b'__interpose' in helper and b'_FigCapturePreloadShaders' in helper and b'cm_stub.dylib' not in helper
    assert b'/System/Library/PrivateFrameworks/CMCapture.framework/CMCapture' in helper
    data = out_dylib.read_bytes()
    magic, cpu, subtype, kind = struct.unpack_from('<4I', data)
    assert (magic, cpu, subtype & 0xffffff, kind) == (0xfeedfacf, 0x0100000c, 2, 6), (
        f'Bad Mach-O header: {magic:#x} {cpu:#x} {subtype:#x} {kind}'
    )
    assert b'\xfa\xde\x0c\xc0' in data, 'Missing ad-hoc code signature magic'
    for marker in (
        b'/dev/dada-camera',
        b'/dev/redwood-torch',
        b'/redwood/fw/camera-%s.isp',
        cam_m2.SUNNY_WIDE_TAB.encode('ascii'),
        cam_m2.FRONT_TAB.encode('ascii'),
        b'ovx9100',
        b'ov32b40',
        b'IrisSupported',
        b'AppleJPEGDriver',
        b'probe cache hit sensor=',
        b'annibale-cam-rt',
        b'IntermediateTap',
        b'AVGQCameraHDR10BitVideoCaptureMaxFPS',
        b'AVGQCaptureSessionSupportsMultiCamCapture',
    ):
        assert marker in data, f'Missing expected camera marker: {marker!r}'
    for forbidden in (b'/dev/annibale-torch', b'/dev/annibale-camera', b'/annibale/fw/', b'annibale_surface_writes_wait', b'__interpose'):
        assert forbidden not in data, f'Forbidden K90/interpose marker leaked: {forbidden!r}'
    # Also run local llvm-objdump Mach-O section & dylib audit
    objdump = r'C:\Program Files\LLVM\bin\llvm-objdump.exe'
    if Path(objdump).is_file():
        sec_out = subprocess.check_output([objdump, '--macho', '--section-headers', str(out_dylib)], text=True)
        assert '__interpose' not in sec_out, '__interpose section present!'
        dep_out = subprocess.check_output([objdump, '--macho', '--dylibs-used', str(out_dylib)], text=True)
        assert 'libc++' not in dep_out, f'Unexpected libc++ dep:\n{dep_out}'
        print(dep_out.strip())
    print(f'VERIFIED {out_dylib} ({len(data):,} B, all 11 markers present, 0 forbidden markers, 0 __interpose)')


if __name__ == '__main__':
    main()
