"""Run in a fresh unpacked V98 link directory on the original Linux build host."""
from pathlib import Path
import hashlib
import os
import shlex
import subprocess

BASE_HASH = "192787a7a194cedb260460b6f531c817f2c9fb503b5dbe0a194a91d08f9038d4"
OLD_ROOT = "/mnt/ios26-build/xnu-v64/obj/DEVELOPMENT_ARM64_BCM2837/"


def link(name, objects, opts, ld):
    filelist = Path(name + ".list")
    filelist.write_text("".join(str(Path.cwd() / f) + "\n" for f in objects))
    Path(name).mkdir()
    out = Path(name) / ("radio97i-kernel" if name == "control" else "radio98-kernel")
    subprocess.run([
        "/usr/bin/clang-21", "--driver-mode=g++", "-target", "arm64e-apple-ios26.0",
        "--ld-path=" + str(ld), "-w", *opts, f"-Wl,-filelist,{filelist.resolve()}",
        "ios26-firehose.a", "ios26-pthread.a", "-o", str(out),
    ], check=True)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(name, digest, flush=True)
    return digest


def main():
    os.environ["TMPDIR"] = str(Path.cwd())
    ld = Path(os.environ["LD64"]).resolve(strict=True)
    args = shlex.split(Path("flags").read_text().strip("\n\x00"))
    opts = [arg.replace(OLD_ROOT, str(Path.cwd()) + "/") for arg in args[1:]
            if not arg.startswith("-miphoneos-version-min=")]
    objects = Path("inputs").read_text().splitlines()
    changes = dict(row.split() for row in Path("replace").read_text().splitlines())
    base = {"port85-MiniIOMobileFramebuffer.cpo", "port85-hakios_dada_dpu.o",
            "port85-hakios_ipa_v55.o", "hakios_dada_wifi.o"}
    allowed = (base, base | {"redwood_ufs.o", "redwood_ufshc.o"})
    names = {Path(k).name for k in changes}
    if (len(objects) != 1146 or names not in allowed or len(names) != len(changes)
            or not changes.keys() <= set(objects)
            or any(v != "new/" + Path(k).name for k, v in changes.items())):
        raise ValueError("unexpected V98 object list or replacements")
    if link("control", objects, opts, ld) != BASE_HASH:
        raise ValueError("V97i baseline mismatch")
    updated = [changes.get(key, key) for key in objects]
    if link("v98", updated, opts, ld) != link("v98-repeat", updated, opts, ld):
        raise ValueError("non-reproducible kernel")


if __name__ == "__main__":
    main()
