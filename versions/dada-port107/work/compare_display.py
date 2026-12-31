"""Compare cumulative counters at matching frame numbers. Each input is a single boot."""
import argparse
import csv
import re
from pathlib import Path

SAMPLE = re.compile(rb'(\d+) frames shown \((\d+) zero-copy, pipe (\d+)\), (\d+) us avg \(latch (\d+) us, pipe_wait (\d+) us,')
CHECKPOINTS = (601, 1201, 1801, 2401, 4201, 9601)

def samples(path):
    files = sorted(path.glob("*.log")) if path.is_dir() else [path]
    found = {}
    for f in files:
        for match in SAMPLE.finditer(f.read_bytes()):
            n, z, p, submit, latch, wait = map(int, match.groups())
            if n not in CHECKPOINTS or n < max(z, p):
                continue
            row = z, p, submit, latch, wait
            if found.setdefault(n, row) != row:
                raise ValueError(f"Conflicting samples at frame {n} in {path}. Use one boot per input.")
    if not found:
        raise ValueError(f"No complete counters in {path}")
    return found

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boots", nargs="+", metavar="LABEL=FILE_OR_DIR")
    parser.add_argument("-o", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    print("pipe_wait_us", *CHECKPOINTS)
    for arg in args.boots:
        label, path = arg.split("=", 1)
        data = samples(Path(path))
        print(label, *(data[n][-1] if n in data else "-" for n in CHECKPOINTS))
        rows.extend((label, n, *data[n]) for n in CHECKPOINTS if n in data)
    with args.o.open("w", newline="", encoding="utf8") as stream:
        out = csv.writer(stream)
        out.writerow(("boot","frames","zero_copy","pipelined","submit_us","latch_us","pipe_wait_us"))
        out.writerows(rows)

if __name__ == "__main__":
    main()
