from hashlib import sha256
from pathlib import Path
import struct
import sys
import zlib

ROOT = Path(sys.argv[1])
DIAGNOSTIC = ROOT / 'artifacts' / 'diagnostic'
CANDIDATE = ROOT / 'artifacts' / 'dsu-candidate'
PAGE = 4096


def payload(blob):
    magic, size = struct.unpack_from('<4sI', blob)
    assert magic == b'XNUP' and len(blob) == size + 8
    offset = 8
    entries = {}
    while offset + 24 <= len(blob):
        name, length, reserved = struct.unpack_from('<16sII', blob, offset)
        offset += 24
        if name == bytes(16):
            assert offset == len(blob) and length == reserved == 0
            return entries
        key = name.rstrip(b'\0').decode('ascii')
        assert reserved == 0 and key not in entries
        entries[key] = blob[offset:offset + length]
        offset += (length + 15) & ~15
        assert offset <= len(blob)
    raise AssertionError('XNUP terminator missing')


def arm64e_kernel(blob):
    magic, cpu, subtype, kind, count, length, flags, _ = struct.unpack_from('<8I', blob)
    assert (magic, cpu, subtype & 0xffffff, kind) == (0xfeedfacf, 0x100000c, 2, 2)
    cursor = 32
    commands = set()
    names = set()
    for _ in range(count):
        command, size = struct.unpack_from('<II', blob, cursor)
        assert size >= 8 and cursor + size <= 32 + length
        commands.add(command)
        if command == 0x19:
            name, _, _, file_offset, file_size = struct.unpack_from('<16sQQQQ', blob, cursor + 8)
            names.add(name.rstrip(b'\0'))
            assert file_offset + file_size <= len(blob)
        cursor += size
    assert cursor == 32 + length
    assert {5, 0x80000034}.issubset(commands), commands
    assert {b'__TEXT', b'__LINKEDIT'}.issubset(names), names


def apfs_container(path):
    with path.open('rb') as file:
        header = file.read(48)
    magic, block_size, blocks = struct.unpack_from('<4sIQ', header, 32)
    assert magic == b'NXSB' and block_size == PAGE
    assert blocks * block_size == path.stat().st_size


loader = (ROOT / 'artifacts' / 'loader-dada.efi').read_bytes()
assert loader.startswith(b'MZ')
pe = struct.unpack_from('<I', loader, 0x3c)[0]
assert loader[pe:pe + 4] == b'PE\0\0'
assert struct.unpack_from('<H', loader, pe + 4)[0] == 0xaa64
pe_optional = pe + 24
assert struct.unpack_from('<H', loader, pe_optional)[0] == 0x20b
assert struct.unpack_from('<Q', loader, pe_optional + 24)[0] == 0xa1000000
assert struct.unpack_from('<H', loader, pe_optional + 68)[0] == 10

usb_payload = (DIAGNOSTIC / 'dada-usb-payload.bin').read_bytes()
assert payload(usb_payload) == {'loader.efi': loader, 'usb': b'1\0'}
image = (DIAGNOSTIC / 'dada-usb.img').read_bytes()
magic, kernel_size, ramdisk_size, _, header_size, *tail = struct.unpack_from('<8s9I', image)
assert magic == b'ANDROID!' and tail[-1] == 4 and header_size == 1584
assert ramdisk_size == 5 and len(image) >= PAGE + kernel_size
gzip_stream = zlib.decompressobj(31)
boot_blob = gzip_stream.decompress(image[PAGE:PAGE + kernel_size])
assert gzip_stream.eof and gzip_stream.unused_data.startswith(b'\xd0\x0d\xfe\xed')
assert boot_blob[0x38:0x3c] == b'ARM\x64'
assert struct.unpack_from('<Q', boot_blob, 0x10)[0] == len(boot_blob)
fd = (DIAGNOSTIC / 'uefi-dada.fd').read_bytes()
assert len(fd) == 0x300000 and fd[0x28:0x2c] == b'_FVH'
position = boot_blob.index(fd)
payload_start = position + len(fd)
assert boot_blob[payload_start:payload_start + len(usb_payload)] == usb_payload
assert not any(boot_blob[payload_start + len(usb_payload):])
print('ARM64 UEFI, Android boot v4 header, DTB and embedded USB loader verified')

kernel = (DIAGNOSTIC / 'kernel-dada-arm64e').read_bytes()
arm64e_kernel(kernel)
early = payload((DIAGNOSTIC / 'dada-kernel-checkpoint32.bin').read_bytes())
assert early == {'kernel': kernel, 'checkpoint': b'32\0', 'cmdline': b'cpus=1 bootcpu=2 debug=0x8\0'}
print('arm64e XNU and kernel checkpoint payload verified')

ramdisk = DIAGNOSTIC / 'root.apfs'
dsu = payload((CANDIDATE / 'dada-dsu-stage0.bin').read_bytes())
assert set(dsu) == {'kernel', 'ramdisk', 'cmdline'}
assert dsu['kernel'] == kernel and dsu['ramdisk'] == ramdisk.read_bytes()
assert {'rd=md0', 'ufs=2', 'dadatouch=1'}.issubset(dsu['cmdline'].rstrip(b'\0').decode().split())
assert 'ufs_write=' not in dsu['cmdline'].decode()
apfs_container(ramdisk)
print('DSU stage-0 payload, small APFS root and read-only storage arguments verified')

system = CANDIDATE / 'system.apfs'
if system.is_file():
    apfs_container(system)
    print(f'DSU system APFS size and header verified ({system.stat().st_size} bytes)')


metal = ROOT / 'artifacts' / 'metal-candidate'
with_gpu = payload((metal / 'dada-metal-stage0.bin').read_bytes())
with_scanout_sync = payload((metal / 'dada-metal-scanout-stage0.bin').read_bytes())
gpu_ramdisk = metal / 'root.apfs'
gpu_kernel = (metal / 'kernel-dada-arm64e').read_bytes()
apfs_container(gpu_ramdisk)
arm64e_kernel(gpu_kernel)
assert gpu_kernel != kernel
assert set(with_gpu) == set(with_scanout_sync) == {'kernel', 'ramdisk', 'cmdline'}
assert with_gpu['ramdisk'] == with_scanout_sync['ramdisk'] == gpu_ramdisk.read_bytes()
assert with_gpu['cmdline'] == with_scanout_sync['cmdline']
assert with_gpu['kernel'] == kernel and with_scanout_sync['kernel'] == gpu_kernel
assert {'dadagpu=6', 'metal=1', 'dadascan=1'}.issubset(with_gpu['cmdline'].rstrip(b'\0').decode().split())
assert len((metal / 'dada-metal-stage0.bin').read_bytes()) < 63 * 1024 * 1024
assert len((metal / 'dada-metal-scanout-stage0.bin').read_bytes()) < 63 * 1024 * 1024
print('Metal comparison payloads verified with identical APFS and boot arguments')

