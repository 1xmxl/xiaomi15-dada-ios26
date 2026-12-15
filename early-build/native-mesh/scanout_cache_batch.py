"""Insert the verified cache-clean loop into the pinned Dada RAM trial kernel."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct

KERNEL_SHA256 = '58654ceda35d6a9a28c2a3ea35c543f5b3aeab0218f8834d0c08e1598382518e'
SITE = 0xBC1770
RESUME = 0xBC1784
BODY = 0xD13820
LOOP_WORDS = (0xAA0103E9, 0xD50B7E29, 0x91010129, 0xEB08013F, 0x54FFFFA3)
GUARD = (0xEB01011F, 0x540000C9)
FOOT = (0xD5033F9F, 0xF9400388, 0x8B130100, 0x94054658, 0xD5033F9F)
O_TEXT = b'__text'


def branch(src, dst):
    delta, rest = divmod(dst - src, 4)
    if rest or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError('The cache-loop branch does not fit')
    return 0x14000000 | (delta & 0x3ffffff)


def object_text(data):
    magic, cpu, _, kind, count, command_size = struct.unpack_from('<6I', data)
    if (magic, cpu, kind) != (0xFEEDFACF, 0x100000C, 1):
        raise ValueError('Expected the arm64 assembly object')
    cursor = 32
    pieces = []
    for _ in range(count):
        command, size = struct.unpack_from('<II', data, cursor)
        if command == 0x19:
            sections, = struct.unpack_from('<I', data, cursor + 64)
            for i in range(sections):
                off = cursor + 72 + 80 * i
                name, _, _, length, pos, _, reloff, relcount = struct.unpack_from('<16s16sQQ4I', data, off)
                if name.rstrip(b'\0') == O_TEXT:
                    if relcount or reloff or not 0 < length <= 128 or pos + length > len(data):
                        raise ValueError('Unexpected text size or unresolved branch')
                    pieces.append(data[pos:pos + length])
        cursor += size
    if cursor != 32 + command_size or len(pieces) != 1:
        raise ValueError('Missing unique assembly text')
    return pieces[0]


def verify_exec_padding_and_rehash(kernel, body, code, site, branch):
    magic, cpu, _, kind, count, command_size = struct.unpack_from('<6I', kernel)
    if (magic, cpu, kind) != (0xFEEDFACF, 0x100000C, 2):
        raise ValueError('Expected the original arm64e kernel')
    cursor = 32
    executable = []
    signature = []
    for _ in range(count):
        command, size = struct.unpack_from('<II', kernel, cursor)
        if size < 8 or cursor + size > 32 + command_size:
            raise ValueError('Malformed kernel load commands')
        if command == 0x19 and kernel[cursor + 8:cursor + 24].rstrip(b'\0') == b'__TEXT_EXEC':
            vaddr, vsize, offset, length, _, access, sections = struct.unpack_from('<4Q3I', kernel, cursor + 24)
            boundaries = []
            if size != 72 + sections * 80 or access != 5:
                raise ValueError('Unexpected execute segment layout')
            for section in range(sections):
                start = cursor + 72 + section * 80
                addr, section_len, section_off = struct.unpack_from('<QQI', kernel, start + 32)
                if addr - vaddr != section_off - offset:
                    raise ValueError('Execute segment has a different file and VM layout')
                boundaries.append((section_off, section_off+section_len))
            if vsize != length or offset <= 0 or length == 0:
                raise ValueError('Unexpected extent for execute segment')
            executable.append((offset,offset+length,boundaries))
        if command == 0x1d:
            signature.append(struct.unpack_from('<II',kernel,cursor+8))
        cursor += size
    if cursor != 32 + command_size or len(executable) != 1 or len(signature) != 1:
        raise ValueError('Missing unique execute segment or signature')
    low, high, sections = executable[0]
    if (not low <= site < body < body + len(code) <= high
            or not any(lo <= site < hi for lo,hi in sections)
            or body < max(hi for lo,hi in sections) or any(kernel[body:body + len(code)])):
        raise ValueError('The requested insertion is not zero-filled executable segment padding')

    sig, size = signature[0]
    magic, total, count = struct.unpack_from('>3I', kernel, sig)
    if magic != 0xFADE0CC0 or total > size or count != 3:
        raise ValueError('Unexpected kernel signature container')
    entries = dict(struct.unpack_from('>2I',kernel,sig+12+8*i) for i in range(count))
    start = sig + entries[0]
    magic, length, version, flags, hashes, _, special, pages, limit = struct.unpack_from('>9I', kernel, start)
    meta = struct.unpack_from('>4B', kernel, start+36)
    if ((magic,version,flags,special,limit,meta)!=(0xFADE0C02,0x20400,2,2,sig,(32,2,0,12))
            or pages != (sig+4095)//4096 or length != hashes + 32*pages):
        raise ValueError('Unexpected code directory')
    if sig + total > len(kernel) or high > sig:
        raise ValueError('Invalid signed range')

    updated=bytearray(kernel)
    updated[site:site+4]=branch
    updated[body:body+len(code)]=code
    first, last = body//4096, (body+len(code)-1)//4096
    changed={site//4096,*range(first,last+1)}
    for index in range(pages):
        left,right=4096*index,min(4096*(index+1),sig)
        tag=start+hashes+32*index
        if sha256(kernel[left:right]).digest()!=kernel[tag:tag+32]:
            raise ValueError(f'Invalid original code page {index}')
        if index in changed:
            updated[tag:tag+32]=sha256(updated[left:right]).digest()
    return bytes(updated)


def upgrade(original, code):
    if sha256(original).hexdigest() != KERNEL_SHA256:
        raise ValueError('The candidate needs the measured offscreen-thermal kernel')
    if (struct.unpack_from('<2I', original, SITE - 8) != GUARD
            or struct.unpack_from('<5I', original, SITE) != LOOP_WORDS
            or struct.unpack_from('<5I', original, RESUME) != FOOT):
        raise ValueError('Unexpected original scanout function')
    if len(code) != 116 or code[-4:] != struct.pack('<I', 0x14000000):
        raise ValueError('Unexpected assembly size or final branch placeholder')
    code = code[:-4] + struct.pack('<I', branch(BODY + len(code) - 4, RESUME))
    return verify_exec_padding_and_rehash(
        original, BODY, code, SITE, struct.pack('<I', branch(SITE, BODY)),
    )


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ('baseline', 'assembly', 'output'):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    patched = upgrade(args.baseline.read_bytes(), object_text(args.assembly.read_bytes()))
    args.output.write_bytes(patched)
    print(f'{sha256(patched).hexdigest()}  {args.output.name}')


