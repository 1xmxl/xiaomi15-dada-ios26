"""Prepare a decoded BGRA8 copy of the exact textures sampled at ASTC mip 1."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct

import texture2ddecoder

from prepare_sponza import HEADER, MAGIC, MESH, check_texture


def decoded_scene(raw):
    magic, meshes, vertices, indices, textures = HEADER.unpack_from(raw)
    if (magic, meshes, vertices, indices, textures) != (MAGIC, 25, 190448, 786723, 24):
        raise ValueError('Unexpected source workload')
    offset = HEADER.size + meshes * MESH.size + vertices * 32 + indices * 2
    result = bytearray(b'DSPONZ02' + raw[8:offset])
    for _ in range(textures):
        n, = struct.unpack_from('<I', raw, offset)
        image = raw[offset + 4:offset + 4 + n]
        w, h, mips = check_texture(image)
        if mips < 2:
            raise ValueError('Required mip 1 is unavailable')
        extra, = struct.unpack_from('<I', image, 60)
        pos = 64 + extra
        first, = struct.unpack_from('<I', image, pos)
        second = pos + 4 + first
        length, = struct.unpack_from('<I', image, second)
        w, h = max(1, w // 2), max(1, h // 2)
        pixels = texture2ddecoder.decode_astc(image[second+4:second+4+length], w, h, 8, 8)
        if len(pixels) != w * h * 4:
            raise ValueError('Incomplete ASTC decode')
        result.extend(struct.pack('<III', len(pixels)+8, w, h))
        result.extend(pixels)
        offset += 4 + n
    if offset != len(raw):
        raise ValueError('Unexpected bytes after the source scene')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    a = parser.parse_args()
    data = decoded_scene(a.source.read_bytes())
    a.output.write_bytes(data)
    print(f'{len(data)} bytes, {sha256(data).hexdigest()} {a.output.name}')

