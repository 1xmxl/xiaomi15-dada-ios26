"""Fetch the pinned Apple IPSW with resumable HTTP range downloads."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import shutil
import subprocess
import time


URL = ('https://updates.cdn-apple.com/2026SummerFCS/'
       'f768ecdf-e037-44e6-bfa6-949b6d127c4f/iPhone18,1_26.6.2_23G90_Restore.ipsw')
SIZE = 11_518_964_040
SHA256 = '0ca5a8e383df508b464951410e9e8d627ead8454e47b57c21d06a27d0d04598c'
CHUNK = 256 * 1024 * 1024
folder = Path(__file__).resolve().parents[1] / 'firmware'
destination = folder / URL.rsplit('/', 1)[1]
parts = folder / '23G90-parts'


def download(piece):
    first = piece * CHUNK
    last = min(first + CHUNK, SIZE) - 1
    part = parts / f'{piece:03}.part'
    head = part.with_suffix('.headers')
    expected = f'content-range: bytes {first}-{last}/{SIZE}'
    if part.is_file() and part.stat().st_size == last - first + 1 and head.is_file():
        if expected in head.read_text().lower().splitlines():
            return part
    error = None
    for attempt in range(4):
        try:
            subprocess.run(['curl', '-fSs', '--connect-timeout', '12', '--max-time', '180',
                            '--range', f'{first}-{last}', '-D', str(head), '-o', str(part), URL],
                           check=True)
            if part.stat().st_size != last - first + 1 or expected not in head.read_text().lower().splitlines():
                raise ValueError(f'Unexpected HTTP range for part {piece}')
            print(f'{piece:03}: verified {first}-{last}', flush=True)
            return part
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            error = exc
            time.sleep(1 + attempt)
    raise RuntimeError(f'Range {piece} failed') from error


def main():
    folder.mkdir(parents=True, exist_ok=True)
    if destination.is_file():
        with destination.open('rb') as file:
            if hashlib.file_digest(file, 'sha256').hexdigest() == SHA256:
                print('IPSW already verified:', destination, flush=True)
                return
        raise RuntimeError('Existing destination has a different SHA-256')
    parts.mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        paths = list(pool.map(download, range((SIZE + CHUNK - 1) // CHUNK)))
    assembled = destination.with_suffix('.assembling')
    with assembled.open('wb') as out:
        for path in paths:
            with path.open('rb') as part:
                shutil.copyfileobj(part, out, 4 * 1024 * 1024)
    with assembled.open('rb') as file:
        actual = hashlib.file_digest(file, 'sha256').hexdigest()
    if actual != SHA256:
        raise RuntimeError(f'IPSW SHA-256 mismatch: {actual}')
    assembled.rename(destination)
    print(actual, destination, flush=True)
    for path in paths:
        path.unlink()
        path.with_suffix('.headers').unlink()
    parts.rmdir()


if __name__ == '__main__':
    main()
