"""Repack the V98 daily RAM disk for the original init's 16 KiB reader."""
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from build_payload import repack
from dada_apfs import inode, require, volume


def compact_manifest(data):
    require(sha256(data).hexdigest() ==
            "396d15c0a7ebb375fba48b03f2b1bcad76a886c0b4e3e8be2439dae983fc76d6",
            "unexpected daily var.skel")
    rows = [line.split("\t") for line in data.decode().splitlines()]
    dirs = [r for r in rows if r[0] == "d"]
    # Omit only empty SoundScapes localization directories. Never remove files.
    omitted = [r for r in dirs if "/com_apple_MobileAsset_SoundScapesPickerAssets/" in r[4]
               and "/AssetData/Resources/" in r[4] and r[4].endswith(".lproj")]
    require(len(omitted) == 38, "unexpected locale list")
    ordered = sorted((r for r in dirs if r not in omitted), key=lambda r: r[4].count("/"))
    ordered += [r for r in rows if r[0] != "d"]
    seen = {"/private"}
    for row in ordered:
        dst = row[2] if row[0] == "l" else row[4]
        require(str(PurePosixPath(dst).parent) in seen, "missing parent: " + dst)
        if row[0] == "d":
            seen.add(dst)
    result = "".join("\t".join(r) + "\n" for r in ordered).encode()
    require(len(result) < 16383 and sum(r[0] == "f" for r in ordered) == 20,
            "incomplete daily skeleton")
    return result


def repaired_ramdisk(raw):
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        original, updated = base / "original.apfs", base / "updated.apfs"
        manifest = base / "var.skel"
        original.write_bytes(raw)
        with volume(original) as vol:
            data = compact_manifest(inode(vol, "/etc/var.skel").contents())
            for row in data.decode().splitlines():
                if row.startswith("f\t"):
                    require(inode(vol, row.split("\t")[5]).size > 0, "empty seed")
        manifest.write_bytes(data)
        repack(original, updated, ["/etc/var.skel=" + str(manifest)])
        return updated.read_bytes()
