"""Offline, device-specific 20 GiB darwin + 12 GiB HFSX DADABOOT builder."""
from pathlib import Path
from hashlib import sha256
import argparse

from build_autoboot_rom import (pack_xnup, unpack_xnup, wrap_dadaboot, unwrap_dadaboot,
                                update_cmdline, FIRST_LBA, DARWIN_BLOCKS, LOG_LBA)
from build_payload import assemble, reference
from dada_apfs import require

KERNEL = "f3c0e10827ef2abbaed818a818c107bf300d9f338a1984134f6835c7efd9d8af"


def build(daily, kernel, mode, *, repair_manifest=False):
    require(mode in ("three", "six"), "unknown display mode")
    raw = reference(daily)
    parts = unpack_xnup(assemble(raw, "daily", kernel))
    require(sha256(parts["kernel"]).hexdigest() == KERNEL, "wrong Dual32 kernel")
    require(parts["ramdisk"] == unpack_xnup(raw)["ramdisk"], "RAM disk changed")
    if repair_manifest:
        from v98_var_manifest import repaired_ramdisk
        parts["ramdisk"] = repaired_ramdisk(parts["ramdisk"])
    cmd = update_cmdline(parts["cmdline"][:-1].decode("ascii"), standalone=True,
                         add_args=["dada_framestats=1", "dadascan_dd=" + str(int(mode == "six"))])
    args = cmd.split()
    require(all(args.count(a) == 1 for a in ("ufs=2", "ufs_native=1", "ufs_native_only=1",
            "ufs_write=1", "var_fs=hfs", "var_store=1", "dada_system=darwin")), "wrong layout")
    require(not any(a.startswith(("bootcpu=", "dsu=")) for a in args), "invalid arguments")
    parts["cmdline"] = cmd.encode("ascii") + b"\0"
    rom = wrap_dadaboot(pack_xnup(parts))
    require(unwrap_dadaboot(rom)[1] == parts, "ROM verification failed")
    require(19901186048 <= LOG_LBA * 4096 < FIRST_LBA * 4096, "APFS overlaps log or ROM")
    require(FIRST_LBA * 4096 + len(rom) <= DARWIN_BLOCKS * 4096 == 20 * 1024**3, "ROM overflow")
    return rom


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("daily", "kernel", "output"):
        cli.add_argument("--" + arg, type=Path, required=True)
    cli.add_argument("--mode", choices=["three", "six"], default="three")
    cli.add_argument("--repair-manifest", action="store_true",
                     help="use the compact V98a var.skel for the 16 KiB init reader")
    args = cli.parse_args()
    img = build(args.daily, args.kernel, args.mode, repair_manifest=args.repair_manifest)
    with args.output.open("xb") as f:
        f.write(img)
    require(args.output.read_bytes() == img, "file readback mismatch")
    print(args.mode, len(img), sha256(img).hexdigest())
