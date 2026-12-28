"""Pack, verify, and unpack DADABOOT standalone ROM images for Xiaomi 15 (dada).

Self-contained Python 3.10+ standard-library tool matching XNULoader's
write_dada_disk_payload() checks for B-slot computer-free boot from the darwin
partition. Never accesses or flashes any device.
"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import struct
import sys
import zlib

BLOCK_SIZE = 4096
MAGIC = b"DADABOOT"
XNUP_MAGIC = b"XNUP"
FIRST_LBA = 5_061_120
LOG_LBA = 5_060_608
DARWIN_BLOCKS = 5_242_880
READ_LIMIT = 128 * 1024 * 1024
MAX_CMDLINE_BYTES = 1024 - 91 - 1

BOOT_MAGIC = b"ANDROID!"
BOOT_V4_HEADER_SIZE = 4096


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def new_output(path):
    require(not os.path.lexists(path), f"output already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)


def unpack_xnup(blob):
    """Parse and validate an XNUP payload, returning an ordered name->bytes dict."""
    require(
        len(blob) >= 32
        and blob[:4] == XNUP_MAGIC
        and struct.unpack_from("<I", blob, 4)[0] == len(blob) - 8,
        "expected an XNUP .bin payload",
    )
    parts = {}
    offset = 8
    while offset + 24 <= len(blob):
        field, length, reserved = struct.unpack_from("<16sII", blob, offset)
        offset += 24
        name = field.rstrip(b"\0").decode("ascii")
        if not name:
            require(
                length == 0
                and reserved == 0
                and offset == len(blob)
                and {"kernel", "cmdline", "ramdisk"} <= parts.keys(),
                "invalid XNUP terminator or missing kernel, cmdline, or ramdisk",
            )
            return parts
        require(
            reserved == 0
            and name not in parts
            and "\0" not in name
            and offset + length <= len(blob),
            f"invalid or duplicate XNUP entry: {name}",
        )
        parts[name] = blob[offset : offset + length]
        offset += (length + 15) & ~15
    raise ValueError("truncated XNUP entries")


def pack_xnup(parts):
    """Serialize validated XNUP parts and verify round-trip equality."""
    body = bytearray()
    for name, value in parts.items():
        encoded = name.encode("ascii")
        require(len(encoded) <= 16 and "\0" not in name, f"invalid entry name: {name}")
        body += struct.pack("<16sII", encoded, len(value), 0)
        body += value
        body += bytes(-len(value) % 16)
    body += bytes(24)
    result = struct.pack("<4sI", XNUP_MAGIC, len(body)) + bytes(body)
    require(unpack_xnup(result) == parts, "XNUP round-trip mismatch")
    return result


def update_cmdline(cmdline, *, override=None, remove_keys=(), add_args=(), standalone=False):
    """Apply optional cmdline edits and enforce the loader's 1024-byte buffer cap."""
    text = override if override is not None else cmdline
    tokens = text.split()
    drop = set(remove_keys)
    if standalone:
        # Release CPU 0 to XNU for full 8-core boot and enforce native UFS storage.
        tokens = [t for t in tokens if not t.startswith("bootcpu=")]
        if "ufs_native_only=1" not in tokens:
            tokens.append("ufs_native_only=1")
    if drop:
        tokens = [t for t in tokens if t not in drop and t.split("=", 1)[0] not in drop]
    for item in add_args:
        require(item and not any(ch.isspace() for ch in item), f"invalid boot arg: {item!r}")
        key = item.split("=", 1)[0]
        if "=" in item:
            tokens = [t for t in tokens if t.split("=", 1)[0] != key]
        if item not in tokens:
            tokens.append(item)
    updated = " ".join(tokens)
    raw = updated.encode("ascii")
    require(
        0 < len(raw) <= MAX_CMDLINE_BYTES,
        f"cmdline length {len(raw)} exceeds limit {MAX_CMDLINE_BYTES}",
    )
    return updated


def wrap_dadaboot(payload):
    """Wrap an XNUP payload in a 4 KiB-aligned DADABOOT envelope and verify it."""
    unpack_xnup(payload)
    size = len(payload)
    require(4096 <= size <= READ_LIMIT, f"payload size {size} outside [4096, {READ_LIMIT}]")
    crc = zlib.crc32(payload) & 0xFFFFFFFF
    header = struct.pack("<8sII", MAGIC, size, crc).ljust(BLOCK_SIZE, b"\0")
    pad = bytes(-size % BLOCK_SIZE)
    envelope = header + payload + pad
    require(len(envelope) % BLOCK_SIZE == 0, "envelope is not 4 KiB aligned")
    require(
        FIRST_LBA * BLOCK_SIZE + len(envelope) <= DARWIN_BLOCKS * BLOCK_SIZE,
        "envelope exceeds darwin partition bounds",
    )
    unwrap_dadaboot(envelope)
    return envelope


def unwrap_dadaboot(envelope):
    """Validate a DADABOOT envelope exactly as XNULoader does and return XNUP bytes."""
    require(
        len(envelope) >= 2 * BLOCK_SIZE and len(envelope) % BLOCK_SIZE == 0,
        "expected a 4 KiB-aligned DADABOOT image (>= 8192 bytes)",
    )
    magic, size, expected_crc = struct.unpack_from("<8sII", envelope, 0)
    require(magic == MAGIC, "missing DADABOOT magic")
    require(not any(envelope[16:BLOCK_SIZE]), "non-zero reserved bytes in DADABOOT header")
    require(4096 <= size <= READ_LIMIT, f"invalid payload size: {size}")
    aligned = (size + BLOCK_SIZE - 1) & ~(BLOCK_SIZE - 1)
    require(
        aligned + BLOCK_SIZE == len(envelope),
        f"image size mismatch: expected {aligned + BLOCK_SIZE}, got {len(envelope)}",
    )
    require(
        FIRST_LBA * BLOCK_SIZE + len(envelope) <= DARWIN_BLOCKS * BLOCK_SIZE,
        "image exceeds darwin partition bounds",
    )
    payload = envelope[BLOCK_SIZE : BLOCK_SIZE + size]
    require(not any(envelope[BLOCK_SIZE + size :]), "non-zero trailing padding")
    actual_crc = zlib.crc32(payload) & 0xFFFFFFFF
    require(actual_crc == expected_crc, f"CRC-32 mismatch: {actual_crc:#010x} != {expected_crc:#010x}")
    parts = unpack_xnup(payload)
    return payload, parts, expected_crc


def inspect_boot_image(path):
    """Check an Android boot v4 image and inspect its embedded gzipped loader payload."""
    data = path.read_bytes()
    require(len(data) > BOOT_V4_HEADER_SIZE, "boot image too small")
    require(data[:8] == BOOT_MAGIC, "missing ANDROID! boot magic")
    kernel_size = struct.unpack_from("<I", data, 8)[0]
    header_version = struct.unpack_from("<I", data, 40)[0]
    require(header_version == 4, f"expected Android boot header v4, got v{header_version}")
    require(BOOT_V4_HEADER_SIZE + kernel_size <= len(data), "truncated kernel section")
    kernel = data[BOOT_V4_HEADER_SIZE : BOOT_V4_HEADER_SIZE + kernel_size]
    idx = kernel.find(b"\x1f\x8b\x08")
    require(idx != -1, "embedded gzip payload not found")
    raw = zlib.decompress(kernel[idx:], 16 + zlib.MAX_WBITS)
    markers = {
        name: (needle in raw)
        for name, needle in (
            ("DADABOOT", b"DADABOOT"),
            ("autoboot", b"autoboot:"),
            ("oem write-rom", b"oem write-rom"),
            ("oem run-disk", b"oem run-disk"),
            ("oem bootloader", b"oem bootloader"),
        )
    }
    return {
        "file": str(path),
        "size": len(data),
        "sha256": sha256(data).hexdigest(),
        "header_version": header_version,
        "decompressed_size": len(raw),
        "markers": markers,
    }


def describe_parts(parts):
    cmd = parts["cmdline"].rstrip(b"\0").decode("ascii")
    tokens = cmd.split()
    has_bootcpu = any(t.startswith("bootcpu=") for t in tokens)
    return {
        "kernel_bytes": len(parts["kernel"]),
        "ramdisk_bytes": len(parts["ramdisk"]),
        "cmdline_bytes": len(cmd),
        "has_bootcpu": has_bootcpu,
        "ufs_native_only": "ufs_native_only=1" in tokens,
        "dada_system_darwin": "dada_system=darwin" in tokens,
        "cmdline": cmd,
    }


def cmd_pack(args):
    payload = args.input.read_bytes()
    parts = unpack_xnup(payload)
    if args.cmdline is not None or args.remove_arg or args.add_arg or args.standalone:
        current = parts["cmdline"].rstrip(b"\0").decode("ascii")
        updated = update_cmdline(
            current,
            override=args.cmdline,
            remove_keys=args.remove_arg,
            add_args=args.add_arg,
            standalone=args.standalone,
        )
        parts["cmdline"] = updated.encode("ascii") + b"\0"
        payload = pack_xnup(parts)
    if args.kernel:
        kernel = args.kernel.read_bytes()
        require(
            kernel[:16] == parts["kernel"][:16] and len(kernel) >= 32,
            "expected matching raw arm64e kernel header",
        )
        parts["kernel"] = kernel
        payload = pack_xnup(parts)
    if args.ramdisk:
        ramdisk = args.ramdisk.read_bytes()
        require(len(ramdisk) >= 4096 and ramdisk[32:36] == b"NXSB", "expected APFS ramdisk (NXSB)")
        parts["ramdisk"] = ramdisk
        payload = pack_xnup(parts)
    envelope = wrap_dadaboot(payload)
    new_output(args.output)
    with args.output.open("xb") as stream:
        stream.write(envelope)
    _, verified_parts, crc = unwrap_dadaboot(args.output.read_bytes())
    info = describe_parts(verified_parts)
    print(f"Built {args.output}")
    print(f"Size: {len(envelope)} bytes (payload {len(payload)} bytes, LBA {FIRST_LBA})")
    print(f"CRC-32: {crc:#010x}")
    print(f"SHA-256: {sha256(envelope).hexdigest()}")
    print(
        f"Profile: kernel={info['kernel_bytes']}B ramdisk={info['ramdisk_bytes']}B "
        f"cmdline={info['cmdline_bytes']}B standalone_8core={not info['has_bootcpu']} "
        f"ufs_native_only={info['ufs_native_only']} darwin={info['dada_system_darwin']}"
    )


def cmd_verify(args):
    envelope = args.image.read_bytes()
    payload, parts, crc = unwrap_dadaboot(envelope)
    info = describe_parts(parts)
    print(f"OK {args.image}")
    print(f"Size: {len(envelope)} bytes (payload {len(payload)} bytes, LBA {FIRST_LBA})")
    print(f"CRC-32: {crc:#010x}")
    print(f"SHA-256: {sha256(envelope).hexdigest()}")
    print(
        f"Profile: kernel={info['kernel_bytes']}B ramdisk={info['ramdisk_bytes']}B "
        f"cmdline={info['cmdline_bytes']}B has_bootcpu={info['has_bootcpu']} "
        f"ufs_native_only={info['ufs_native_only']} darwin={info['dada_system_darwin']}"
    )


def cmd_unpack(args):
    payload, _, crc = unwrap_dadaboot(args.image.read_bytes())
    new_output(args.output)
    with args.output.open("xb") as stream:
        stream.write(payload)
    print(f"Extracted {args.output} ({len(payload)} bytes, CRC-32 {crc:#010x})")


def cmd_inspect_boot(args):
    info = inspect_boot_image(args.image)
    print(f"OK {info['file']}")
    print(f"Size: {info['size']} bytes, Android boot v{info['header_version']}")
    print(f"SHA-256: {info['sha256']}")
    print(f"Decompressed payload: {info['decompressed_size']} bytes")
    for name, present in info["markers"].items():
        print(f"  marker {name}: {'yes' if present else 'no'}")
    if args.require_autoboot and not info["markers"]["autoboot"]:
        raise ValueError("boot image does not contain autoboot marker")
    if not info["markers"]["DADABOOT"] or not info["markers"]["oem write-rom"]:
        raise ValueError("boot image missing DADABOOT or oem write-rom support")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)

    pack = sub.add_parser("pack", help="wrap an XNUP .bin payload into a DADABOOT .img")
    pack.add_argument("input", type=Path, help="source XNUP .bin payload")
    pack.add_argument("output", type=Path, help="new output DADABOOT .img path")
    pack.add_argument(
        "--standalone",
        action="store_true",
        help="drop bootcpu=* and add ufs_native_only=1 for 8-core standalone boot",
    )
    pack.add_argument("--cmdline", help="replace the entire boot cmdline")
    pack.add_argument("--remove-arg", action="append", default=[], help="remove arg or key=value")
    pack.add_argument("--add-arg", action="append", default=[], help="append or replace arg")
    pack.add_argument("--kernel", type=Path, help="optional replacement raw arm64e kernel")
    pack.add_argument("--ramdisk", type=Path, help="optional replacement APFS ramdisk")

    verify = sub.add_parser("verify", help="verify a DADABOOT .img envelope and inner XNUP")
    verify.add_argument("image", type=Path)

    unpack = sub.add_parser("unpack", help="extract the inner XNUP .bin from a DADABOOT .img")
    unpack.add_argument("image", type=Path)
    unpack.add_argument("output", type=Path)

    boot = sub.add_parser("inspect-boot", help="verify a B-slot Android boot v4 XNULoader image")
    boot.add_argument("image", type=Path)
    boot.add_argument("--require-autoboot", action="store_true")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    handlers = {
        "pack": cmd_pack,
        "verify": cmd_verify,
        "unpack": cmd_unpack,
        "inspect-boot": cmd_inspect_boot,
    }
    try:
        handlers[args.action](args)
    except (ValueError, OSError, zlib.error, struct.error, UnicodeDecodeError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
