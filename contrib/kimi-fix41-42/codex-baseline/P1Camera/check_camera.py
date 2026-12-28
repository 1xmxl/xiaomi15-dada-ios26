"""Read LF-delimited loader logs. Report observations, never infer visual success."""
from pathlib import Path
import re
import sys

patterns = {
    'M2 loaded': r'media: loaded in cameracaptured .*camera=1 torch=1',
    'rear ID': r'rear wide sensor matched .*chip_id=0x5650',
    'front ID': r'front OV32B40 matched .*chip_id=0x3242',
    'Camera app': r'Successfully spawned Camera\[',
    'stream opened': r'annibale: camera: .*stream: start',
    'capture/release error': r'dada_cam\(.*?\): (?:capture error|release failed|release blocked)',
    'camera daemon exit': r'cameracaptured \[\d+\]\).*exited (?:with|due)',
}


def report(data):
    lines = data.split('\n')
    for name, expression in patterns.items():
        matches = [str(i) for i, line in enumerate(lines, 1) if re.search(expression, line)]
        print(name, ', '.join(matches) or 'unobserved')
    stops = [tuple(map(int, pair)) for pair in re.findall(
        r'annibale: camera: [^\n]*?stream: stop \((\d+) frames, (\d+) pictures given\)', data)]
    print('stream stop counters (frames, pictures)', stops or 'unobserved')
    return any(frames > 0 for frames, _ in stops)


if __name__ == '__main__':
    for path in sys.argv[1:]:
        print(Path(path).name)
        print('positive stop counter', report(Path(path).read_bytes().decode('utf-8', 'replace')))
