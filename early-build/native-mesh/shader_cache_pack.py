"""Validate and pack a Xiaomi 15 shader-cache export for a matched replay."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile


EXPORT_MAGIC = b'SHEXR001'
STREAM_MAGIC = b'M2VCACH1'
ROOT = b'/private/var'
CACHE_PREFIX = b'mobile/Library/Caches/com.redwood.m2v-shared/'
RENDER_TRACE_PATH = b'tmp/dada-frame-export/frames.trace'
PIPELINE_JOURNAL_PATH = b'tmp/dada-frame-export/pipelines.log'
RENDER_EXPORT_LIMITS = {RENDER_TRACE_PATH: 64 << 20, PIPELINE_JOURNAL_PATH: 4 << 20}
MAX_EXPORT_MIB = 128
MAX_EXPORT_BYTES = MAX_EXPORT_MIB * 1024 * 1024
MAX_RENDER_TRACE_BYTES = RENDER_EXPORT_LIMITS[RENDER_TRACE_PATH]
FILE_HEADER = struct.Struct('<IIIIQ')
IDENTITY = ('system_sha256', 'kernel_sha256', 'metal_sha256', 'turnip_sha256')


def read_files(stream, *, render_trace=False):
    if len(stream) > MAX_EXPORT_BYTES or len(stream) < 28 or stream[:8] != STREAM_MAGIC:
        raise ValueError('Invalid cache stream')
    root_len, = struct.unpack_from('<I', stream, 8)
    cursor = 12 + root_len
    if root_len != len(ROOT) or stream[12:cursor] != ROOT:
        raise ValueError('Unexpected cache root')
    count, = struct.unpack_from('<I', stream, cursor)
    cursor += 4
    if not 0 < count <= (len(RENDER_EXPORT_LIMITS) if render_trace else 20000):
        raise ValueError('Invalid shader cache file count')
    files = {}
    for _ in range(count):
        if cursor + FILE_HEADER.size > len(stream):
            raise ValueError('Truncated shader cache file header')
        length, mode, uid, gid, size = FILE_HEADER.unpack_from(stream, cursor)
        cursor += FILE_HEADER.size
        end = cursor + length + size
        if not 0 < length < 1024 or end > len(stream):
            raise ValueError('Invalid cache entry length')
        path = stream[cursor:cursor + length]
        if render_trace and not 0 < size <= RENDER_EXPORT_LIMITS.get(path, 0):
            raise ValueError('Unexpected file in the render trace export')
        prefix = RENDER_TRACE_PATH.rsplit(b'/', 1)[0] + b'/' if render_trace else CACHE_PREFIX
        relative = path.removeprefix(prefix)
        components = relative.split(b'/')
        if (relative == path or any(not part for part in components) or b'..' in path or b'.' in components
                or b'\\' in path or any(char < 32 or char > 126 for char in path) or path in files):
            raise ValueError(f'Invalid shader cache path {path!r}')
        owner = 0 if render_trace else 501
        if ((mode & 0o170000) not in (0, 0o100000) or mode & 0o7133 or (mode & 0o600) != 0o600
                or uid != owner or (not render_trace and gid != owner)):
            raise ValueError(f'Wrong permissions on shader cache file {path!r}')
        files[path] = (mode, uid, gid, stream[cursor + length:end])
        cursor = end
    if cursor != len(stream):
        raise ValueError('Unexpected trailing cache data')
    if render_trace and RENDER_TRACE_PATH not in files:
        raise ValueError('Missing binary render trace')
    return files


def cache_stream(files):
    packed = bytearray(STREAM_MAGIC + struct.pack('<I', len(ROOT)) + ROOT + struct.pack('<I', len(files)))
    for path, (_, uid, gid, data) in sorted(files.items()):
        packed += FILE_HEADER.pack(len(path), 0o100600, uid, gid, len(data)) + path + data
    return bytes(packed)


def validated_export(blob, *, render_trace=False):
    if not 16 <= len(blob) <= MAX_EXPORT_BYTES or blob[:8] != EXPORT_MAGIC:
        raise ValueError('Invalid shader cache export')
    length, reserved = struct.unpack_from('<II', blob, 8)
    if reserved or length != len(blob) - 16:
        raise ValueError('Invalid shader cache export length')
    stream = blob[16:]
    read_files(stream, render_trace=render_trace)
    return stream


def read_identity(path):
    record = json.loads(path.read_text(encoding='ascii'))
    for field in IDENTITY:
        digest = record[field]
        if type(digest) is not str or len(digest) != 64 or not set(digest) <= set('0123456789abcdef'):
            raise ValueError(f'Invalid {field}')
    return {key: record[key] for key in IDENTITY}


def verify_stream(stream, record):
    if sha256(stream).hexdigest() != record['pack_sha256']:
        raise ValueError('Shader cache pack checksum mismatch')
    return read_files(stream)


def validate_pack(pack, meta, expected):
    if read_identity(meta) != read_identity(expected):
        raise ValueError('The shader cache comes from a different system, kernel or GPU runtime')
    if pack.stat().st_size > MAX_EXPORT_BYTES:
        raise ValueError('Shader cache pack is too large')
    stream = pack.read_bytes()
    verify_stream(stream, json.loads(meta.read_text(encoding='ascii')))
    return stream


def write_atomic(path, data):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temp = Path(file.name)
            file.write(data)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def identity_key(identity):
    return sha256(json.dumps(identity, sort_keys=True).encode('ascii')).hexdigest()


def best_snapshot(store, identity_path):
    """Select a complete, verified snapshot with the widest collected file coverage."""
    identity = read_identity(identity_path)
    candidates = []
    for meta in (store / identity_key(identity)).glob('*.json'):
        pack = meta.with_suffix('.pack')
        try:
            if read_identity(meta) != identity or pack.stat().st_size > MAX_EXPORT_BYTES:
                continue
            record = json.loads(meta.read_text(encoding='ascii'))
            if meta.stem != record['pack_sha256']:
                continue
            stream = pack.read_bytes()
            files = verify_stream(stream, record)
            candidates.append((len(files), meta.stat().st_mtime_ns, pack))
        except (OSError, KeyError, UnicodeError, ValueError):
            continue
    if not candidates:
        return None
    _, _, pack = max(candidates)
    return validate_pack(pack, pack.with_suffix('.json'), identity_path)


def publish_export(export, identity_path, pack, store=None):
    if export.stat().st_size > MAX_EXPORT_BYTES:
        raise ValueError('Shader cache export is too large')
    files = read_files(validated_export(export.read_bytes()))
    files = {path: entry for path, entry in files.items()
             if path.rsplit(b'/', 1)[-1] not in (b'frames.trace', b'.probe', b'imported')}
    if not files:
        raise ValueError('Only shader-cache marker and trace files were exported')
    stream = cache_stream(files)
    record = read_identity(identity_path)
    digest = sha256(stream).hexdigest()
    metadata = (json.dumps({**record, 'pack_sha256': digest}, indent=2) + '\n').encode('ascii')
    write_atomic(pack, stream)
    write_atomic(pack.with_suffix('.json'), metadata)
    if store is not None:
        folder = store / identity_key(record)
        folder.mkdir(parents=True, exist_ok=True)
        # Keep generations, shared index and driver pipeline blob from the same boot.
        write_atomic(folder / f'{digest}.pack', stream)
        write_atomic(folder / f'{digest}.json', metadata)
    return len(files), len(stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('export', type=Path)
    parser.add_argument('identity', type=Path, help='Identity of the exact build used to collect the export')
    parser.add_argument('pack', type=Path)
    parser.add_argument('--store', type=Path, help='Publish a complete snapshot for automatic reuse')
    args = parser.parse_args()
    count, size = publish_export(args.export, args.identity, args.pack, args.store)
    print(f'{count} shader cache files, {size} bytes')


if __name__ == '__main__':
    main()
