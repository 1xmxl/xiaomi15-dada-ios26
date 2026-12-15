"""Repack the same mesh shader bitcode with the function table layout used by mtltest."""

import argparse
from pathlib import Path
import struct


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--fragment', type=Path)
    args = parser.parse_args()
    data = args.original.read_bytes()
    total, functions, length, public, pub_size, private, priv_size, bitcode, air_size = struct.unpack_from('<9Q', data, 16)
    assert data[:4] == b'MTLB' and len(data) == total == bitcode + air_size
    assert functions == 88 and functions + length == public
    assert public + pub_size == private and private + priv_size == bitcode
    assert struct.unpack_from('<I', data, functions)[0] == 2
    assert data[public-4:public] == b'ENDT'
    header = bytearray(data[:functions])
    entries = bytearray(data[functions:public])
    air = data[bitcode:]
    if args.fragment:
        from hashlib import sha256
        offset = 4 + struct.unpack_from('<I', entries, 4)[0] + 4
        fields = {}
        while entries[offset:offset+4] != b'ENDT':
            tag, size = struct.unpack_from('<4sH', entries, offset)
            fields[tag] = offset + 6
            offset += 6 + size
        start = struct.unpack_from('<Q', entries, fields[b'OFFT'] + 16)[0]
        old = air[start:]
        wrapper = bytearray(old[:20])
        assert wrapper[:4] == b'\xde\xc0\x17\x0b'
        payload = args.fragment.read_bytes()
        if payload.startswith(wrapper[:4]):
            inner, size = struct.unpack_from('<II', payload, 8)
            payload = payload[inner:inner+size]
        assert payload.startswith(b'BC\xc0\xde')
        struct.pack_into('<I', wrapper, 12, len(payload))
        module = bytes(wrapper) + payload
        struct.pack_into('<Q', entries, fields[b'MDSZ'], len(module))
        offset = fields[b'HASH']
        entries[offset:offset+32] = sha256(module).digest()
        air = air[:start] + module
    struct.pack_into('<9Q', header, 16, bitcode+4+len(air), functions, length-4,
                     public+4, pub_size, private+4, priv_size, bitcode+4, len(air))
    args.output.write_bytes(header + entries + b'ENDT' + data[public:bitcode] + air)


if __name__ == '__main__':
    main()
