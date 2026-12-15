"""Pack Xiaomi 15 (dada) v68 images (7-core USB + 8-core USB + 8-core persistent ROM)."""

from hashlib import sha256
import os
from pathlib import Path
from runpy import run_path
import struct
import time
import zlib
from tempfile import TemporaryDirectory

PROJECT = Path("G:/15系统/ios26-dada")
APFS_TOOLS = Path("F:/15-ios-2/metal-encode-20261204/pack.py")
REF_PACK = Path("F:/dada-v64-work/pack-v64.py")
BASE_IMAGE = Path("F:/dada-v64-bootfix-work/dada-v64-bootfix-usb.bin")

KERNEL_PATH = Path("F:/dada-v68-work/dada-v68-kernel")
METAL_PATH = Path("F:/dada-v68-work/RedwoodMetal")
TURNIP_PATH = Path("F:/dada-v68-work/libvulkan_freedreno.dylib")
GB6_INSTALLER_PATH = Path("F:/dada-v68-work/dada-install-geekbench6")

RAM_METAL = "/lib/RedwoodMetal.bundle/RedwoodMetal"
RAM_TURNIP = "/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib"
RAM_CLIENTS = "/lib/NativeAdrenoMetal.clients"
RAM_GB6 = "/bin/dada-install-geekbench6"
RAM_RC_JOBS = "/etc/rc.jobs"

OUT_DIR = Path("F:/dada-v68-out")


def build_rom(raw_bytes: bytes, out_rom: Path) -> int:
    crc = zlib.crc32(raw_bytes) & 0xFFFFFFFF
    header = b"DADABOOT" + struct.pack("<IIII", 1, len(raw_bytes), crc, 0)
    header += b"\x00" * (4096 - len(header))
    rom = header + raw_bytes
    pad = (-len(rom)) % 4096
    if pad:
        rom += b"\x00" * pad
    out_rom.write_bytes(rom)
    return crc


def add_v68_bootargs(cmd: str) -> str:
    # dadafasttime=1, dadagpu_fence_irq=1, and dadagpu_switch_irq=1 are compiled-in defaults=1 in dada-v68-kernel.
    tokens = [t for t in cmd.split() if not t.startswith("dada_compositor=")]
    tokens.append("dada_compositor=2")
    return " ".join(tokens)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    kernel_bytes = KERNEL_PATH.read_bytes()
    metal_bytes = METAL_PATH.read_bytes()
    turnip_bytes = TURNIP_PATH.read_bytes()
    gb6_bytes = GB6_INSTALLER_PATH.read_bytes()

    # Verify required v68 markers before packing
    for needle in (
        b"MC0/SH0/ACV",
        b"ufs_hfs_ready",
        b"dadafasttime",
        b"dadagpu_fence_irq",
        b"gpu_surface_coherent",
        b"gpu_host_coherent",
        b"CP interrupts enabled",
    ):
        assert needle in kernel_bytes, f"Missing kernel marker: {needle!r}"
    for needle in (
        b"adrenometal-v68-dada-perf",
        b"METAL2VULKAN_PSB_BOUNDS_CHECK",
        b"METAL2VULKAN_GPU_TIMESTAMPS",
        b"METAL2VULKAN_INLINE_ENCODE",
        b"NB_SYNC_PRESENT_COMMIT",
        b"NB_SURFACE_FLUSH",
    ):
        assert needle in metal_bytes, f"Missing RedwoodMetal marker: {needle!r}"
    for needle in (
        b"/usr/lib/libvulkan_freedreno.dylib",
        b"vk_icdGetInstanceProcAddr",
        b"tu_darwin_touch_host",
        b"TU_DARWIN_HOST_SELECTIVE",
        b"tu_pandora_render_stats",
    ):
        assert needle in turnip_bytes, f"Missing Turnip marker: {needle!r}"
    for needle in (b"A6B6DA7A-6100-4000-8000-000000006100", b"skipping download"):
        assert needle in gb6_bytes, f"Missing GB6 installer marker: {needle!r}"

    os.chdir(PROJECT)
    ref = run_path(str(REF_PACK))
    tools = run_path(str(APFS_TOOLS))
    unpack = tools["ctx"]["unpack"]
    read_inventory = tools["ctx"]["read_inventory"]
    pack_payload = ref["pack_payload"]
    packer = ref["PACKER"]
    update_cmdline = ref["update_cmdline"]

    base = unpack(BASE_IMAGE)
    old_cmd = base["cmdline"].rstrip(b"\0").decode("ascii")
    epoch_now = int(time.time())
    cmd_7c = add_v68_bootargs(update_cmdline(old_cmd, eight_core=False, rom_only=False, epoch_now=epoch_now))
    cmd_8c_usb = add_v68_bootargs(update_cmdline(old_cmd, eight_core=True, rom_only=True, epoch_now=epoch_now))
    cmd_8c_rom = add_v68_bootargs(update_cmdline(old_cmd, eight_core=True, rom_only=True, epoch_now=epoch_now))

    assert "bootcpu=2" in cmd_7c.split()
    assert not any(t.startswith("bootcpu=") for t in cmd_8c_usb.split())
    assert "dadacpu_khz=0" in cmd_7c.split() and "dadagpu_mhz=0" in cmd_7c.split()
    assert "dada_compositor=2" in cmd_7c.split()

    out_7c = OUT_DIR / "dada-v68-usb.bin"
    out_8c_usb = OUT_DIR / "dada-v68-8core-usb.bin"
    out_8c_raw = OUT_DIR / "dada-v68-8core-rom-raw.bin"
    out_8c_rom = OUT_DIR / "dada-v68-8core-darwin-rom.img"

    with TemporaryDirectory(dir=OUT_DIR, prefix="pack-") as tmp:
        stage = Path(tmp)
        nodes, root, volume = read_inventory(base["ramdisk"], stage / "base.apfs")
        assert RAM_METAL in nodes and RAM_TURNIP in nodes and RAM_CLIENTS in nodes

        modified = {RAM_METAL, RAM_TURNIP, RAM_CLIENTS, RAM_GB6, RAM_RC_JOBS}
        originals = {
            k: sha256(v[3]).digest()
            for k, v in nodes.items()
            if k not in modified and isinstance(v[3], bytes)
        }

        nodes[RAM_METAL] = (*nodes[RAM_METAL][:3], metal_bytes)
        nodes[RAM_TURNIP] = (*nodes[RAM_TURNIP][:3], turnip_bytes)
        nodes[RAM_GB6] = (0o100755, 0, 0, gb6_bytes)

        clients = nodes[RAM_CLIENTS][3].decode("ascii").splitlines()
        if "Geekbench 6" not in clients:
            clients.append("Geekbench 6")
        new_clients = ("\n".join(c for c in clients if c.strip()) + "\n").encode("ascii")
        nodes[RAM_CLIENTS] = (*nodes[RAM_CLIENTS][:3], new_clients)

        rc_lines = [l for l in nodes[RAM_RC_JOBS][3].decode("ascii").splitlines() if l.strip()]
        if "/redwood/bin/dada-install-geekbench6" not in rc_lines:
            rc_lines.append("/redwood/bin/dada-install-geekbench6")
        new_rc = ("\n".join(rc_lines) + "\n").encode("ascii")
        nodes[RAM_RC_JOBS] = (*nodes[RAM_RC_JOBS][:3], new_rc)

        ramdisk = tools["make_ram"](nodes, root, volume, stage)
        ramdisk_bytes = ramdisk.read_bytes()

        # Round-trip verify ramdisk inventory
        check_nodes, _, _ = read_inventory(ramdisk_bytes, stage / "verify.apfs")
        assert check_nodes[RAM_METAL][3] == metal_bytes
        assert check_nodes[RAM_TURNIP][3] == turnip_bytes
        assert check_nodes[RAM_CLIENTS][3] == new_clients
        assert check_nodes[RAM_GB6][3] == gb6_bytes
        assert check_nodes[RAM_RC_JOBS][3] == new_rc
        assert {
            k: sha256(v[3]).digest()
            for k, v in check_nodes.items()
            if k not in modified and isinstance(v[3], bytes)
        } == originals

        kfile = stage / "kernel"
        kfile.write_bytes(kernel_bytes)

        d7 = pack_payload(packer, unpack, kfile, kernel_bytes, ramdisk, ramdisk_bytes, cmd_7c, out_7c, stage)
        d8u = pack_payload(packer, unpack, kfile, kernel_bytes, ramdisk, ramdisk_bytes, cmd_8c_usb, out_8c_usb, stage)
        d8r = pack_payload(packer, unpack, kfile, kernel_bytes, ramdisk, ramdisk_bytes, cmd_8c_rom, out_8c_raw, stage)
        crc = build_rom(d8r, out_8c_rom)
        out_8c_raw.unlink(missing_ok=True)

    print(f"7-core USB : {out_7c} ({len(d7)} B, sha256={sha256(d7).hexdigest()[:16]})")
    print(f"8-core USB : {out_8c_usb} ({len(d8u)} B, sha256={sha256(d8u).hexdigest()[:16]})")
    print(f"8-core ROM : {out_8c_rom} ({out_8c_rom.stat().st_size} B, crc32=0x{crc:08x})")
    print(f"7-core cmd : {cmd_7c}")
    print(f"8-core cmd : {cmd_8c_usb}")


if __name__ == "__main__":
    main()
