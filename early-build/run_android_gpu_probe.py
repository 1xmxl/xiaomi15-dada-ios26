"""Run the GPU-only tests under the current Android build using authorized ADB."""
import argparse
from datetime import datetime
from pathlib import Path
import re
import shlex
import subprocess
import sys

from run_android_baseline import adb_run


WALL_TRIALS = (
    ("no-query", "--mesh-profile-no-timestamps", False, False),
    ("query", "--mesh-profile", True, False),
    ("cached-readback", "--mesh-profile-cached-readback", False, True),
)


def android_wall_runs(adb, remote, output):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "native-mesh"))
    from summarize_mesh_wall_time import memory_summary, wall_summary

    cd = f"cd {shlex.quote(remote)}"
    rows = []
    for round_number, trials in enumerate((WALL_TRIALS, WALL_TRIALS[::-1]), 1):
        for label, flag, timestamps, cached in trials:
            output.write(f"GPU_WALL_ANDROID_RUN {round_number} {label}\n")
            output.write(adb("shell", "dumpsys thermalservice && dumpsys battery", timeout=15))
            output.flush()
            result = adb("shell", f"{cd} && ./mesh-vulkan-wall 8 6 --1440p {flag}", timeout=45)
            output.write(result)
            output.flush()
            if not re.search(r"^MESH_VK_DEVICE .*Adreno.* vendor=0x5143 ", result, re.M):
                raise RuntimeError("Mesh wall test did not use Adreno")
            memory = memory_summary(result, cached)
            rows.extend((round_number, label, *row, *memory)
                        for row in wall_summary("VULKAN", result, timestamps))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("adb", "artifacts", "logs"):
        parser.add_argument(name, type=Path)
    parser.add_argument("serial")
    parser.add_argument("mode", choices=("copy", "compute", "wall"))
    args = parser.parse_args()

    def adb(*command, timeout=25):
        return adb_run(args.adb, args.serial, *command, timeout=timeout)

    if adb("shell", "getprop ro.product.device").strip() != "dada":
        raise RuntimeError("Expected Xiaomi 15 (dada)")
    program = "mesh-vulkan-wall" if args.mode == "wall" else "mesh-vulkan"
    files = [program]
    if args.mode == "compute":
        files.append("gpu-mix.spv")
    if args.mode == "wall":
        files.extend(("mesh.vert.spv", "mesh.frag.spv"))
    for name in files:
        if not (args.artifacts / name).is_file():
            parser.error(f"Missing {name}")
    remote = adb("shell", "mktemp -d /data/local/tmp/dada-gpu.XXXXXX").strip()
    if not re.fullmatch(r"/data/local/tmp/dada-gpu\.[a-zA-Z0-9]{6}", remote):
        raise RuntimeError(f"Unexpected temporary directory {remote!r}")
    token = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    log_path = args.logs / f"android-dada-gpu-{args.mode}-{token}.log"
    command = f"cd {shlex.quote(remote)} && ./mesh-vulkan --gpu-{args.mode}"
    with log_path.open("x", encoding="utf-8") as output:
        try:
            if args.mode == "wall":
                fingerprint = adb("shell", "getprop ro.build.fingerprint").strip()
                output.write(f"ANDROID_BUILD {fingerprint}\n")
            for name in files:
                adb("push", args.artifacts / name, f"{remote}/{name}")
            adb("shell", f"chmod 755 {shlex.quote(remote + '/' + program)}")
            if args.mode == "wall":
                results = android_wall_runs(adb, remote, output)
            else:
                for sample in (1, 2):
                    output.write(f"GPU_PROBE_ANDROID_RUN {sample}\n")
                    output.write(adb("shell", "dumpsys thermalservice && dumpsys battery", timeout=15))
                    output.flush()
                    result = adb("shell", command, timeout=45)
                    output.write(result)
                    output.flush()
                    if f"GPU_{args.mode.upper()}_PASS" not in result or "Adreno" not in result:
                        raise RuntimeError("GPU workload did not validate")
        finally:
            targets = " ".join(shlex.quote(f"{remote}/{name}") for name in files)
            try:
                adb("shell", f"rm -f {targets} && rmdir {shlex.quote(remote)}")
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                output.write(f"GPU_PROBE_CLEANUP_FAILED {error}\n")
    print(log_path)
    if args.mode == "wall":
        summary = log_path.with_suffix(".tsv")
        with summary.open("x", encoding="ascii") as output:
            print("round\tmode\tdraws\ttimestamps\twindows\tframes\twall_fps\twall_us_per_frame\t"
                  "render_us_per_frame\tquery_us_per_frame\treadback_us_per_frame\tverify_us_per_frame\t"
                  "other_us_per_frame\tmemory_flags\tcached_available\tcached_selected\tcpu_staging\t"
                  "encode_submit_wait_fps_equivalent", file=output)
            for row in results:
                print(*(f"{item:.3f}" if isinstance(item, float) else item for item in row),
                      f"{1e6 / row[8]:.3f}", sep="\t", file=output)
        print(summary)


if __name__ == "__main__":
    main()
