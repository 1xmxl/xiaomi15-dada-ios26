"""Build or check pinned Xiaomi 15 V98 DSU profiles. Offline by default."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct
import tempfile

from build_payload import assemble, reference, unpack
from dada_apfs import digest, require
from phone_test import DSU, LOADER, boot, verify


def variant(raw, kernel, mode):
    require(mode in ("three", "six"), "unknown profile")
    baseline = assemble(raw, "dsu")
    require(sha256(baseline).hexdigest() == DSU, "wrong reference")
    parts = unpack(assemble(raw, "dsu", kernel))
    for tag in (b"dada_framestats", b"dadascan_dd", b"dada: scan intervals"):
        require(tag in parts["kernel"], "missing V98 marker")
    cmd = parts["cmdline"][:-1].split()
    for key in (b"dadascan_dd", b"dada_framestats", b"ufs_write", b"ufs_native",
                b"var_store", b"dada_system", b"var_fs"):
        require(not any(arg.startswith(key + b"=") for arg in cmd), "unexpected baseline")
    cmd += [b"dada_framestats=1", b"dadascan_dd=1" if mode == "six" else b"dadascan_dd=0"]
    parts["cmdline"] = b" ".join(cmd) + b"\0"
    require(len(parts["cmdline"]) <= 920, "cmdline too long")
    body = b"".join(struct.pack("<16sII", k.encode(), len(v), 0) + v + bytes(-len(v) % 16)
                    for k, v in parts.items()) + bytes(24)
    blob = struct.pack("<4sI", b"XNUP", len(body)) + body
    require(len(blob) <= 128 * 1024**2 and unpack(blob) == parts, "bad XNUP")
    original = unpack(baseline)
    require(parts["ramdisk"] == original["ramdisk"], "RAM disk changed")
    require(parts["cmdline"].startswith(original["cmdline"][:-1] + b" "), "base args changed")
    verify(baseline, baseline, False)
    return blob


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--assets", type=Path, required=True)
    cli.add_argument("--kernel", type=Path, required=True)
    cli.add_argument("--mode", choices=["three", "six"], required=True)
    cli.add_argument("--file", type=Path, required=True)
    cli.add_argument("--build", action="store_true")
    cli.add_argument("--boot-installed-dsu", action="store_true",
                     help="Only for an already installed and verified 23G90 DSU volume")
    cli.add_argument("--fastboot", default="fastboot")
    args = cli.parse_args()
    if args.build and args.boot_installed_dsu:
        cli.error("build offline first")
    loader = args.assets / "dada92-usb.img"
    require(digest(loader) == LOADER, "wrong USB loader")
    raw = reference(args.assets / "dada97i-daily.bin")
    blob = variant(raw, args.kernel, args.mode)
    if args.build:
        with args.file.open("xb") as f:
            f.write(blob)
    require(args.file.read_bytes() == blob, "payload mismatch")
    print(args.mode, len(blob), sha256(blob).hexdigest())
    if args.boot_installed_dsu:
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "verified.bin"
            stage.write_bytes(blob)
            boot(args.fastboot, loader.resolve(), stage, "dsu", False)


if __name__ == "__main__":
    main()
