#!/usr/bin/env python3
"""Pack dada-v71-clean-usb.bin (7-core USB live image) and verify round-trip."""

from hashlib import sha256
import os
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
import time


WORK = Path("F:/dada-v71-work")
OUT_DIR = Path("F:/dada-v71-out")
PROJECT = Path("G:/15系统/ios26-dada")

BASE_USB = Path(
    "C:/Users/LOCAL_USER/Documents/Codex/2026-12-10/codex-threads-01a258be-8f7a-75e2-98f1-4/outputs/dada-v68-icons-usb.bin"
)
KERNEL_PATH = WORK / "dada-v71-kernel"
METAL_PATH = WORK / "RedwoodMetal"
TURNIP_PATH = Path(
    "C:/Users/LOCAL_USER/Documents/Codex/2026-12-10/codex-threads-01a258be-8f7a-75e2-98f1-4/work/v70-performance/libvulkan_freedreno.dylib"
)

RAM_METAL = "/lib/RedwoodMetal.bundle/RedwoodMetal"
RAM_TURNIP = "/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    kernel_bytes = KERNEL_PATH.read_bytes()
    metal_bytes = METAL_PATH.read_bytes()
    turnip_bytes = TURNIP_PATH.read_bytes()

    for needle in (
        b"dadafasttime",
        b"dadagpu_fence_irq",
        b"gpu_surface_coherent",
        b"dadaddr_mc0",
        b"gemNew rejected size",
    ):
        assert needle in kernel_bytes, f"Missing kernel marker: {needle!r}"

    os.chdir(PROJECT)
    tools = run_path("F:/15-ios-2/metal-encode-20261204/pack.py")
    ref = run_path("F:/dada-v64-work/pack-v64.py")
    unpack = tools["ctx"]["unpack"]
    read_inventory = tools["ctx"]["read_inventory"]
    make_ram = tools["make_ram"]
    pack_payload = ref["pack_payload"]
    packer = ref["PACKER"]

    base = unpack(BASE_USB)
    old_cmd = base["cmdline"].rstrip(b"\0").decode("ascii")
    epoch_now = int(time.time())
    tokens = [
        f"epoch={epoch_now}" if t.startswith("epoch=") else t
        for t in old_cmd.split()
    ]
    cmd = " ".join(tokens)
    assert "bootcpu=2" in tokens
    assert "dadacpu_khz=0" in tokens and "dadagpu_mhz=0" in tokens
    assert "dada_compositor=2" in tokens

    out_usb = OUT_DIR / "dada-v71-clean-usb.bin"
    with TemporaryDirectory(dir=OUT_DIR, prefix="v71-pack-") as tmp:
        stage = Path(tmp)
        nodes, root, volume = read_inventory(base["ramdisk"], stage / "base.apfs")
        assert "/bin/dada-install-geekbench6" in nodes
        patched = dict(nodes)
        patched[RAM_METAL] = (*nodes[RAM_METAL][:3], metal_bytes)
        patched[RAM_TURNIP] = (*nodes[RAM_TURNIP][:3], turnip_bytes)

        ram_file = make_ram(patched, root, volume, stage)
        ram_bytes = ram_file.read_bytes()
        k_file = stage / "kernel"
        k_file.write_bytes(kernel_bytes)
        pending = stage / "dada-v71-clean-usb.bin"
        assemble = stage / "assemble"
        assemble.mkdir()

        pack_payload(packer, unpack, k_file, kernel_bytes, ram_file, ram_bytes, cmd, pending, assemble)

        # Round-trip verify
        res = unpack(pending)
        assert res["kernel"] == kernel_bytes
        assert res["cmdline"].rstrip(b"\0").decode("ascii") == cmd
        rebuilt, r_root, r_vol = read_inventory(res["ramdisk"], stage / "verify.apfs")
        assert (r_root, r_vol) == (root, volume)
        changed = {k for k in nodes.keys() | rebuilt.keys() if nodes.get(k) != rebuilt.get(k)}
        assert changed == {RAM_METAL, RAM_TURNIP}, f"Unexpected ramdisk diff: {changed}"
        assert rebuilt[RAM_METAL][3] == metal_bytes
        assert rebuilt[RAM_TURNIP][3] == turnip_bytes

        pending.replace(out_usb)

    print(f"PACKED & VERIFIED: {out_usb} ({out_usb.stat().st_size} bytes)")
    print(f"  SHA256: {sha256(out_usb.read_bytes()).hexdigest()}")
    print(f"  Kernel: {len(kernel_bytes)} B")
    print(f"  Metal : {len(metal_bytes)} B")
    print(f"  Turnip: {len(turnip_bytes)} B")
    print(f"  Cmd   : {cmd}")


if __name__ == "__main__":
    main()
