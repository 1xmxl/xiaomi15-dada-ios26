"""Check the two bundle seals and the executable pages of MeshPresent.app."""

from hashlib import sha256
from pathlib import Path
import plistlib
import struct
import sys


def verify_bundle(app):
    info_bytes = (app / "Info.plist").read_bytes()
    info = plistlib.loads(info_bytes)
    resource_bytes = (app / "_CodeSignature" / "CodeResources").read_bytes()
    resource_files = plistlib.loads(resource_bytes)["files2"]
    icon_names = info["CFBundleIcons"]["CFBundlePrimaryIcon"]["CFBundleIconFiles"]
    for icon_name in icon_names:
        for scale in (2, 3):
            icon = (app / f"{icon_name}@{scale}x.png").read_bytes()
            assert icon[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
            assert struct.unpack_from(">II", icon, 16) == (60 * scale, 60 * scale)
    assert "mesh.metallib" in resource_files
    for name in (p.name for p in app.iterdir() if p.suffix in (".png", ".metallib")):
        assert resource_files[name]["hash2"] == sha256((app / name).read_bytes()).digest(), name

    executable = (app / info["CFBundleExecutable"]).read_bytes()
    magic, cpu, subtype, kind, commands = struct.unpack_from("<5I", executable)
    assert (magic, cpu, subtype & 0xffffff, kind) == (0xfeedfacf, 0x100000c, 2, 2)
    command_offset = 32
    for _ in range(commands):
        command, size = struct.unpack_from("<II", executable, command_offset)
        if command == 0x1d:  # LC_CODE_SIGNATURE
            offset, length = struct.unpack_from("<II", executable, command_offset + 8)
            signature = executable[offset:offset + length]
            break
        command_offset += size
    else:
        raise ValueError("Executable has no embedded signature")

    magic, length, count = struct.unpack_from(">III", signature)
    assert magic == 0xfade0cc0 and length <= len(signature)
    slots = dict(struct.unpack_from(">II", signature, 12 + i * 8) for i in range(count))
    directory = slots[0]
    fields = struct.unpack_from(">9I4B", signature, directory)
    magic, length, _, _, hashes, identifier, special, pages, limit, hsize, htype, _, shift = fields
    assert magic == 0xfade0c02 and (hsize, htype) == (32, 2) and special >= 3
    signed_id = signature[directory + identifier:directory + length].split(b"\0", 1)[0]
    assert signed_id.decode("utf-8") == info["CFBundleIdentifier"]
    hash_start = directory + hashes
    assert signature[hash_start - 32:hash_start] == sha256(info_bytes).digest()
    assert signature[hash_start - 96:hash_start - 64] == sha256(resource_bytes).digest()
    assert limit == offset
    page_size = 1 << shift
    page_hashes = b"".join(
        sha256(executable[start:min(start + page_size, limit)]).digest()
        for start in range(0, limit, page_size)
    )
    assert page_hashes == signature[hash_start:hash_start + pages * hsize]


if __name__ == "__main__":
    verify_bundle(Path(sys.argv[1]))
    print("MeshPresent bundle metadata, resource and code hashes match")
