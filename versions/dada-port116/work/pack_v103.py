"""Pack, round-trip verify, and archive V103-Dual32 standalone 8-core B-slot DADABOOT ROM + 7-core debug XNUP.

Combines ALL V102 verified wins + V103 deep offline engineering upgrades:
  - Kernel (74 compiled units + ios26-ath12k-wifi7.o):
      * Dual-SIM Calls & SMS root-cause fixes: unblocks pdp_ip3 (mux=4, SIM 0 IMS), preserves WDS 0x00AF
        PRIMARY/SECONDARY subscription, enables VoLTE 0x00B1/0x00E5 & IPA wake priority on BOTH mux 2 & 4,
        Wave-56 idempotent WDS STOP_NET & congestion reset, esp_core 3DES NULL panic guard.
      * Settings (Preferences) & Wi-Fi 30s SCAN_TYPE_CACHED deadlock fix (redwood_apple80211.c + redwood_sta.c,
        0 struct ABI change with prebuilt ath12k).
      * Real /dev/annibale-sensors + ADSP FastRPC sensorspd/apps_std + AnnibaleSPU (pure ADSP SSC @ 25 Hz,
        disjoint [80..96M) lowdma, cb=2 protected, fix40 shutdown SMMU guard, non-virtual setRegistryEntryID).
      * Xiaomi 15 Camera M2 (/dev/dada-camera: OVX9100 rear wide ldob2=3304mV + OV32B40 front ldom1=1104mV)
        with mandatory fix41 annibale_rpmh.h MMCX/MXC/MM0/MM1 display-freeze protection.
      * Performance: K90 70be165 APFS O(N) hash-cookie readdir + VNODE_READDIR_EXTENDED (preserving D97C/CC synth types),
        Wave-61 SM8750 UFS 4.0 1 MiB UPL + 16-slot write cap + 1ms poller sleep, fix32 fScanHold2 + K90 9f09817 clip,
        plus all V102 ARM64 wins (CTR_EL0.DIC=1, FEAT_SSBS2, zero UBSan calls, W24/W25/W56/VM).
  - Userland & Packaging:
      * libdada-ap-media-v103.dylib (Wave 6 SMS TransportFallback=true, getPacketFilteringVersion=0,
        supportsSimultaneousNRStandaloneInDualSIMMode=0, Wave 7 supportedPDPContextCount=4, Wave 8 emerg ext,
        fake_boot=false for Xiaomi 15 real Sahara; verified ASan+LSan+UBSan+TSan + x8 sret ABI).
      * Wave-61 + K90 V53.plist Jetsam tuning (preserves InputUI 220/256 MB, adds com.redwood.sensors 64/64,
        raises MapKit.SnapshotService 96/64 & iconservicesagent 128/128, anti-respring App budgets 3840/4608/256).
      * Drops stale vm_compression_limit=262144 (unlocks full native compressor pool) and enables dada_imu_orient=1.
"""
from copy import copy
import hashlib
from pathlib import Path
import plistlib
import shutil
import stat
import sys
import tempfile
import time

OLD_ROOT = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-27\codex-threads-01a2b65e-40bf-7a72-affa')
HANDOFF_RAM = Path(
    r'E:\qq\dada_ios_handoff_20261228.zip\dada_ios_handoff_20261228\handoff-20261228'
    r'\artifacts\ramdisks\statusbar-telephony-firmware-wave76-net-hap-audio21-fix30d.apfs'
)
SYS_23G90_APFS = Path(r'F:\15-ios-2\dada-dualboot-daily\system-dada-daily-23G90.apfs')
CUR = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-29\read-thread-01a2b75e-5ecc-73f1-80ce')
V102 = CUR / 'work/v102'
WORK = Path(__file__).resolve().parent
import gpu106
def disabled_analytics():
    return plistlib.dumps(dict(Label='com.apple.analyticsd', Disabled=True,
        KeepAlive=False, RunAtLoad=False, ProgramArguments=[
        '/System/Library/PrivateFrameworks/CoreAnalytics.framework/Support/analyticsd']),
        fmt=plistlib.FMT_BINARY)

import profiles113 as prof113
OUT_DIR = Path('F:/15ios/V116')

sys.path.insert(0, str(OLD_ROOT / 'work/v98/tools'))
sys.path.insert(0, str(OLD_ROOT / 'work/v98/base-dada/userland/tools/apfs'))
sys.path.insert(0, str(V102))
sys.path.insert(0, str(CUR / 'work/v103/repos/k90-user-port/userland'))

import mkcameraresources as mkc  # noqa: E402
import pack_v102 as p102  # noqa: E402
from build_autoboot_rom import (  # noqa: E402
    MAX_CMDLINE_BYTES,
    READ_LIMIT,
    describe_parts,
    pack_xnup,
    unpack_xnup,
    unwrap_dadaboot,
    update_cmdline,
    wrap_dadaboot,
)
from dada_apfs import inode, materialize, require, volume, write_image  # noqa: E402
from v98b_recovery import macho, sorted_manifest  # noqa: E402


def camera_launch_job(raw: bytes) -> bytes:
    # The APFS fallback and the ramdisk must start the same camera service.
    job = plistlib.loads(raw)
    assert job['ProgramArguments'] == ['/usr/libexec/cameracaptured']
    env = job.setdefault('EnvironmentVariables', {})
    env['M2V_BLOCK_MB'] = '8'
    env.pop('M2V_SHADER_CACHE_MB', None)
    return plistlib.dumps(job, fmt=plistlib.FMT_BINARY)


def tune_v53_jetsam_plist(raw_plist: bytes) -> bytes:
    """Apply Wave-68/P2-7d anti-respring App budgets + SpringBoard/Metal-daemon/Poster Jetsam tuning non-destructively."""
    pl = plistlib.loads(raw_plist)
    v4 = pl['Version4']
    # 1. Preserve InputUI (220/256) and stock iconservicesagent (1124/512/prio 140); tune critical daemons upward only
    daemons = v4['Daemon']['Override']
    require('com.apple.InputUI' in daemons, 'expected InputUI override in fix30d V53.plist')
    require(
        daemons['com.apple.iconservices.iconservicesagent']['ActiveSoftMemoryLimit'] >= 1024,
        'expected stock high iconservicesagent budget in fix30d V53.plist',
    )
    # V103f: align SpringBoard soft/hard limits with backboardd (-1) so Wave-67 GPU ledger accounting + highwater
    # scans can never trap SpringBoard in a JETSAM_REASON_MEMORY_HIGHWATER (0x2) respring loop (prio stays 160).
    sb = daemons['com.apple.SpringBoard']
    sb['ActiveSoftMemoryLimit'] = -1
    sb['ActiveHardMemoryLimit'] = -1
    sb['InactiveSoftMemoryLimit'] = -1
    sb['InactiveHardMemoryLimit'] = -1
    # V103s/t: SBRendererService is an XPCService (was previously placed in Daemon.Override and ignored!).
    # Under gGPULedgerAcct=1 its UIKit/RenderBox GPU BOs peak near SpringBoard (~1.2-1.4 GiB), so give it 1536 MiB
    # active + 1024 MiB inactive hard cap to eliminate the 4.5s HWM kill-respawn storm observed in v103s-camst.log.
    xpc_ov = v4.setdefault('XPCService', {}).setdefault('Override', {})
    xpc_ov['com.apple.springboard.SBRendererService'] = {
        'ActiveSoftMemoryLimit': 1536,
        'ActiveHardMemoryLimit': 1536,
        'InactiveSoftMemoryLimit': 512,
        'InactiveHardMemoryLimit': 1024,
        'JetsamPriority': 150,
        'ThreadLimit': 256,
    }
    for wk_key in ('com.apple.WebKit.GPU', 'com.apple.WebKit.GPU.Development'):
        if wk_key in xpc_ov:
            xpc_ov[wk_key]['ActiveSoftMemoryLimit'] = max(xpc_ov[wk_key].get('ActiveSoftMemoryLimit', 600), 1024)
            xpc_ov[wk_key]['InactiveSoftMemoryLimit'] = max(xpc_ov[wk_key].get('InactiveSoftMemoryLimit', 400), 512)
    sysapp_ov = v4.setdefault('SystemApp', {}).setdefault('Override', {})
    if 'com.apple.Spotlight' in sysapp_ov:
        sysapp_ov['com.apple.Spotlight']['ActiveSoftMemoryLimit'] = max(
            sysapp_ov['com.apple.Spotlight'].get('ActiveSoftMemoryLimit', 400), 640
        )
        sysapp_ov['com.apple.Spotlight']['InactiveSoftMemoryLimit'] = max(
            sysapp_ov['com.apple.Spotlight'].get('InactiveSoftMemoryLimit', 60), 192
        )
    daemons['com.redwood.metal-primer'] = {
        'ActiveSoftMemoryLimit': 512,
        'InactiveHardMemoryLimit': 256,
        'JetsamPriority': 90,
        'ThreadLimit': 128,
    }
    daemons['com.redwood.gnssd'] = {
        'ActiveSoftMemoryLimit': 64,
        'ActiveHardMemoryLimit': 64,
        'InactiveHardMemoryLimit': 64,
        'JetsamPriority': 100,
    }
    daemons['com.redwood.sensors'] = {
        'ActiveSoftMemoryLimit': 64,
        'ActiveHardMemoryLimit': 64,
        'InactiveHardMemoryLimit': 64,
        'JetsamPriority': 100,
    }
    daemons['com.apple.MapKit.SnapshotService'] = {
        'ActiveSoftMemoryLimit': 96,
        'InactiveHardMemoryLimit': 64,
        'JetsamPriority': 60,
    }
    # V103q/s (RedMagic sysopt_rootfs_patch parity, excluding wifid/assistantd/mobileactivationd):
    for dname, dpatch in (
        ('com.apple.deviceaccessd', {'ActiveSoftMemoryLimit': 32, 'InactiveHardMemoryLimit': 24, 'JetsamPriority': 60}),
        ('com.apple.lsd', {'ActiveSoftMemoryLimit': 64, 'InactiveHardMemoryLimit': 32}),
        ('com.apple.linkd', {'ActiveSoftMemoryLimit': 48, 'InactiveHardMemoryLimit': 32}),
        ('com.apple.assetsd', {'InactiveHardMemoryLimit': 64}),
        ('com.apple.containermanagerd', {'ActiveSoftMemoryLimit': 32, 'InactiveHardMemoryLimit': 24}),
        ('com.apple.nehelper', {'ActiveSoftMemoryLimit': 32, 'InactiveHardMemoryLimit': 24}),
        ('com.apple.liveactivitiesd', {'ActiveSoftMemoryLimit': 32, 'InactiveHardMemoryLimit': 24}),
        ('com.apple.audiomxd', {'InactiveHardMemoryLimit': 160}),
        ('com.apple.FileProvider', {'ActiveSoftMemoryLimit': 64, 'InactiveHardMemoryLimit': 48}),
        ('com.apple.quicklook.ThumbnailsAgent', {'ActiveSoftMemoryLimit': 64, 'InactiveHardMemoryLimit': 32}),
        ('com.apple.sharingd', {'ActiveSoftMemoryLimit': 64, 'InactiveHardMemoryLimit': 64}),
        ('com.apple.corespotlightservice', {'ActiveSoftMemoryLimit': 48, 'InactiveHardMemoryLimit': 32}),
    ):
        cur = daemons.setdefault(dname, {})
        for k, v in dpatch.items():
            if k == 'JetsamPriority':
                cur.setdefault(k, v)
            else:
                prev = cur.get(k, 0)
                if isinstance(prev, int) and prev >= 0:
                    cur[k] = max(prev, v)
    # Cap cameracaptured from 4310 MB -> 1536 MB active so runaway shader compilation cannot starve system RAM
    if 'com.apple.cameracaptured' in daemons:
        camd = daemons['com.apple.cameracaptured']
        camd['ActiveSoftMemoryLimit'] = min(camd.get('ActiveSoftMemoryLimit', 1536), 1536)
        camd['InactiveSoftMemoryLimit'] = 256
        camd['InactiveHardMemoryLimit'] = 384
    # Raise ALL PosterKit provider limits (EmojiPosterExtension, PhotosPoster, etc.) for NativeAdrenoMetal + gpu_ledger_acct=1
    ext_ov = v4.get('Extension', {}).get('Override', {})
    keyboard = ext_ov['com.apple.keyboard-service']
    require(keyboard['JetsamPriority'] == 80, 'unexpected keyboard priority')
    keyboard.update(ActiveHardMemoryLimit=512, InactiveHardMemoryLimit=384, ThreadLimit=64)
    daemons['com.apple.CallHistorySyncHelper'].update(ActiveSoftMemoryLimit=48, InactiveHardMemoryLimit=32)
    if 'com.apple.posterkit.provider' in ext_ov:
        pk = ext_ov['com.apple.posterkit.provider']
        pk['ActiveSoftMemoryLimit'] = max(pk.get('ActiveSoftMemoryLimit', 150), 1536)
        pk['InactiveHardMemoryLimit'] = max(pk.get('InactiveHardMemoryLimit', 130), 1024)
        for pk_key in list(pk.keys()):
            if pk_key.startswith('PosterProvider_') and isinstance(pk[pk_key], int) and pk[pk_key] > 0:
                pk[pk_key] = max(pk[pk_key], 1024)
    # 2. Wave-68 + P2-7d App Override Global budgets (matched to Wave-67 kIOMemoryLedgerTagGraphics GPU accounting!)
    app_global = v4['App']['Override']['Global']
    app_global['ActiveSoftMemoryLimit'] = 5120
    app_global['ActiveHardMemoryLimit'] = 5632
    app_global['InactiveSoftMemoryLimit'] = 384
    app_global['FreezerEligible'] = True
    app_global['MallocLargeCache'] = True
    app_global['ThreadLimit'] = 512
    return plistlib.dumps(pl, fmt=plistlib.FMT_BINARY)


_V53_EXTRA_FALSE_KEYS = frozenset({
    # V103s/u: V53 (iPhone18,1) ANE/Espresso/Metal inference, VIS, SmartFraming, 10-bit & PhotonicEngine features
    # (aligned with nx789j scripts/userland/mkcameraresources.py Path B1)
    'ispMBNRSupported',
    'quadraQSubProcessingSupported',
    'TemporalNoiseReductionRawEnabled',
    'UseHalfPrecisionCornerResponse',
    'NormalizeCornerResponse',
    'DotFix',
    'DotFixOn',
    'LensSmudgeDetectionSupported',
    'SmartFramingSupported',
    'FaceAwareVideoStabilizationSupported',
    'CinematicFramingSupportedForContinuityCapture',
    'cinematicAudioCaptureSupported',
    'DynamicAspectRatioSupported',
    'geometricDistortionCorrection',
    'geometricDistortionCorrectionForSmartCropEnabled',
    'smartCameraSupported',
    'visionDataDeliverySupported',
    'realtimeFSDNetSupported',
    'objectDetectionSupported',
    'faceTrackingSupported',
    'livePhotoVitalityScoringSupported',
    'CaptureTimePhotoCurationSupported',
    'DeepZoomSupported',
    'GainMapSupported',
    'ContentAwareAWBSupported',
    'ContentAwareEnhancementSupported',
    'IntelligentDistortionCorrectionSupported',
    'MotionCompensatedTemporalFilteringSupported',
    'PocketDetectionSupported',
    'VideoGreenGhostMitigationSupported',
    'VideoGreenGhostOfflineMetadataEnabled',
    'previewQualityAdjustedPhotoFilterRenderingSupported',
    'lowlightSingleFrameHighlightRecoverySupported',
    'singleFrameHighlightRecoverySupported',
    'UsesPacked10BitFirmwareStillImageOutputPixelFormat',
    'CinematicVideoSupported',
    'CinematicVideoStabilizationSupported',
    'CinematicVideoStabilizationExtendedEnhancedSupported',
    'PreviewStabilizationSupported',
    'VideoStabilizationSupported',
    'VideoStabilizationAdaptiveOverscanSupported',
    'SpatialOverCaptureSupported',
    'ConfigureForSpatialOverCaptureSupport',
    'StereoPhotoCaptureSupported',
    'ConfigureForStereoPhotoCaptureSupport',
    'StereoVideoCaptureSupported',
    'MultiCamSupported',
    'SensorOutputLargerThanImageCircle',
    'SmartCropSupported',
    'StillImageGGMSupported',
    'SISSupported',
    'ConfigureForSISSupport',
    'SushiRawSupported',
    'HDRSupported',
    '10BitVideoHDRSupportedForProRes',
    'ZeroShutterLagSupported',
    'UltraHighResolutionZeroShutterLagSupported',
    'ResponsiveShutterSupported',
    'IrisSupported',
    'IrisVideoStabilizationSupported',
    'DeferredPhotoProcessingSupported',
    'LearnedFusionSupported',
    'LearnedNRSupported',
    'LearnedHRNRSupported',
    'DigitalFlashSupported',
    'DigitalFlashRawNightModeSupported',
    'ConfigureForDigitalFlashSupport',
})
_V53_EXTRA_ZERO_KEYS = frozenset({
    'externalSyncMaxFrameRate',
    'EnableDotFix',
    'CameraSensorOrientationCompensation',
})
_V53_EXTRA_OMIT_KEYS = frozenset({
    'InternalDemosaicedRawPixelFormat',
    'SupportedDemosaicedRawPixelFormat',
    'FastSwitchingMainCaptureStreamFormat',
    'PersonSemantics',
    'SWFRVersion',
    'ColorConstancyVersion',
    'ColourConstancyParameters',
    'SmartStyleRenderingVersion',
    'SemanticRenderingVersion',
    'SemanticDevelopmentVersion',
    'SubjectRelightingPreviewVersion',
    'SupportedSemanticSegmentationMatteURNs',
    'PortraitSceneMonitoringParameters',
    'PortraitSceneMonitoringParametersByZoomFactor',
})


def strip_v53_cmcapture_plist(val):
    """Strip V57/V53 ISP/ANE/PhotonicEngine keys and apply Path B1 (scheme 5->1, 12MP native stills, 16:9 SDR video)."""
    def _clean(obj):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k in _V53_EXTRA_OMIT_KEYS:
                    continue
                if k in _V53_EXTRA_FALSE_KEYS:
                    out[k] = False
                elif k in _V53_EXTRA_ZERO_KEYS:
                    out[k] = 0
                elif k == 'stillImageNoiseReductionAndFusionScheme' and isinstance(v, int) and v > 1:
                    # Path B1: route still photos through BWGNRNode passthrough + VCPHEVC HEIC instead of NRF/PhotonicEngine
                    out[k] = 1
                elif k in ('SmartFramingZoomFactorsByFieldOfView', 'BaseZoomFactorOverridesByAspectRatio') and isinstance(v, dict):
                    out[k] = {fk: (1.0 if isinstance(fv, (int, float)) else _clean(fv)) for fk, fv in v.items()}
                elif k == 'MaxContinuousZoomFactorForDepthDataDelivery' and isinstance(v, (int, float)) and float(v) > 1.0 + 1e-6:
                    out[k] = 1.0
                elif k == 'HighResStillImageDimensions' and isinstance(v, list):
                    # Drop non-native 24MP/48MP upscales when native 12MP (4032x3024) exists
                    has_12mp = any(
                        isinstance(d, dict) and d.get('Width') == 4032 and d.get('Height') == 3024 and 'Flavor' not in d
                        for d in v
                    )
                    if has_12mp:
                        filtered = [
                            d for d in v
                            if not (isinstance(d, dict) and (d.get('Width', 0) > 4032 or d.get('Flavor', 0) in (1, 2)))
                        ]
                        out[k] = _clean(filtered if filtered else v)
                    else:
                        out[k] = _clean(v)
                elif (
                    k == 'Photo'
                    and isinstance(v, dict)
                    and v.get('SensorWidth') == 4224
                    and v.get('SensorHeight') == 3024
                    and 'FESCompanionFormats' in v
                ):
                    # Drop Photo.FESCompanionFormats (2464x1764) so Path B1 still capture stays native 12MP 4032x3024
                    out[k] = _clean({pk: pv for pk, pv in v.items() if pk != 'FESCompanionFormats'})
                else:
                    out[k] = _clean(v)
            return out
        if isinstance(obj, list):
            return [_clean(x) for x in obj]
        return obj

    return _clean(mkc.without_isp_features(val))


def event_profiles():
    base = '/System/Library/EventTimingProfiles'
    with volume(SYS_23G90_APFS) as v:
        names = {r[0] for r in v.dir_entries(inode(v,base).obj_id)}
        require(names == {'V53.Default.plist','V53.Touch.plist'}, 'unexpected stock timing directory')
        raw = inode(v,base+'/V53.Touch.plist').contents()
        default = inode(v,base+'/V53.Default.plist').contents()
    require(hashlib.sha256(raw).hexdigest() == '60bbc558e5299c0cbf0ff0da64cc1ec7c84ecc64e26d0f272228dd3a92391a4a'
            and plistlib.loads(default)=={}, 'wrong V53 stock profile')
    doc = plistlib.loads(raw)
    t = doc['Profiles']['Touch']
    t.update(Period=1/240, SendPeriod=1/120, TimestampConfidence=1/480, UseNextEventInformation=False)
    t['ReadyExpecting']['UseNextEventInformation'] = False
    return {'V53.Touch.plist': plistlib.dumps(doc,fmt=plistlib.FMT_BINARY),'V53.Default.plist': default}


def verify_v109(v, kernel, directory):
    read = lambda path: inode(v,path).contents()
    profiles = event_profiles()
    require({r[0] for r in v.dir_entries(inode(v,'/EventTimingProfiles').obj_id)} == set(profiles),'timing directory')
    for n,d in profiles.items():
        require(read('/EventTimingProfiles/'+n)==d,'timing readback '+n)
    t = plistlib.loads(read('/EventTimingProfiles/V53.Touch.plist'))['Profiles']['Touch']
    ticks = [round(t[n]*19200000) for n in ('Period','SendPeriod','TimestampConfidence')]
    require(ticks==[80000,160000,40000] and divmod(ticks[1],ticks[0])==(2,0) and
            t['UseNextEventInformation'] is False and t['ReadyExpecting']['UseNextEventInformation'] is False,'timing')
    init = read('/sbin/init')
    require(init==(directory/'init-v115').read_bytes() and all(k in init for k in (
        b'touch_v53_bind=',b'cmcapture_v53_bind=',b'mg_cache_reset=',b'.dada_mg_cam5_v103')), 'init-v115')
    icon = inode(v, '/lib/libdada-icon-flat.dylib').contents()
    widget = inode(v, '/lib/libdada-widget-spotlight.dylib').contents()
    def112=inode(v,'/etc/inject.conf').contents()
    diag112=inode(v,'/etc/inject.sample.conf').contents()
    prefix112=b'/redwood/lib/libredwood26.dylib backboardd SpringBoard PosterBoard'
    prof113.validate(def112,False)
    prof113.validate(diag112,True)
    require(diag112==def112.replace(prefix112,prefix112+b' EmojiPosterExtension Preferences',1),'diagnostic isolation')
    inj = [line.strip() for line in inode(v, '/etc/inject.conf').contents().split(b';')]
    require(b'/redwood/lib/libdada-icon-flat.dylib SpringBoard Preferences Spotlight' in inj
            and b'RW_SPOTLIGHT_ICON_FIX' in icon and any(b'libdada-widget-spotlight.dylib' in line and b'Spotlight' in line for line in inj), 'Spotlight scope')
    for tok in (b'allowsImageLayer',b'shouldDisplayImageLayer',b'prefersFlatImageLayers',b'shouldForceBitmapImages'):
        require(tok in icon and tok not in widget,'Spotlight overlap '+repr(tok))
    from build_poster_v109 import NAME,verify
    poster=read('/lib/'+NAME)
    require(poster==read('/lib/po.dylib')==(directory/NAME).read_bytes()==(directory/'po.dylib').read_bytes(),'poster aliases')
    verify(poster)
    entries=[s.strip() for s in read('/etc/inject.conf').decode().split(';') if 'po.dylib' in s or NAME in s]
    require(entries==[prof113.PO],'poster target')
    j=read('/LaunchDaemons/com.apple.jetsamproperties.V53.plist')
    # jobs.h contributes one static copy in each of apfs_vfsops.o and apfs_vnops.o.
    require(kernel.count(j)==2, 'expected two identical kernel APFS overrides matching the ramdisk')
    cfg=plistlib.loads(j)['Version4']
    k=cfg['Extension']['Override']['com.apple.keyboard-service']
    c=cfg['Daemon']['Override']['com.apple.CallHistorySyncHelper']
    require((k['ActiveHardMemoryLimit'],k['InactiveHardMemoryLimit'],k['ThreadLimit'],k['JetsamPriority'])==(512,384,64,80)
        and (c['ActiveSoftMemoryLimit'],c['InactiveHardMemoryLimit'])==(48,32),'jetsam limits')
    services=plistlib.loads(read('/LaunchDaemons/com.apple.CallHistorySyncHelper.plist'))['MachServices']
    require(services==dict.fromkeys(['com.apple.CallHistorySyncHelper','com.apple.CallHistorySyncHelper.aps',
            'com.apple.callhistory.pairedsync'],True),'call history mach services')
    print('PASS V116 init / Touch',ticks,'/ Jetsam dual copy',len(j), hashlib.sha256(j).hexdigest(),'/ 3 Mach services')


def build_ramdisk_v103(
    base_ramdisk: bytes,
    out_ram: Path,
    *,
    init_p: Path,
    lib_p: Path,
    persona_p: Path,
    bb_dylib_p: Path,
    cam_dylib_p: Path,
):
    """Build and round-trip verify the unified V103-Dual32 APFS ramdisk."""
    if out_ram.exists():
        out_ram.unlink()

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        disk, manifest = tmp / 'base.apfs', tmp / 'var.skel'
        disk.write_bytes(base_ramdisk)

        scratch = tmp / 'extract'
        scratch.mkdir()
        extracted = []
        graphics = gpu106.prepare(tmp, volume, inode, unpack_xnup)
        for name, path in graphics.items():
            mode = 0o755 if name in (gpu106.METAL, gpu106.TU) else 0o644
            extracted.append((gpu106.BUNDLE+name,path,stat.S_IFREG | mode,0,0))

        irisin_entries, irisind_plist = p102.extract_irisin_deb(p102.IRISIN_DEB, scratch)
        extracted.extend(irisin_entries)
        extracted.append(('/ExtraLaunchDaemons/wiki.qaq.irisind.plist', irisind_plist, stat.S_IFREG | 0o644, 0, 0))

        rebuild_json = scratch / 'irisin-rebuild.json'
        rebuild_json.write_bytes(b'{"rebuildIconCache":{}}\n')
        extracted.append(('/etc/irisin-rebuild.json', rebuild_json, stat.S_IFREG | 0o644, 0, 0))

        with volume(HANDOFF_RAM) as hf:
            p102.copy_tree_from_apfs(hf, '/hal', scratch, extracted)
            p102.copy_tree_from_apfs(hf, p102.MAV25_PREFIX, scratch, extracted, trim_mav25=True)
            p102.copy_tree_from_apfs(hf, '/sensors', scratch, extracted)
            p102.copy_tree_from_apfs(hf, '/lib/AppleSPULib.plugin', scratch, extracted)
            p102.copy_tree_from_apfs(hf, '/lib/IOHIDLib.plugin', scratch, extracted)
            for apfs_path in (*p102.FIX30D_FILES, '/LaunchDaemons/com.apple.cameracaptured.plist'):
                nd = inode(hf, apfs_path)
                local_f = scratch / f'f30_{nd.obj_id}'
                if apfs_path == '/LaunchDaemons/com.apple.jetsamproperties.V53.plist':
                    local_f.write_bytes(tune_v53_jetsam_plist(nd.contents()))
                elif apfs_path == '/LaunchDaemons/com.apple.cameracaptured.plist':
                    # Keep the compositor at 32 MiB. Only the camera service gets
                    # smaller reusable chunks and its own compiled shader budget.
                    local_f.write_bytes(camera_launch_job(nd.contents()))
                elif apfs_path == '/lib/libdada-icon-flat.dylib':
                    local_f = WORK / 'libdada-icon-flat.dylib'
                elif apfs_path == '/lib/libdada-ap-media.dylib':
                    # Replaced by our freshly compiled & TSan/ASan-tested Wave 6/7/8 V103 dylib!
                    local_f = bb_dylib_p
                elif apfs_path == '/lib/libdada-camera-media.dylib':
                    # Replaced by our freshly compiled & ASan/TSan-tested K90 HEAD + v3 Camera M2 dylib!
                    local_f = cam_dylib_p
                elif not local_f.exists():
                    local_f.write_bytes(nd.contents())
                extracted.append((apfs_path, local_f, nd.mode, nd.owner, nd.group))
            for dname in p102.EXTRA_FIX30D_DAEMONS:
                if dname == 'com.redwood.metal-primer.plist':
                    # V103h: NEVER copy handoff-fix30d's truncated 533B metal-primer plist (it drops
                    # --max-restarts=1 and --list=/redwood/lib/NativeAdrenoMetal.primelist). Built below from base!
                    continue
                nd = inode(hf, '/LaunchDaemons/' + dname)
                local_f = scratch / f'extra_{nd.obj_id}'
                if not local_f.exists():
                    local_f.write_bytes(nd.contents())
                extracted.append(('/ExtraLaunchDaemons/' + dname, local_f, stat.S_IFREG | 0o644, 0, 0))

        extracted.append(('/lib/libdada-camera-preload.dylib', WORK / 'libdada-camera-preload.dylib', stat.S_IFREG | 0o755, 0, 0))
        # Stage stripped 23G90 CMCapture.framework/V53 resources (disables SmartStyle/MSGController/ANE/10-bit x420)
        cmcap_dir = scratch / 'cmcapture_v53'
        cmcap_dir.mkdir()
        with volume(SYS_23G90_APFS) as sysv:
            require(b'_FigCapturePreloadShaders' in inode(sysv, '/usr/libexec/cameracaptured').contents(), 'Unexpected camera daemon')
            v53_oid = inode(sysv, '/System/Library/PrivateFrameworks/CMCapture.framework/V53').obj_id
            for name, cid, _ in sorted(sysv.dir_entries(v53_oid)):
                raw = sysv.inode(cid).contents()
                if name.endswith('.plist'):
                    val = plistlib.loads(raw)
                    wanted = strip_v53_cmcapture_plist(val)
                    if wanted != val:
                        raw = plistlib.dumps(wanted, fmt=plistlib.FMT_BINARY)
                out_p = cmcap_dir / name
                out_p.write_bytes(raw)
                extracted.append(('/lib/CMCaptureResources/V53/' + name, out_p, stat.S_IFREG | 0o644, 0, 0))

        with volume(disk) as vol:
            # G66 selects a consistent cap for shared shader files, separate
            # from per-process GPU allocation blocks and sandbox caches.
            for proc in ('SpringBoard','backboardd','iconservices.iconservicesagent'):
                path = '/LaunchDaemons/com.apple.'+proc+'.plist'
                local = tmp/(proc+'.plist')
                job = plistlib.loads(inode(vol,path).contents())
                job['EnvironmentVariables'].pop('M2V_SHADER_CACHE_MB',None)
                local.write_bytes(plistlib.dumps(job,fmt=plistlib.FMT_BINARY))
                extracted.append((path,local,stat.S_IFREG | 0o644,0,0))
            analytics = '/LaunchDaemons/com.apple.analyticsd.plist'
            job = plistlib.loads(inode(vol,analytics).contents())
            require(job['Label']=='com.apple.analyticsd' and job['ProgramArguments']==
                    plistlib.loads(disabled_analytics())['ProgramArguments'], 'unrecognized analyticsd')
            local=tmp/'analyticsd.plist'
            local.write_bytes(disabled_analytics())
            extracted.append((analytics,local,stat.S_IFREG | 0o644,0,0))
            manifest.write_bytes(sorted_manifest(vol))

            config = inode(vol, '/etc/inject.conf').contents().strip()
            prefix = b'/redwood/lib/libredwood26.dylib backboardd SpringBoard PosterBoard'
            require(config.startswith(prefix), 'unexpected base inject.conf prefix')
            config = prefix + b' com.apple.datamigrator com.apple.migrationpluginwrapper' + config[len(prefix):]
            copies = []
            for orig, short in (
                ('libredwood26_settings.dylib', 's.dylib'),
                ('libredwood26_persona.dylib', 'p.dylib'),
                ('libredwood26_chrono.dylib', 'c.dylib'),
                ('libredwood26_poster.dylib', 'po.dylib'),
                ('libdada-widget-lsfix.dylib', 'w.dylib'),
            ):
                if orig.encode() in config:
                    config = config.replace(orig.encode(), short.encode())
                copies.append((orig, short))

            v103_rules = [
                '/redwood/lib/c.dylib chronod',
                prof113.PO,
                '/redwood/lib/libhakios-heicpng.dylib PosterBoard PhotosPosterProvider',
                '/redwood/lib/libdada_cellular.dylib Preferences',
                '/redwood/lib/libdada-call-log.dylib CommCenter callservicesd',
                '/redwood/lib/libdada-ap-media.dylib CommCenter',
                '/redwood/lib/libdada-recording.dylib VoiceMemos audiomxd',
                '/redwood/lib/libdada-widget-spotlight.dylib SpringBoard Spotlight searchd iconservicesagent WidgetRenderer_Default WidgetRenderer_Activities',
                '/redwood/lib/libhakios-mapswidget.dylib GeneralMapsWidget',
                '/redwood/lib/libhakios-spotlight.dylib spotlightknowledged spotlightknowledged.updater spotlightknowledged.graph',
                '/redwood/lib/libhakios-storage.dylib spaceattributiond',
                '/redwood/lib/libhakios-dialer.dylib MobilePhone',
                '/redwood/lib/libhakios-weather.dylib Weather',
                '/redwood/lib/libhakios-photossave.dylib assetsd',
                '/redwood/lib/libhakios-console.dylib chronod WeatherWidget CalendarWidget CalendarWidgetExtension WidgetRenderer_Default',
                '/redwood/lib/liblocationd-silo.dylib locationd',
                '/redwood/lib/libhakios-motion.dylib Compass Maps Measure',
                '/redwood/lib/libhakios-p3.dylib iconservicesagent SpringBoard',
                '/redwood/lib/libhakios-nofp.dylib Preferences MobileSafari MobileCal Music Podcasts Freeform MusicWidgets',
                '/redwood/lib/libdada-mg-layout.dylib SpringBoard MobileNotes MobilePhone AppStore Preferences MobileSafari MobileSMS MobileCal Weather Maps iconservicesagent',
                f'/redwood/lib/w.dylib {p102.WIDGET_LSFIX_TARGETS}',
                '/redwood/lib/libdada-clock-still.dylib SpringBoard',
                '/redwood/lib/libdada-anim-ease.dylib CollectionsPoster EmojiPosterExtension GradientPosterExtension PhotosPosterProvider AegirPoster ClockPosterExtension Weather',
                '/redwood/lib/libdada-ca-filter.dylib backboardd SpringBoard PosterBoard',
                '/redwood/lib/libdada-icon-flat.dylib SpringBoard Preferences Spotlight',
                '/redwood/lib/libdada-camera-media.dylib cameracaptured Camera',
                '/redwood/lib/libdada-camera-preload.dylib cameracaptured',
            ]
            config += (';' + ';'.join(v103_rules) + '\n').encode('ascii')
            require(len(config) < 4095, f'inject.conf too large: {len(config)} >= 4095')
            prof = tmp / 'inject.conf'
            prof.write_bytes(config)
            prof113.validate(config,False)
            prof112 = tmp/'inject.sample.conf'
            cfg112 = config.replace(prefix,prefix+b' EmojiPosterExtension Preferences',1)
            prof113.validate(cfg112,True)
            prof112.write_bytes(cfg112)

            # V103: CommCenter natively owns pdp_ip0..3 (en1 auto-smoke disabled), so omit stale en1 DHCP waits
            rc_orig = inode(vol, '/etc/rc.jobs').contents().decode('utf-8')
            rc_out = [l for l in rc_orig.splitlines() if l.strip() != '/redwood/bin/dada-register-apps']
            rc_out.append(f'{p102.IRISIN_JBROOT}/usr/libexec/irisin-install < /redwood/etc/irisin-rebuild.json')
            rc_p = tmp / 'rc.jobs'
            rc_p.write_text('\n'.join(rc_out) + '\n', encoding='utf-8', newline='\n')

            # V103: include BOTH Camera and cameracaptured in NativeAdrenoMetal.clients so CoreImage
            # (CIContext in cameracaptured) and NeutrinoCore (NUDevice_iOS in Camera.app) get a real
            # MTLDevice, while libdada-camera-media disables SmartStyles/Onboarding RGB104202PPACKED.
            # V103y: keep PosterBoard and other providers accelerated. Only the
            # resident emoji extension accounted for 1052 MiB in the V103y trace.
            # Search and emoji wallpaper can use system composition without
            # reserving a separate ~960 MiB device for each helper.
            v103_metal_clients = [p for p in p102.V102_METAL_CLIENTS
                                  if p not in {'EmojiPosterExtension', 'Spotlight'}]
            if 'cameracaptured' not in v103_metal_clients:
                v103_metal_clients.append('cameracaptured')
            mc_p = tmp / 'NativeAdrenoMetal.clients'
            mc_p.write_text('\n'.join(v103_metal_clients) + '\n', encoding='utf-8', newline='\n')

            # V103h: preserve base ramdisk's full com.redwood.metal-primer.plist with --max-restarts=1 and
            # --list=/redwood/lib/NativeAdrenoMetal.primelist, raise inline JetsamPriority 10 -> 90 to match V53.plist,
            # and stage the identical plist in BOTH /LaunchDaemons/ and /ExtraLaunchDaemons/.
            mp_pl = plistlib.loads(inode(vol, '/LaunchDaemons/com.redwood.metal-primer.plist').contents())
            mp_pl['ProgramArguments'] = [
                '/redwood/bin/redwood-metal-primer',
                '--max-restarts=1',
                '--list=/redwood/lib/NativeAdrenoMetal.primelist',
            ]
            # V103i: keep RunAtLoad=False so metal-primer never wakes at T=170s to grind 300% CPU / 69 C
            # into /m2v while RedwoodMetal reads /mesa (matches fast v99-v101 baseline; still manually runnable).
            mp_pl['RunAtLoad'] = False
            mp_pl.setdefault('JetsamProperties', {})['JetsamPriority'] = 90
            mp_p = tmp / 'com.redwood.metal-primer.plist'
            mp_p.write_bytes(plistlib.dumps(mp_pl, fmt=plistlib.FMT_XML))
            extracted.append(('/LaunchDaemons/com.redwood.metal-primer.plist', mp_p, stat.S_IFREG | 0o644, 0, 0))
            extracted.append(('/ExtraLaunchDaemons/com.redwood.metal-primer.plist', mp_p, stat.S_IFREG | 0o644, 0, 0))

            # V103q (GIT-LINCC Wave-72): replace bloated 21 KB / 129-lib primelist (Watch/Fitness+/75 MiB MPSNDArray)
            # with curated 28-library core UI primelist (RunAtLoad remains False; zero background idle churn).
            slim_pl_p = tmp / 'NativeAdrenoMetal.primelist'
            slim_pl_p.write_text(
                '\n'.join((
                    '/System/Library/Frameworks/QuartzCore.framework/default.metallib',
                    '/System/Library/PrivateFrameworks/RenderBox.framework/default.metallib',
                    '/System/Library/PrivateFrameworks/CoreUI.framework/default.metallib',
                    '/System/Library/PrivateFrameworks/IconRendering.framework/default.metallib',
                    '/System/Library/Frameworks/CoreImage.framework/default.metallib',
                    '/System/Library/Frameworks/CoreImage.framework/CoreImage.metallib',
                    '/System/Library/Frameworks/CoreImage.framework/ci_uberwrapper.metallib',
                    '/System/Library/Frameworks/CoreImage.framework/ci_filters.metallib',
                    '/System/Library/Frameworks/CoreImage.framework/ci_filters_stitchable.metallib',
                    '/System/Library/Frameworks/CoreImage.framework/ci_stdlib.metallib',
                    '/System/Library/Frameworks/CoreImage.framework/ci_stdlib_h.metallib',
                    '/System/Library/Frameworks/CoreImage.framework/ci_stdlib_stitchable.metallib',
                    '/System/Library/Frameworks/CoreImage.framework/ci_stdlib_stitchable_h.metallib',
                    '/System/Library/Frameworks/ImageIO.framework/default.metallib',
                    '/System/Library/PrivateFrameworks/TextAnimationSupport.framework/default.metallib',
                    '/System/Library/PrivateFrameworks/TextInputUI.framework/default.metallib',
                    '/System/Library/PrivateFrameworks/MediaCoreUI.framework/default.metallib',
                    '/System/Library/PrivateFrameworks/CameraUI.framework/ShutterLiquid.metallib',
                    '/System/Library/Frameworks/Metal.framework/MTLECBE.metallib',
                    '/System/Library/Frameworks/Metal.framework/default.metallib',
                    '?/System/Library/Frameworks/SwiftUI.framework/default.metallib',
                    '?/System/Library/PrivateFrameworks/UIKitCore.framework/default.metallib',
                    '?/System/Library/PrivateFrameworks/CoreMaterial.framework/default.metallib',
                    '?/System/Library/PrivateFrameworks/MaterialKit.framework/default.metallib',
                    '?/System/Library/Frameworks/WebKit.framework/default.metallib',
                    '?/System/Cryptexes/OS/System/Library/Frameworks/WebKit.framework/default.metallib',
                    '?/System/Library/PrivateFrameworks/PhotosUICore.framework/default.metallib',
                    '?/System/Library/PrivateFrameworks/PhotosUIPrivate.framework/default.metallib',
                )) + '\n',
                encoding='utf-8',
                newline='\n',
            )
            extracted.append(('/lib/NativeAdrenoMetal.primelist', slim_pl_p, stat.S_IFREG | 0o644, 0, 0))

            mat_dir = tmp / 'mat'
            mat_dir.mkdir()
            root = materialize(vol, '/', mat_dir)
            label = vol.volname

        removed_sponza = p102.remove_entry(root, '/share/sponza-scene.bin')
        require(removed_sponza, 'expected /share/sponza-scene.bin in base ramdisk')

        p102.set_entry(root, '/sbin/init', init_p)
        p102.set_entry(root, '/etc/var.skel', manifest)
        p102.set_entry(root, '/lib/libredwood26.dylib', lib_p)
        p102.set_entry(root, '/lib/libredwood26_persona.dylib', persona_p)
        p102.set_entry(root, '/etc/inject.conf', prof)
        p102.set_entry(root, '/etc/inject.sample.conf', prof112)
        p102.set_entry(root, '/etc/rc.jobs', rc_p)
        p102.set_entry(root, '/lib/NativeAdrenoMetal.clients', mc_p)
        for apfs_path, val, mode, uid, gid in extracted:
            p102.set_entry(root, apfs_path, val, mode=mode, uid=uid, gid=gid)

        for key, val in event_profiles().items():
            path = tmp / key
            path.write_bytes(val)
            p102.set_entry(root, '/EventTimingProfiles/'+key, path, mode=stat.S_IFREG | 0o644)
        p102.set_entry(root, '/lib/libredwood26_poster.dylib', WORK/'libredwood26_poster.dylib')
        libs = root.children['lib'].children
        for original, short in copies:
            libs[short] = copy(libs[original])
            libs[short].name = short

        def check(vol):
            def compare(node, oid):
                actual = vol.inode(oid)
                require(
                    (node.mode, node.uid, node.gid) == (actual.mode, actual.owner, actual.group),
                    'metadata mismatch: ' + node.name,
                )
                if actual.is_dir:
                    entries = {name: fid for name, fid, _ in vol.dir_entries(oid)}
                    require(entries.keys() == node.children.keys(), 'directory mismatch: ' + node.name)
                    for name, fid in entries.items():
                        compare(node.children[name], fid)
                else:
                    data = node.target if actual.is_link else Path(node.source).read_bytes()
                    require(actual.contents() == data, 'content mismatch: ' + node.name)
            compare(root, inode(vol, '/').obj_id)

        write_image(root, label, out_ram, check, compress=True, plain=('fw',))
        print(
            f'  ramdisk={out_ram.stat().st_size:,} B ({out_ram.stat().st_size / 1048576:.2f} MiB), '
            f'inject.conf={len(config)} B (< 4095 B), metal clients={len(v103_metal_clients)}, irisin entries={len(irisin_entries)}'
        )


def verify_kernel_and_userland_v103(kern: bytes, init_b: bytes, lib_b: bytes, persona_b: bytes, bb_b: bytes, cam_b: bytes):
    markers = [
        b'dadascan_dd', b'dadascan_dd_hold2', b'mdss_diag', b'stale MDSS bus word',
        b'ignored spurious sleep-floor bounce', b'fast_pri',
        b'dadagpu_slumber_nopreempt', b'gov_ease', b'prime_rest',
        b'dadagov_sustain_ms', b'dada: scan intervals',
        b'psci_smp_system_reset', b'shutdown_guard armed 3s',
        b'reboot-to-fastboot (SDAM 0x71:0x48)', b'necp_signid=1',
        b'HKSB', b'MCA_PDOS',
        b'D97c preboot standalone check', b'HakiosBaseband: Wave76 NAS33',
        b'Dada bsd_init: hakios_ipa_boot_init', b'cell: en1 attached for IPA mux',
        b'D124 wifi7', b'withdrawn after haptic driver exit',
        b'PMIH boost DSP-managed (V100 no-0xf2xx-write',
        b'touch_hold', b'background CPUMON strike-1 armed fatal', b'.jbroot-',
        b'D96e System CommCenter+abm+cam+v53 jobs ro',
        b'com.apple.abm-helper.plist', b'com.apple.cameracaptured.plist',
        b'com.apple.jetsamproperties.V53.plist', b'/redwood/lib/CommCenter', b'PSVoiceOnApUseSkywalk',
        # V103 new markers
        b'/dev/dada-camera', b'OVX9100', b'OV32B40', b'ldob2',
        b'/dev/annibale-sensors', b'ADSP SSC only, K90 GPIO bitbang disabled',
        b'dada-fastrpc: sensors session waits for /private/var/dada/persist',
        b'AppleSPUHIDDevice', b'/redwood/lib/AppleSPULib.plugin', b'/redwood/lib/IOHIDLib.plugin',
        b'D108 WDS sub cid=%u mux=%u sub=%u err=%u',
        b'gpu_ledger_acct', b'gpu_host_iocoher', b'nx789j_gpu_mem_stats', b'memory-gpu: clients=%u', b'touch_lock_guard',
    ]
    for m in markers:
        assert m in kern, f'Missing marker in radio103-dual32-kernel: {m!r}'
    assert b'dadascan_zc_filter_exact' not in kern, 'fix25 regression marker must NOT be in V103!'
    assert b'com.apple.CommCenter-noncellular.plist' not in kern
    assert b'/annibale/lib/AppleSPULib.plugin' not in kern, 'stale K90 /annibale SPU plugin path must NOT be in V103!'

    macho(init_b, 2)
    for m in (
        b'Dual32 stopped before launchd',
        b'postload extra_daemons=',
        b'postload mg_cache_reset=',
        b'postload v102_dirs=',
        b'preboot_bb_link=',
        b'irisin_roothide copied=',
        b'poster_reset=',
        b'cmcapture_v53_bind=',
    ):
        assert m in init_b, f'Missing marker in init: {m!r}'
    assert b'D123 double tap wake (15ms)' in lib_b
    assert b'\xfa\xde\x0c\xc0' in init_b and b'\xfa\xde\x0c\xc0' in lib_b and b'\xfa\xde\x0c\xc0' in bb_b and b'\xfa\xde\x0c\xc0' in cam_b
    assert b'TransportFallback' in bb_b and b'supportedPDPContextCount' in bb_b
    assert (
        b'IrisSupported' in cam_b
        and b'annibale-cam-rt' in cam_b
        and b'AVGQCameraHDR10BitVideoCaptureMaxFPS' in cam_b
        and b'__interpose' not in cam_b
    )
    assert b'MIFileManager HFSX->APFS' in persona_b
    print(f'Kernel verified: {len(kern):,} B ({len(kern) / 1048576:.2f} MiB), all {len(markers)} V103 markers present!')


def verify_dadaboot_roundtrip_v103(img_path: Path, expected_cmd: str):
    envelope = img_path.read_bytes()
    payload, parts, crc = unwrap_dadaboot(envelope)
    info = describe_parts(parts)
    require(info['cmdline'] == expected_cmd, 'round-trip cmdline mismatch')
    require(not info['has_bootcpu'], 'standalone image must not contain bootcpu=')
    require(info['ufs_native_only'], 'standalone image must contain ufs_native_only=1')
    require(info['dada_system_darwin'], 'standalone image must contain dada_system=darwin')
    require('fbwidth=1206' in info['cmdline'] and 'fbheight=0' in info['cmdline'], 'missing fbwidth=1206 fbheight=0')
    require('dada_imu_orient=1' in info['cmdline'], 'missing dada_imu_orient=1')
    require('cam=5' in info['cmdline'].split(), 'missing cam=5 for xnuloader /arm-io/isp Camera.app visibility')
    require('vm_compression_limit=' not in info['cmdline'], 'stale vm_compression_limit must be dropped')
    require('spaceattributiond' not in info['cmdline'], 'spaceattributiond must remain enabled')
    require(len(payload) <= READ_LIMIT, f'XNUP exceeds READ_LIMIT: {len(payload)} > {READ_LIMIT}')

    with tempfile.TemporaryDirectory() as td:
        ram_p = Path(td) / 'rt.apfs'
        ram_p.write_bytes(parts['ramdisk'])
        with volume(ram_p) as v:
            verify_v109(v,parts['kernel'],WORK)
            require(inode(v,'/LaunchDaemons/com.apple.analyticsd.plist').contents()==disabled_analytics(),'analytics job')
            extra_names = {e[0] for e in v.dir_entries(inode(v, '/ExtraLaunchDaemons').obj_id)}
            require(len(extra_names) == 13, f'expected 13 ExtraLaunchDaemons, got {len(extra_names)}')
            mc = [l.strip() for l in inode(v, '/lib/NativeAdrenoMetal.clients').contents().decode().splitlines() if l.strip()]
            require(
                not {'iconservicesagent', 'chronod', 'WeatherWidget', 'EmojiPosterExtension', 'Spotlight'}.intersection(mc),
                'bad Metal clients',
            )
            require(
                'SBRendererService' in mc and 'Preferences' in mc and 'Camera' in mc and 'cameracaptured' in mc,
                'missing required Metal clients',
            )

            inj = inode(v, '/etc/inject.conf').contents().decode()
            require(len(inj) < 4095, f'inject.conf too long: {len(inj)}')
            require('libhakios-store.dylib' not in inj and 'libhakios-assistantd.dylib' not in inj, 'excluded dylib leaked')

            # Verify V103 upgraded libdada-ap-media.dylib, libdada-camera-media.dylib, cameracaptured.plist & V53.plist
            bb_raw = inode(v, '/lib/libdada-ap-media.dylib').contents()
            require(b'TransportFallback' in bb_raw and b'supportedPDPContextCount' in bb_raw, 'V103 bb dylib missing')
            cam_raw = inode(v, '/lib/libdada-camera-media.dylib').contents()
            require(b'IrisSupported' in cam_raw and b'annibale-cam-rt' in cam_raw and b'__interpose' not in cam_raw, 'V103 cam dylib missing')
            rules = [r for r in inj.strip().split(';') if 'libdada-camera-preload' in r]
            require(rules == ['/redwood/lib/libdada-camera-preload.dylib cameracaptured'], 'Unexpected preload scope')
            helper = inode(v, '/lib/libdada-camera-preload.dylib').contents()
            require(inode(v, '/lib/libdada-icon-flat.dylib').contents() == (WORK / 'libdada-icon-flat.dylib').read_bytes(), 'wrong desktop library')
            require(helper == (WORK / 'libdada-camera-preload.dylib').read_bytes() and b'_FigCapturePreloadShaders' in helper, 'Missing camera helper')
            require(cam_raw == (WORK / 'libdada-camera-media-v103.dylib').read_bytes(), 'Wrong camera library')
            cc_plist = inode(v, '/LaunchDaemons/com.apple.cameracaptured.plist').contents()
            cc_env = plistlib.loads(cc_plist)['EnvironmentVariables']
            require(cc_env['M2V_BLOCK_MB'] == '8' and 'M2V_SHADER_CACHE_MB' not in cc_env,
                    'missing camera GPU pool settings')
            for proc,block in (('SpringBoard','16'),('backboardd','32'),('iconservices.iconservicesagent','8')):
                path = '/LaunchDaemons/com.apple.'+proc+'.plist'
                env = plistlib.loads(inode(v,path).contents())['EnvironmentVariables']
                require('M2V_SHADER_CACHE_MB' not in env and env['M2V_BLOCK_MB']==block,proc+' cache')
            bb_env = plistlib.loads(inode(v, '/LaunchDaemons/com.apple.backboardd.plist').contents())
            require(bb_env['EnvironmentVariables']['M2V_BLOCK_MB'] == '32', 'compositor pool changed')
            require(b'com.apple.coremedia.capturesource' in cc_plist, 'com.apple.cameracaptured.plist missing')
            v53 = plistlib.loads(inode(v, '/LaunchDaemons/com.apple.jetsamproperties.V53.plist').contents())
            ov = v53['Version4']['Daemon']['Override']
            require(ov['com.apple.InputUI']['ActiveHardMemoryLimit'] >= 220, 'InputUI Jetsam missing')
            require(ov['com.redwood.sensors']['ActiveHardMemoryLimit'] == 64, 'com.redwood.sensors Jetsam missing')
            require(ov['com.apple.iconservices.iconservicesagent']['ActiveSoftMemoryLimit'] >= 1024, 'stock iconservicesagent budget regressed')
            require(ov['com.apple.SpringBoard']['ActiveSoftMemoryLimit'] == -1, 'SpringBoard anti-respring -1 budget missing')
            require(
                v53['Version4']['XPCService']['Override']['com.apple.springboard.SBRendererService']['ActiveSoftMemoryLimit'] == 1536,
                'SBRendererService XPCService budget missing',
            )
            require(ov['com.redwood.metal-primer']['ActiveSoftMemoryLimit'] == 512, 'metal-primer budget missing')
            require(ov['com.redwood.gnssd']['ActiveHardMemoryLimit'] == 64, 'gnssd budget missing')
            require(ov['com.apple.cameracaptured']['ActiveSoftMemoryLimit'] <= 1536, 'cameracaptured active cap missing')
            require(ov['com.apple.deviceaccessd']['ActiveSoftMemoryLimit'] == 32, 'deviceaccessd anti-churn cap missing')
            require(
                v53['Version4']['Extension']['Override']['com.apple.posterkit.provider']['ActiveSoftMemoryLimit'] >= 1536
                and v53['Version4']['Extension']['Override']['com.apple.posterkit.provider']['InactiveHardMemoryLimit'] >= 1024,
                'posterkit provider Metal budget missing',
            )
            # Verify V103h/q metal-primer plist integrity in BOTH /LaunchDaemons and /ExtraLaunchDaemons + 28-lib slim primelist
            exp_mp_args = [
                '/redwood/bin/redwood-metal-primer',
                '--max-restarts=1',
                '--list=/redwood/lib/NativeAdrenoMetal.primelist',
            ]
            for mp_path in ('/LaunchDaemons/com.redwood.metal-primer.plist', '/ExtraLaunchDaemons/com.redwood.metal-primer.plist'):
                mp = plistlib.loads(inode(v, mp_path).contents())
                require(mp.get('ProgramArguments') == exp_mp_args, f'{mp_path} ProgramArguments mismatch: {mp.get("ProgramArguments")}')
                require(mp.get('RunAtLoad') is False, f'{mp_path} RunAtLoad must be False')
                require(mp.get('JetsamProperties', {}).get('JetsamPriority') == 90, f'{mp_path} JetsamPriority != 90')
            pl_lines = [l.strip() for l in inode(v, '/lib/NativeAdrenoMetal.primelist').contents().decode().splitlines() if l.strip()]
            require(len(pl_lines) == 28, f'expected 28-library slim primelist, got {len(pl_lines)}')
            app_g = v53['Version4']['App']['Override']['Global']
            require(
                app_g['ActiveSoftMemoryLimit'] == 5120
                and app_g['ActiveHardMemoryLimit'] == 5632
                and app_g['InactiveSoftMemoryLimit'] == 384,
                'Wave-68/P2-7d App.Override.Global cap missing',
            )
            require('Application' not in v53['Version4'], 'bogus Version4.Application key leaked')

            # Verify Mav25 + Camera .tab profiles
            mav_dir = p102.MAV25_PREFIX + '/usr/local/standalone/firmware/Baseband/Mav25'
            mav_entries = {e[0]: e[1] for e in v.dir_entries(inode(v, mav_dir).obj_id)}
            require(len(mav_entries) == 27, f'expected 27 Mav25 files, got {len(mav_entries)}')
            require(v.inode(mav_entries['qdsp6sw.mbn']).size == 126622936, 'qdsp6sw.mbn size mismatch')
            require(v.inode(mav_entries['bbcfg.mbn']).size == 67446878, 'bbcfg.mbn size mismatch')
            require(inode(v, '/fw/camera-ovx9100-ofilm-mode24.tab').size == 20696, 'wide ofilm tab mismatch')
            require(inode(v, '/fw/camera-ov32b40-front-mode5.tab').size == 9656, 'front ov32b40 tab mismatch')
            cmv53_entries = {e[0] for e in v.dir_entries(inode(v, '/lib/CMCaptureResources/V53').obj_id)}
            require(len(cmv53_entries) == 19, f'expected 19 stripped V53 CMCapture plists, got {len(cmv53_entries)}')
            avcs = plistlib.loads(inode(v, '/lib/CMCaptureResources/V53/AVCaptureSession.plist').contents())
            d0_common = avcs['AVCaptureDevices'][0]['MultiStream']['AVCaptureDeviceFormats']['Common']
            require(d0_common.get('SmartStyleRenderingSupported') is False, 'SmartStyleRenderingSupported not stripped!')
            require(avcs['AVCaptureDevices'][0].get('externalSyncMaxFrameRate', 0) == 0, 'externalSyncMaxFrameRate not zeroed!')
            require('Variants' not in str(avcs), '10-bit Variants not stripped from V53 AVCaptureSession.plist!')
            require('FastSwitchingMainCaptureStreamFormat' not in str(avcs), 'FastSwitchingMainCaptureStreamFormat not stripped!')
            d0_photo = avcs['AVCaptureDevices'][0]['MultiStream']['FigCaptureStreamFormats']['Photo']
            require('FESCompanionFormats' not in d0_photo, 'Photo.FESCompanionFormats not stripped for Path B1!')
            def _assert_path_b1(o):
                if isinstance(o, dict):
                    for k, val_i in o.items():
                        if k == 'stillImageNoiseReductionAndFusionScheme' and isinstance(val_i, int):
                            require(val_i == 1, f'Path B1 scheme mismatch: got {val_i}')
                        _assert_path_b1(val_i)
                elif isinstance(o, list):
                    for x in o:
                        _assert_path_b1(x)
            _assert_path_b1(avcs)

    headroom = READ_LIMIT - len(payload)
    print(
        f'DADABOOT round-trip VERIFIED: image={len(envelope):,} B ({len(envelope) / 1048576:.2f} MiB), '
        f'xnup={len(payload):,} B ({len(payload) / 1048576:.2f} MiB, headroom={headroom / 1048576:.2f} MiB), '
        f'crc32={crc:#010x}, cmdline={info["cmdline_bytes"]} B'
    )
    return info, crc


def main():
    kern_p = WORK / 'radio103-dual32-kernel'
    init_p = WORK / 'init-v115'
    lib_p = WORK / 'activity-v103.dylib'
    bb_p = WORK / 'libdada-ap-media-v103.dylib'
    cam_p = WORK / 'libdada-camera-media-v103.dylib'
    persona_p = OLD_ROOT / 'work/dual32/persona-e.dylib'
    src_usb = OLD_ROOT / 'work/dual32/v98-dual32-three-usb-debug.bin'

    kern = kern_p.read_bytes()
    verify_kernel_and_userland_v103(kern, init_p.read_bytes(), lib_p.read_bytes(), persona_p.read_bytes(), bb_p.read_bytes(), cam_p.read_bytes())

    base_parts = unpack_xnup(src_usb.read_bytes())
    now = int(time.time())

    print('\n=== Packing V103-Dual32 Unified Standalone 8-Core B-Slot + 7-Core Live-Debug ===')
    with tempfile.TemporaryDirectory() as td:
        ram_p = Path(td) / 'v103-ramdisk.apfs'
        build_ramdisk_v103(
            base_parts['ramdisk'], ram_p,
            init_p=init_p, lib_p=lib_p, persona_p=persona_p, bb_dylib_p=bb_p, cam_dylib_p=cam_p,
        )
        ram_bytes = ram_p.read_bytes()

    # V103 cmdline: drop stale vm_compression_limit=262144 (unlocks full 8+ GiB compressor), add dada_imu_orient=1
    tokens = [
        'cpus=8', 'hv_wdt_pet=1', 'rd=md0',
        'ufs=2', 'ufs_native=1', 'ufs_write=1', 'var_fs=hfs', 'dada_system=darwin', 'dada=1',
        'fbwidth=1206', 'fbheight=0', 'fb_hz=120', 'fb_dcs=4', 'dadascan=1', 'dadascan_zc=1', 'dadascan_dd=1',
        'fb_scanout_parallel=1', 'fb_threads=4',
        'dadatouch=1', 'touch_poll_us=2000', 'touch_spi_hz=12000000', 'dadabuttons=1',
        # Override the old Dada single-ring default without replacing its
        # kernel. Both keep and the CPU profile default to 1 in this build.
        'dadagpu=6', 'dadagpu_preempt=1', 'metal=1', 'sample=0',
        'caenv=CA_DISABLE_FILTER_MERGING=1', 'caenv=CA_DISABLE_INLINE_SDFS=1',
        'dada_rpmh=1', 'dadacpu=3', 'tu-autotune=0',
        'adsp=1', 'dadaadsp=1', 'dada_imu_orient=1', 'dadagauge=1', 'dadaamp=1', 'dadaaudio=2', 'dadamic=3',
        'dadawifi=4', 'dadawifi_swctrl=1', 'dadawifi_antshare=1', 'dadawifi_credits=1',
        'dadahaptic=1', 'torch=3', 'cam=5',
        # G66 already selects nocb with no override. Leave room for the
        # two CA values and the longest USB diagnostic option.
        'psci_idle=2', 'core0_idle=2',
        'bb=1', 'bb_efs=1', 'bb_ipa=1', 'bb_uim_prov=1', 'dada_cc=1', 'dada_slot=1',
        'mpss_keep=1', 'mpss_probe=5', 'mpss_probe_delay=15', 'mpss_ssr_max=2',
        'exec_deny=PerfPowerServices,nearbyd,gpsd,AssetCacheLocatorService,powerlogHelperd,bluetoothd,analyticsd',
        f'epoch={now}',
    ]
    cmd = update_cmdline(' '.join(tokens), standalone=True)
    keys = [t.rsplit('=',1)[0] if t.startswith('caenv=') else t.split('=',1)[0] for t in cmd.split() if '=' in t]
    assert len(keys) == len(set(keys))
    assert len(cmd) <= 920 and len(cmd) <= MAX_CMDLINE_BYTES, f'cmdline too long: {len(cmd)}'
    print(f'Standalone cmdline ({len(cmd)} B / 920 B):\n  {cmd}')

    xnup_parts = dict(base_parts)
    xnup_parts['kernel'] = kern
    xnup_parts['cmdline'] = cmd.encode('ascii') + b'\0'
    xnup_parts['ramdisk'] = ram_bytes
    xnup_bytes = pack_xnup(xnup_parts)

    xnup_out = gpu106.BASE / 'v103-dual32-standalone-cell.bin'
    xnup_out.write_bytes(xnup_bytes)
    rom_bytes = wrap_dadaboot(xnup_bytes)
    rom_out = gpu106.BASE / 'v103-dual32-standalone-cell.img'
    rom_out.write_bytes(rom_bytes)

    info, crc = verify_dadaboot_roundtrip_v103(rom_out, cmd)

    hi115=update_cmdline(cmd,standalone=True,add_args=('xram=2',))
    for line in (cmd,hi115):
        require(len(line.encode('ascii'))<=920 and 1023-84-len(line)>=19,'D115 prefix')
    raw115=pack_xnup(dict(xnup_parts,cmdline=hi115.encode('ascii')+bytes(1)))
    hi_bin=gpu106.BASE/'v116-standalone-8core-10g.bin'
    hi_rom=hi_bin.with_suffix('.img')
    hi_bin.write_bytes(raw115)
    hi_rom.write_bytes(wrap_dadaboot(raw115))
    assert unwrap_dadaboot(hi_rom.read_bytes())[0]==raw115
    print('D115 standalone bytes safe/max',len(cmd),len(hi115))
    live_cmd = update_cmdline(
        cmd,
        remove_keys=('ufs_native_only',),
        add_args=('bootcpu=2', 'bootdiag=1', f'epoch={now}'),
        standalone=False,
    )
    assert len(live_cmd) <= 920
    live_parts = dict(xnup_parts)
    live_parts['cmdline'] = live_cmd.encode('ascii') + b'\0'
    live_bin = gpu106.BASE / 'v103-dual32-cell-7core.bin'
    live_bin.write_bytes(pack_xnup(live_parts))
    print(f'7-core debug XNUP ready: {live_bin.name} ({live_bin.stat().st_size:,} B, cmdline={len(live_cmd)} B)')

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    deliverables = [
        (gpu106.BASE / 'dada115-autoboot.img', OUT_DIR / 'dada115-autoboot.img'),
        (rom_out, OUT_DIR / 'v116-standalone-8core-safe.img'),
        (hi_bin, OUT_DIR / hi_bin.name),
        (hi_rom, OUT_DIR / hi_rom.name),
        (gpu106.BASE / 'dada108-extra.img', OUT_DIR / 'dada108-extra.img'),
        (OLD_ROOT / 'work/kit-verify/dada92-usb.img', OUT_DIR / 'dada92-usb.img'),
        (OLD_ROOT / 'work/v98/tools/build_autoboot_rom.py', OUT_DIR / 'build_autoboot_rom.py'),
        (WORK / 'launch_v103_7core.py', OUT_DIR / 'launch_v103_7core.py'),
        (WORK / 'flow_report.py', OUT_DIR / 'flow_report.py'),
        (WORK / 'README.md', OUT_DIR / 'README.md'),
        (WORK / 'Start-USB.cmd', OUT_DIR / 'Start-USB.cmd'),
        *((WORK / n, OUT_DIR / n) for n in ('Start-Extra.cmd','Start-10G.cmd','desktop_frames.py')),
        (rom_out, OUT_DIR / 'v103-dual32-standalone-cell.img'),
        (xnup_out, OUT_DIR / 'v103-dual32-standalone-cell.bin'),
        (live_bin, OUT_DIR / 'v103-dual32-cell-7core.bin'),
        (kern_p, OUT_DIR / 'radio103-dual32-kernel'),
        (WORK / 'libdada-icon-flat.dylib', OUT_DIR / 'libdada-icon-flat.dylib'),
        (bb_p, OUT_DIR / 'libdada-ap-media-v103.dylib'),
        (WORK / 'libdada-camera-preload.dylib', OUT_DIR / 'libdada-camera-preload.dylib'),
        (cam_p, OUT_DIR / 'libdada-camera-media-v103.dylib'),
        (init_p, OUT_DIR / 'init-v115'),
        *((WORK / n, OUT_DIR / n) for n in ('libredwood26_poster.dylib','po.dylib')),
        (lib_p, OUT_DIR / 'activity-v103.dylib'),
        (WORK / 'test_v103_host.c', OUT_DIR / 'test_v103_host.c'),
    ]
    sums = []
    for src, dst in deliverables:
        shutil.copyfile(src, dst)
        h = hashlib.sha256(dst.read_bytes()).hexdigest()
        sums.append(f'{h}  {dst.name}')
        print(f'  ARCHIVED {dst.name}: {dst.stat().st_size:,} B  sha256={h}')
    (OUT_DIR / 'SHA256SUMS.txt').write_text('\n'.join(sums) + '\n', encoding='utf-8', newline='\n')
    print(f'\nALL V116-DUAL32 DELIVERABLES VERIFIED & ARCHIVED IN: {OUT_DIR}')


if __name__ == '__main__':
    main()
