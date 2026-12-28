#!/usr/bin/env python3
"""Poll fastboot/adb every 5s until device `DADA_DEVICE_SERIAL` enters fastboot.

If the device boots into Android/HyperOS (adb), automatically runs
`adb -s <serial> reboot bootloader` and keeps polling until it appears
in `fastboot devices`. Ignores `xnuloader`.

Usage:
    python3.12 v97i-dsu-fixed/wait_for_device.py && \
    python3.12 v97i-dsu-fixed/auto_run.py ...
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time

ADB = 'adb'
FB = 'fastboot'


def _run(cmd: list[str], timeout: float = 5.0) -> str:
    try:
        r = subprocess.run(cmd, timeout=timeout, capture_output=True, text=True, check=False)
        return r.stdout or ''
    except Exception:
        return ''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--serial', default='DADA_DEVICE_SERIAL')
    ap.add_argument('--interval', type=float, default=5.0)
    ap.add_argument('--timeout', type=float, default=0.0, help='0 = wait indefinitely')
    ap.add_argument('--no-adb-reboot', action='store_true')
    ap.add_argument('--chime', action='store_true')
    args = ap.parse_args()

    if args.chime:
        subprocess.run(['afplay', '/System/Library/Sounds/Glass.aiff'], check=False)

    t0 = time.monotonic()
    print(f'Waiting for {args.serial} (fastboot/adb every {args.interval:.1f}s)...', flush=True)
    rebooted_adb = False
    while True:
        fb_out = _run([FB, 'devices'], timeout=4.0)
        for line in fb_out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == args.serial and parts[1] == 'fastboot':
                print(f'DETECTED FASTBOOT {args.serial} at {time.strftime("%H:%M:%S")}', flush=True)
                return 0

        adb_out = _run([ADB, 'devices'], timeout=4.0)
        for line in adb_out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == args.serial and parts[1] == 'device':
                if args.no_adb_reboot:
                    print(f'DETECTED ADB {args.serial} at {time.strftime("%H:%M:%S")}', flush=True)
                    return 0
                if not rebooted_adb:
                    print(f'DETECTED ADB {args.serial} -> adb reboot bootloader at {time.strftime("%H:%M:%S")}', flush=True)
                    _run([ADB, '-s', args.serial, 'reboot', 'bootloader'], timeout=10.0)
                    rebooted_adb = True
                    time.sleep(2.0)
                    break

        if args.timeout > 0 and (time.monotonic() - t0) >= args.timeout:
            print(f'TIMEOUT waiting for {args.serial} after {args.timeout:.0f}s', flush=True)
            return 1
        time.sleep(args.interval)


if __name__ == '__main__':
    raise SystemExit(main())
