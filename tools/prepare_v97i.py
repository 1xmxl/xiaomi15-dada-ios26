"""Prepare V97i sources in a NEW directory. No SDK, network or device access."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CURRENT = ROOT / "current"


def verify(tree):
    expected = json.loads((CURRENT / "sources.json").read_bytes())
    for name, digest in expected.items():
        if hashlib.sha256((tree / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"source mismatch: {name}")
    print(f"PASS {len(expected)} V97i source files")


def prepare(source, dest):
    if dest.exists() or dest.is_relative_to(source):
        raise ValueError("Choose a new output path outside the input tree")
    if not (source / "osfmk/arm64/genassym.c").is_file():
        raise ValueError("Expected a clean xnu-12377.121.6 source directory")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tree = Path(tmp) / "src"
        shutil.copytree(source, tree, symlinks=True, ignore=shutil.ignore_patterns(".git", "BUILD"))
        # Keep git apply independent of any enclosing checkout.
        subprocess.run(["git", "init", "-q"], cwd=tree, check=True)
        for patch in (ROOT / "base-dada/kernel/xnu-12377.121.6-dada.patch",
                      CURRENT / "v97i-from-base.patch"):
            subprocess.run(["git", "-c", "core.autocrlf=false", "apply",
                            "--whitespace=nowarn", patch], cwd=tree, check=True)
        shutil.copytree(CURRENT / "hfs", tree / "bsd/hfs")
        shutil.copyfile(CURRENT / "v64_dev_stubs.c", tree / "osfmk/kern/v64_dev_stubs.c")
        verify(tree)
        shutil.rmtree(tree / ".git")
        tree.rename(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    args = parser.parse_args()
    if args.output:
        prepare(args.source.resolve(), args.output.resolve())
    else:
        verify(args.source.resolve())
