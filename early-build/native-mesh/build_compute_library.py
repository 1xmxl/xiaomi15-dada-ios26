"""Package the isolated compute probe as a single-function Metal library."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct


def tag(name, data):
    return struct.pack("<4sH", name, len(data)) + data


def build(template, bitcode):
    header = bytearray(template[:88])
    assert header[:4] == b"MTLB"
    module_offset = struct.unpack_from("<Q", header, 0x48)[0]
    wrapper = bytearray(template[module_offset:module_offset+20])
    assert wrapper[:4] == bytes.fromhex("dec0170b")
    assert struct.unpack_from("<I", wrapper, 8)[0] == len(wrapper)
    if bitcode.startswith(wrapper[:4]):
        offset, length = struct.unpack_from("<II", bitcode, 8)
        bitcode = bitcode[offset:offset+length]
    assert bitcode[:4] == b"BC\xc0\xde"
    struct.pack_into("<I", wrapper, 12, len(bitcode))
    body = bytes(wrapper) + bitcode
    vers_at = template.index(b"VERS", len(header)) + 6
    fields = b"".join((
        tag(b"NAME", b"mixWords\0"),
        tag(b"TYPE", b"\x02"),
        tag(b"HASH", sha256(body).digest()),
        tag(b"MDSZ", struct.pack("<Q", len(body))),
        tag(b"OFFT", bytes(24)),
        tag(b"VERS", template[vers_at:vers_at+8]),
        b"ENDT",
    ))
    entries = struct.pack("<II", 1, len(fields)+4) + fields
    # The header stores the sum of entry sizes, excluding the count and extended terminator.
    metadata = struct.pack("<I4s", 4, b"ENDT")
    offset = len(header)
    struct.pack_into("<QQ", header, 0x18, offset, len(entries) - 4)
    offset += len(entries) + 4
    for index, section in enumerate((metadata, metadata, body), 1):
        struct.pack_into("<QQ", header, 0x18 + 16 * index, offset, len(section))
        offset += len(section)
    struct.pack_into("<Q", header, 0x10, offset)
    return bytes(header) + entries + b"ENDT" + metadata * 2 + body


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("template", "bitcode", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.write_bytes(build(args.template.read_bytes(), args.bitcode.read_bytes()))


if __name__ == "__main__":
    main()
