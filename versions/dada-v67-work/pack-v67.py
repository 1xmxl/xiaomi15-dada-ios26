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

KERNEL_PATH = Path("F:/dada-v66-work/dada-v66-kernel")
METAL_PATH = Path("F:/dada-v67-work/RedwoodMetal")
TURNIP_PATH = Path("F:/dada-v67-work/libvulkan_freedreno.dylib")

RAM_METAL = "/lib/RedwoodMetal.bundle/RedwoodMetal"
RAM_TURNIP = "/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib"
RAM_CLIENTS = "/lib/NativeAdrenoMetal.clients"

OUT_DIR = Path("F:/dada-v67-out")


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


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    kernel_bytes = KERNEL_PATH.read_bytes()
    metal_bytes = METAL_PATH.read_bytes()
    turnip_bytes = TURNIP_PATH.read_bytes()

    # Verify required v67 markers before packing
    for needle in (b"MC0/SH0/ACV", b"ufs_hfs_ready", b"dadafasttime"):
        assert needle in kernel_bytes, f"Missing kernel marker: {needle!r}"
    for needle in (b"adrenometal-v67-dada-perf", b"METAL2VULKAN_PSB_BOUNDS_CHECK", b"METAL2VULKAN_INLINE_ENCODE"):
        assert needle in metal_bytes, f"Missing RedwoodMetal marker: {needle!r}"
    for needle in (b"vk_icdGetInstanceProcAddr", b"tu_darwin_touch_host", b"TU_DARWIN_HOST_SELECTIVE", b"tu_pandora_render_stats"):
        assert needle in turnip_bytes, f"Missing Turnip marker: {needle!r}"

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
    cmd_7c = update_cmdline(old_cmd, eight_core=False, rom_only=False, epoch_now=epoch_now)
    cmd_8c_usb = update_cmdline(old_cmd, eight_core=True, rom_only=True, epoch_now=epoch_now)
    cmd_8c_rom = update_cmdline(old_cmd, eight_core=True, rom_only=True, epoch_now=epoch_now)

    assert "bootcpu=2" in cmd_7c.split()
    assert not any(t.startswith("bootcpu=") for t in cmd_8c_usb.split())
    assert "dadacpu_khz=0" in cmd_7c.split() and "dadagpu_mhz=0" in cmd_7c.split()

    out_7c = OUT_DIR / "dada-v67-usb.bin"
    out_8c_usb = OUT_DIR / "dada-v67-8core-usb.bin"
    out_8c_raw = OUT_DIR / "dada-v67-8core-rom-raw.bin"
    out_8c_rom = OUT_DIR / "dada-v67-8core-darwin-rom.img"

    with TemporaryDirectory(dir=OUT_DIR, prefix="pack-") as tmp:
        stage = Path(tmp)
        nodes, root, volume = read_inventory(base["ramdisk"], stage / "base.apfs")
        assert RAM_METAL in nodes and RAM_TURNIP in nodes and RAM_CLIENTS in nodes

        originals = {
            k: sha256(v[3]).digest()
            for k, v in nodes.items()
            if k not in (RAM_METAL, RAM_TURNIP, RAM_CLIENTS) and isinstance(v[3], bytes)
        }

        nodes[RAM_METAL] = (*nodes[RAM_METAL][:3], metal_bytes)
        nodes[RAM_TURNIP] = (*nodes[RAM_TURNIP][:3], turnip_bytes)

        clients = nodes[RAM_CLIENTS][3].decode("ascii").splitlines()
        if "Geekbench 6" not in clients:
            clients.append("Geekbench 6")
        new_clients = ("\n".join(c for c in clients if c.strip()) + "\n").encode("ascii")
        nodes[RAM_CLIENTS] = (*nodes[RAM_CLIENTS][:3], new_clients)

        ramdisk = tools["make_ram"](nodes, root, volume, stage)
        ramdisk_bytes = ramdisk.read_bytes()

        # Round-trip verify ramdisk inventory
        check_nodes, _, _ = read_inventory(ramdisk_bytes, stage / "verify.apfs")
        assert check_nodes[RAM_METAL][3] == metal_bytes
        assert check_nodes[RAM_TURNIP][3] == turnip_bytes
        assert check_nodes[RAM_CLIENTS][3] == new_clients
        assert {
            k: sha256(v[3]).digest()
            for k, v in check_nodes.items()
            if k not in (RAM_METAL, RAM_TURNIP, RAM_CLIENTS) and isinstance(v[3], bytes)
        } == originals

        kfile = stage / "kernel"
        kfile.write_bytes(kernel_bytes)

        d7 = pack_payload(packer, unpack, kfile, kernel_bytes, ramdisk, ramdisk_bytes, cmd_7c, out_7c, stage)
        d8 = pack_payload(packer, unpack, kfile, kernel_bytes, ramdisk, ramdisk_bytes, cmd_8c_usb, out_8c_usb, stage)
        d8_raw = pack_payload(packer, unpack, kfile, kernel_bytes, ramdisk, ramdisk_bytes, cmd_8c_rom, out_8c_raw, stage)
        crc = build_rom(d8_raw, out_8c_rom)
        out_8c_raw.unlink(missing_ok=True)

    # Copy proven B-slot autoboot image alongside v67 outputs
    boot_b_src = Path("F:/dada-v64-out/dada-v64-boot-b-autoboot.img")
    boot_b_dst = OUT_DIR / "dada-v67-boot-b-autoboot.img"
    if boot_b_src.exists():
        boot_b_dst.write_bytes(boot_b_src.read_bytes())

    print("=== v67 PACK VERIFIED OK ===")
    for p in (out_7c, out_8c_usb, out_8c_rom, boot_b_dst):
        if p.exists():
            b = p.read_bytes()
            print(f"  {p.name:36s} {len(b):10d} B  sha256={sha256(b).hexdigest()}")
    print(f"  DADABOOT CRC32 = {crc:#010x}")


if __name__ == "__main__":
    main()
