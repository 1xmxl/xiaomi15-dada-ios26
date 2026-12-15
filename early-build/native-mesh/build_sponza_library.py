"""Replace both shader modules in the known working Dada two-function Metal library."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct


def wrap(template, bitcode):
    if bitcode.startswith(bytes.fromhex('dec0170b')):
        offset, length = struct.unpack_from('<II', bitcode, 8)
        bitcode = bitcode[offset:offset+length]
    if not bitcode.startswith(b'BC\xc0\xde'):
        raise ValueError('Expected verified LLVM 14 AIR bitcode')
    result = bytearray(template[:20])
    if result[:4] != bytes.fromhex('dec0170b') or struct.unpack_from('<I', result, 8)[0] != 20:
        raise ValueError('Invalid AIR wrapper')
    struct.pack_into('<I', result, 12, len(bitcode))
    result.extend(bitcode)
    result.extend(bytes(-len(result) % 16))
    return bytes(result)


def build(data, vertex, fragment):
    total, functions, length, public, pubsize, private, prvsize, air, airsize = struct.unpack_from('<9Q', data, 16)
    if (data[:4] != b'MTLB' or (total, air+airsize) != (len(data),len(data))
            or functions != 88 or private+prvsize != air or public+pubsize != private
            or public not in (functions+length, functions+length+8)
            or struct.unpack_from('<I',data,functions)[0] != 2):
        raise ValueError('Unexpected Metal library template')
    header = bytearray(data[:functions])
    entries = bytearray(data[functions:public])
    bodies = []
    cursor = 4
    for name, binary in ((b'meshVertex\0', vertex),(b'meshFragment\0', fragment)):
        entrylen, = struct.unpack_from('<I',entries,cursor)
        fields = {}
        pos = cursor+4
        end = cursor+entrylen
        while pos + 4 <= end and entries[pos:pos+4] != b'ENDT':
            tag, fieldsize = struct.unpack_from('<4sH',entries,pos)
            fields[tag] = pos+6, fieldsize
            pos += 6+fieldsize
        if pos+4 != end:
            raise ValueError('Invalid Metal function table')
        start, count = fields[b'NAME']
        if entries[start:start+count] != name:
            raise ValueError('The shader template has different entry names')
        start, count = fields[b'OFFT']
        if count != 24:
            raise ValueError('Invalid function offset')
        old, = struct.unpack_from('<Q',entries,start+16)
        body = wrap(data[air+old:air+old+20], binary)
        struct.pack_into('<Q',entries,start+16,sum(map(len,bodies)))
        struct.pack_into('<Q',entries,fields[b'MDSZ'][0],len(body))
        start, count = fields[b'HASH']
        if count != 32:
            raise ValueError('Invalid function digest')
        entries[start:start+count] = sha256(body).digest()
        bodies.append(body)
        cursor = end
    if entries[cursor:] != b'ENDT':
        raise ValueError(f'Unexpected extended function table terminator: {entries[cursor:].hex()}')
    newair = b''.join(bodies)
    struct.pack_into('<Q',header,16,air+len(newair))
    struct.pack_into('<Q',header,80,len(newair))
    return bytes(header+entries) + data[public:air] + newair


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('template','vertex','fragment','output'):
        parser.add_argument(name,type=Path)
    a=parser.parse_args()
    a.output.write_bytes(build(a.template.read_bytes(),a.vertex.read_bytes(),a.fragment.read_bytes()))


