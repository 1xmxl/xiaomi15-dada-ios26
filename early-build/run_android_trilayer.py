"""Collect a verified, unprivileged Android Vulkan control on Xiaomi 15."""

import argparse
from datetime import datetime
from hashlib import file_digest
from pathlib import Path
import re
import shlex
import subprocess

from run_android_baseline import adb_run


BINARY = 'mesh-vulkan-trilayer'
INPUTS = (BINARY, 'mesh.vert.spv', 'mesh.frag.spv')
FILES = 'SHA256-mesh-trilayer-20261203.txt'
SNAPSHOT = """echo clock; date +%s
echo battery; dumpsys battery
echo thermal; dumpsys thermalservice
for node in /sys/class/kgsl/kgsl-3d0/gpuclk /sys/class/kgsl/kgsl-3d0/devfreq/cur_freq \
  /sys/devices/system/cpu/cpufreq/policy*/scaling_cur_freq; do
  if value=$(cat "$node" 2>/dev/null) && [ -n "$value" ]; then printf 'frequency %s %s\n' "$node" "$value"; fi
done"""
SAMPLE_CLOCKS = """i=0
while [ "$i" -lt 9 ]; do
  printf 'ANDROID_CLOCK time_s='; cut -d ' ' -f 1 /proc/uptime
  for node in /sys/class/kgsl/kgsl-3d0/gpuclk /sys/class/kgsl/kgsl-3d0/devfreq/cur_freq \
    /sys/devices/system/cpu/cpufreq/policy*/scaling_cur_freq; do
    if value=$(cat "$node" 2>/dev/null) && [ -n "$value" ]; then printf 'frequency %s %s\n' "$node" "$value"; fi
  done
  i=$((i+1))
  sleep 2
done"""


def verify(artifacts):
    pairs = [line.split('  ', 1) for line in (artifacts / FILES).read_text(encoding='ascii').splitlines()]
    if len(pairs) != len(INPUTS) or {name for _, name in pairs} != set(INPUTS):
        raise ValueError('Unexpected Android input manifest')
    for expected, name in pairs:
        with (artifacts / name).open('rb') as handle:
            if file_digest(handle, 'sha256').hexdigest() != expected:
                raise ValueError(f'Android input changed: {name}')


def run(adb, invoke, remote, round_number, out):
    out.write(f'ANDROID_MESH_BEGIN {round_number} {datetime.now().astimezone().isoformat()}\n')
    out.write(invoke('shell', SNAPSHOT, timeout=20))
    out.flush()
    workload = (
        f'cd {shlex.quote(remote)} || exit 1\n'
        "printf 'ANDROID_RENDER_UPTIME_BEGIN '; cut -d ' ' -f 1 /proc/uptime\n"
        f'./{BINARY} 8 6 --1440p --mesh-profile\n'
        'result=$?\n'
        "printf 'ANDROID_RENDER_UPTIME_END '; cut -d ' ' -f 1 /proc/uptime\n"
        'exit "$result"'
    )
    argv = ('shell', workload)
    args = [str(adb[0]), '-s', adb[1]]
    with subprocess.Popen([*args, 'shell', SAMPLE_CLOCKS], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding='utf-8', errors='replace') as sampler:
        try:
            output = invoke(*argv, timeout=60)
            out.write(output)
        finally:
            try:
                clocks, _ = sampler.communicate(timeout=23)
            except subprocess.TimeoutExpired:
                sampler.kill()
                clocks, _ = sampler.communicate()
            out.write('\nANDROID_CONCURRENT_CLOCKS_BEGIN\n')
            out.write(clocks)
            out.write('\nANDROID_CONCURRENT_CLOCKS_END\n')
    out.write(invoke('shell', SNAPSHOT, timeout=20))
    if 'PASS: indexed textured depth mesh' not in output:
        raise RuntimeError(f'Android run {round_number} did not pass its local pixel check')
    out.write(f'ANDROID_MESH_END {round_number} {datetime.now().astimezone().isoformat()}\n')
    out.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('adb', type=Path)
    parser.add_argument('artifacts', type=Path)
    parser.add_argument('serial')
    parser.add_argument('log', type=Path)
    args = parser.parse_args()
    verify(args.artifacts)

    def adb(*command, timeout=25):
        return adb_run(args.adb, args.serial, *command, timeout=timeout)

    if adb('shell', 'getprop ro.product.device').strip() != 'dada':
        raise RuntimeError('Expected Xiaomi 15 (dada)')
    with args.log.open('x', encoding='utf-8') as out:
        out.write('ANDROID_BUILD ' + adb('shell', 'getprop ro.build.fingerprint').strip() + '\n')
        remote = adb('shell', 'mktemp -d /data/local/tmp/dada-trilayer.XXXXXX').strip()
        if not re.fullmatch(r'/data/local/tmp/dada-trilayer\.[a-zA-Z0-9]{6}', remote):
            raise RuntimeError(f'Unexpected test directory {remote!r}')
        try:
            for name in INPUTS:
                adb('push', args.artifacts / name, f'{remote}/{name}')
            adb('shell', f'chmod 755 {shlex.quote(remote + "/" + BINARY)}')
            for number in (1, 2):
                run((args.adb, args.serial), adb, remote, number, out)
        finally:
            names = ' '.join(shlex.quote(f'{remote}/{name}') for name in INPUTS)
            try:
                adb('shell', f'rm -f {names} && rmdir {shlex.quote(remote)}')
            except (RuntimeError, subprocess.TimeoutExpired) as failure:
                out.write(f'ANDROID_CLEANUP_FAILED {failure}\n')
    print(args.log)


if __name__ == '__main__':
    main()
