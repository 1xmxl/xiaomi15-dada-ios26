"""Collect the current Android build baseline from an ADB-authorized Xiaomi 15."""
import argparse
from datetime import datetime
from pathlib import Path
import re
import shlex
import subprocess

from summarize_performance import memory_latency, summarize

ARTIFACTS = ("cpu-test", "stream-dada", "mesh-vulkan", "mesh.vert.spv", "mesh.frag.spv")


def adb_run(adb, serial, *arguments, timeout=25):
    result = subprocess.run(
        [str(adb), "-s", serial, *map(str, arguments)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
        encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise RuntimeError(f"ADB {arguments[0]} failed: {result.stdout.strip()}")
    return result.stdout


def render_summary(log):
    parsed = summarize(log)
    streams = {key: value for key, value in parsed.items() if key.startswith("stream_")}
    if not parsed.get("mesh_pixel_check") or not parsed.get("stream_validated"):
        raise RuntimeError("GPU pixel validation or STREAM results missing")
    lines = []
    for draws in (64, 256):
        summary = re.search(rf"^MESH_VK_SUMMARY draws={draws} frames=(\d+) fps=([\d.]+)", log, re.M)
        if not summary:
            raise RuntimeError(f"missing final GPU result for {draws} draws")
        gpu = parsed.get(f"mesh_{draws}_gpu_p95_us_median_of_windows", "unavailable")
        lines.append(f"Android Vulkan {draws} draws: {summary[2]} FPS, GPU window P95 {gpu} us")
    samples = re.findall(r"cpu_test: one thread took (\d+) ms; 7 threads at once took (\d+) ms", log)
    if len(samples) != 5:
        raise RuntimeError("expected five seven-thread CPU samples")
    lines.append(f"CPU 1/7 thread samples (ms): {samples}")
    lines.extend(f"{key}={value}" for key, value in sorted(streams.items()))
    return "\n".join(lines) + "\n"


def render_comparison(android_log, ios_log):
    android, ios = (summarize(log) for log in (android_log, ios_log))
    for platform, parsed in (("Android", android), ("iOS", ios)):
        if not (parsed.get("mesh_pixel_check") and parsed.get("stream_validated")
                and parsed.get("cpu_threads") == 7 and parsed.get("cpu_samples") == 5):
            raise ValueError(f"{platform} log does not contain the matched validated suite")
        if any(parsed.get(f"mesh_{draws}_missing_windows") != 0 for draws in (64, 256)):
            raise ValueError(f"{platform} log has missing offscreen windows")

    rows = ["metric\tAndroid\tiOS\tiOS % of Android"]
    metrics = [
        ("CPU single-thread median (ms)", "cpu_single_ms_median"),
        ("CPU seven-thread median (ms)", "cpu_parallel_ms_median"),
    ]
    for label, key in metrics:
        baseline, candidate = android[key], ios[key]
        rows.append(f"{label}\t{baseline:g}\t{candidate:g}\t{100 * baseline / candidate:.1f}")
    for prefix, size in (("mesh", "720p"), ("mesh_1440p", "1440p")):
        if not (android.get(f"{prefix}_pixel_check") and ios.get(f"{prefix}_pixel_check")):
            continue
        for draws in (64, 256):
            key = f"{prefix}_{draws}"
            if any(s.get(f"{key}_missing_windows") != 0 for s in (android, ios)):
                raise ValueError(f"incomplete {size} log for {draws} draws")
            baseline, candidate = (s[f"{key}_observed_frames"] / s[f"{key}_observed_seconds"]
                                   for s in (android, ios))
            name = f"Offscreen {draws} draws" if prefix == "mesh" else f"Offscreen {size} {draws} draws"
            rows.append(f"{name} (FPS)\t{baseline:.2f}\t{candidate:.2f}\t{100 * candidate / baseline:.1f}")
    for kernel in ("copy", "scale", "add", "triad"):
        key = f"stream_{kernel}_average_MBps"
        baseline, candidate = android[key], ios[key]
        rows.append(f"STREAM {kernel} (MB/s)\t{baseline:.1f}\t{candidate:.1f}\t{100 * candidate / baseline:.1f}")
    latency_a, latency_i = memory_latency(android_log), memory_latency(ios_log)
    for size in sorted(latency_a.keys() & latency_i.keys()):
        baseline, candidate = latency_a[size], latency_i[size]
        rows.append(f"Serial {size >> 10} KiB (ns/load)\t{baseline:.2f}\t{candidate:.2f}\t{100 * candidate / baseline:.1f}")
    return "\n".join(rows) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adb", type=Path)
    parser.add_argument("serial", help="ADB serial of the Xiaomi 15")
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("logs", type=Path)
    parser.add_argument('--ios-log', type=Path, help='Optional matched iOS log for side-by-side results')
    parser.add_argument('--gpu-1440p', action='store_true', help='Also capture the matching 1440p Vulkan workload')
    parser.add_argument('--memory-latency', action='store_true', help='Include serial cache and DRAM latency')
    args = parser.parse_args()

    artifacts = (*ARTIFACTS, "memory-latency") if args.memory_latency else ARTIFACTS
    for name in artifacts:
        if not (args.artifacts / name).is_file():
            parser.error(f"missing artifact {name}")
    args.logs.mkdir(parents=True, exist_ok=True)
    stem = "android-dada-baseline-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    log_path = args.logs / f"{stem}.log"

    def adb(*arguments, timeout=25):
        return adb_run(args.adb, args.serial, *arguments, timeout=timeout)

    product = adb("shell", "getprop ro.product.device").strip()
    if product != "dada":
        raise RuntimeError(f"expected Android product dada, got {product!r}")
    fingerprint = adb("shell", "getprop ro.build.fingerprint").strip()
    hardware_sku = adb("shell", "getprop ro.boot.hardware.sku").strip()
    rom = adb("shell", "getprop ro.build.version.oplusrom").strip()
    remote = adb("shell", "mktemp -d /data/local/tmp/dada-baseline.XXXXXX").strip()
    if not re.fullmatch(r"/data/local/tmp/dada-baseline\.[a-zA-Z0-9]{6}", remote):
        raise RuntimeError(f"unexpected temporary directory {remote!r}")

    with log_path.open("x", encoding="utf-8") as output:
        def write(value):
            output.write(value.rstrip() + "\n")
            output.flush()

        def run(command, timeout=25):
            try:
                value = adb("shell", f"cd {shlex.quote(remote)} && {command}", timeout=timeout)
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                write(str(error))
                raise
            write(value)
            return value

        def thermal(label):
            write(f"ANDROID_THERMAL {label}")
            write(adb("shell", "dumpsys thermalservice && dumpsys battery", timeout=15))

        write(f"ANDROID_BUILD {fingerprint}")
        write(f"ANDROID_HARDWARE sku={hardware_sku} coloros={rom or 'unreported'}")
        try:
            for name in artifacts:
                write(adb("push", args.artifacts / name, f"{remote}/{name}"))
            run("ls -l cpu-test stream-dada mesh-vulkan mesh.vert.spv mesh.frag.spv")
            programs = "cpu-test stream-dada mesh-vulkan" + (" memory-latency" if args.memory_latency else "")
            run(f"chmod 755 {programs}")
            thermal("before_gpu")
            write("argv[1] = DPU_OFFSCREEN_BEGIN")
            gpu = run("./mesh-vulkan 8 20", timeout=65)
            write("argv[1] = DPU_OFFSCREEN_END")
            if not re.search(r"^MESH_VK_DEVICE .*Adreno.* vendor=0x5143 ", gpu, re.M):
                raise RuntimeError("expected Qualcomm Adreno 830")
            thermal("after_gpu")
            if args.gpu_1440p:
                write("argv[1] = GPU_1440P_BEGIN")
                high = run("./mesh-vulkan 8 12 --1440p", timeout=45)
                write("argv[1] = GPU_1440P_END")
                if not re.search(r"^MESH_VK_DEVICE .*Adreno.* vendor=0x5143 ", high, re.M):
                    raise RuntimeError("1440p test did not use Adreno")
                if "PASS: indexed textured depth mesh" not in high:
                    raise RuntimeError("1440p pixel validation failed")
                thermal("after_gpu_1440p")
            for _ in range(5):
                run("./cpu-test 1 7")
            thermal("after_cpu")
            write("argv[1] = STREAM_BEGIN")
            stream = run("./stream-dada")
            write("argv[1] = STREAM_END")
            if "Solution Validates" not in stream:
                raise RuntimeError("STREAM did not validate")
            thermal("after_stream")
            if args.memory_latency:
                latency = run("./memory-latency", timeout=45)
                if not memory_latency(latency):
                    raise RuntimeError("Memory latency samples did not validate")
                thermal("after_memory_latency")
        finally:
            paths = " ".join(shlex.quote(f"{remote}/{name}") for name in artifacts)
            try:
                adb("shell", f"rm -f {paths} && rmdir {shlex.quote(remote)}")
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                write(f"ANDROID_TEMP_CLEANUP_FAILED {remote}: {error}")

    log = log_path.read_text(encoding="utf-8")
    summary = render_summary(log)
    if args.ios_log:
        ios_log = args.ios_log.read_text(encoding="utf-8", errors="replace").replace("\0", "\n")
        log_path.with_suffix(".tsv").write_text(render_comparison(log, ios_log), encoding="utf-8")
    log_path.with_suffix(".txt").write_text(summary, encoding="utf-8")
    print(summary, end="")
    print(f"Raw log: {log_path}")


if __name__ == "__main__":
    main()
