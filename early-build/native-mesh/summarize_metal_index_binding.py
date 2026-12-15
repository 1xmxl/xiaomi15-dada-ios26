"""Verify recorded switches, frame fingerprints and timing for the Metal bridge trials."""

import argparse
import csv
from pathlib import Path
import re
import sys

from summarize_mesh_trilayer import THERMAL, phase_rows, text
from summarize_sponza import summarize as sponza_rows


MODES = {
    "off": ("0", "0"),
    "on": ("1", "0"),
    "indices": ("0", "1"),
    "offset": ("0", "0"),
}
SWITCH = re.compile(r"DADA_METAL_SWITCHES process=(metal_mesh|sponza-metal) resource_owners=([01]) index_binding=([01])\b")
RUNTIME_SWITCH = re.compile(r"DADA_M2V_INDEX_BINDING enabled=([01])\b")
OFFSET_SWITCH = re.compile(r"DADA_M2V_BUFFER_OFFSET enabled=([01])\b")
METRICS = ("encode_us", "caller_cpu_us", "gpu_us", "render_us", "encode_p95_us")


def phase(log, label, process, mode, offset_trial=False):
    boundary = rf"argv\[1\] = {label}_BEGIN\b(.*?)argv\[1\] = {label}_END\b"
    spans = re.findall(boundary, log, re.S)
    if len(spans) != 1:
        raise ValueError(f"Expected one complete {label} phase")
    body, = spans
    expected = [(process, *MODES[mode])]
    if SWITCH.findall(body) != expected:
        raise ValueError(f"{label}: expected the {mode} plugin switches, saw {SWITCH.findall(body)}")
    if RUNTIME_SWITCH.findall(body) != [MODES[mode][1]]:
        raise ValueError(f"{label}: Rust runtime did not report the requested {mode} setting")
    if offset_trial and OFFSET_SWITCH.findall(body) != [str(int(mode == "offset"))]:
        raise ValueError(f"{label}: Rust runtime did not report the requested buffer offset switch")
    return body


def thermals(body):
    rows = THERMAL.findall(body)
    return (
        len(rows),
        tuple(sorted({int(row[2]) for row in rows})),
        tuple(sorted({int(row[3]) for row in rows})),
        max((float(row[4]) for row in rows), default=None),
    )


def measurements(prefix, mode, offset_trial=False):
    mesh_log = text(Path(f"{prefix}-{mode}-checkpoint-gpu_1440p_end.log"))
    sponza_log = text(Path(f"{prefix}-{mode}-checkpoint-sponza_end.log"))
    mesh = phase(mesh_log, "GPU_1440P", "metal_mesh", mode, offset_trial)
    sponza = phase(sponza_log, "SPONZA", "sponza-metal", mode, offset_trial)
    if "MESH_TARGET mode=shared bind=rebind readback=blit bytes=14745600 depth=store" not in mesh:
        raise ValueError("The 1440p geometry test must use the common target and readback")
    for row in phase_rows("METAL", mesh):
        draws, _, frames = row[:3]
        if row[9] != frames or not row[12] or row[11] < 0:
            raise ValueError(f"Mesh {draws}: incomplete GPU and CPU timing samples")
        yield f"mesh-1440p-{draws}", row[-4:], tuple(row[i] for i in (6, 13, 10, 5, 19)), thermals(mesh)

    for row in sponza_rows(sponza_log, "bgra8"):
        stage, width, height, frames, _, _, cpu, gpu = row[:8]
        if cpu != frames or gpu != frames:
            raise ValueError(f"Sponza {stage}: incomplete GPU and CPU timing samples")
        yield (f"sponza-{stage}-{width}x{height}", row[10:13],
               tuple(row[i] for i in (16, 19, 31, 13, 17)), thermals(sponza))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("prefix", type=Path)
    cli.add_argument("--modes", nargs="+", choices=tuple(MODES), default=["off", "on", "indices"])
    args = cli.parse_args()
    if args.modes[0] != "off" or len(set(args.modes)) != len(args.modes):
        cli.error("Start with off and list each mode once")
    offset_trial = "offset" in args.modes
    try:
        samples = [dict((label, (pixels, stats, heat)) for label, pixels, stats, heat in measurements(args.prefix, mode, offset_trial))
                   for mode in args.modes]
        rows = []
        for mode, sample in zip(args.modes, samples, strict=True):
            control = samples[0]
            if sample.keys() != control.keys() or len(sample) != 5:
                raise ValueError("Mismatched or incomplete workload set")
            for label, (pixels, stats, heat) in sample.items():
                baseline_pixels, baseline_stats, (base_n, base_gpu, base_cap, base_hot) = control[label]
                if pixels != baseline_pixels:
                    raise ValueError(f"{mode} {label}: rendered pixels differ from off")
                n, gpu, cap, hot = heat
                status = "unsampled" if not n or not base_n else (
                    "same_gpu_clock_and_cap" if (gpu, cap) == (base_gpu, base_cap) and len(gpu) == 1
                    else "different_or_mixed_gpu_clocks"
                )
                rows.append((mode, label, pixels[0], *stats,
                             *(f"{value - base:.3f}" for value, base in zip(stats, baseline_stats, strict=True)),
                             n, ",".join(map(str, gpu)), ",".join(map(str, cap)), hot,
                             hot - base_hot if hot is not None and base_hot is not None else "", status))
    except (OSError, ValueError) as error:
        cli.exit(2, str(error) + "\n")
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("mode", "workload", "pixel_hash", *METRICS,
                     *(name + "_delta_from_off" for name in METRICS), "thermal_samples", "gpu_mhz",
                     "gpu_cap_mhz", "max_soc_c", "max_soc_delta_c", "clock_comparison"))
    writer.writerows(rows)


if __name__ == "__main__":
    main()
