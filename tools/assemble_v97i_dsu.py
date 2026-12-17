"""Reassemble and verify the split V97i DSU system gzip."""
from __future__ import annotations
import argparse
import hashlib
from pathlib import Path

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("first", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    first = args.first.resolve()
    if not first.name.endswith(".part01"):
        raise SystemExit("expected a .part01 file")
    prefix = first.name[:-7]
    parts = []
    i = 1
    while True:
        path = first.with_name(f"{prefix}.part{i:02d}")
        if not path.is_file():
            break
        parts.append(path)
        i += 1
    if not parts:
        raise SystemExit("no parts found")
    out = (args.output or first.with_name(prefix)).resolve()
    if out in parts or out.exists():
        raise SystemExit(f"output already exists: {out}")
    digest = hashlib.sha256()
    with out.open("xb") as target:
        for n, path in enumerate(parts, 1):
            part_hash = hashlib.sha256()
            with path.open("rb") as source:
                while chunk := source.read(1024 * 1024):
                    part_hash.update(chunk)
                    digest.update(chunk)
                    target.write(chunk)
            print(f"part {n:02d}: {part_hash.hexdigest()}  {path.name}")
    print(f"complete: {digest.hexdigest()}  {out.name}  {out.stat().st_size} bytes")

if __name__ == "__main__":
    main()
