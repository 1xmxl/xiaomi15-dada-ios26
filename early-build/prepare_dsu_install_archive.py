"""Prepare a padded gzip for Android's DSU installer, without touching the phone."""
import argparse
import gzip
import hashlib
from pathlib import Path
import shutil


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--slot-gib', type=int, required=True)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    size = args.image.stat().st_size
    slot = args.slot_gib << 30
    if size > slot or size % 4096:
        parser.error('image must fit the slot and be 4 KiB aligned')
    staging = args.output.with_suffix('.gz.partial')
    if args.output.exists() or staging.exists():
        parser.error('output already exists')
    source_hash = hashlib.sha256()
    zero = bytes(4 * 1024 * 1024)
    with args.image.open('rb') as image, staging.open('xb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, compresslevel=1, mtime=0) as output:
            while chunk := image.read(len(zero)):
                source_hash.update(chunk)
                output.write(chunk)
            if source_hash.hexdigest() != args.sha256.lower():
                raise ValueError('image SHA-256 mismatch')
            for offset in range(size, slot, len(zero)):
                output.write(zero[:min(len(zero), slot - offset)])
    with gzip.open(staging, 'rb') as restored:
        verified = hashlib.sha256()
        remaining = size
        while remaining:
            chunk = restored.read(min(len(zero), remaining))
            if not chunk:
                raise ValueError('truncated gzip image')
            verified.update(chunk)
            remaining -= len(chunk)
        if verified.digest() != source_hash.digest():
            raise ValueError('decompressed image SHA-256 mismatch')
        remaining = slot - size
        while remaining:
            chunk = restored.read(min(len(zero), remaining))
            if not chunk or chunk != zero[:len(chunk)]:
                raise ValueError('invalid DSU padding')
            remaining -= len(chunk)
        if restored.read(1):
            raise ValueError('unexpected trailing data')
    with staging.open('rb') as archive:
        compressed_hash = hashlib.file_digest(archive, 'sha256').hexdigest()
    staging.replace(args.output)
    args.output.with_name(args.output.name + '.sha256').write_text(
        f'{compressed_hash}  {args.output.name}\n', encoding='ascii')
    print(f'{size} bytes APFS; {slot} bytes DSU; {args.output.stat().st_size} bytes gzip')
    print(f'SHA-256 {compressed_hash}')


if __name__ == '__main__':
    main()

