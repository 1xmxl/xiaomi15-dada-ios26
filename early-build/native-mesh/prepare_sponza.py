"""Bake the pinned Khronos Sponza asset into a small, read-only GPU scene."""
import argparse
from array import array
from hashlib import sha256
import json
from math import isfinite, sqrt
from pathlib import Path
import struct
import sys

MAGIC = b'DSPONZ01'
HEADER = struct.Struct('<8s4I')
MESH = struct.Struct('<5I')
COMPONENTS = {'VEC2': 2, 'VEC3': 3, 'SCALAR': 1}
FORMATS = {5126: ('f', 4), 5123: ('H', 2), 5121: ('B', 1)}
KTX_TAG = bytes.fromhex('ab4b5458203131bb0d0a1a0a')


def source_file(folder, name):
    if Path(name).name != name or '\\' in name or ':' in name:
        raise ValueError(f'Unexpected source asset path: {name}')
    return (folder / name).read_bytes()


def accessor(doc, geometry, index, kind, types):
    record = doc['accessors'][index]
    view = doc['bufferViews'][record['bufferView']]
    if (record['type'] != kind or record['componentType'] not in types
            or record.get('normalized') or 'sparse' in record or view['buffer'] != 0):
        raise ValueError(f'Unexpected accessor {index}')
    char, element = FORMATS[record['componentType']]
    size = element * COMPONENTS[kind]
    offset = record.get('byteOffset', 0)
    begin = view.get('byteOffset', 0) + offset
    stride = view.get('byteStride', size)
    count = record['count']
    if (count <= 0 or begin < 0 or offset < 0 or stride < size
            or offset + (count - 1) * stride + size > view['byteLength']
            or begin + (count - 1) * stride + size > len(geometry)):
        raise ValueError(f'Accessor {index} exceeds its data')
    layout = struct.Struct('<' + char * COMPONENTS[kind])
    return [layout.unpack_from(geometry, begin + i * stride) for i in range(count)]


def rotation(v, q):
    x, y, z = v
    qx, qy, qz, qw = q
    tx, ty, tz = 2 * (qy*z-qz*y), 2 * (qz*x-qx*z), 2 * (qx*y-qy*x)
    return (x+qw*tx+qy*tz-qz*ty, y+qw*ty+qz*tx-qx*tz, z+qw*tz+qx*ty-qy*tx)


def check_texture(data):
    if len(data) < 64 or data[:12] != KTX_TAG:
        raise ValueError('Expected a KTX 1 texture')
    endian, kind, item, fmt, internal, base, width, height, depth, layers, faces, mips, extra = (
        struct.unpack_from('<13I', data, 12))
    if ((endian, kind, fmt, internal, base, depth, layers, faces)
            != (0x04030201, 0, 0, 0x93D7, 0x1908, 0, 0, 1)
            or item not in (0, 1) or not 1 <= width <= 4096 or not 1 <= height <= 4096
            or not 1 <= mips <= max(width, height).bit_length() or extra % 4):
        raise ValueError('Unexpected ASTC 8x8 RGBA texture metadata')
    offset = 64 + extra
    for mip in range(mips):
        if offset + 4 > len(data):
            raise ValueError('Truncated texture')
        length, = struct.unpack_from('<I', data, offset)
        w, h = max(1, width >> mip), max(1, height >> mip)
        if length != ((w+7)//8) * ((h+7)//8) * 16:
            raise ValueError('Wrong ASTC mip size')
        offset += 4 + length
    if offset != len(data):
        raise ValueError('Invalid ASTC file length')
    return width, height, mips


def bake(folder, output):
    if sys.byteorder != 'little':
        raise ValueError('The scene builder requires a little-endian host')
    doc = json.loads(source_file(folder, 'Sponza01.gltf'))
    buffer, = doc['buffers']
    geometry = source_file(folder, buffer['uri'])
    if len(geometry) != buffer['byteLength'] or doc['asset']['version'] != '2.0':
        raise ValueError('Source glTF geometry size disagrees with its manifest')
    nodes = doc['scenes'][doc.get('scene', 0)]['nodes']
    positions = array('f')
    indices = array('H')
    mesh_rows = []
    textures = {}
    bounds = [(float('inf'), -float('inf')) for _ in range(3)]
    for number in nodes:
        node = doc['nodes'][number]
        if any(key in node for key in ('children', 'matrix', 'scale', 'translation')) and 'mesh' in node:
            raise ValueError('Unexpected Sponza transform')
        if 'mesh' not in node:
            continue
        q = node.get('rotation', [0, 0, 0, 1])
        norm = sqrt(sum(value*value for value in q))
        if not isfinite(norm) or not 0.999 < norm < 1.001:
            raise ValueError('Expected a unit quaternion')
        q = [value / norm for value in q]
        for primitive in doc['meshes'][node['mesh']]['primitives']:
            if primitive.get('mode', 4) != 4:
                raise ValueError('Expected indexed triangles')
            attributes = primitive['attributes']
            xyz = accessor(doc, geometry, attributes['POSITION'], 'VEC3', (5126,))
            normals = accessor(doc, geometry, attributes['NORMAL'], 'VEC3', (5126,))
            uv = accessor(doc, geometry, attributes['TEXCOORD_0'], 'VEC2', (5126,))
            face = accessor(doc, geometry, primitive['indices'], 'SCALAR', (5121, 5123))
            if not len(xyz) == len(normals) == len(uv) <= 65536 or len(face) % 3:
                raise ValueError('Invalid mesh geometry sizes')
            if any(i >= len(xyz) for i, in face):
                raise ValueError('A face index exceeds its local mesh')
            mat = doc['materials'][primitive['material']]
            texture = mat['pbrMetallicRoughness']['baseColorTexture']
            if texture.get('texCoord', 0) != 0:
                raise ValueError('Unexpected material UV set')
            name = doc['images'][doc['textures'][texture['index']]['source']]['uri']
            if name not in textures:
                payload = source_file(folder, name)
                textures[name] = (len(textures), payload, check_texture(payload))
            mesh_rows.append(MESH.pack(len(positions) // 8, len(xyz), len(indices), len(face), textures[name][0]))
            for position, normal, st in zip(xyz, normals, uv):
                world = [value * 0.01 for value in rotation(position, q)]
                vertex = (*world, *rotation(normal, q), *st)
                if not all(map(isfinite, vertex)):
                    raise ValueError('Non-finite vertex')
                bounds = [(min(lo, value), max(hi, value)) for (lo, hi), value in zip(bounds, world)]
                positions.extend(vertex)
            indices.extend(i for i, in face)
    if (len(mesh_rows), len(positions)//8, len(indices)//3, len(textures)) != (25, 190448, 262241, 24):
        raise ValueError('Sponza does not match the pinned scene workload')
    with output.open('wb') as stream:
        stream.write(HEADER.pack(MAGIC, len(mesh_rows), len(positions)//8, len(indices), len(textures)))
        stream.writelines(mesh_rows)
        positions.tofile(stream)
        indices.tofile(stream)
        for _, payload, _ in textures.values():
            stream.write(struct.pack('<I', len(payload)))
            stream.write(payload)
    print(f'{len(mesh_rows)} meshes, {len(positions)//8} vertices, {len(indices)//3} triangles, {len(textures)} textures')
    print('Bounds:', [(round(lo, 2), round(hi, 2)) for lo, hi in bounds])
    print(f'{sha256(output.read_bytes()).hexdigest()} {output.name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assets', type=Path)
    parser.add_argument('output', type=Path)
    options = parser.parse_args()
    bake(options.assets, options.output)


