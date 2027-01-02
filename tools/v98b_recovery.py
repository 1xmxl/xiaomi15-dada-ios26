"""Offline Dual32 recovery XNUP. Only for the existing 12 GiB HFSX test volume."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path, PurePosixPath
import struct
from tempfile import TemporaryDirectory
import time

from build_autoboot_rom import READ_LIMIT, pack_xnup, unpack_xnup, update_cmdline
from build_payload import repack
from dada_apfs import inode, require, volume
from v98_dual32 import KERNEL

INPUT = "8ce3dbbf16b180984165407e5102e3585826dbc0c278ecc7eee2ae4feef2d675"
SEED = "7c8a375699fbbbd56ec83dbfea80e37ba001c4ce880be99c4ffbdc0d0e33c504"


def sorted_manifest(vol):
    data = inode(vol, "/etc/var.skel").contents()
    require(sha256(data).hexdigest() ==
            "396d15c0a7ebb375fba48b03f2b1bcad76a886c0b4e3e8be2439dae983fc76d6", "unexpected template")
    rows = [line.split("\t") for line in data.decode().splitlines()]
    require(Counter(r[0] for r in rows) == {"d": 200, "f": 20, "l": 2}, "unexpected entries")
    rows.sort(key=lambda r: r[4].count("/") if r[0] == "d" else 1000)
    seen, migrations = {"/private"}, 0
    for row in rows:
        dst = row[2] if row[0] == "l" else row[4]
        require(str(PurePosixPath(dst).parent) in seen, "missing parent " + dst)
        if row[0] == "d":
            seen.add(dst)
        elif row[0] == "f":
            content = inode(vol, row[5]).contents()
            require(content and len(row[5]) < 247, "bad seed " + dst)
            if "migration" in dst.lower():
                require(sha256(content).hexdigest() == SEED, "unexpected migration template")
                migrations += 1
    result = "".join("\t".join(r) + "\n" for r in rows).encode()
    require(migrations == 7 and len(result) == len(data) < 32768 and
            sorted(result.splitlines()) == sorted(data.splitlines()), "template changed")
    return result


def macho(data, kind):
    magic, arch, sub, k, count, size, flags, _ = struct.unpack_from("<8I", data)
    require((magic, arch, sub, k) == (0xfeedfacf, 0x100000c, 0x80000002, kind)
            and flags & 1 and size <= len(data)-32, "wrong Mach-O")
    off, commands, libs = 32, set(), []
    for _ in range(count):
        cmd, length = struct.unpack_from("<II", data, off)
        require(length >= 8 and off + length <= 32 + size, "invalid command size")
        commands.add(cmd)
        if cmd in (12, 13, 0x80000018, 0x8000001f):
            libs.append((cmd, data[off+24:off+length].rstrip(b"\0")))
        if cmd == 0x1d:
            pos, n = struct.unpack_from("<II", data, off+8)
            require(pos+n <= len(data) and n > 8 and data[pos:pos+4] == b"\xfa\xde\x0c\xc0",
                    "invalid signature container")
        off += length
    require(off == 32 + size and 0x1d in commands, "missing signature")
    if kind == 2:
        require(5 in commands and 14 not in commands and not flags & 4 and not libs, "expected static init")
    return libs


def prepare(source, init, library, *, persona=None, migration_activity=False, install_repair=False):
    raw = source.read_bytes()
    require(sha256(raw).hexdigest() == INPUT, "need the original Dual32 three-slot USB debug XNUP")
    parts = unpack_xnup(raw)
    require(sha256(parts["kernel"]).hexdigest() == KERNEL, "kernel mismatch")
    executable, dylib = init.read_bytes(), library.read_bytes()
    persona_bytes = persona.read_bytes() if persona else None
    require(not install_repair or migration_activity, "install repair needs migration activity")
    require((b"bootdiag: IX verified=" in executable) == install_repair
            and (b"IX root=" in dylib) == install_repair, "install repair build flag mismatch")
    macho(executable, 2)
    require(all(x in executable for x in (b"Dual32 stopped", b"bootdiag: seeds", b".v98b-original"))
            and not any(x in executable for x in (b"newfs_hfs", b"fsck_hfs", b"/bin/var_store",
                        b"mount a memory filesystem on /private/var")), "unsafe init profile")
    require(b"dada.bootdiag" in dylib and b"bootdiag=1" in dylib and b"D123 double" not in dylib
            and b"redwood: exit" not in dylib, "wrong library profile")
    with TemporaryDirectory() as td:
        tmp = Path(td)
        disk, out, manifest = tmp / "base.apfs", tmp / "new.apfs", tmp / "var.skel"
        disk.write_bytes(parts["ramdisk"])
        replacements = ["/sbin/init=" + str(init), "/etc/var.skel=" + str(manifest),
                        "/lib/libredwood26.dylib=" + str(library)]
        require((b"V98c worker" in dylib) == migration_activity, "diagnostic build flag mismatch")
        copies = []
        with volume(disk) as vol:
            manifest.write_bytes(sorted_manifest(vol))
            previous = inode(vol, "/lib/libredwood26.dylib").contents()
            require(macho(previous, 6) == macho(dylib, 6), "library dependencies changed")
            if persona_bytes is not None:
                prev_p = inode(vol, "/lib/libredwood26_persona.dylib").contents()
                require(macho(prev_p, 6) == macho(persona_bytes, 6), "persona dependencies changed")
                replacements.append("/lib/libredwood26_persona.dylib=" + str(persona))
            if migration_activity:
                conf = inode(vol, "/etc/inject.conf").contents()
                prefix = b"/redwood/lib/libredwood26.dylib backboardd SpringBoard PosterBoard"
                jobs = b" com.apple.datamigrator com.apple.migrationpluginwrapper"
                require(conf.startswith(prefix + b";") and
                        all(x in dylib and x not in conf for x in jobs.split()), "unexpected diagnostic jobs")
                profile = tmp / "diagnostic.conf"
                config = prefix + jobs + conf[len(prefix):]
                # Dual32 uses the 512-byte field in the compiled V97i kernel.
                # Keep all jobs and the original files, including their metadata.
                for role in ("settings", "persona"):
                    original, short = "libredwood26_" + role + ".dylib", role[0] + ".dylib"
                    require(config.count(original.encode()) == 1, "unexpected library list")
                    config = config.replace(original.encode(), short.encode())
                    copies.append((original, short))
                require(len(config.rstrip(b" \n")) + 1 < 512 and b"\0" not in config,
                        "profile too long for Dual32 kernel")
                profile.write_bytes(config)
                replacements.append("/etc/inject.conf=" + str(profile))
        repack(disk, out, replacements, library_copies=copies)
        parts["ramdisk"] = out.read_bytes()
    return parts


def timed(parts):
    args = parts["cmdline"][:-1].decode("ascii")
    cmd = update_cmdline(args, add_args=["bootdiag=1", "epoch=" + str(int(time.time()))])
    tokens = cmd.split()
    require(all(tokens.count(x) == 1 for x in ("bootcpu=2", "ufs=2", "ufs_native=1", "ufs_write=1",
                "var_fs=hfs", "dada_system=darwin", "dadascan_dd=0", "bootdiag=1"))
            and not any(x.startswith(("dsu=", "sample=0")) for x in tokens), "wrong launch profile")
    return {**parts, "cmdline": cmd.encode("ascii") + b"\0"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "init", "library", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--persona", type=Path, help="Optional updated libredwood26_persona.dylib")
    parser.add_argument("--migration-activity", action="store_true", help="V98c self-sampling diagnostic build")
    parser.add_argument("--install-repair", action="store_true", help="V98d paired init and installation observer")
    a = parser.parse_args()
    parts = timed(prepare(a.source, a.init, a.library, persona=a.persona, migration_activity=a.migration_activity,
                          install_repair=a.install_repair))
    blob = pack_xnup(parts)
    require(len(blob) <= READ_LIMIT, "USB payload too large")
    with a.output.open("xb") as f:
        f.write(blob)
    require(unpack_xnup(a.output.read_bytes()) == parts, "readback failed")
    print("Dual32 USB only", len(blob), sha256(blob).hexdigest(), "cmdline", len(parts["cmdline"])-1)


if __name__ == "__main__":
    main()
