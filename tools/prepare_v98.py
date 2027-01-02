"""Materialize the experimental V98 source overlay without changing V97i."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from prepare_v97i import CURRENT, prepare

OVERLAY = CURRENT / "v98"


def verify(tree):
    base = json.loads((CURRENT / "sources.json").read_bytes())
    changes = json.loads((OVERLAY / "sources.json").read_bytes())
    for rel, expected in (base | changes).items():
        if hashlib.sha256((tree / rel).read_bytes()).hexdigest() != expected:
            raise ValueError(f"V98 source mismatch: {rel}")
    print(f"PASS {len(base | changes)} sources including {len(changes)} V98 files")


def build(source, output):
    if output.exists() or output.is_relative_to(source):
        raise ValueError("Choose a new directory outside the input tree")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        tree = Path(tmp) / "v98"
        prepare(source, tree)
        subprocess.run(["git", "init", "-q"], cwd=tree, check=True)
        cmd = ["git", "-c", "core.autocrlf=false", "apply"]
        patches = [OVERLAY / f"{name}.patch" for name in ("ipa", "wifi", "dpu", "fb")]
        subprocess.run([*cmd, "--check", *patches], cwd=tree, check=True)
        subprocess.run([*cmd, *patches], cwd=tree, check=True)
        shutil.copyfile(OVERLAY / "DadaFrameIntervals.h", tree / "iokit/Kernel/DadaFrameIntervals.h")
        verify(tree)
        shutil.rmtree(tree / ".git")
        tree.rename(output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", nargs="?", type=Path)
    args = cli.parse_args()
    if args.output:
        build(args.source.resolve(), args.output.resolve())
    else:
        verify(args.source.resolve())
