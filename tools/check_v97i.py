"""Read-only comparison of a local XNUP payload with the V97i build."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
REF = json.loads((ROOT / "versions/dada-port97i/verified97i.json").read_bytes())


def unpack(blob):
    if len(blob) < 32 or blob[:4] != b"XNUP" or struct.unpack_from("<I", blob, 4)[0] != len(blob)-8:
        raise ValueError("expected an XNUP .bin payload, not IPSW, boot.img or a raw kernel")
    parts = {}
    i = 8
    while i+24 <= len(blob):
        field, length, reserved = struct.unpack_from("<16sII", blob, i)
        i += 24
        name = field.rstrip(b"\0").decode("ascii")
        if not name:
            if length or reserved or i != len(blob) or not {"kernel", "cmdline", "ramdisk"} <= parts.keys():
                raise ValueError("invalid terminator or missing kernel, cmdline or ramdisk")
            return parts
        if reserved or name in parts or "\0" in name or i+length > len(blob):
            raise ValueError("invalid or duplicate XNUP entry")
        parts[name] = blob[i:i+length]
        i += (length+15) & ~15
    raise ValueError("truncated XNUP entries")


def compare_args(cmd, expected):
    if not cmd.endswith(b"\0") or b"\0" in cmd[:-1]:
        raise ValueError("invalid cmdline terminator")
    actual = {}
    for pair in cmd[:-1].decode("ascii").split():
        key, _, value = pair.partition("=")
        actual.setdefault(key, []).append(value)
    want = dict(item.split("=", 1) for item in expected.split())
    print("missing:", " ".join(sorted(want.keys() - actual.keys())) or "-")
    print("changed:", " ".join(k for k, v in want.items() if k in actual and actual[k] != [v]) or "-")
    print("extra keys:", len(actual.keys() - want.keys()))
    print("duplicate keys:", sum(len(values) > 1 for values in actual.values()))


def check_files(root):
    expected = json.loads((ROOT / "current/daily-files.json").read_bytes())
    failed = 0
    for name, digest in expected.items():
        f = (root / name.lstrip("/")).resolve()
        if not f.is_relative_to(root) or not f.is_file():
            print("missing or outside tree:", name)
        elif sha256(f.read_bytes()).hexdigest() != digest:
            print("different:", name)
        else:
            continue
        failed += 1
    print("daily file matches:", len(expected)-failed, "/", len(expected))
    return failed == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path, nargs="?")
    parser.add_argument("--profile", choices=REF["payloads"], default="daily")
    parser.add_argument("--daily-root", type=Path, help="already extracted daily RAM disk")
    args = parser.parse_args()
    if not args.payload and not args.daily_root:
        parser.error("provide a payload or --daily-root")
    ok = True
    if args.payload:
        ref = REF["payloads"][args.profile]
        data = args.payload.read_bytes()
        parts = unpack(data)
        for key, val, expected in (("kernel", parts["kernel"], REF["kernel"]),
                                   ("ramdisk", parts["ramdisk"], ref["ramdisk"]),
                                   ("payload", data, ref["sha256"])):
            print(key, "MATCH" if sha256(val).hexdigest() == expected else "DIFFERENT")
        compare_args(parts["cmdline"], ref["cmd"])
        ok = sha256(data).hexdigest() == ref["sha256"]
    if args.daily_root:
        ok = check_files(args.daily_root.resolve()) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        sys.exit(f"Cannot check input: {exc}")
