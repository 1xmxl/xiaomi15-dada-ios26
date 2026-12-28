#!/usr/bin/env python3
"""Hands-free single-boot runner for dada (fix40 + APFS).

Uses time.monotonic() (never OS cron/timer jitter) and strict 5s timeouts:
  1. Reboots from adb -> fastboot if needed, boots dada-usb-no-wdt.img.
  2. Stages oem ramdisk -> APFS -> XNUP -> oem run.
  3. Pulls logs at exact t=90s and t=115s (avoiding t=24-30s USB window).
  4. Optional --stop: waits until t=210s (after reboot-probe) and sends `oem stop`
     to return straight to DADA_DEVICE_SERIAL fastboot (fallback: adb reboot bootloader).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import time

ADB = 'adb'
FB = 'fastboot'
UEFI = '${DADA_WORKSPACE}/dada-uefi-release/dada-usb-no-wdt.img'
LOGS = Path('${DADA_WORKSPACE}/logs')


def _run(cmd: list[str], timeout: float = 15, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, timeout=timeout, check=check, text=True, capture_output=True)


def wait_for_fastboot(serial: str, timeout: float = 35) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        r = _run([FB, 'devices'], timeout=5, check=False)
        if serial in r.stdout:
            return True
        time.sleep(0.5)
    return False


def pull_log(path: Path) -> bool:
    t_start = time.monotonic()
    try:
        r1 = _run([FB, '-s', 'xnuloader', 'oem', 'log'], timeout=12, check=True)
        t_log = time.monotonic() - t_start
        _run([FB, '-s', 'xnuloader', 'get_staged', str(path)], timeout=12, check=True)
        t_tot = time.monotonic() - t_start
        print(f'PULLED {path.name} ({path.stat().st_size} B, oem_log={t_log:.2f}s, total={t_tot:.2f}s)', flush=True)
        _ = r1
        return True
    except Exception as exc:
        print(f'PULL FAIL {path.name} after {time.monotonic() - t_start:.2f}s: {exc}', flush=True)
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--xnup', required=True, type=Path)
    ap.add_argument('--apfs', required=True, type=Path)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--offsets', default='15,90,115')
    ap.add_argument('--stop', action='store_true')
    ap.add_argument('--stop-at', type=int, default=215)
    args = ap.parse_args()

    offsets = [int(x) for x in args.offsets.split(',') if x.strip()]

    # Ensure DADA_DEVICE_SERIAL fastboot
    fb_devs = _run([FB, 'devices'], timeout=5, check=False).stdout
    if 'DADA_DEVICE_SERIAL' not in fb_devs:
        adb_devs = _run([ADB, 'devices'], timeout=5, check=False).stdout
        if 'DADA_DEVICE_SERIAL' in adb_devs:
            print('adb -> reboot bootloader', flush=True)
            _run([ADB, '-s', 'DADA_DEVICE_SERIAL', 'reboot', 'bootloader'], timeout=10, check=False)
        if not wait_for_fastboot('DADA_DEVICE_SERIAL', 35):
            print('ERROR: DADA_DEVICE_SERIAL fastboot not found', flush=True)
            return 2

    print(f'Booting UEFI for {args.tag}...', flush=True)
    _run([FB, '-s', 'DADA_DEVICE_SERIAL', 'boot', UEFI], timeout=20)
    if not wait_for_fastboot('xnuloader', 30):
        print('ERROR: xnuloader timeout', flush=True)
        return 3
    time.sleep(1.0)

    _run([FB, '-s', 'xnuloader', 'oem', 'ramdisk'], timeout=10)
    _run([FB, '-s', 'xnuloader', 'stage', str(args.apfs)], timeout=30)
    _run([FB, '-s', 'xnuloader', 'stage', str(args.xnup)], timeout=20)
    _run([FB, '-s', 'xnuloader', 'oem', 'run'], timeout=10)
    t0 = time.monotonic()
    print(f'OEM RUN SENT for {args.tag} at {time.strftime("%H:%M:%S")}', flush=True)

    LOGS.mkdir(parents=True, exist_ok=True)
    ok_any = False
    for off in offsets:
        rem = (t0 + off) - time.monotonic()
        if rem > 0:
            time.sleep(rem)
        out = LOGS / f'auto-{args.tag}-{off}s.log'
        if pull_log(out):
            ok_any = True
        else:
            break

    if args.stop and ok_any:
        rem = (t0 + args.stop_at) - time.monotonic()
        if rem > 0:
            time.sleep(rem)
        # Try pulling final pre-stop log with reboot-probe
        pull_log(LOGS / f'auto-{args.tag}-{args.stop_at}s.log')
        try:
            _run([FB, '-s', 'xnuloader', 'oem', 'stop'], timeout=5, check=True)
            print('oem stop OKAY -> waiting for DADA_DEVICE_SERIAL fastboot', flush=True)
        except Exception as exc:
            print(f'oem stop failed: {exc}', flush=True)
            return 4
        end = time.monotonic() + 35
        while time.monotonic() < end:
            if 'DADA_DEVICE_SERIAL' in _run([FB, 'devices'], timeout=5, check=False).stdout:
                print(f'DIRECT FASTBOOT at {time.strftime("%H:%M:%S")}', flush=True)
                return 0
            if 'DADA_DEVICE_SERIAL' in _run([ADB, 'devices'], timeout=5, check=False).stdout:
                print('HYPEROS -> adb reboot bootloader', flush=True)
                _run([ADB, '-s', 'DADA_DEVICE_SERIAL', 'reboot', 'bootloader'], timeout=10, check=False)
                if wait_for_fastboot('DADA_DEVICE_SERIAL', 25):
                    print('FASTBOOT VIA ADB OK', flush=True)
                    return 0
                return 5
            time.sleep(0.8)
        print('REBOOT TIMEOUT', flush=True)
        return 6
    return 0 if ok_any else 7


if __name__ == '__main__':
    raise SystemExit(main())
