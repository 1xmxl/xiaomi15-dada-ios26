"""WSL build tools and Mach-O verification shared by audio21 components."""
from hashlib import sha256
from pathlib import Path
import struct
import subprocess


TOOLS = Path(__file__).resolve().parents[1] / 'toolchain'
LINKER = TOOLS / 'theos-ios-test-210562a/linux/iphone/bin/ld'
SIGNER = (TOOLS / 'rcodesign-0.29.0'
          / 'apple-codesign-0.29.0-x86_64-pc-windows-msvc/rcodesign.exe')


def wsl_path(path):
    path = path.resolve()
    return f'/mnt/{path.drive[0].lower()}/{path.relative_to(path.anchor).as_posix()}'


def wsl(*args, **options):
    return subprocess.run(['wsl.exe', '-d', 'Ubuntu', '--exec', *args], check=True, timeout=45, **options)


def verify_bridge_signature(data):
    _, _, _, _, command_count, command_bytes = struct.unpack_from('<6I', data)
    end = 32 + command_bytes
    cursor = 32
    signature = None
    for _ in range(command_count):
        command, size = struct.unpack_from('<2I', data, cursor)
        if size < 8 or cursor + size > end:
            raise ValueError('Invalid Mach-O load command')
        if command == 0x1d and size == 16:
            signature = struct.unpack_from('<2I', data, cursor + 8)
        cursor += size
    if cursor != end or signature is None:
        raise ValueError('Missing Mach-O code signature')
    offset, size = signature
    if offset < end or offset + size != len(data):
        raise ValueError('Invalid Mach-O code signature range')
    magic, length, count = struct.unpack_from('>3I', data, offset)
    if magic != 0xfade0cc0 or length > size or 12 + 8 * count > length:
        raise ValueError('Invalid embedded code signature')
    slots = dict(struct.unpack_from('>2I', data, offset + 12 + 8 * index) for index in range(count))
    start = slots.get(0, 0)
    if not 12 + 8 * count <= start <= length - 44:
        raise ValueError('Missing primary CodeDirectory')
    directory = memoryview(data)[offset + start:offset + length]
    magic, length, _, flags, hashes, _, _, pages, limit = struct.unpack_from('>9I', directory)
    hash_size, hash_type, _, page_shift = struct.unpack_from('4B', directory, 36)
    if (magic != 0xfade0c02 or not flags & 2 or limit != offset or hash_size != 32 or hash_type != 2
            or not 12 <= page_shift <= 14 or not 44 <= hashes <= hashes + pages * hash_size <= length <= len(directory)):
        raise ValueError('Unexpected ad-hoc CodeDirectory')
    page_size = 1 << page_shift
    if pages != (limit + page_size - 1) // page_size:
        raise ValueError('Unexpected CodeDirectory page count')
    for page, begin in enumerate(range(0, limit, page_size)):
        expected = directory[hashes + page * hash_size:hashes + (page + 1) * hash_size]
        if sha256(data[begin:min(begin + page_size, limit)]).digest() != expected:
            raise ValueError(f'CodeDirectory hash failed for page {page}')
