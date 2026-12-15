"""Build Xiaomi 15 (dada) v64 images:
  1. F:/dada-v64-out/dada-v64-usb.bin              (7-core USB-debug live payload, bootcpu=2)
  2. F:/dada-v64-out/dada-v64-8core-usb.bin        (8-core USB live test payload, no bootcpu=2, ufs_native_only=1)
  3. F:/dada-v64-out/dada-v64-8core-darwin-rom.img (8-core DADABOOT autonomous dual-boot ROM for darwin LBA 5061120)
  4. F:/dada-v64-out/dada-v64-boot-b-autoboot.img  (verified 8-core B-slot autoboot XNULoader)
"""
import os
import time
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from shutil import copy2
from struct import pack, unpack_from
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from zlib import crc32

WORK = Path(r"F:\dada-v64-work")
V63_WORK = Path(r"C:\Users\LOCAL_USER\Documents\Codex\2026-12-09\read-thread-01a25660-7227-7cc2-b128\work\v63")
OUTPUTS = V63_WORK.parent.parent / "outputs"
PROJECT = Path("G:/15系统/ios26-dada")
APFS_TOOLS = Path("F:/15-ios-2/metal-encode-20261204/pack.py")
PACKER = PROJECT / "sources/hakios-arm64e-dada/base/xnuloader/mkpayload.py"
BASE_IMAGE = OUTPUTS / "dada-v32-usb.bin"
BASE_HASH = "495578a4d0d373c4d559bcc939572505ce4a568173dde744391ecb4aa99ce4b0"
AUTOBOOT_LOADER_SRC = Path(
    "C:/Users/LOCAL_USER/Documents/Codex/2026-12-06/read-thread-01a210d1-ddfc-7821-b49c-4/"
    "work/dada-rom-slot-preflight/ios26-dada-final-boot-b-autoboot.img"
)
AUTOBOOT_LOADER_HASH = "dbe290f7078e8073e45249f01c8e718936c1b498ee80191381e99fb6f861e29b"

INIT_BIN = "/sbin/init"
WATCHER = "/bin/var_store"
PERSONA_LIB = "/lib/libredwood26_persona.dylib"
METAL_BIN = "/lib/RedwoodMetal.bundle/RedwoodMetal"
METAL_CLIENTS = "/lib/NativeAdrenoMetal.clients"
AUDIO_BIN = "/lib/RedwoodAudio.driver/RedwoodAudio"
INJECT_CONF = "/etc/inject.conf"
RC_JOBS = "/etc/rc.jobs"

BLOCK = 4096
FIRST_LBA = 5_061_120
READ_LIMIT = 128 * 1024**2


def update_cmdline(command: str, *, eight_core: bool, rom_only: bool, epoch_now: int) -> str:
    tokens = command.split()
    out = []
    saw_deny = False
    saw_haptic = False
    for tok in tokens:
        if tok.startswith("exec_deny="):
            saw_deny = True
            items = [x for x in tok[len("exec_deny="):].split(",") if x]
            for extra in ("powerlogHelperd", "bluetoothd", "analyticsd"):
                if extra not in items:
                    items.append(extra)
            out.append("exec_deny=" + ",".join(items))
        elif tok.startswith("epoch="):
            out.append(f"epoch={epoch_now}")
        elif tok.startswith("dadacpu_khz="):
            out.append("dadacpu_khz=0")
        elif tok.startswith("psci_idle="):
            out.append("psci_idle=1")
        elif tok.startswith("dadaddr="):
            out.append("dadaddr=15498")
        elif tok.startswith("dadaddr_idle="):
            out.append("dadaddr_idle=2048")
        elif tok.startswith("dadahot="):
            out.append("dadahot=950")
        elif tok.startswith("dadacool="):
            out.append("dadacool=900")
        elif tok.startswith("dadatoohot="):
            out.append("dadatoohot=1050")
        elif tok in ("dadatherm=1", "dadaboost=1500") or tok.startswith("dadaboost="):
            continue
        elif tok.startswith("dadamemlat="):
            continue
        elif tok.startswith("dadahaptic="):
            saw_haptic = True
            out.append("dadahaptic=1")
        elif tok.startswith("bootcpu=") and eight_core:
            continue
        elif tok == "ufs_native_only=1":
            continue
        elif tok in (
            "caenv=CA_DISABLE_FILTER_MERGING=1",
            "gpu_fence_poll_fast=1",
        ) or tok.startswith("ufs_native_auto_hibern8=") or tok.startswith("fb_scanout_changed_rows="):
            continue
        else:
            out.append(tok)
    assert saw_deny
    if not saw_haptic:
        out.append("dadahaptic=1")
    if "dadamemlat=0" not in out:
        out.append("dadamemlat=0")
    if "var_fs=hfs" not in out:
        out.append("var_fs=hfs")
    if rom_only:
        idx = out.index("ufs_native=1") + 1
        out.insert(idx, "ufs_native_only=1")
    return " ".join(out)


def pack_payload(packer: Path, unpack, kernel: Path, kernel_bytes: bytes, ramdisk: Path, ramdisk_bytes: bytes,
                 command: str, out_path: Path, stage: Path) -> bytes:
    assert len(command) + 91 < 1024, f"cmdline too long with XNULoader prefix: {len(command)} B"
    assert not any(arg.startswith("loader_return_after=") for arg in command.split())
    pending = stage / out_path.name
    run(
        [
            sys.executable,
            str(packer),
            "-o",
            str(pending),
            f"kernel={kernel}",
            f"ramdisk={ramdisk}",
            "--cmdline",
            command,
        ],
        check=True,
    )
    assert unpack(pending) == {
        "cmdline": command.encode("ascii") + b"\0",
        "kernel": kernel_bytes,
        "ramdisk": ramdisk_bytes,
    }
    data = pending.read_bytes()
    pending.replace(out_path)
    return data


def main():
    assert sha256(BASE_IMAGE.read_bytes()).hexdigest() == BASE_HASH
    assert sha256(AUTOBOOT_LOADER_SRC.read_bytes()).hexdigest() == AUTOBOOT_LOADER_HASH

    kernel = WORK / "dada-v64-kernel"
    kernel_bytes = kernel.read_bytes()
    init_bin = (V63_WORK / "init").read_bytes()
    watcher = (V63_WORK / "var_store_dada").read_bytes()
    persona = (V63_WORK / "libredwood26_persona.dylib").read_bytes()
    metal = (WORK / "RedwoodMetal").read_bytes()
    audio = (V63_WORK / "RedwoodAudio").read_bytes()

    # Verify all v30-v64 kernel symbols are present in the rebuilt zero-debug kernel
    for needle in (
        b"var_uptime_ms",
        b"post-hot-rst (%ums):",
        b"dadawifi_mrrs",
        b"LTR/L1SS as Android",
        b"cryptex graft dirs on",
        b"FSIOC_GET_GRAFT_INFO id=",
        b"Auto-Hibern8 runtime: enabled=",
        b"ufs_native_auto_hibern8",
        b"single-layer GPU-composite mode enabled",
        b"frames to the panel: latch reaper",
        b"resting Dynamic Island mask",
        b"fb_island_top",
        b"direct bq27z561 battery fallback active",
        b"SPMI charger observer channel",
        b"gpu_wait_spin_us",
        b"YC uperf performance",
        b"THE MOTOR PLAYS WHAT IOS PLAYS ON ITS ACTUATOR (/dev/redwood-haptic)",
        b"AHSFirmwareReadyNotifier",
        b"published /product/audio acoustic-id=",
        b"GMU IFPC disabled by default",
        b"fence stalled >=3s",
        b"boot tap at",
        b"hfs_mount",
        b"ramfs: dedicated dual page maps",
        b"llcc: GPU slice 9 active",
        b"GPU SMMU ACTLR: wanted",
        b"contiguous SMMU groups mapped since boot",
        b"MC0/SH0/ACV",
        b"ufs_hfs_ready",
    ):
        assert needle in kernel_bytes, f"Missing kernel symbol: {needle!r}"

    # Verify v64 userspace + RedwoodMetal markers
    assert b"var_fs=hfs" in init_bin
    assert b"var_store[hfs-standby]" in watcher
    assert b"SpringBoard NSFileManager mkdir" in persona
    assert b"metal worker QoS interpose active" in persona
    assert b"TU_AUTOTUNE_ALGO" not in persona
    assert b"METAL2VULKAN_INLINE_ENCODE" in metal
    assert b"optimizeContentsForGPUAccess:" in metal
    assert b"adrenometal-v64-dada-perf" in metal
    assert b"METAL2VULKAN_PSB_BOUNDS_CHECK" in metal
    assert b"/dev/redwood-haptic" in audio
    assert b"RedwoodAudio_Create" in audio

    os.chdir(PROJECT)
    tools = run_path(str(APFS_TOOLS))
    unpack = tools["ctx"]["unpack"]
    read_inventory = tools["ctx"]["read_inventory"]
    previous = unpack(BASE_IMAGE)
    old_cmd = previous["cmdline"].rstrip(b"\0").decode("ascii")
    epoch_now = int(time.time())

    cmd_7c = update_cmdline(old_cmd, eight_core=False, rom_only=False, epoch_now=epoch_now)
    cmd_8c_usb = update_cmdline(old_cmd, eight_core=True, rom_only=True, epoch_now=epoch_now)
    cmd_8c_rom = update_cmdline(old_cmd, eight_core=True, rom_only=True, epoch_now=epoch_now)

    assert "bootcpu=2" in cmd_7c.split()
    assert not any(t.startswith("bootcpu=") for t in cmd_8c_usb.split())
    assert "ufs_native_only=1" in cmd_8c_usb.split()
    assert "ufs_native_only=1" in cmd_8c_rom.split()
    assert "dadahaptic=1" in cmd_7c.split()

    print(f"CMDLINE 7C-USB ({len(cmd_7c)} B): {cmd_7c}")
    print(f"CMDLINE 8C-ROM ({len(cmd_8c_rom)} B): {cmd_8c_rom}")

    OUT_DIR = Path("F:/dada-v64-out")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_7c = OUT_DIR / "dada-v64-usb.bin"
    out_8c_usb = OUT_DIR / "dada-v64-8core-usb.bin"
    out_8c_raw = OUT_DIR / "dada-v64-8core-rom-raw.bin"
    out_8c_rom = OUT_DIR / "dada-v64-8core-darwin-rom.img"

    with TemporaryDirectory(dir=OUT_DIR, prefix="pack-") as tmp:
        stage = Path(tmp)
        nodes, root, volume = read_inventory(previous["ramdisk"], stage / "v32.apfs")
        assert INIT_BIN in nodes
        assert PERSONA_LIB in nodes
        assert METAL_BIN in nodes
        assert AUDIO_BIN in nodes
        assert "/share/unixnu-worker-scheduling" in nodes

        nodes[INIT_BIN] = (*nodes[INIT_BIN][:3], init_bin)
        nodes[WATCHER] = (*nodes[WATCHER][:3], watcher)
        nodes[PERSONA_LIB] = (*nodes[PERSONA_LIB][:3], persona)
        nodes[METAL_BIN] = (*nodes[METAL_BIN][:3], metal)
        assert METAL_CLIENTS in nodes
        metal_clients = (
            "backboardd\n"
            "MeshPresent\n"
            "SpringBoard\n"
            "iconservicesagent\n"
            "PosterBoard\n"
            "MobileSafari\n"
            "com.apple.WebKit.GPU\n"
            "com.apple.WebKit.WebContent\n"
            "Preferences\n"
            "Photos\n"
            "MobileSlideShow\n"
            "PhotosPosterProvider\n"
            "PhotosPicker\n"
            "CollectionsPoster\n"
            "GradientPosterExtension\n"
            "EmojiPosterExtension\n"
            "ClockPosterExtension\n"
            "KaleidoscopePoster\n"
            "AegirPoster\n"
            "Maps\n"
            "Camera\n"
            "Spotlight\n"
            "Geekbench 5\n"
        ).encode("ascii")
        nodes[METAL_CLIENTS] = (*nodes[METAL_CLIENTS][:3], metal_clients)
        nodes[AUDIO_BIN] = (*nodes[AUDIO_BIN][:3], audio)

        rc_lines = [
            l for l in nodes[RC_JOBS][3].decode("ascii").splitlines()
            if l.strip() and "dada-import-photo" not in l and "dada-install-geekbench" not in l
        ]
        new_rc = ("\n".join(rc_lines) + "\n").encode("ascii")
        nodes[RC_JOBS] = (*nodes[RC_JOBS][:3], new_rc)

        old_inject = nodes[INJECT_CONF][3].decode("ascii").strip()
        tail = old_inject.split("/redwood/lib/libredwood26_persona.dylib", 1)[1]
        additions = []
        for proc in ("SpringBoard", "backboardd", "PhotosPicker", "PhotosPosterProvider", "assetsd"):
            if proc not in tail.split():
                additions.append(proc)
        new_inject = (old_inject + (" " + " ".join(additions) if additions else "") + "\n").encode("ascii")
        assert len(new_inject) < 500, f"inject.conf too long: {len(new_inject)}"
        nodes[INJECT_CONF] = (*nodes[INJECT_CONF][:3], new_inject)

        ramdisk = tools["make_ram"](nodes, root, volume, stage)
        ramdisk_bytes = ramdisk.read_bytes()

        pack_payload(PACKER, unpack, kernel, kernel_bytes, ramdisk, ramdisk_bytes, cmd_7c, out_7c, stage)
        pack_payload(PACKER, unpack, kernel, kernel_bytes, ramdisk, ramdisk_bytes, cmd_8c_usb, out_8c_usb, stage)
        rom_payload = pack_payload(PACKER, unpack, kernel, kernel_bytes, ramdisk, ramdisk_bytes, cmd_8c_rom, out_8c_raw, stage)

        assert 4096 <= len(rom_payload) <= READ_LIMIT
        envelope = pack("<8sII", b"DADABOOT", len(rom_payload), crc32(rom_payload)).ljust(BLOCK, b"\0")
        envelope += rom_payload + bytes(-len(rom_payload) % BLOCK)
        assert len(envelope) % BLOCK == 0
        assert FIRST_LBA * BLOCK + len(envelope) <= 5_242_880 * BLOCK
        magic, sz, crc = unpack_from("<8sII", envelope, 0)
        assert magic == b"DADABOOT" and sz == len(rom_payload) and crc == crc32(envelope[BLOCK:BLOCK + sz])
        out_8c_rom.write_bytes(envelope)

    copy2(AUTOBOOT_LOADER_SRC, OUT_DIR / "dada-v64-boot-b-autoboot.img")
    for dst_name in (
        "dada-v64-usb.bin",
        "dada-v64-8core-usb.bin",
        "dada-v64-8core-darwin-rom.img",
        "dada-v64-boot-b-autoboot.img",
    ):
        dst = OUT_DIR / dst_name
        print(f"WROTE {dst}: {dst.stat().st_size} B  sha256={sha256(dst.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
