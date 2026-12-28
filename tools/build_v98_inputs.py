"""Compile V98 deltas against a trusted local V97i cache for the Linux linker."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

from prepare_v98 import verify

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "versions/dada-port97i"
OBJ = "ios26-build/xnu-v64/obj/DEVELOPMENT_ARM64_BCM2837"
UNITS = (
    "iokit/Kernel/MiniIOMobileFramebuffer.cpp",
    "bsd/dev/hakios_dada_dpu.c",
    "bsd/dev/hakios_ipa_v55.c",
    "bsd/dev/hakios_dada_wifi.c",
)


def dual_sources(source, tmp):
    overlay = ROOT / "current/v98"
    expected = json.loads((overlay / "dual32.json").read_bytes())
    if set(expected) != {"bsd/dev/redwood_ufs.c", "bsd/dev/redwood_ufshc.c"}:
        raise ValueError("unexpected Dual32 files")
    for rel in expected:
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / rel, tmp / rel)
    subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
    subprocess.run(["git", "-c", "core.autocrlf=false", "apply", overlay / "dual32.patch"],
                   cwd=tmp, check=True)
    for rel, digest in expected.items():
        if hashlib.sha256((tmp / rel).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Dual32 source mismatch: {rel}")
    return tuple(expected)


def compile_units(args, tmp):
    resource = subprocess.check_output([args.clang, "-print-resource-dir"], text=True).strip()

    def translate(value):
        value = re.sub(r"/home/[^/]+/dada/features-r3/kernel/support/xnu-deps",
                       (ROOT / "base-dada/base/xnu-deps").as_posix(), value)
        return (value.replace("/mnt/ios26-build/xnu-v64/src", args.source.as_posix())
                .replace("/mnt/", args.cache.as_posix() + "/")
                .replace("/usr/lib/llvm-21/lib/clang/21", Path(resource).as_posix()))

    units = {}
    extra = dual_sources(args.source, tmp) if args.dual32 else ()
    for rel in UNITS + extra:
        src = (tmp if rel in extra else args.source) / rel
        name = src.stem + (".cpo" if src.suffix == ".cpp" else ".o")
        directory = args.cache / OBJ / rel.split("/")[0] / "DEVELOPMENT"
        # IPA was added later. Use the DPU compilation record for this BSD driver.
        record = "hakios_dada_dpu.o" if name == "hakios_ipa_v55.o" else name
        rec = json.loads((directory / (record + ".json")).read_text().strip().rstrip(","))
        options = rec["arguments"][1:]
        options[options.index(rec["file"])] = src.as_posix()
        for opt in ("-o", "-MF", "-MJ"):
            if opt in options:
                options[options.index(opt) + 1] = (tmp / (name if opt == "-o" else name + opt)).as_posix()
        includes = ["-I" + (args.source / x).as_posix()
                    for x in ("bsd", "bsd/dev", "osfmk", "iokit", "libkern", "pexpert")]
        flags = [translate(a) for a in options if not a.startswith("--ld-path=")]
        subprocess.run([args.clang, *includes, "-ferror-limit=3", "-I" + tmp.as_posix(), *flags],
                       cwd=translate(rec["directory"]), check=True)
        units[name] = tmp / name
    return units


def package(args, tmp, units):
    hashes = json.loads((REF / "radio97i.json").read_bytes())
    inputs = (REF / "radio97i.filelist").read_text().splitlines()
    if len(inputs) != 1146:
        raise ValueError("unexpected input count")
    files, changes = [], []
    with tarfile.open(tmp / "inputs.tgz", "w:gz", compresslevel=1) as archive:
        for index, key in enumerate(inputs):
            path = args.cache / key.removeprefix("/mnt/")
            if not path.exists():
                path = args.ports / key.removeprefix("/mnt/ios26-build/")
            if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[key]:
                raise ValueError(f"baseline object mismatch: {key}")
            rel = f"o/{index}/{path.name}"
            archive.add(path, rel)
            files.append(rel)
            replace = units.pop(path.name.removeprefix("port85-"), None)
            if replace:
                archive.add(replace, "new/" + path.name)
                changes.append(rel + " new/" + path.name)
        if units or len(changes) != len(UNITS) + (2 if args.dual32 else 0):
            raise ValueError("missing replacements")
        for name, lines in (("inputs", files), ("replace", changes)):
            (tmp / name).write_bytes(("\n".join(lines) + "\n").encode())
            archive.add(tmp / name, name)
        archive.add(Path(__file__).with_name("v98_link.py"), "link.py")
        archive.add(args.cache / OBJ / ".LDFLAGS", "flags")
        for name in ("all-alias.exp", "symbolsets.plist"):
            archive.add(args.cache / OBJ / name, name)
        for name in ("ios26-firehose.a", "ios26-pthread.a"):
            archive.add(args.cache / "dada-gpt-ios26-20261206/merge-dec07/v53" / name, name)
    (tmp / "inputs.tgz").rename(args.output)
    print(f"Verified {len(files)} objects, replaced {len(changes)} in {args.output}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("source", "cache", "ports", "output"):
        cli.add_argument("--" + option, type=lambda p: Path(p).resolve(), required=True)
    cli.add_argument("--clang", default="clang")
    cli.add_argument("--dual32", action="store_true", help="Use the 20 + 12 GiB storage layout")
    args = cli.parse_args()
    if args.output.exists():
        cli.error("choose a new output file")
    verify(args.source)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as directory:
        tmp = Path(directory)
        package(args, tmp, compile_units(args, tmp))
