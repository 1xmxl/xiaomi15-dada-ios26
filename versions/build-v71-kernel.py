#!/usr/bin/env python3
"""Build dada-v71-kernel on the Linux VM.

Combines:
- v69 locore.s fast-time screening (screens w16 before stack/ESR_EL1 reads)
- v68 machine_routines.c (dadafasttime=1 default)
- v68 hakios_dada_gpu.c (GIC SPI 300 hardware fence/switch IRQ)
- v68 hakios_dada_wifi.c & redwood_adsp.c (serial spam silencing)
- v71 hakios_dada_cpu.c:
    * Reverts MC0/SH0/ACV votes by default (boot-arg dadaddr_mc0=1 opt-in) to restore
      v61's MC4/SH5 54 GB/s read bandwidth.
    * Restores v61's cpu_burst=6 and heavy DDR/LLCC hysteresis to eliminate v64's 107 C
      thermal throttling mid-benchmark while keeping quiet transition logging.
- v71 RedwoodGPU.cpp + v70 redwood_gpu_zpool.inc:
    * Keeps v68 hardware IRQ fence wait and v70 background 32 MiB zero-pool refill.
    * Resets gGPUSurfaceCoherent=0 and gGPUHostCoherent=0 by default (tunable opt-in)
      to prevent cache-coherency display flicker while keeping coherent GEM buffers ON.
    * Raises GPU_BUFFER_MAX from 256 MiB to 512 MiB and logs any size-limit rejection.
"""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor


ROOT = Path("/mnt/ios26-build")
WORK = ROOT / "dada-v71"
V68 = ROOT / "dada-v68"
V69 = ROOT / "dada-v69-performance"
V70 = ROOT / "dada-v70-performance"
XNU_SRC = ROOT / "xnu-v64/src"
XNU_OBJ = ROOT / "xnu-v64/obj/DEVELOPMENT_ARM64_BCM2837"
LIBS = Path("/mnt/dada-gpt-ios26-20261206/merge-dec07/v53")


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"Expected 1 match for {label}, found {count}")
    return text.replace(old, new, 1)


def patch_cpu_v71(src: str) -> str:
    """Restore v61 MC4/SH5-only memory vote (with dadaddr_mc0=1 opt-in) and v61 burst/heavy thresholds."""
    old_mem_fn = (
        "static bool\n"
        "cpu_memory_set(enum cpu_memory_level level)\n"
        "{\n"
        "\tconst uint32_t acv = (1u << 30) | (1u << 29) | (level != CPU_MEMORY_IDLE ? (1u << 2) : 0u);\n"
        "\tconst bool mc0 = hakios_rpmh_write(\"MC0\", cpu_memory_mc0_bcm[level][0]);\n"
        "\tconst bool sh0 = hakios_rpmh_write(\"SH0\", cpu_memory_mc0_bcm[level][1]);\n"
        "\tconst bool ddr = hakios_rpmh_write(\"MC4\", cpu_memory_bcm[level][0]);\n"
        "\tconst bool llcc = hakios_rpmh_write(\"SH5\", cpu_memory_bcm[level][1]);\n"
        "\tconst bool qos = hakios_rpmh_write(\"ACV\", acv);\n"
        "\tif (!ddr || !llcc) {\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tstatic bool mem_logged_once;\n"
        "\tstatic int32_t mem_log_verbose = -1;\n"
        "\tif (mem_log_verbose < 0) {\n"
        "\t\tuint32_t v = 0;\n"
        "\t\tmem_log_verbose = (PE_parse_boot_argn(\"dadacpu_log\", &v, sizeof(v)) && v != 0) ? 1 : 0;\n"
        "\t}\n"
        "\tcpu_memory_level = level;\n"
        "\tif (!mem_logged_once || mem_log_verbose > 0) {\n"
        "\t\tmem_logged_once = true;\n"
        "\t\tsay(\"memory bandwidth: requested DDR %u MHz (MC4 %#x), LLCC %u MHz (SH5 %#x) MC0/SH0/ACV %u%u%u\\n\",\n"
        "\t\t    cpu_memory_khz[level][0] / 1000, cpu_memory_bcm[level][0],\n"
        "\t\t    cpu_memory_khz[level][1] / 1000, cpu_memory_bcm[level][1],\n"
        "\t\t    mc0, sh0, qos);\n"
        "\t}\n"
        "\treturn true;\n"
        "}\n"
    )
    new_mem_fn = (
        "static bool\n"
        "cpu_memory_set(enum cpu_memory_level level)\n"
        "{\n"
        "\tstatic int32_t vote_mc0 = -1;\n"
        "\tif (vote_mc0 < 0) {\n"
        "\t\tuint32_t v = 0;\n"
        "\t\tvote_mc0 = (PE_parse_boot_argn(\"dadaddr_mc0\", &v, sizeof(v)) && v != 0) ? 1 : 0;\n"
        "\t}\n"
        "\tbool mc0 = false, sh0 = false, qos = false;\n"
        "\tif (vote_mc0 > 0) {\n"
        "\t\tconst uint32_t acv = (1u << 30) | (1u << 29) | (level != CPU_MEMORY_IDLE ? (1u << 2) : 0u);\n"
        "\t\tmc0 = hakios_rpmh_write(\"MC0\", cpu_memory_mc0_bcm[level][0]);\n"
        "\t\tsh0 = hakios_rpmh_write(\"SH0\", cpu_memory_mc0_bcm[level][1]);\n"
        "\t\tqos = hakios_rpmh_write(\"ACV\", acv);\n"
        "\t}\n"
        "\tconst bool ddr = hakios_rpmh_write(\"MC4\", cpu_memory_bcm[level][0]);\n"
        "\tconst bool llcc = hakios_rpmh_write(\"SH5\", cpu_memory_bcm[level][1]);\n"
        "\tif (!ddr || !llcc) {\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tstatic bool mem_logged_once;\n"
        "\tstatic int32_t mem_log_verbose = -1;\n"
        "\tif (mem_log_verbose < 0) {\n"
        "\t\tuint32_t v = 0;\n"
        "\t\tmem_log_verbose = (PE_parse_boot_argn(\"dadacpu_log\", &v, sizeof(v)) && v != 0) ? 1 : 0;\n"
        "\t}\n"
        "\tcpu_memory_level = level;\n"
        "\tif (!mem_logged_once || mem_log_verbose > 0) {\n"
        "\t\tmem_logged_once = true;\n"
        "\t\tsay(\"memory bandwidth: requested DDR %u MHz (MC4 %#x), LLCC %u MHz (SH5 %#x) mc0=%u (%u%u%u)\\n\",\n"
        "\t\t    cpu_memory_khz[level][0] / 1000, cpu_memory_bcm[level][0],\n"
        "\t\t    cpu_memory_khz[level][1] / 1000, cpu_memory_bcm[level][1],\n"
        "\t\t    (uint32_t)(vote_mc0 > 0), mc0, sh0, qos);\n"
        "\t}\n"
        "\treturn true;\n"
        "}\n"
    )
    src = replace_once(src, old_mem_fn, new_mem_fn, "v71 cpu_memory_set MC4/SH5 default")

    old_burst = (
        "\t\t\t\tif (!short_sample) {\n"
        "\t\t\t\t\t/* v68: 80 ms hold on real sustained compute bursts without keeping idle cores pinned hot. */\n"
        "\t\t\t\t\tif (busy[d] >= 800u || (busy[d] >= 700u && eff_busy >= 600u) ||\n"
        "\t\t\t\t\t    busy_sum[d] >= 1400u || (busy[d] >= 600u && eff_sum >= 1400u)) {\n"
        "\t\t\t\t\t\tcpu_burst[d] = 8;\n"
        "\t\t\t\t\t} else if (cpu_burst[d] != 0) {\n"
        "\t\t\t\t\t\tcpu_burst[d]--;\n"
        "\t\t\t\t\t}\n"
        "\t\t\t\t}\n"
    )
    new_burst = (
        "\t\t\t\tif (!short_sample) {\n"
        "\t\t\t\t\t/* v71: restore v61 60 ms compute burst hold so sustained benchmarks avoid thermal creep. */\n"
        "\t\t\t\t\tif (busy[d] >= 900u || (busy[d] >= 750u && eff_busy >= 650u) ||\n"
        "\t\t\t\t\t    (busy[d] >= 650u && eff_sum >= 1800u)) {\n"
        "\t\t\t\t\t\tcpu_burst[d] = 6;\n"
        "\t\t\t\t\t} else if (cpu_burst[d] != 0) {\n"
        "\t\t\t\t\t\tcpu_burst[d]--;\n"
        "\t\t\t\t\t}\n"
        "\t\t\t\t}\n"
    )
    src = replace_once(src, old_burst, new_burst, "v71 cpu_burst restore v61")

    old_heavy = (
        "\t\tif (cpu_memory_native) {\n"
        "\t\t\t/* v68: require sustained CPU/GPU load for HEAVY (4761/1211 MHz) and hold 3.5 s across subtests. */\n"
        "\t\t\tconst bool heavy = (busy[0] >= 750u && ewma_busy[0] >= 550u) || busy_sum[0] >= 1400u ||\n"
        "\t\t\t    (domains > 1 && busy[1] >= 700u && ewma_busy[1] >= 550u) ||\n"
        "\t\t\t    gpu_busy >= 350u || gpu_pending_windows >= 2;\n"
        "\t\t\tconst enum cpu_memory_level want = heavy ? CPU_MEMORY_HEAVY :\n"
        "\t\t\t    (memory_active ? CPU_MEMORY_ACTIVE : CPU_MEMORY_IDLE);\n"
        "\t\t\tif (want >= cpu_memory_level) {\n"
        "\t\t\t\tmemory_decay = 0;\n"
        "\t\t\t}\n"
        "\t\t\tif (want > cpu_memory_level ||\n"
        "\t\t\t    (want < cpu_memory_level && !short_sample && ++memory_decay >= 3500u / WINDOW_MS)) {\n"
    )
    new_heavy = (
        "\t\tif (cpu_memory_native) {\n"
        "\t\t\t/* v71: restore v61 heavy DDR/LLCC trigger with 1.5 s hold. */\n"
        "\t\t\tconst bool heavy = busy[0] >= 850u || busy_sum[0] >= 1600u ||\n"
        "\t\t\t    (domains > 1 && busy[1] >= 800u) ||\n"
        "\t\t\t    (gpu_pending_windows >= 2 && gpu_busy >= 750u);\n"
        "\t\t\tconst enum cpu_memory_level want = heavy ? CPU_MEMORY_HEAVY :\n"
        "\t\t\t    (memory_active ? CPU_MEMORY_ACTIVE : CPU_MEMORY_IDLE);\n"
        "\t\t\tif (want >= cpu_memory_level) {\n"
        "\t\t\t\tmemory_decay = 0;\n"
        "\t\t\t}\n"
        "\t\t\tif (want > cpu_memory_level ||\n"
        "\t\t\t    (want < cpu_memory_level && !short_sample && ++memory_decay >= 1500u / WINDOW_MS)) {\n"
    )
    return replace_once(src, old_heavy, new_heavy, "v71 cpu_memory heavy restore v61")


def patch_redwood_gpu_v71(src: str) -> str:
    """Fix surface/host coherency defaults, raise GPU_BUFFER_MAX to 512 MiB, log size rejections."""
    src = replace_once(
        src,
        "#define GPU_BUFFER_MAX          (256u << 20)\n",
        "#define GPU_BUFFER_MAX          (512u << 20)\n",
        "v71 GPU_BUFFER_MAX 512 MiB",
    )
    src = replace_once(
        src,
        'static TUNABLE(uint32_t, gGPUSurfaceCoherent, "gpu_surface_coherent", 1);\n'
        'static TUNABLE(uint32_t, gGPUHostCoherent, "gpu_host_coherent", 1);\n',
        'static TUNABLE(uint32_t, gGPUSurfaceCoherent, "gpu_surface_coherent", 0);\n'
        'static TUNABLE(uint32_t, gGPUHostCoherent, "gpu_host_coherent", 0);\n',
        "v71 safe surface/host coherency defaults",
    )
    src = replace_once(
        src,
        "\tif (size == 0 || size > GPU_BUFFER_MAX) {\n"
        "\t\treturn kIOReturnBadArgument;\n"
        "\t}\n",
        "\tif (size == 0 || size > GPU_BUFFER_MAX) {\n"
        "\t\tstatic uint32_t badSizeLogged;\n"
        "\t\tif (badSizeLogged++ < 16) {\n"
        "\t\t\tIOLog(\"RedwoodGPU: pid %d gemNew rejected size %llu (max %u)\\n\",\n"
        "\t\t\t    proc_selfpid(), (unsigned long long)size, GPU_BUFFER_MAX);\n"
        "\t\t}\n"
        "\t\treturn kIOReturnBadArgument;\n"
        "\t}\n",
        "v71 gemNew size rejection log",
    )
    return src


def compile_unit(spec):
    obj_rel, src_rel, content, extra_inc = spec
    src_path = WORK / Path(src_rel).name
    src_path.write_text(content)
    obj_path = WORK / Path(obj_rel).name
    rec = json.loads((XNU_OBJ / (obj_rel + ".json")).read_text().strip().rstrip(","))
    args = list(rec["arguments"])
    args[0] = "/usr/bin/clang-21"
    insert_flags = ["-iquote", str(WORK), "-iquote", str((XNU_SRC / src_rel).parent)]
    if extra_inc:
        insert_flags.extend(extra_inc)
    args[1:1] = insert_flags
    args[args.index(rec["file"])] = str(src_path)
    args[args.index("-o") + 1] = str(obj_path)
    for flag in ("-MF", "-MJ"):
        if flag in args:
            args[args.index(flag) + 1] = str(obj_path) + flag
    subprocess.run(args, cwd=rec["directory"], check=True)
    return obj_rel, str(obj_path)


def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    # Copy v70's background-refill 32 MiB zero-pool header so WORK's RedwoodGPU.cpp includes it first via -iquote WORK
    shutil.copy2(V70 / "redwood_gpu_zpool.inc", WORK / "redwood_gpu_zpool.inc")

    cpu_src = patch_cpu_v71((V68 / "hakios_dada_cpu.c").read_text())
    gpu_cpp_src = patch_redwood_gpu_v71((V68 / "RedwoodGPU.cpp").read_text())

    specs = [
        ("bsd/DEVELOPMENT/hakios_dada_cpu.o", "bsd/dev/hakios_dada_cpu.c", cpu_src, []),
        ("iokit/DEVELOPMENT/RedwoodGPU.cpo", "iokit/Kernel/RedwoodGPU.cpp", gpu_cpp_src, []),
    ]
    with ThreadPoolExecutor(max_workers=2) as ex:
        rebuilt = dict(ex.map(compile_unit, specs))

    # Verify zero FP instructions in rebuilt objects
    for obj_path in rebuilt.values():
        dump = subprocess.check_output(["llvm-objdump", "-d", obj_path], text=True)
        for bad in ("\tfadd\t", "\tfsub\t", "\tfmul\t", "\tfdiv\t", "\tscvtf\t", "\tucvtf\t"):
            if bad in dump:
                raise RuntimeError(f"FP instruction {bad.strip()} found in {obj_path}")

    # Start from v70's link.filelist (already has v69 locore.o, v68 machine_routines/gpu/wifi/adsp)
    manifest = (V70 / "link.filelist").read_text().splitlines()
    replacements = {
        str(V68 / "hakios_dada_cpu.o"): rebuilt["bsd/DEVELOPMENT/hakios_dada_cpu.o"],
        str(V70 / "RedwoodGPU.cpo"): rebuilt["iokit/DEVELOPMENT/RedwoodGPU.cpo"],
    }
    for old_p, new_p in replacements.items():
        if manifest.count(old_p) != 1:
            raise RuntimeError(f"Expected 1 entry for {old_p} in v70 link.filelist, got {manifest.count(old_p)}")
        manifest[manifest.index(old_p)] = new_p

    # Sanity check that v69 locore.o and v68 gpu/wifi/adsp/machine_routines are present
    for required in (
        str(V69 / "locore.o"),
        str(V68 / "machine_routines.o"),
        str(V68 / "hakios_dada_gpu.o"),
        str(V68 / "hakios_dada_wifi.o"),
        str(V68 / "redwood_adsp.o"),
    ):
        assert required in manifest, f"Missing expected object in manifest: {required}"

    link_list = WORK / "link.filelist"
    link_list.write_text("\n".join(manifest) + "\n")

    flags = shlex.split((XNU_OBJ / ".LDFLAGS").read_text().strip("\x00\n"))
    out_kernel = WORK / "dada-v71-kernel"
    subprocess.run(
        [
            *flags,
            f"-Wl,-filelist,{link_list}",
            str(LIBS / "ios26-firehose.a"),
            str(LIBS / "ios26-pthread.a"),
            "-o",
            str(out_kernel),
        ],
        cwd=XNU_OBJ,
        env={**os.environ, "DADA_XNU_CLANG": "/usr/bin/clang-21"},
        check=True,
    )
    print(f"BUILT {out_kernel} ({out_kernel.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
