"""Build the v70 GPU allocation and submission changes on the Linux VM."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess


WORK = Path(__file__).resolve().parent
ROOT = WORK.parent
PREVIOUS = ROOT / "dada-v69-performance"
KERNEL = ROOT / "dada-v68"
SOURCE = ROOT / "xnu-v64/src/iokit/Kernel"
XNU = ROOT / "xnu-v64/obj/DEVELOPMENT_ARM64_BCM2837"


def kernel():
    source = WORK / "RedwoodGPU.cpp"
    source.write_bytes((KERNEL / source.name).read_bytes())
    obj = WORK / "RedwoodGPU.cpo"
    record = json.loads((XNU / "iokit/DEVELOPMENT/RedwoodGPU.cpo.json").read_text().strip().rstrip(","))
    args = record["arguments"]
    args[0] = "/usr/bin/clang-21"
    args[1:1] = ["-iquote", str(SOURCE)]
    args[args.index(record["file"])] = str(source)
    args[args.index("-o") + 1] = str(obj)
    for flag in ("-MF", "-MJ"):
        if flag in args:
            args[args.index(flag) + 1] = str(obj) + flag
    subprocess.run(args, cwd=record["directory"], check=True)

    link_list = WORK / "link.filelist"
    manifest = (PREVIOUS / link_list.name).read_text().splitlines()
    previous_gpu = str(KERNEL / obj.name)
    assert manifest.count(previous_gpu) == 1
    manifest[manifest.index(previous_gpu)] = str(obj)
    link_list.write_text("\n".join(manifest) + "\n")
    flags = shlex.split((XNU / ".LDFLAGS").read_text().strip("\x00\n"))
    libs = Path("/mnt/dada-gpt-ios26-20261206/merge-dec07/v53")
    subprocess.run([
        *flags, f"-Wl,-filelist,{link_list}",
        str(libs / "ios26-firehose.a"), str(libs / "ios26-pthread.a"),
        "-o", str(WORK / "dada-v70-kernel"),
    ], cwd=XNU, env={**os.environ, "DADA_XNU_CLANG": "/usr/bin/clang-21"}, check=True)


def turnip():
    spec = importlib.util.spec_from_file_location("v69_build", PREVIOUS / "build.py")
    previous = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(previous)
    previous.WORK = WORK
    previous.build_turnip()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("component", choices=("kernel", "turnip"))
    {"kernel": kernel, "turnip": turnip}[parser.parse_args().component]()
