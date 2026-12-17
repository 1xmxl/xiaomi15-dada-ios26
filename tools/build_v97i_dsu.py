"""Convert the pinned V97i daily XNUP to the temporary DSU profile, offline."""
import argparse
import hashlib
from pathlib import Path
import struct
from check_v97i import REF, unpack

DROP = {"ufs_native=1", "ufs_write=1", "var_store=1", "dada_system=darwin", "var_fs=hfs"}


def build(raw):
    daily = REF["payloads"]["daily"]
    if hashlib.sha256(raw).hexdigest() != daily["sha256"]:
        raise ValueError("expected the original V97i daily payload")
    parts = unpack(raw)
    args = daily["cmd"].split()
    if not DROP.issubset(args) or not {"rd=md0", "ufs=2"}.issubset(args):
        raise ValueError("unexpected daily storage profile")
    parts["cmdline"] = " ".join(x for x in args if x not in DROP).encode("ascii") + b"\0"
    body = bytearray()
    for key, value in parts.items():
        body += struct.pack("<16sII", key.encode(), len(value), 0)
        body += value + bytes(-len(value) % 16)
    body += bytes(24)
    packed = struct.pack("<4sI", b"XNUP", len(body)) + body
    if unpack(packed) != parts:
        raise ValueError("XNUP round trip failed")
    return packed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("daily", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = build(args.daily.read_bytes())
    with args.output.open("xb") as f:
        f.write(data)
    print(hashlib.sha256(data).hexdigest(), args.output)

