"""Read a complete Sponza replay without accepting failed or partial sample windows."""
import argparse
import csv
from hashlib import sha256
from pathlib import Path
import re
import sys

from summarize_foreground import THERMAL

PIPELINE = re.compile(r'SPONZA_PIPELINE load_us=(\d+) create_us=(\d+)\b')
PIXELS = re.compile(r'SPONZA_PIXELS (\d+)x(\d+) hash=([0-9a-f]{16}) distinct=(\d+) changed=(\d+)\b')
WINDOW = re.compile(
    r'SPONZA_WINDOW width=(\d+) height=(\d+) frames=(\d+) draws=(\d+) triangles=(\d+) '
    r'cpu_samples=(\d+) gpu_samples=(\d+) ([^\r\n]+)'
)
CUTS = ('wall', 'encode', 'cpu', 'offcpu', 'commit', 'wait', 'gpu')
COLS = tuple(f'{cut}_{p}_us' for cut in CUTS for p in ('p50','p95','p99'))
ORDER = ((1280, 720), (2560, 1440), (1280, 720))
AUTOTUNE = re.compile(r"TU_AUTOTUNE: Algorithm: ([A-Z_]+),")


def phase_span(log, label):
    begin = f'argv[1] = {label}_BEGIN'
    end = f'argv[1] = {label}_END'
    spans = re.findall(re.escape(begin) + r'([\s\S]*?)' + re.escape(end), log)
    if len(spans) != 1 or log.count(begin) != 1 or log.count(end) != 1:
        raise ValueError('The boot does not contain a complete Sponza phase')
    return spans[0]


def summarize(log, texture_format, specialized=False, profiled=False):
    label = 'SPONZA_PROFILED' if profiled else 'SPONZA_SPECIALIZED' if specialized else 'SPONZA'
    log = phase_span(log, label)
    if (specialized or profiled) and 'DADA_FEEDBACK_ROUTE specialized' not in log:
        raise ValueError('Sponza did not activate the specialized feedback path')
    if profiled and set(AUTOTUNE.findall(log)) != {'PROFILED'}:
        raise ValueError('Sponza did not confirm the profiled Turnip autotuner')
    if re.search(r'SPONZA_(?:FAIL|[A-Z_]*ERROR)\b', log) or len(re.findall(r'SPONZA_PASS\b',log)) != 1:
        raise ValueError('The Sponza executable did not pass')
    formats = re.findall(r'SPONZA_TEXTURES format=(astc|bgra8)\b', log)
    if formats != [texture_format]:
        raise ValueError('Sponza rendered with an unexpected texture format')
    pipelines = PIPELINE.findall(log)
    pix = PIXELS.findall(log)
    records = WINDOW.findall(log)
    if len(pipelines) != 1 or len(pix) != 3 or len(records) != 3:
        raise ValueError('Incomplete Sponza timing or pixel data')
    load, build = map(int, pipelines[0])
    if build <= 0 or pix[0][2] != pix[-1][2]:
        raise ValueError('Invalid pipeline duration or 720p repeat rendered a different frame')
    for phase, (window, image, size) in enumerate(zip(records, pix, ORDER), 1):
        w,h,n,draws,triangles,cpu,gpu = map(int,window[:7])
        if (w,h) != size or (int(image[0]),int(image[1])) != size:
            raise ValueError(f'Unexpected resolution in phase {phase}')
        if (n,draws,triangles) != (600,25,262241) or not 0 <= cpu <= n or not 0 <= gpu <= n:
            raise ValueError(f'Invalid workload or sample count in phase {phase}')
        if int(image[3]) < 10 or int(image[4]) < w*h//640:
            raise ValueError(f'The image was blank or uniform in phase {phase}')
        costs = {}
        for label, value in re.findall(r'\b([a-z]+_p(?:50|95|99)_us)=(\d+\.\d+)\b',window[7]):
            if label not in COLS or label in costs:
                raise ValueError(f'Duplicate or unexpected timing {label}')
            costs[label] = float(value)
        for cut, expected in (('wall',True),('encode',True),('commit',True),('wait',True),('cpu',cpu==n),('offcpu',cpu==n),('gpu',gpu==n)):
            p = tuple(costs.get(f'{cut}_{percentile}_us') for percentile in ('p50','p95','p99'))
            if expected:
                if any(x is None for x in p) or not 0 <= p[0] <= p[1] <= p[2] or (cut not in ('offcpu', 'commit') and not p[2]):
                    raise ValueError(f'Incomplete timings for {cut} in phase {phase}')
            elif any(x is not None for x in p):
                raise ValueError(f'Statistics have incomplete underlying samples for {cut}')
        if costs['wall_p50_us'] <= 0:
            raise ValueError('Invalid elapsed time')
        yield (phase,w,h,n,draws,triangles,cpu,gpu,load,build,image[2],image[3],image[4],
               *(costs.get(cut,'') for cut in COLS))


def compare_feedback(prefix, texture_format):
    modes = (
        ('auto', 'sponza', False, False),
        ('specialized', 'sponza_specialized', True, False),
        ('profiled', 'sponza_profiled', True, True),
    )
    images = {}
    for order in ('metal-first', 'vulkan-first'):
        for mode, marker, specialized, profiled in modes:
            file = Path(f'{prefix}-{order}-checkpoint-{marker}_end.log')
            log = file.read_bytes().decode('utf-8', errors='replace').replace('\0', '\n')
            heat = THERMAL.findall(phase_span(log, marker.upper()))
            clocks = ','.join(map(str, sorted({int(item[2]) for item in heat})))
            caps = ','.join(map(str, sorted({int(item[3]) for item in heat})))
            hottest = max((float(item[4]) for item in heat), default='')
            for row in summarize(log, texture_format, specialized, profiled):
                image = row[10:13]
                if image != images.setdefault(row[0], image):
                    raise ValueError(f'Sponza pixel mismatch in {order}, {mode}, phase {row[0]}')
                wall_p50, wall_p95, wall_p99 = row[13:16]
                gpu_p50, gpu_p95, gpu_p99 = row[-3:]
                if not gpu_p50:
                    raise ValueError(f'Sponza missing GPU timing in {order}, {mode}, phase {row[0]}')
                yield (order, mode, *row[:3], *image, wall_p50, wall_p95, wall_p99,
                       gpu_p50, gpu_p95, gpu_p99, len(heat), clocks, caps, hottest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path, help='A Sponza checkpoint, or a run prefix with --compare-feedback')
    parser.add_argument('--texture-format', choices=('astc','bgra8'), required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--feedback-specialized', action='store_true')
    mode.add_argument('--feedback-profiled', action='store_true')
    mode.add_argument('--compare-feedback', action='store_true')
    args = parser.parse_args()
    try:
        if args.compare_feedback:
            rows = list(compare_feedback(args.log, args.texture_format))
            writer = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
            writer.writerow(('order','mode','phase','width','height','pixel_hash','distinct','changed',
                             'wall_p50_us','wall_p95_us','wall_p99_us','gpu_p50_us','gpu_p95_us','gpu_p99_us',
                             'phase_thermal_samples','phase_gpu_mhz','phase_gpu_cap_mhz','phase_max_soc_c'))
            writer.writerows(rows)
            return
        data = args.log.read_bytes()
        rows = list(summarize(data.decode('utf-8',errors='replace').replace('\0','\n'),
                              args.texture_format, args.feedback_specialized, args.feedback_profiled))
    except (OSError, ValueError) as error:
        parser.exit(2,f'{error}\n')
    writer = csv.writer(sys.stdout,delimiter='\t',lineterminator='\n')
    writer.writerow(('phase','width','height','frames','draws','triangles','cpu_samples','gpu_samples',
                     'library_load_us','pipeline_create_us','pixel_hash','distinct','changed',*COLS,'log_sha256'))
    writer.writerows((*row,sha256(data).hexdigest()) for row in rows)


if __name__ == '__main__':
    main()

