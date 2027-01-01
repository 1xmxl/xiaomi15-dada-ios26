"""Build V103-Dual32 kernel inputs (74 compiled units + ios26-ath12k-wifi7.o):
  - All V102 verified units (Dual32 + en3f cellular/audio21/Wi-Fi7 + RedMagic W24/W25/W56/VM
    + CTR_EL0.DIC=1 + FEAT_SSBS2 + K90 RootHide AMFI & AKS -501 + Pandora Haptics & Touch
    + V101 jobs.h/abm-helper + 460 PPI + 6 V98_FINAL audit units; NO fix25 regression)
  - V103 Dual-SIM Calls & SMS root-cause fixes:
      1. hakios_bb_qmux.c + dada_ap_wds.h + hakios_nx789j_modem.c + hakios_ipa_v55.c:
         - Unblock Dual-SIM pdp_ip3 (mux=4, SIM 0 IMS) by removing hardcoded mux==4U ban & disabling
           en1 auto-smoke under dada_cc=1 (fixes D106 bind valid=0 -> pdp=3 error=64 -> blockcscall!)
         - Preserve host WDS 0x00AF (BIND_SUBSCRIPTION) 1=PRIMARY / 2=SECONDARY instead of forcing 1
         - Allow VoLTE 0x00B1/0x00E5 forwarding & IPA zero-batch/wake priority on BOTH mux=2 & mux=4
         - Wave-56 idempotent WDS STOP_NET (0x1A/0x09) & locked IPA congestion latch reset
      2. bsd/netinet6/esp_core.c: recompiled from V98_FINAL with minicrypto 3DES/DES NULL panic guard
  - V103 Settings (Preferences) & Daily-Use stability fixes:
      3. bsd/dev/redwood_apple80211.c + redwood_sta.c (0 struct ABI change with prebuilt ath12k):
         - Wave-56 23G90 SCAN_TYPE_CACHED async scan deadlock fix (eliminates 30s wifid/Preferences stall)
         - POWER=0 stale BSS clear, skip_air preservation, K90 terminal join error stop
      4. iokit/Kernel/MiniIOMobileFramebuffer.cpp: fix32 fScanHold2 (3-stage surface retirement,
         eliminates fast-swipe lower-half flash) + K90 9f09817 signed drawLayer clip guard
      5. osfmk/arm64/loader_return.c: fix37 bounds-safe release-ordered USB log ring + quiesce hooks
  - V103 Sensors (/dev/annibale-sensors) + ADSP FastRPC + AnnibaleSPU:
      6. redwood_sensors.c + dada_adsp_fastrpc.c + AnnibaleSPU.cpp + IORegistryEntry.h/.cpp:
         - Real /dev/annibale-sensors (ADSP SSC QMI @ 25 Hz, K90 GPIO I2C disabled)
         - FastRPC sensorspd/apps_std listener (/redwood/sensors/ + /private/var/dada/persist/)
         - Disjoint [80..96 MiB) lowdma window (above 80M Wi-Fi, below 96M MPSS), cb=2 protected
         - Mandatory fix40 shutdown SMMU quiesce guard (zero shutdown external abort)
         - Non-virtual IORegistryEntry::setRegistryEntryID (zero vtable / struct ABI change)
  - V103 Performance upgrades:
      7. APFS O(N) hash-cookie readdir + VNODE_READDIR_EXTENDED (K90 70be165)
      8. SM8750 UFS 4.0 native 31-slot 1 MiB UPL + 16-slot write fairness cap + 1ms poller sleep (Wave-61)
  - V103 Xiaomi 15 Camera M2 (/dev/dada-camera):
      9. Rear Wide OVX9100 (ldob2=3304mV) + Front OV32B40 (ldom1=1104mV) via dada_camera_m2_fix35.py
         + mandatory fix41 annibale_rpmh.h fix (NEVER votes 0 on shared mmcx/mxc/MM0/MM1 display rails!)
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

OLD_ROOT = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-27\codex-threads-01a2b65e-40bf-7a72-affa')
REPO = OLD_ROOT / 'work/v98'
REF = REPO / 'versions/dada-port97i'
V98_FINAL = OLD_ROOT / 'work/v98-final'
EN3F_KERN = REPO / 'current/en3f-audio21/kernel'
HANDOFF_REV = OLD_ROOT / 'work/handoff-review'
HANDOFF = Path(r'E:\qq\dada_ios_handoff_20261228.zip\dada_ios_handoff_20261228\handoff-20261228')
HANDOFF_V97I = HANDOFF / 'scripts/v97i-dsu-fixed'
CACHE = Path(r'F:\dada-port96f\base')
CLANG = r'C:\Program Files\LLVM\bin\clang.exe'
OBJ_REL = 'ios26-build/xnu-v64/obj/DEVELOPMENT_ARM64_BCM2837'

CUR = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-29\read-thread-01a2b75e-5ecc-73f1-80ce')
V100 = CUR / 'work/v100'
V101 = CUR / 'work/v101'
V102 = CUR / 'work/v102'
AUD = V100 / 'audit'
WORK = Path(__file__).resolve().parent
WORK.mkdir(parents=True, exist_ok=True)

# Point dada_camera_m2_fix35 at our checked-out K90 repos BEFORE importing it
os.environ['DADA_K90_KERNEL'] = str(CUR / 'work/v103/repos/k90-kern-port')
os.environ['DADA_K90_USERLAND'] = str(CUR / 'work/v103/repos/k90-user-port')

sys.path.insert(0, str(OLD_ROOT / 'work/v98/tools'))
sys.path.insert(0, str(OLD_ROOT / 'work/v98/base-dada/userland/tools/apfs'))
sys.path.insert(0, str(CUR / 'work'))
sys.path.insert(0, str(V100))
sys.path.insert(0, str(V101))
sys.path.insert(0, str(V102))
sys.path.insert(0, str(WORK))
sys.path.insert(0, str(HANDOFF_V97I))

import build_v99c as v99c  # noqa: E402
import build_v99d as v99d  # noqa: E402
import build_v100 as v100  # noqa: E402
import build_v101 as v101  # noqa: E402
import build_v102 as v102  # noqa: E402
import plistlib
import dada_camera_m2_fix35 as cam_m2  # noqa: E402
import pack_v103 as pk103  # noqa: E402
import v103_patches as p103  # noqa: E402
import v103_sensors_stage as ss103  # noqa: E402
from dada_apfs import inode as apfs_inode, volume as apfs_volume  # noqa: E402

r1 = v99c.r1

V103_SYSTEM_JOBS = (
    ('com.apple.CommCenter.plist', 0),
    ('com.apple.CommCenterMobileHelper.plist', 0),
    ('com.apple.CommCenterRootHelper.plist', 0),
    ('com.apple.abm-helper.plist', 0),
    ('com.apple.cameracaptured.plist', 0),
    ('com.apple.jetsamproperties.V53.plist', 1),
)


def generate_v103_jobs_h() -> str:
    """Generate bsd/miscfs/apfs/jobs.h for Dual32: CommCenter+abm+cameracaptured (if absent) + Wave-68/P2-7d V53 Jetsam override."""
    blobs = []
    with apfs_volume(pk103.HANDOFF_RAM) as hf:
        for name, override in V103_SYSTEM_JOBS:
            raw = apfs_inode(hf, f'/LaunchDaemons/{name}').contents()
            if name == 'com.apple.cameracaptured.plist':
                raw = pk103.camera_launch_job(raw)
            if name == 'com.apple.jetsamproperties.V53.plist':
                raw = pk103.tune_v53_jetsam_plist(raw)
                pl = plistlib.loads(raw)
                assert pl['Version4']['App']['Override']['Global']['ActiveSoftMemoryLimit'] == 5120
                assert pl['Version4']['Daemon']['Override']['com.apple.SpringBoard']['ActiveSoftMemoryLimit'] == -1
                assert pl['Version4']['XPCService']['Override']['com.apple.springboard.SBRendererService']['ActiveSoftMemoryLimit'] == 1536
                assert pl['Version4']['Extension']['Override']['com.apple.posterkit.provider']['InactiveHardMemoryLimit'] >= 1024
                assert pl['Version4']['Daemon']['Override']['com.apple.cameracaptured']['ActiveSoftMemoryLimit'] <= 1536
                assert 'com.redwood.sensors' in pl['Version4']['Daemon']['Override']
            else:
                pl = plistlib.loads(raw)
                if name == 'com.apple.CommCenter.plist':
                    assert pl.get('ProgramArguments') == ['/redwood/lib/CommCenter']
                    assert pl.get('EnvironmentVariables', {}).get('FEATUREFLAGS_DISABLED') == 'ipTelephony/PSVoiceOnApUseSkywalk'
                    assert len(pl.get('MachServices', {})) == 16
                elif name == 'com.apple.abm-helper.plist':
                    assert pl.get('Program') == '/System/Library/PrivateFrameworks/ABMHelper.framework/Support/abm-helper'
                elif name == 'com.apple.cameracaptured.plist':
                    assert pl.get('ProgramArguments') == ['/usr/libexec/cameracaptured']
                    assert 'com.apple.coremedia.capturesource' in pl.get('MachServices', {})
            blobs.append((name, raw, override))
    blobs.append(('com.apple.analyticsd.plist', pk103.disabled_analytics(), 2))

    lines = [
        '/* V103-Dual32 verified 23G90 CommCenter+abm+cameracaptured + Wave-68/P2-7d V53 Jetsam jobs on System. */',
        '#define D96_CC_BASE (APFS_SYNTH_BASE + 0x100ULL)',
        f'#define D96_CC_COUNT {len(blobs)}U',
    ]
    for idx, (name, raw, override) in enumerate(blobs):
        lines.append(f'/* {name} ({len(raw)} bytes, override={override}) */')
        lines.append(f'static const uint8_t cc_blob_{idx}[] = {{')
        for off in range(0, len(raw), 24):
            lines.append('    ' + ','.join(str(b) for b in raw[off:off + 24]) + ',')
        lines.append('};')
    lines.append('static const struct d96_job {const char *name; const uint8_t *bytes; size_t size; uint8_t override;} cc_jobs[] = {')
    for idx, (name, _, override) in enumerate(blobs):
        lines.append(f'    {{"{name}",cc_blob_{idx},sizeof(cc_blob_{idx}),{override}}},')
    lines.append('};')
    lines.append('static inline const struct d96_job *')
    lines.append('cc_job(uint64_t id)')
    lines.append('{')
    lines.append('\treturn id >= D96_CC_BASE && id < D96_CC_BASE+D96_CC_COUNT ?')
    lines.append('\t    &cc_jobs[id-D96_CC_BASE] : NULL;')
    lines.append('}')
    return '\n'.join(lines) + '\n'


def make_link_script(expected_changes: int) -> str:
    return f'''"""Link V103-Dual32 kernel with V97i control hash check and deterministic double-link."""
from pathlib import Path
import hashlib
import os
import shlex
import subprocess

BASE_HASH = "192787a7a194cedb260460b6f531c817f2c9fb503b5dbe0a194a91d08f9038d4"
OLD_ROOT = "/mnt/ios26-build/xnu-v64/obj/DEVELOPMENT_ARM64_BCM2837/"


def link(name, objects, opts, ld):
    filelist = Path(name + ".list")
    filelist.write_text("".join(str(Path.cwd() / f) + "\\n" for f in objects))
    Path(name).mkdir()
    out = Path(name) / ("radio97i-kernel" if name == "control" else "radio103-dual32-kernel")
    subprocess.run([
        "/usr/bin/clang-21", "--driver-mode=g++", "-target", "arm64e-apple-ios26.0",
        "--ld-path=" + str(ld), "-w", *opts, f"-Wl,-filelist,{{filelist.resolve()}}",
        "ios26-firehose.a", "ios26-pthread.a", "-o", str(out),
    ], check=True)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(name, digest, flush=True)
    return digest


def main():
    os.environ["TMPDIR"] = str(Path.cwd())
    ld = Path(os.environ["LD64"]).resolve(strict=True)
    args = shlex.split(Path("flags").read_text().strip("\\n\\x00"))
    opts = [arg.replace(OLD_ROOT, str(Path.cwd()) + "/") for arg in args[1:]
            if not arg.startswith("-miphoneos-version-min=")]
    objects = Path("inputs").read_text().splitlines()
    changes = dict(row.split() for row in Path("replace").read_text().splitlines())
    assert len(objects) == 1146 and len(changes) == {expected_changes}, f"len={{len(objects)}} changes={{len(changes)}}"
    assert changes.keys() <= set(objects)
    if link("control", objects, opts, ld) != BASE_HASH:
        raise ValueError("V97i baseline mismatch")
    updated = [changes.get(key, key) for key in objects] + [
        "new/redwood_sensors.o",
        "new/dada_adsp_fastrpc.o",
        "new/AnnibaleSPU.cpo",
    ]
    h1 = link("v103", updated, opts, ld)
    h2 = link("v103-repeat", updated, opts, ld)
    binname = "radio103-dual32-kernel"
    if h1 != h2 or (Path("v103")/binname).read_bytes() != (Path("v103-repeat")/binname).read_bytes():
        raise ValueError("non-reproducible V115 kernel")
    print("V115_BYTE_IDENTICAL_OK", h1, flush=True)


if __name__ == "__main__":
    main()
'''


def main():
    ports = v99c.find_ports_dir()
    wifi7_obj = HANDOFF / 'artifacts/kernels/ios26-ath12k-wifi7.o'
    assert hashlib.sha256(wifi7_obj.read_bytes()).hexdigest() == 'c065a58b81f1c5da795bbd713cbba78a472e26f92957618dcd17816050f406e9'

    jobs_h_src = generate_v103_jobs_h()
    assym_s_src = v102.generate_assym_s()

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ov = tmp / 'src'
        ov.mkdir()

        # 1. Stage V98_FINAL base files (V102 + 3 V103 replacement units & headers)
        v98_files = [
            'bsd/dev/redwood_ufs.c',
            'bsd/dev/redwood_ufshc.c',
            'bsd/dev/redwood_ufshc.h',
            'bsd/dev/hakios_dada_dpu.c',
            'bsd/dev/hakios_dada_wifi.c',
            'bsd/dev/hakios_dada_gpu.c',
            'bsd/dev/hakios_dada_cpu.c',
            'bsd/dev/hakios_dada_touch.c',
            'bsd/dev/redwood_haptic.c',
            'bsd/dev/annibale_haptic_stream.inc',
            'bsd/dev/annibale_haptic_data.h',
            'bsd/dev/hakios_dada_camera.c',
            'bsd/dev/redwood_input.c',
            'bsd/dev/redwood_apple80211.c',
            'bsd/net/necp.c',
            'bsd/netinet6/esp_core.c',
            'bsd/kern/kern_xxx.c',
            'bsd/kern/kern_shutdown.c',
            'bsd/kern/kern_time.c',
            'bsd/kern/kern_ntptime.c',
            'bsd/kern/kern_exec.c',
            'bsd/kern/kern_minimac.c',
            'bsd/kern/kern_memorystatus.c',
            'bsd/kern/sys_work_interval.c',
            'bsd/kern/sys_persona.c',
            'bsd/kern/ubc_subr.c',
            'bsd/kern/kern_event.c',
            'bsd/skywalk/nexus/nexus_traffic_rule_inet.c',
            'bsd/skywalk/nexus/nexus_traffic_rule_eth.c',
            'bsd/sys/work_interval.h',
            'bsd/sys/persona.h',
            'bsd/miscfs/bindfs/bind_vnops.c',
            'bsd/miscfs/apfs/apfs.h',
            'bsd/miscfs/apfs/apfs_vnops.c',
            'bsd/miscfs/apfs/apfs_lib.c',
            'bsd/miscfs/apfs/apfs_lib.h',
            'bsd/miscfs/apfs/apfs_write.c',
            'osfmk/kern/sched_prim.c',
            'osfmk/kern/sched_clutch.c',
            'osfmk/kern/thread_group.c',
            'osfmk/kern/thread_group.h',
            'osfmk/kern/work_interval.c',
            'osfmk/kern/work_interval.h',
            'osfmk/kern/machine.h',
            'osfmk/kern/thread.c',
            'osfmk/kern/task.c',
            'osfmk/arm/machine_routines_common.c',
            'osfmk/arm64/psci_smp.c',
            'osfmk/arm64/hakios_cpu_idle.c',
            'osfmk/arm64/machine_routines.c',
            'osfmk/arm64/loader_return.c',
            'osfmk/arm64/gic_v3_irq.c',
            'osfmk/arm64/loose_ends.c',
            'osfmk/arm64/caches_asm.s',
            'osfmk/arm64/start.s',
            'osfmk/arm64/cswitch.s',
            'osfmk/arm64/pcb.c',
            'osfmk/arm64/proc_reg.h',
            'pexpert/pexpert/arm64/BCM2837.h',
            'osfmk/vm/vm_apple_protect.c',
            'osfmk/vm/vm_object.c',
            'osfmk/vm/vm_shared_region.c',
            'osfmk/vm/vm_dyld_pager.c',
            'iokit/IOKit/IORegistryEntry.h',
            'iokit/Kernel/IORegistryEntry.cpp',
            'iokit/Kernel/RedwoodGPU.cpp',
            'iokit/Kernel/MiniIOSurface.h',
            'iokit/Kernel/MiniIOMobileFramebuffer.cpp',
            'iokit/Kernel/MiniFramebufferDCS.inc',
            'iokit/Kernel/MiniAppleARMBacklight.cpp',
            'iokit/Kernel/MiniIONetworkStack.cpp',
            'iokit/Kernel/IOPMrootDomain.cpp',
            'iokit/Kernel/MiniAppleKeyStore.cpp',
            'iokit/Kernel/DadaFrameIntervals.h',
        ]
        for rel in v98_files:
            dst = ov / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(V98_FINAL / rel, dst)

        # Stage isolated overlay headers + generated assym.s + V101 jobs.h
        shutil.copyfile(AUD / 'ch_sched_clutch_interactivity.h', ov / 'osfmk/kern/sched_clutch_interactivity.h')
        shutil.copyfile(AUD / 'pandora_haptic_feel.h', ov / 'bsd/dev/pandora_haptic_feel.h')
        shutil.copyfile(AUD / 'pandora_touch_hold.h', ov / 'bsd/dev/pandora_touch_hold.h')
        (ov / 'bsd/miscfs/apfs/jobs.h').write_text(jobs_h_src, encoding='utf-8', newline='\n')
        for adir in (ov, ov / 'osfmk', ov / 'osfmk/arm64'):
            (adir / 'assym.s').write_text(assym_s_src, encoding='utf-8', newline='\n')

        # 2. Stage en3f cellular + audio21 + OOM sources & headers (NO fix25 MiniIOSurface!)
        en3f_sources = [
            'bsd/dev/hakios_nx789j_modem.c',
            'bsd/dev/hakios_bb_qmux.c',
            'bsd/dev/hakios_ipa_v55.c',
            'bsd/dev/redwood_adsp.c',
            'bsd/dev/hakios_dada_gauge.c',
            'bsd/dev/redwood_net.c',
            'bsd/dev/redwood_torch.c',
            'bsd/dev/redwood_sta.c',
            'bsd/dev/hakios_dada_audio.c',
            'bsd/dev/redwood_audio.c',
            'bsd/dev/hakios_dada_amp.c',
            'bsd/kern/bsd_init.c',
            'bsd/miscfs/apfs/apfs_vfsops.c',
            'iokit/Kernel/HakiosBaseband.cpp',
            'iokit/Kernel/MiniIOSurface.cpp',
            'osfmk/arm/rtclock.c',
            'osfmk/vm/vm_compressor.c',
        ]
        for rel in en3f_sources:
            dst = ov / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(EN3F_KERN / rel, dst)

        en3f_headers = [
            'dada_ap_bridge.h', 'dada_ap_format.h', 'dada_ap_wds.h',
            'dada_audio_route.h', 'dada_call_log.h', 'dada_mca_charge.h', 'dada_wave76_nas.h',
        ]
        for hname in en3f_headers:
            text = (EN3F_KERN / hname).read_text(encoding='utf-8')
            if hname == 'dada_ap_wds.h':
                text = p103.patch_dada_wds_h_v103(text)
            for d in (ov, ov / 'bsd/dev', ov / 'bsd/kern', ov / 'iokit/Kernel'):
                (d / hname).write_text(text, encoding='utf-8', newline='\n')

        # 3. Stage audio21 host_clock header + V103 real /dev/annibale-sensors + FastRPC + AnnibaleSPU
        (ov / 'bsd/sys').mkdir(parents=True, exist_ok=True)
        ra_hdr = (V98_FINAL / 'bsd/sys/redwood_audio.h').read_text(encoding='utf-8')
        ra_patch = (
            '\nstruct redwood_host_clock_patch {\n'
            '\tuint64_t address;\n\tuint64_t expected;\n\tuint64_t replacement;\n'
            '\tuint32_t status;\n\tuint32_t reserved;\n};\n'
            '#define REDWOOD_AUDIO_PATCH_HOST_CLOCK _IOWR(\'r\', 4, struct redwood_host_clock_patch)\n'
        )
        ra_hdr = r1(ra_hdr, '#ifdef KERNEL', ra_patch + '\n#ifdef KERNEL', 'ra_hdr:host_clock')
        (ov / 'bsd/sys/redwood_audio.h').write_text(ra_hdr, encoding='utf-8', newline='\n')

        ss103.stage_sensors_headers_and_sources(ov)

        # 4. Stage Xiaomi 15 Camera M2 (/dev/dada-camera) + mandatory fix41 annibale_rpmh.h MMCX/MM0/MM1 fix + cb=2 guard!
        cam_work = tmp / 'v103-camera-src'
        cam_src_fn, _cam_lr_fn = cam_m2.prepare_kernel_sources(cam_work)
        p103.patch_camera_rpmh_fix41(cam_work / 'annibale_rpmh.h')
        p103.patch_camera_smmu_cb2_v103(cam_work / 'annibale_camera_smmu.inc')
        p103.patch_camera_exposure_dada_v103(cam_work / 'annibale_camera_exposure.inc')
        p103.patch_camera_bayer_dada_v103(cam_work / 'annibale_camera_profile.inc')
        p103.patch_camera_bobb2_dada_v103(cam_work / 'annibale_camera_hw.inc', cam_work / 'annibale_camera_clock.inc')
        p103.patch_camera_lens_dada_v103(cam_work / 'annibale_camera_clock.inc')
        p103.patch_camera_phy_dada_o3_v103(cam_work / 'annibale_camera_phy.inc')
        p103.patch_camera_lane_assign_dada_v103(cam_work / 'annibale_camera_native.inc')
        print('Staged Camera M2 (/dev/dada-camera) with fix41 MMCX/MM0/MM1 + bobb2=3296mV + RGGB/BGGR Bayer + 4x wide gain + cb=2 SMMU + O3 3.5Gsps PHY3 + 480MHz RX + 0x0210/0x3210', flush=True)

        # 5. Prepare subset git patches
        w25_subset = tmp / 'ch_w25_apfs_gic.patch'
        w25_subset.write_text(
            v100.extract_patch_subset(
                (AUD / 'ch_w25_smc_apfs_spi.patch').read_text(encoding='utf-8'),
                {'bsd/miscfs/apfs/apfs_lib.c', 'bsd/miscfs/apfs/apfs_write.c', 'osfmk/arm64/gic_v3_irq.c'},
            ),
            encoding='utf-8',
            newline='\n',
        )
        ssbs2_subset = tmp / 'nx_ssbs2_subset.patch'
        ssbs2_subset.write_text(
            v100.extract_patch_subset(
                (AUD / 'nx_arm64_ssbs_ccidx.patch').read_text(encoding='utf-8'),
                {'osfmk/arm64/proc_reg.h', 'osfmk/arm64/start.s', 'osfmk/arm64/pcb.c'},
            ),
            encoding='utf-8',
            newline='\n',
        )

        # Verify V98_FINAL already carries the V101 audit guards + esp_core 3DES NULL guard
        for rel, needle in [
            ('bsd/skywalk/nexus/nexus_traffic_rule_inet.c', 'if (NA(ifp) == NULL || NA(ifp)->nifna_netif == NULL)'),
            ('bsd/skywalk/nexus/nexus_traffic_rule_eth.c', 'if (NA(ifp) == NULL || NA(ifp)->nifna_netif == NULL)'),
            ('bsd/kern/ubc_subr.c', 'signed_monitor_obj = (tmp_blob.csb_csm_obj == NULL) ? NULL :'),
            ('bsd/kern/kern_event.c', 'm = total_size > MLEN ? m_getcl(wait, MT_DATA, 0) : m_get(wait, MT_DATA);'),
            ('osfmk/arm64/loose_ends.c', 'char bounce[256];'),
            ('osfmk/vm/vm_object.c', 'unsigned int preheat_min_bytes = (1024 * 64);'),
            ('osfmk/arm64/cswitch.s', 'S3_3_C4_C2_6'),
            ('osfmk/vm/vm_shared_region.c', 'use_ptr_auth ? task->jop_pid : ~0ULL'),
            ('osfmk/vm/vm_dyld_pager.c', 'current_task()->disable_user_jop'),
            ('bsd/netinet6/esp_core.c', 'g_crypto_funcs->cctdes_ecb_encrypt != NULL'),
        ]:
            assert needle in (ov / rel).read_text(encoding='utf-8'), f'Missing expected guard in {rel}: {needle}'

        # 6. Apply all git patches cleanly
        subprocess.run(['git', 'init', '-q'], cwd=ov, check=True)
        for patch_file in [
            REPO / 'current/v98/dual32.patch',
            HANDOFF_REV / 'v97i-mdss.patch',
            HANDOFF_REV / 'v97i-dcs.patch',
            HANDOFF_REV / 'v97i-backlight.patch',
            HANDOFF_REV / 'v97i-sched.patch',
            AUD / 'ch_w24_sched_wi.patch',
            w25_subset,
            AUD / 'nx_cpumon_bg.patch',
            AUD / 'nx_vm_decrypt.patch',
            ssbs2_subset,
        ]:
            print('Applying patch:', patch_file.name, flush=True)
            subprocess.run(['git', '-c', 'core.autocrlf=false', 'apply', str(patch_file)], cwd=ov, check=True)

        # 7. Apply K90 70be165 APFS O(N) hash-cookie readdir AFTER dual32 & W25 patches
        p103.stage_apfs_readdir_v103(ov)
        print('Applied K90 70be165 APFS O(N) hash-cookie readdir + VNODE_READDIR_EXTENDED', flush=True)

        # 8. Apply V103 transforms
        transforms = [
            ('pexpert/pexpert/arm64/BCM2837.h', v102.patch_bcm2837_ssbs2),
            ('osfmk/arm64/caches_asm.s', v102.patch_caches_asm_dic_v102),
            ('bsd/dev/redwood_ufshc.h', p103.patch_ufshc_h_v103),
            ('bsd/dev/redwood_ufs.c', p103.patch_ufs_v103),
            ('bsd/dev/redwood_ufshc.c', p103.patch_ufshc_v103),
            ('osfmk/arm64/gic_v3_irq.c', p103.patch_gic_irq_storm_v103),
            ('bsd/dev/hakios_dada_dpu.c', p103.patch_dpu_poll_v105),
            ('bsd/dev/hakios_dada_gpu.c', lambda s: p103.patch_gpu_cache_v103(v99c.patch_gpu_v99c(s))),
            ('bsd/dev/hakios_dada_cpu.c', lambda s: p103.patch_cpu_cam_streaming_v103(v99c.patch_cpu_v99c(s))),
            ('bsd/dev/hakios_dada_touch.c', lambda s: p103.camera_swipe(v100.patch_touch_v100(s))),
            ('bsd/dev/redwood_haptic.c', v100.patch_haptic_v100),
            ('bsd/dev/annibale_haptic_stream.inc', v100.patch_haptic_stream_v100),
            ('iokit/Kernel/MiniIONetworkStack.cpp', lambda s: v99c.dada_haptics.notifier_source(s, r1)),
            ('iokit/Kernel/MiniIOMobileFramebuffer.cpp', lambda s: p103.patch_fb_v103(v101.patch_fb_dpi_v101(s))),
            ('iokit/Kernel/MiniAppleARMBacklight.cpp', p103.patch_backlight_dark_v103),
            ('iokit/Kernel/RedwoodGPU.cpp', p103.patch_redwood_gpu_w67_v103),
            ('iokit/Kernel/MiniIOSurface.h', p103.patch_miniiosurface_h_v103),
            ('iokit/Kernel/MiniIOSurface.cpp', p103.patch_miniiosurface_cpp_v103),
            ('bsd/kern/kern_memorystatus.c', p103.patch_kern_memorystatus_w67_v103),
            ('osfmk/kern/task.c', p103.patch_task_corpse_w68_v103),
            ('osfmk/kern/sched_prim.c', p103.patch_sched_prim_v105),
            ('osfmk/arm64/hakios_cpu_idle.c', p103.patch_cpu_idle_w69_v103),
            ('iokit/IOKit/IORegistryEntry.h', ss103.patch_ioregistry_entry_h),
            ('iokit/Kernel/IORegistryEntry.cpp', ss103.patch_ioregistry_entry_cpp),
            ('osfmk/arm64/psci_smp.c', lambda s: p103.patch_cpu_start_v105(v99c.patch_psci_smp_v99c(s))),
            ('osfmk/arm64/machine_routines.c', v99c.patch_machine_routines_v99c),
            ('bsd/kern/kern_xxx.c', v99c.patch_kern_xxx_v99c),
            ('bsd/kern/kern_shutdown.c', v99c.patch_kern_shutdown_v99c),
            ('iokit/Kernel/IOPMrootDomain.cpp', v99c.patch_iopm_v99c),
            ('osfmk/arm64/loader_return.c', lambda s: p103.patch_loader_return_v103(v99c.patch_loader_return_v99c(s))),
            ('bsd/dev/redwood_adsp.c', lambda s: p103.patch_adsp_v103(v99d.patch_en3f_adsp_v99d(s))),
            ('bsd/dev/hakios_bb_qmux.c', p103.patch_qmux_v103),
            ('bsd/dev/hakios_nx789j_modem.c', p103.patch_modem_v103),
            ('bsd/dev/hakios_ipa_v55.c', lambda s: p103.patch_ipa_v103(v102.patch_ipa_v102(s))),
            ('bsd/dev/redwood_audio.c', p103.patch_audio_skip_legacy_cam_v103),
            ('bsd/dev/hakios_dada_camera.c', lambda s: p103.patch_camera_streaming_export_v103(cam_src_fn(s))),
            ('bsd/dev/hakios_dada_wifi.c', lambda s: p103.patch_fw_memory_v105(v99c.patch_wifi_v99c(s))),
            ('bsd/dev/redwood_apple80211.c', p103.patch_apple80211_v103),
            ('bsd/dev/redwood_sta.c', p103.patch_sta_v103),
            ('bsd/net/necp.c', v99c.patch_necp_v99c),
            ('bsd/dev/redwood_input.c', lambda s: p103.patch_input_w70_v103(v99c.patch_input_v99c(s))),
            ('iokit/Kernel/MiniAppleKeyStore.cpp', v100.patch_aks_v100),
            ('bsd/miscfs/bindfs/bind_vnops.c', v99c.patch_bind_vnops_v99c),
            ('bsd/miscfs/apfs/apfs.h', p103.patch_apfs_h_v103),
            ('bsd/miscfs/apfs/apfs_vnops.c', lambda s: p103.patch_apfs_vnops_override_v103(v99c.patch_apfs_vnops_v99c(s))),
            ('bsd/miscfs/apfs/apfs_vfsops.c', p103.patch_apfs_vfsops_v103),
            ('bsd/kern/bsd_init.c', p103.patch_bsd_init_v103),
            ('bsd/kern/kern_time.c', v99c.p_cj.patch_kern_time_source),
            ('bsd/kern/kern_ntptime.c', v99c.p_cj.patch_kern_ntptime_source),
            ('bsd/kern/kern_exec.c', v99c.patch_kern_exec_v99c),
            ('bsd/kern/kern_minimac.c', v100.patch_minimac_v100),
        ]
        for rel, fn in transforms:
            p = ov / rel
            p.write_text(fn(p.read_text(encoding='utf-8')), encoding='utf-8', newline='\n')
            print('Patched:', rel, flush=True)

        # Ensure Camera M2 never pulls in dead M1 markers and keeps fix41 MMCX protection
        assert 'fix41: preserve shared mmcx.lvl' in (cam_work / 'annibale_rpmh.h').read_text(encoding='utf-8')

        resource = subprocess.check_output([CLANG, '-print-resource-dir'], text=True).strip()

        def translate(value: str) -> str:
            value = re.sub(
                r'/home/[^/]+/dada/features-r3/kernel/support/xnu-deps',
                (REPO / 'base-dada/base/xnu-deps').as_posix(),
                value,
            )
            return (
                value.replace('/mnt/ios26-build/xnu-v64/src', V98_FINAL.as_posix())
                .replace('/mnt/', CACHE.as_posix() + '/')
                .replace('/usr/lib/llvm-21/lib/clang/21', Path(resource).as_posix())
            )

        compile_list = [
            ('bsd/dev/redwood_ufs.c', 'redwood_ufs.o', 'redwood_ufs.o'),
            ('bsd/dev/redwood_ufshc.c', 'redwood_ufshc.o', 'redwood_ufshc.o'),
            ('bsd/dev/hakios_dada_dpu.c', 'hakios_dada_dpu.o', 'hakios_dada_dpu.o'),
            ('bsd/dev/hakios_dada_wifi.c', 'hakios_dada_wifi.o', 'hakios_dada_wifi.o'),
            ('bsd/dev/hakios_dada_gpu.c', 'hakios_dada_gpu.o', 'hakios_dada_gpu.o'),
            ('bsd/dev/hakios_dada_cpu.c', 'hakios_dada_cpu.o', 'hakios_dada_cpu.o'),
            ('bsd/dev/hakios_cputop.c', 'hakios_cputop.o', 'hakios_cputop.o'),
            ('bsd/dev/hakios_dada_touch.c', 'hakios_dada_touch.o', 'hakios_dada_touch.o'),
            ('bsd/dev/redwood_haptic.c', 'redwood_haptic.o', 'redwood_haptic.o'),
            ('bsd/dev/redwood_sensors.c', 'redwood_sensors.o', 'hakios_dada_dpu.o'),
            ('bsd/dev/dada_adsp_fastrpc.c', 'dada_adsp_fastrpc.o', 'hakios_dada_dpu.o'),
            ('bsd/dev/hakios_dada_camera.c', 'hakios_dada_camera.o', 'hakios_dada_camera.o'),
            ('bsd/dev/redwood_input.c', 'redwood_input.o', 'redwood_input.o'),
            ('bsd/dev/redwood_apple80211.c', 'redwood_apple80211.o', 'redwood_apple80211.o'),
            ('bsd/net/necp.c', 'necp.o', 'necp.o'),
            ('bsd/netinet6/esp_core.c', 'esp_core.o', 'esp_core.o'),
            ('bsd/kern/kern_xxx.c', 'kern_xxx.o', 'kern_xxx.o'),
            ('bsd/kern/kern_shutdown.c', 'kern_shutdown.o', 'kern_shutdown.o'),
            ('bsd/kern/kern_time.c', 'kern_time.o', 'kern_time.o'),
            ('bsd/kern/kern_ntptime.c', 'kern_ntptime.o', 'kern_ntptime.o'),
            ('bsd/kern/kern_exec.c', 'kern_exec.o', 'kern_exec.o'),
            ('bsd/miscfs/bindfs/bind_vnops.c', 'bind_vnops.o', 'bind_vnops.o'),
            ('bsd/miscfs/apfs/apfs_vnops.c', 'apfs_vnops.o', 'apfs_vnops.o'),
            ('osfmk/kern/sched_prim.c', 'sched_prim.o', 'sched_prim.o'),
            ('osfmk/arm64/psci_smp.c', 'psci_smp.o', 'psci_smp.o'),
            ('osfmk/arm64/machine_routines.c', 'machine_routines.o', 'machine_routines.o'),
            ('osfmk/arm64/loader_return.c', 'loader_return.o', 'loader_return.o'),
            ('iokit/Kernel/MiniIOMobileFramebuffer.cpp', 'MiniIOMobileFramebuffer.cpo', 'MiniIOMobileFramebuffer.cpo'),
            ('iokit/Kernel/RedwoodGPU.cpp', 'RedwoodGPU.cpo', 'RedwoodGPU.cpo'),
            ('iokit/Kernel/MiniAppleARMBacklight.cpp', 'MiniAppleARMBacklight.cpo', 'MiniIOMobileFramebuffer.cpo'),
            ('iokit/Kernel/MiniIONetworkStack.cpp', 'MiniIONetworkStack.cpo', 'MiniIONetworkStack.cpo'),
            ('iokit/Kernel/IOPMrootDomain.cpp', 'IOPMrootDomain.cpo', 'IOPMrootDomain.cpo'),
            ('iokit/Kernel/MiniAppleKeyStore.cpp', 'MiniAppleKeyStore.cpo', 'MiniAppleKeyStore.cpo'),
            ('iokit/Kernel/IORegistryEntry.cpp', 'IORegistryEntry.cpo', 'IORegistryEntry.cpo'),
            ('iokit/Kernel/AnnibaleSPU.cpp', 'AnnibaleSPU.cpo', 'MiniIOMobileFramebuffer.cpo'),
            ('bsd/dev/hakios_nx789j_modem.c', 'hakios_nx789j_modem.o', 'hakios_dada_dpu.o'),
            ('bsd/dev/hakios_bb_qmux.c', 'hakios_bb_qmux.o', 'hakios_dada_dpu.o'),
            ('bsd/dev/hakios_ipa_v55.c', 'hakios_ipa_v55.o', 'hakios_dada_dpu.o'),
            ('bsd/dev/redwood_adsp.c', 'redwood_adsp.o', 'redwood_adsp.o'),
            ('bsd/dev/hakios_dada_gauge.c', 'hakios_dada_gauge.o', 'hakios_dada_gauge.o'),
            ('bsd/dev/redwood_net.c', 'redwood_net.o', 'redwood_net.o'),
            ('bsd/dev/redwood_torch.c', 'redwood_torch.o', 'redwood_torch.o'),
            ('bsd/dev/redwood_sta.c', 'redwood_sta.o', 'redwood_sta.o'),
            ('bsd/dev/hakios_dada_audio.c', 'hakios_dada_audio.o', 'hakios_dada_audio.o'),
            ('bsd/dev/redwood_audio.c', 'redwood_audio.o', 'redwood_audio.o'),
            ('bsd/dev/hakios_dada_amp.c', 'hakios_dada_amp.o', 'hakios_dada_amp.o'),
            ('bsd/kern/bsd_init.c', 'bsd_init.o', 'bsd_init.o'),
            ('bsd/miscfs/apfs/apfs_vfsops.c', 'apfs_vfsops.o', 'apfs_vfsops.o'),
            ('iokit/Kernel/HakiosBaseband.cpp', 'HakiosBaseband.cpo', 'MiniIOMobileFramebuffer.cpo'),
            ('iokit/Kernel/MiniIOSurface.cpp', 'MiniIOSurface.cpo', 'MiniIOSurface.cpo'),
            ('osfmk/arm/rtclock.c', 'rtclock.o', 'rtclock.o'),
            ('osfmk/vm/vm_compressor.c', 'vm_compressor.o', 'vm_compressor.o'),
            ('bsd/kern/kern_minimac.c', 'kern_minimac.o', 'kern_minimac.o'),
            ('bsd/kern/kern_memorystatus.c', 'kern_memorystatus.o', 'kern_memorystatus.o'),
            ('osfmk/kern/sched_clutch.c', 'sched_clutch.o', 'sched_clutch.o'),
            ('osfmk/kern/thread_group.c', 'thread_group.o', 'thread_group.o'),
            ('osfmk/kern/work_interval.c', 'work_interval.o', 'work_interval.o'),
            ('osfmk/arm/machine_routines_common.c', 'machine_routines_common.o', 'machine_routines_common.o'),
            ('bsd/kern/sys_work_interval.c', 'sys_work_interval.o', 'sys_work_interval.o'),
            ('bsd/kern/sys_persona.c', 'sys_persona.o', 'sys_persona.o'),
            ('bsd/miscfs/apfs/apfs_lib.c', 'apfs_lib.o', 'apfs_lib.o'),
            ('bsd/miscfs/apfs/apfs_write.c', 'apfs_write.o', 'apfs_write.o'),
            ('osfmk/arm64/gic_v3_irq.c', 'gic_v3_irq.o', 'gic_v3_irq.o'),
            ('osfmk/kern/thread.c', 'thread.o', 'thread.o'),
            ('osfmk/kern/task.c', 'task.o', 'task.o'),
            ('osfmk/arm64/hakios_cpu_idle.c', 'hakios_cpu_idle.o', 'hakios_cpu_idle.o'),
            ('osfmk/vm/vm_apple_protect.c', 'vm_apple_protect.o', 'vm_apple_protect.o'),
            ('bsd/skywalk/nexus/nexus_traffic_rule_inet.c', 'nexus_traffic_rule_inet.o', 'nexus_traffic_rule_inet.o'),
            ('bsd/skywalk/nexus/nexus_traffic_rule_eth.c', 'nexus_traffic_rule_eth.o', 'nexus_traffic_rule_eth.o'),
            ('bsd/kern/ubc_subr.c', 'ubc_subr.o', 'ubc_subr.o'),
            ('bsd/kern/kern_event.c', 'kern_event.o', 'kern_event.o'),
            ('osfmk/arm64/loose_ends.c', 'loose_ends.o', 'loose_ends.o'),
            ('osfmk/vm/vm_object.c', 'vm_object.o', 'vm_object.o'),
            ('osfmk/arm64/caches_asm.s', 'caches_asm.o', 'caches_asm.o'),
            ('osfmk/arm64/start.s', 'start.o', 'start.o'),
            ('osfmk/arm64/cswitch.s', 'cswitch.o', 'cswitch.o'),
            ('osfmk/arm64/pcb.c', 'pcb.o', 'pcb.o'),
            ('osfmk/vm/vm_shared_region.c', 'vm_shared_region.o', 'vm_shared_region.o'),
            ('osfmk/vm/vm_dyld_pager.c', 'vm_dyld_pager.o', 'vm_dyld_pager.o'),
        ]
        assert len(compile_list) == 79, f'Expected 79 compile units, got {len(compile_list)}'

        import v108
        compile_list.extend(v108.stage(ov,V98_FINAL))
        pe = 'iokit/Kernel/GenericARMPE.cpp'
        data = (V98_FINAL / pe).read_text(encoding='utf8')
        anchor = 'bool\nGenericARMPE::start(IOService * provider)'
        data = r1(data, anchor, (WORK/'image4_v109.inc').read_text(encoding='utf8') + '\n' + anchor, 'PE:properties')
        anchor = '\t/* BSD looks the platform expert up by class (IOSecureBSDRoot). */'
        data = r1(data, anchor, '\tpublishImage4Properties();\n'+anchor, 'PE:publish')
        (ov/pe).write_text(data,encoding='utf8',newline='\n')
        compile_list.append((pe, 'GenericARMPE.cpo', 'GenericARMPE.cpo'))
        adsp = ov/'bsd/dev/redwood_adsp.c'
        data = adsp.read_text(encoding='utf8')
        data = r1(data,'uint32_t v26_coal = 1u;', """uint32_t v26_coal = 1u;
    uint32_t diag109 = 0, cycles109 = 0, empty109 = 0, fast109 = 0, dark109 = 0;
    (void)PE_parse_boot_argn("cputop", &diag109, sizeof(diag109));""", 'ADSP:diag')
        data = r1(data, '\t\tif (had_activity) {\n\t\t\tidle_loops = 0;', r"""        if (__builtin_expect(diag109 != 0, 0)) {
            empty109 += !had_activity;
            fast109 += wait_us == 1000u;
            dark109 += dark;
            if (++cycles109 == 8192u) {
                printf("D109 adsp cycles=8192 empty=%u wait1ms=%u dark=%u\n",
                    empty109, fast109, dark109);
                cycles109 = empty109 = fast109 = dark109 = 0;
            }
        }
        if (had_activity) {
            idle_loops = 0;""", 'ADSP:cycles')
        adsp.write_text(data,encoding='utf8',newline='\n')
        import v110
        v110.apply(ov)
        import v111
        v111.apply(ov, V98_FINAL)
        import v112
        v112.apply(ov)
        import v113
        v113.apply(ov)
        ret115=ov/'osfmk/arm64/loader_return.c'
        import v108 as overlay115
        overlay115.replace(ret115,'extern unsigned int memorystatus_available_pages, memorystatus_available_pages_critical,\n    memorystatus_available_pages_critical_base;',
            'extern unsigned int memorystatus_available_pages;\nextern uint32_t memorystatus_get_idle_exit_page_shortage_threshold(void);\nextern uint32_t memorystatus_get_critical_page_shortage_threshold(void);')
        overlay115.replace(ret115,'MB(memorystatus_available_pages_critical), MB(memorystatus_available_pages_critical_base)',
            'MB(memorystatus_get_idle_exit_page_shortage_threshold()), MB(memorystatus_get_critical_page_shortage_threshold())')
        shutil.copytree(ov,WORK.parent/'src',dirs_exist_ok=True)
        out_objs = tmp / 'objs'
        out_objs.mkdir()

        def compile_one(item):
            rel, out_name, rec_name = item
            src_file = ov / rel
            sub = rel.split('/')[0]
            rec_path = CACHE / OBJ_REL / sub / 'DEVELOPMENT' / (rec_name + '.json')
            rec = json.loads(rec_path.read_text().strip().rstrip(','))
            options = rec['arguments'][1:]
            options[options.index(rec['file'])] = src_file.as_posix()
            for opt in ('-o', '-MF', '-MJ'):
                if opt in options:
                    options[options.index(opt) + 1] = (out_objs / (out_name if opt == '-o' else out_name + opt)).as_posix()
            extra_inc = []
            if rel in ('bsd/dev/redwood_sensors.c', 'bsd/dev/dada_adsp_fastrpc.c'):
                extra_inc = ['-iquote', (ov / 'bsd/dev/v103_sensors_inc').as_posix(), '-I' + (ov / 'bsd/dev/v103_sensors_inc').as_posix()]
            elif rel == 'bsd/dev/hakios_dada_camera.c':
                extra_inc = ['-iquote', cam_work.as_posix(), '-I' + cam_work.as_posix()]

            if sub == 'osfmk':
                includes = [
                    '-I' + (ov / 'osfmk').as_posix(),
                    '-I' + (ov / 'pexpert').as_posix(),
                    '-I' + (ov / 'bsd').as_posix(),
                ]
            else:
                includes = [
                    '-I' + (ov / 'iokit').as_posix(),
                    '-I' + (ov / 'iokit/Kernel').as_posix(),
                    '-I' + (ov / 'bsd').as_posix(),
                    '-I' + (ov / 'bsd/dev').as_posix(),
                    '-I' + (ov / 'osfmk').as_posix(),
                    '-I' + (ov / 'pexpert').as_posix(),
                    '-I' + (V98_FINAL / 'iokit').as_posix(),
                    '-I' + (V98_FINAL / 'iokit/Kernel').as_posix(),
                    '-I' + (V98_FINAL / 'bsd').as_posix(),
                    '-I' + (V98_FINAL / 'bsd/dev').as_posix(),
                    '-I' + (V98_FINAL / 'osfmk').as_posix(),
                    '-I' + (V98_FINAL / 'libkern').as_posix(),
                    '-I' + (V98_FINAL / 'pexpert').as_posix(),
                ]
            flags = [translate(a) for a in options if not a.startswith('--ld-path=')]
            cmd = [
                CLANG,
                # Keep __FILE__ stable across fresh staging directories.
                '-fmacro-prefix-map=' + ov.as_posix() + '=/xnu',
                *extra_inc,
                '-iquote', (ov / Path(rel).parent).as_posix(),
                '-iquote', (V98_FINAL / Path(rel).parent).as_posix(),
                '-iquote', ov.as_posix(),
                *includes, '-ferror-limit=5', '-I' + ov.as_posix(), *flags,
            ]
            if rel == 'osfmk/arm/pmap/pmap.c':
                cmd += ['-Xclang','-target-feature','-Xclang','+tlb-rmi','-D__ARM_RANGE_TLBI__=1']
            p = subprocess.run(cmd, cwd=translate(rec['directory']), capture_output=True, text=True)
            (WORK.parent/'logs'/(out_name+'.txt')).write_text(p.stderr,encoding='utf8')
            if p.returncode != 0:
                raise RuntimeError(f'Compile FAILED for {rel}:\n{p.stdout}\n{p.stderr}')
            return rel, out_name, out_objs / out_name, p.stderr.strip()

        v103_owned_units = {
            'bsd/dev/hakios_cputop.c',
            'bsd/dev/redwood_ufs.c', 'bsd/dev/redwood_ufshc.c', 'bsd/dev/hakios_dada_cpu.c',
            'bsd/dev/redwood_sensors.c', 'bsd/dev/dada_adsp_fastrpc.c', 'bsd/dev/hakios_dada_camera.c',
            'bsd/dev/redwood_input.c', 'bsd/dev/redwood_apple80211.c', 'bsd/dev/redwood_sta.c',
            'bsd/dev/redwood_adsp.c', 'bsd/dev/hakios_nx789j_modem.c', 'bsd/dev/hakios_bb_qmux.c',
            'bsd/dev/hakios_ipa_v55.c', 'bsd/dev/hakios_dada_audio.c', 'bsd/miscfs/apfs/apfs_lib.c',
            'bsd/miscfs/apfs/apfs_vfsops.c', 'bsd/miscfs/apfs/apfs_vnops.c', 'bsd/kern/kern_memorystatus.c',
            'bsd/kern/bsd_init.c', 'osfmk/arm64/loader_return.c', 'osfmk/kern/task.c',
            'osfmk/arm64/hakios_cpu_idle.c', 'iokit/Kernel/RedwoodGPU.cpp',
            'iokit/Kernel/MiniIOMobileFramebuffer.cpp', 'iokit/Kernel/MiniAppleARMBacklight.cpp',
            'iokit/Kernel/MiniIOSurface.cpp', 'iokit/Kernel/IORegistryEntry.cpp', 'iokit/Kernel/AnnibaleSPU.cpp',
        }
        units = {}
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = [ex.submit(compile_one, item) for item in compile_list]
            for fut in as_completed(futs):
                rel, out_name, path, warn_txt = fut.result()
                units[out_name] = path
                print(f'  OK {out_name}: {path.stat().st_size:,} B', flush=True)
                if warn_txt and rel in v103_owned_units:
                    print(f'  WARN [{rel}]:\n{warn_txt}', flush=True)

        assert b'_gARM_FEAT_TLBIRANGE' in units['pmap.o'].read_bytes()
        # Object-level verification of V103 markers & ARM64 instructions
        for apfs_obj in ('apfs_vfsops.o', 'apfs_vnops.o'):
            data = units[apfs_obj].read_bytes()
            for needle in (
                b'com.apple.abm-helper.plist',
                b'com.apple.cameracaptured.plist',
                b'com.apple.jetsamproperties.V53.plist',
                b'/redwood/lib/CommCenter',
                b'PSVoiceOnApUseSkywalk',
            ):
                assert needle in data, f'{apfs_obj} missing expected jobs.h bytes: {needle!r}'
        assert b'D96e System CommCenter+abm+cam+v53 jobs ro' in units['apfs_vfsops.o'].read_bytes()
        assert b'_apfs_readdir_from' in units['apfs_lib.o'].read_bytes(), 'apfs_lib.o missing O(N) apfs_readdir_from!'
        cam_obj = units['hakios_dada_camera.o'].read_bytes()
        assert b'/dev/dada-camera' in cam_obj, 'camera missing /dev/dada-camera!'
        assert b'OVX9100' in cam_obj and b'OV32B40' in cam_obj
        assert b'ldob2' in cam_obj and b'bobb2=3296mV' in cam_obj
        assert b'/dev/annibale-sensors' in units['redwood_sensors.o'].read_bytes()
        spu_obj = units['AnnibaleSPU.cpo'].read_bytes()
        assert b'/redwood/lib/AppleSPULib.plugin' in spu_obj and b'/redwood/lib/IOHIDLib.plugin' in spu_obj
        assert b'/annibale/lib/AppleSPULib.plugin' not in spu_obj
        assert b'dadascan_dd_hold2' in units['MiniIOMobileFramebuffer.cpo'].read_bytes()
        assert b'hakios_fb_presented' in units['MiniIOMobileFramebuffer.cpo'].read_bytes()
        assert b'ufshc_queue_depth' in units['redwood_ufshc.o'].read_bytes()
        assert b'gic_spi_storm_count' in units['gic_v3_irq.o'].read_bytes()
        cpu_obj = units['hakios_dada_cpu.o'].read_bytes()
        assert b'game_pace_w73' in cpu_obj and b'w66 smooth_therm' in cpu_obj and b'gpu_therm_v78' in cpu_obj
        gpu_obj = units['RedwoodGPU.cpo'].read_bytes()
        assert b'gpu_ledger_acct' in gpu_obj and b'redwood_gpu_jetsam_reclaim' in gpu_obj
        assert b'gpu_ring_sync_fs_ms' in gpu_obj and b'gpu_ring_sync_fs_px' in gpu_obj
        assert b'MiniIOSurfaceDrainKept' in units['MiniIOSurface.cpo'].read_bytes()
        km_bytes = units['kern_memorystatus.o'].read_bytes()
        assert b'redwood_gpu_jetsam_reclaim' in km_bytes and b'dada-jetsam: hiwat' in km_bytes
        assert b'pre-kill recovered' in km_bytes
        assert b'corpse fork suppressed (>=1024 MB)' in units['task.o'].read_bytes()
        assert b'_hakios_bg_prime_iso_get' in units['hakios_cpu_idle.o'].read_bytes()
        assert b'touch_lock_guard' in units['redwood_input.o'].read_bytes()
        assert b'_redwood_input_set_panel_dark' in units['redwood_input.o'].read_bytes()
        assert b'_redwood_input_panel_is_dark' in units['redwood_input.o'].read_bytes()
        assert b'_redwood_input_panel_is_dark' in units['redwood_sensors.o'].read_bytes()
        assert b'_redwood_input_set_panel_dark' in units['MiniAppleARMBacklight.cpo'].read_bytes()
        assert b'D108 WDS sub cid=%u mux=%u sub=%u err=%u' in units['hakios_bb_qmux.o'].read_bytes()

        objdump = r'C:\Program Files\LLVM\bin\llvm-objdump.exe'
        ca_dis = subprocess.check_output([objdump, '-d', str(units['caches_asm.o'])], text=True, errors='replace')
        assert '#0x1d' in ca_dis and 'ctr_el0' in ca_dis.lower(), 'caches_asm.o missing CTR_EL0.DIC!'
        st_dis = subprocess.check_output([objdump, '-d', str(units['start.o'])], text=True, errors='replace')
        assert 'id_aa64pfr1_el1' in st_dis.lower() and ('ssbs' in st_dis.lower() or 's3_3_c4_c2_6' in st_dis.lower())
        cs_dis = subprocess.check_output([objdump, '-d', str(units['cswitch.o'])], text=True, errors='replace')
        assert 'ssbs' in cs_dis.lower() or 's3_3_c4_c2_6' in cs_dis.lower()
        fr_dis = subprocess.check_output([objdump, '-d', str(units['dada_adsp_fastrpc.o'])], text=True, errors='replace')
        assert '#0x4200' in fr_dis.lower() and '#0xc16' in fr_dis.lower(), 'dada_adsp_fastrpc.o missing yielding 0x42000c16 SCM_MP_ASSIGN!'
        assert 'ml_io_map_wcomb' not in fr_dis, 'dada_adsp_fastrpc.o must NOT use ml_io_map_wcomb!'
        print('Verified ALL V103 object invariants (DIC, SSBS2, APFS O(N)+V53/cam override, Camera M2+fix41+cb2, /dev/annibale-sensors, /redwood SPU plugins, yielding TZ waitq, W70 backlight dark)!')

        units['ios26-ath12k-sta-ps.o'] = wifi7_obj

        hashes = json.loads((REF / 'radio97i.json').read_bytes())
        inputs = (REF / 'radio97i.filelist').read_text().splitlines()
        assert len(inputs) == 1146
        files, changes = [], []
        tgz = WORK / 'v103-inputs.tgz'
        with tarfile.open(tgz, 'w:gz', compresslevel=1) as archive:
            for index, key in enumerate(inputs):
                path = CACHE / key.removeprefix('/mnt/')
                if not path.exists():
                    path = ports / key.removeprefix('/mnt/ios26-build/')
                if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[key]:
                    raise ValueError(f'baseline object mismatch: {key}')
                rel_o = f'o/{index}/{path.name}'
                archive.add(path, rel_o)
                files.append(rel_o)
                base_name = path.name.removeprefix('port85-')
                replace = units.pop(base_name, None)
                if replace:
                    archive.add(replace, 'new/' + path.name)
                    changes.append(rel_o + ' new/' + path.name)
            for extra_name in ('redwood_sensors.o', 'dada_adsp_fastrpc.o', 'AnnibaleSPU.cpo'):
                archive.add(units.pop(extra_name), 'new/' + extra_name)
            if units:
                raise ValueError(f'unmatched compiled units: {list(units)}')
            expected_changes = 84  # 83 compiled replacements + ios26-ath12k-wifi7.o
            assert len(changes) == expected_changes, f'expected {expected_changes} changes, got {len(changes)}'
            for name, lines in (('inputs', files), ('replace', changes)):
                (tmp / name).write_bytes(('\n'.join(lines) + '\n').encode())
                archive.add(tmp / name, name)
            (tmp / 'link_v103.py').write_text(make_link_script(expected_changes), encoding='utf-8', newline='\n')
            archive.add(tmp / 'link_v103.py', 'link_v103.py')
            archive.add(CACHE / OBJ_REL / '.LDFLAGS', 'flags')
            for name in ('all-alias.exp', 'symbolsets.plist'):
                archive.add(CACHE / OBJ_REL / name, name)
        print(f'PACKAGED {tgz} ({tgz.stat().st_size:,} B) with 84 replacements + 3 extra units!')


if __name__ == '__main__':
    main()
