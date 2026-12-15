"""Summarize validated copy, compute and mesh runs from Android and iOS logs."""
import argparse
from math import ceil
from pathlib import Path
import re
from statistics import median

SAMPLE = re.compile(r"GPU_(COPY|COMPUTE)_SAMPLE (?:bytes|rounds)=(\d+) index=(\d+)"
                    r" wall_us=(\d+\.\d+) gpu_us=(\d+\.\d+)")
EXPECTED = {"COPY": (4 << 20, 16 << 20, 64 << 20), "COMPUTE": (8, 128)}
LAYER_PHASE = re.compile(r'argv\[1\] = LAYER_(METAL|VULKAN)_BEGIN\b(.*?)argv\[1\] = LAYER_\1_END\b', re.S)
LAYER_CHECKPOINT = re.compile(r'^(.+)-checkpoint-layer_(metal|vulkan)_end\.log$')
# The kernel console can prefix an intact userland record with another message.
MESH_HEADER = re.compile(r'dada-(metal|vulkan)-mesh: (\d+)x(\d+), (\d+)/(\d+) draws,')
MESH_WINDOW = re.compile(r'MESH_WINDOW draws=(64|256) window=(\d+) frames=(\d+) seconds=([\d.]+)\b')


LOAD_SAMPLE = re.compile(r"GPU_LOAD_SAMPLE width=(\d+) height=(\d+) group=(\d+)"
                         r" order=(\d+) discard=(\d+) wall_us=(\d+\.\d+) gpu_us=(\d+\.\d+)")
LOAD_DIMENSIONS = ((1280, 720), (2560, 1440))
LOAD_GROUPS = 16
SCISSOR_PASS = re.compile(r'GPU_SCISSOR_PASS width=(\d+) height=(\d+)')


def attachment_summary(part, run):
    scissors = {tuple(map(int, match)) for match in SCISSOR_PASS.findall(part)}
    if scissors != set(LOAD_DIMENSIONS):
        raise ValueError(f'Missing scissor pixel check in run {run}')
    samples = {}
    for w, h, group, order, discard, wall, gpu in LOAD_SAMPLE.findall(part):
        width, height, group, order, discard = map(int, (w, h, group, order, discard))
        key = (width, height, group, order)
        sample = (discard, float(wall), float(gpu))
        if key in samples and samples[key] != sample:
            raise ValueError(f"Conflicting attachment sample {key} in run {run}")
        samples[key] = sample

    expected = {(width, height, group, order) for width, height in LOAD_DIMENSIONS
                for group in range(LOAD_GROUPS) for order in range(4)}
    if set(samples) != expected:
        raise ValueError(f"Incomplete attachment samples in run {run}")
    for width, height in LOAD_DIMENSIONS:
        actions = [[], []]
        wall_deltas, gpu_deltas = [], []
        for group in range(LOAD_GROUPS):
            rows = [samples[width, height, group, order] for order in range(4)]
            expected_order = [(order in (1, 2)) ^ bool(group % 2) for order in range(4)]
            if [action for action, _, _ in rows] != expected_order or any(wall <= 0 for _, wall, _ in rows):
                raise ValueError(f"Invalid attachment action or time in run {run}, group {group}")
            timings = [[], []]
            for action, wall, gpu in rows:
                actions[action].append((wall, gpu))
                timings[action].append((wall, gpu))
            wall_deltas.append(median(wall for wall, _ in timings[1]) -
                               median(wall for wall, _ in timings[0]))
            if all(gpu > 0 for _, _, gpu in rows):
                gpu_deltas.append(median(gpu for _, gpu in timings[1]) -
                                  median(gpu for _, gpu in timings[0]))

        for name, action in zip(("LOAD", "DONT_CARE"), actions):
            wall = sorted(row[0] for row in action)
            gpu = [row[1] for row in action if row[1] > 0]
            yield (run, name, f"{width}x{height}", median(wall), wall[ceil(len(wall) * .95) - 1],
                   median(gpu) if len(gpu) == len(wall) else None, None)
        yield (run, "DONT_CARE-minus-LOAD", f"{width}x{height}", median(wall_deltas), None,
               median(gpu_deltas) if len(gpu_deltas) == LOAD_GROUPS else None, None)


def summarize(data):
    chunks = re.split(r"(?m)^GPU_PROBE_ANDROID_RUN \d+\s*$", data)
    android = len(chunks) > 1
    for run, part in enumerate(chunks[1:] if android else chunks, 1):
        if "GPU_LOAD_PASS" in part and "GPU_LOAD_FAIL" not in part:
            yield from attachment_summary(part, run)
        for kind, sizes in EXPECTED.items():
            if f"GPU_{kind}_PASS" not in part or f"GPU_{kind}_FAIL" in part:
                continue
            for size in sizes:
                rows = {}
                for mode, amount, index, wall, gpu in SAMPLE.findall(part):
                    if (mode, int(amount)) != (kind, size):
                        continue
                    sample = float(wall), float(gpu)
                    index = int(index)
                    if index in rows and rows[index] != sample:
                        raise ValueError(f"Conflicting sample for {kind} {size} run {run}")
                    rows[index] = sample
                if set(rows) != set(range(32)):
                    raise ValueError(f"Incomplete sample set for {kind} {size} run {run}")
                wall = sorted(value[0] for value in rows.values())
                if wall[0] <= 0:
                    raise ValueError(f"Invalid wall time for {kind} {size} run {run}")
                gpu = [value[1] for value in rows.values() if value[1] > 0]
                med = median(wall)
                yield (run, kind, size, med, wall[ceil(len(wall) * .95) - 1],
                       median(gpu) if len(gpu) == len(wall) else None,
                       2 * size / (med * 1000) if kind == "COPY" else None)


def mesh_measurements(api, phase, dimensions=(2560, 1440)):
    width, height = dimensions
    stats = {}
    if (phase.count('PASS: indexed textured depth mesh') != 1 or
            MESH_HEADER.findall(phase) != [(api.lower(), str(width), str(height), '64', '256')]):
        raise ValueError(f'Missing validated {width}x{height} offscreen mesh for {api}')
    for draws in (64, 256):
        selected = [row for row in MESH_WINDOW.findall(phase) if int(row[0]) == draws]
        if not selected or sorted(int(row[1]) for row in selected) != list(range(1, len(selected) + 1)):
            raise ValueError(f'Incomplete offscreen graphics windows at {draws} draws')
        seconds = sum(float(row[3]) for row in selected)
        if seconds < 5.90:
            raise ValueError(f'Incomplete offscreen graphics interval at {draws} draws')
        stats[draws] = sum(int(row[2]) for row in selected) / seconds
    return stats


def read_phases(path):
    data = path.read_bytes().decode("utf-8", errors="replace").replace("\0", "\n")
    return LAYER_PHASE.findall(data)


def load_paired_phases(paths, from_checkpoints):
    if not from_checkpoints:
        for path in paths:
            phases = read_phases(path)
            if len(phases) != 2 or {api for api, _ in phases} != {'METAL', 'VULKAN'}:
                raise SystemExit(f"{path.name}: expected two complete paired API phases from one boot")
            yield path.name, phases
        return

    if len(paths) != 2:
        raise SystemExit("Provide the two end checkpoints from one boot in execution order")
    names = [LAYER_CHECKPOINT.fullmatch(path.name) for path in paths]
    if (None in names or paths[0].resolve().parent != paths[1].resolve().parent or
            names[0][1] != names[1][1] or names[0][2] == names[1][2]):
        raise SystemExit("Expected LAYER_METAL_END and LAYER_VULKAN_END checkpoints with the same run prefix")

    phases = []
    for path, name in zip(paths, names):
        complete = read_phases(path)
        seen = [api for api, _ in complete]
        api = name[2].upper()
        allowed = [[api], [names[0][2].upper(), api]] if phases else [[api]]
        if seen not in allowed:
            raise SystemExit(f"{path.name}: missing a complete phase or inconsistent execution order")
        phases.append(next((label, body) for label, body in complete if label == api))
    yield names[0][1], phases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+")
    parser.add_argument("--compare-apis", action="store_true", help="Compare paired Metal and Turnip phases in each iOS boot")
    parser.add_argument("--phase-checkpoints", action="store_true",
                        help="Read two matching API end checkpoints in execution order")
    args = parser.parse_args()
    if args.phase_checkpoints and not args.compare_apis:
        parser.error("--phase-checkpoints requires --compare-apis")
    if args.compare_apis:
        expected = {(kind, size) for kind, sizes in EXPECTED.items() for size in sizes}
        print("log\tfirst_api\ttest\tsize\tmetal_p50_us\tvulkan_p50_us\tmetal_p95_us\tvulkan_p95_us\t"
              "metal_gpu_p50_us\tvulkan_gpu_p50_us\tmetal_vs_vulkan_wall_pct\tmetal_fps\tvulkan_fps\t"
              "metal_vs_vulkan_throughput_pct")
        for run_name, phases in load_paired_phases(args.logs, args.phase_checkpoints):
            summaries = {api: {(kind, size): values
                               for _, kind, size, *values in summarize(phase)}
                         for api, phase in phases}
            if any(set(summary) != expected for summary in summaries.values()):
                raise SystemExit(f"{run_name}: different or incomplete checked workloads")
            graphics = {api: mesh_measurements(api, phase) for api, phase in phases}
            for key in sorted(expected):
                m50, m95, m_gpu, _ = summaries["METAL"][key]
                v50, v95, v_gpu, _ = summaries["VULKAN"][key]
                numbers = (m50, v50, m95, v95, m_gpu, v_gpu, 100 * (m50 - v50) / v50)
                print(run_name, phases[0][0], *key,
                      *(f"{value:.3f}" if value is not None else "" for value in numbers), "", "", "", sep="\t")
            for draws in (64, 256):
                metal, vulkan = graphics["METAL"][draws], graphics["VULKAN"][draws]
                print(run_name, phases[0][0], "GRAPHICS_1440P", draws, *([""] * 7),
                      f"{metal:.3f}", f"{vulkan:.3f}", f"{100 * (metal - vulkan) / vulkan:+.3f}", sep="\t")
        return
    print("log\trun\ttest\tbytes_or_rounds\twall_p50_us\twall_p95_us\tgpu_p50_us\tread_plus_write_GBps")
    for path in args.logs:
        data = path.read_bytes().decode("utf-8", errors="replace").replace("\0", "\n")
        results = list(summarize(data))
        if not results:
            raise SystemExit(f"{path.name}: no validated samples")
        for entry in results:
            print(path.name, *(f"{value:.3f}" if isinstance(value, float) else
                               value if value is not None else "" for value in entry), sep="\t")


if __name__ == "__main__":
    main()
