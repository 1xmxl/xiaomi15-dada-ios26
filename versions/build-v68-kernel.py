#!/usr/bin/env python3
"""Build XNU kernel v68 incrementally on the Linux build VM."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shlex
import subprocess

work = Path("/mnt/ios26-build/dada-v68")
root = Path("/mnt/ios26-build/xnu-v64")
base = Path("/mnt/ios26-build/dada-v64-bootfix")
v66 = Path("/mnt/ios26-build/dada-v66")
obj = root / "obj/DEVELOPMENT_ARM64_BCM2837"
merge = Path("/mnt/dada-gpt-ios26-20261206/merge-dec07")

SOURCES = {
    "osfmk/DEVELOPMENT/locore.o": "osfmk/arm64/locore.s",
    "osfmk/DEVELOPMENT/machine_routines.o": "osfmk/arm64/machine_routines.c",
    "bsd/DEVELOPMENT/hakios_dada_wifi.o": "bsd/dev/hakios_dada_wifi.c",
    "bsd/DEVELOPMENT/redwood_adsp.o": "bsd/dev/redwood_adsp.c",
    "bsd/DEVELOPMENT/hakios_dada_cpu.o": "bsd/dev/hakios_dada_cpu.c",
    "bsd/DEVELOPMENT/hakios_dada_gpu.o": "bsd/dev/hakios_dada_gpu.c",
    "iokit/DEVELOPMENT/RedwoodGPU.cpo": "iokit/Kernel/RedwoodGPU.cpp",
}


def replace_once(text: str, old: str, new: str, label: str) -> str:
    n = text.count(old)
    if n != 1:
        raise RuntimeError(f"Expected 1 match for {label}, found {n}")
    return text.replace(old, new, 1)


def patch_locore(src: str) -> str:
    src = replace_once(
        src,
        "#include <mach/exception_types.h>\n",
        "#include <mach/exception_types.h>\n#include <mach/arm/traps.h>\n",
        "locore traps include",
    )
    return replace_once(
        src,
        "el0_synchronous_vector_64_long:\n",
        "el0_synchronous_vector_64_long:\n" + (v66 / "fast-time.inc").read_text(),
        "locore fast-time.inc",
    )


def patch_machine_routines(src: str) -> str:
    old = 'TUNABLE(uint32_t, yield_delay_us, "yield_delay_us", 0);\n'
    return replace_once(
        src,
        old,
        old
        + "\n#if defined(ARM64_BOARD_CONFIG_BCM2837)\n"
        + 'static_assert(offsetof(cpu_data_t, cpu_base_timebase) == 88, "Dada assembly timebase offset");\n'
        + 'TUNABLE(uint32_t, dada_fast_user_time, "dadafasttime", 1);\n'
        + "#endif\n",
        "machine_routines dadafasttime default=1",
    )


def patch_wifi(src: str) -> str:
    old = (
        '\tstatic const char *const chatter[] = { "target_reg ", "bdf download req fixed addr", "bdf download request remaining",\n'
        '\t\t"qrtr: data from", "ext irq:", "rx ce pipe ", "WMI chan scan list chan[", "mac channel [" };\n'
    )
    new = (
        '\tstatic const char *const chatter[] = { "target_reg ", "bdf download req fixed addr", "bdf download request remaining",\n'
        '\t\t"qrtr: data from", "ext irq:", "rx ce pipe ", "WMI chan scan list chan[", "mac channel [",\n'
        '\t\t"mgmt rx event", "event mgmt rx" };\n'
    )
    return replace_once(src, old, new, "wifi chatter mgmt rx")


def patch_adsp(src: str) -> str:
    old = (
        '\tprintf("rpmh: %s (%#x): %u mV, %s, mode %u: %s\\n", name, address, mv, enable ? "on" : "off", mode,\n'
        '\t    done ? "done" : "NOT DONE");\n'
    )
    new = (
        '\tif (!done || mode != 0xffffffffu) {\n'
        '\t\tprintf("rpmh: %s (%#x): %u mV, %s, mode %u: %s\\n", name, address, mv, enable ? "on" : "off", mode,\n'
        '\t\t    done ? "done" : "NOT DONE");\n'
        '\t}\n'
    )
    return replace_once(src, old, new, "adsp silence bcm rpmh printf")


def patch_cpu(src: str) -> str:
    # 1. Silence per-transition memory bandwidth serial spam unless dadacpu_log=1 (still log first set).
    old_mem = (
        '\tcpu_memory_level = level;\n'
        '\tsay("memory bandwidth: requested DDR %u MHz (MC4 %#x), LLCC %u MHz (SH5 %#x) MC0/SH0/ACV %u%u%u\\n",\n'
        '\t    cpu_memory_khz[level][0] / 1000, cpu_memory_bcm[level][0],\n'
        '\t    cpu_memory_khz[level][1] / 1000, cpu_memory_bcm[level][1],\n'
        '\t    mc0, sh0, qos);\n'
        '\treturn true;\n'
    )
    new_mem = (
        '\tstatic bool mem_logged_once;\n'
        '\tstatic int32_t mem_log_verbose = -1;\n'
        '\tif (mem_log_verbose < 0) {\n'
        '\t\tuint32_t v = 0;\n'
        '\t\tmem_log_verbose = (PE_parse_boot_argn("dadacpu_log", &v, sizeof(v)) && v != 0) ? 1 : 0;\n'
        '\t}\n'
        '\tcpu_memory_level = level;\n'
        '\tif (!mem_logged_once || mem_log_verbose > 0) {\n'
        '\t\tmem_logged_once = true;\n'
        '\t\tsay("memory bandwidth: requested DDR %u MHz (MC4 %#x), LLCC %u MHz (SH5 %#x) MC0/SH0/ACV %u%u%u\\n",\n'
        '\t\t    cpu_memory_khz[level][0] / 1000, cpu_memory_bcm[level][0],\n'
        '\t\t    cpu_memory_khz[level][1] / 1000, cpu_memory_bcm[level][1],\n'
        '\t\t    mc0, sh0, qos);\n'
        '\t}\n'
        '\treturn true;\n'
    )
    src = replace_once(src, old_mem, new_mem, "cpu memory_set quiet logging")

    # 2. Reduce excessive idle cpu_burst (180ms -> 80ms) and tighten trigger to prevent idle thermal creep.
    old_burst = (
        '\t\t\t\tif (!short_sample) {\n'
        '\t\t\t\t\t/* Cover sustained compute bursts across brief waits, subtest transitions, or core migration. */\n'
        '\t\t\t\t\tif (busy[d] >= 750u || (busy[d] >= 650u && eff_busy >= 550u) ||\n'
        '\t\t\t\t\t    busy_sum[d] >= 1200u || (busy[d] >= 550u && eff_sum >= 1200u)) {\n'
        '\t\t\t\t\t\tcpu_burst[d] = 18;\n'
        '\t\t\t\t\t} else if (cpu_burst[d] != 0) {\n'
        '\t\t\t\t\t\tcpu_burst[d]--;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
    )
    new_burst = (
        '\t\t\t\tif (!short_sample) {\n'
        '\t\t\t\t\t/* v68: 80 ms hold on real sustained compute bursts without keeping idle cores pinned hot. */\n'
        '\t\t\t\t\tif (busy[d] >= 800u || (busy[d] >= 700u && eff_busy >= 600u) ||\n'
        '\t\t\t\t\t    busy_sum[d] >= 1400u || (busy[d] >= 600u && eff_sum >= 1400u)) {\n'
        '\t\t\t\t\t\tcpu_burst[d] = 8;\n'
        '\t\t\t\t\t} else if (cpu_burst[d] != 0) {\n'
        '\t\t\t\t\t\tcpu_burst[d]--;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
    )
    src = replace_once(src, old_burst, new_burst, "cpu_burst v68 tuning")

    # 3. Stop idle DDR/LLCC bouncing while holding HEAVY cleanly (3500ms) during compute/GPU runs.
    old_heavy = (
        '\t\tif (cpu_memory_native) {\n'
        '\t\t\t/* Keep work bursts at full DDR/LLCC/ACV latency and bandwidth without mid-run downclock jitter. */\n'
        '\t\t\tconst bool heavy = busy[0] >= 700u || busy_sum[0] >= 1200u ||\n'
        '\t\t\t    (domains > 1 && busy[1] >= 650u) ||\n'
        '\t\t\t    gpu_busy >= 350u || gpu_pending_windows >= 1;\n'
        '\t\t\tconst enum cpu_memory_level want = heavy ? CPU_MEMORY_HEAVY :\n'
        '\t\t\t    (memory_active ? CPU_MEMORY_ACTIVE : CPU_MEMORY_IDLE);\n'
        '\t\t\tif (want >= cpu_memory_level) {\n'
        '\t\t\t\tmemory_decay = 0;\n'
        '\t\t\t}\n'
        '\t\t\tif (want > cpu_memory_level ||\n'
        '\t\t\t    (want < cpu_memory_level && !short_sample && ++memory_decay >= 2500u / WINDOW_MS)) {\n'
    )
    new_heavy = (
        '\t\tif (cpu_memory_native) {\n'
        '\t\t\t/* v68: require sustained CPU/GPU load for HEAVY (4761/1211 MHz) and hold 3.5 s across subtests. */\n'
        '\t\t\tconst bool heavy = (busy[0] >= 750u && ewma_busy[0] >= 550u) || busy_sum[0] >= 1400u ||\n'
        '\t\t\t    (domains > 1 && busy[1] >= 700u && ewma_busy[1] >= 550u) ||\n'
        '\t\t\t    gpu_busy >= 350u || gpu_pending_windows >= 2;\n'
        '\t\t\tconst enum cpu_memory_level want = heavy ? CPU_MEMORY_HEAVY :\n'
        '\t\t\t    (memory_active ? CPU_MEMORY_ACTIVE : CPU_MEMORY_IDLE);\n'
        '\t\t\tif (want >= cpu_memory_level) {\n'
        '\t\t\t\tmemory_decay = 0;\n'
        '\t\t\t}\n'
        '\t\t\tif (want > cpu_memory_level ||\n'
        '\t\t\t    (want < cpu_memory_level && !short_sample && ++memory_decay >= 3500u / WINDOW_MS)) {\n'
    )
    return replace_once(src, old_heavy, new_heavy, "cpu_memory heavy hysteresis")


def patch_gpu(src: str) -> str:
    # 1. Expose MSM_PARAM_DADA_COHERENT (0x7f) for Turnip CachedCoherent discovery.
    old_param = (
        '\tcase 0x14:                              /* UCHE_TRAP_BASE */\n'
        '\t\t*value = UCHE_TRAP_BASE;\n'
        '\t\treturn true;\n'
        '\tdefault:\n'
    )
    new_param = (
        '\tcase 0x14:                              /* UCHE_TRAP_BASE */\n'
        '\t\t*value = UCHE_TRAP_BASE;\n'
        '\t\treturn true;\n'
        '\tcase 0x7f:                              /* v68: DADA_COHERENT_READY */\n'
        '\t\t*value = gpu_coherent_ok ? 1 : 0;\n'
        '\t\treturn true;\n'
        '\tdefault:\n'
    )
    src = replace_once(src, old_param, new_param, "gpu param 0x7f coherent")

    # 2. Wire real Adreno 830 CP_CACHE_FLUSH_TS (bit 20) completion IRQ on existing GIC SPI 300.
    old_irq = (
        'static TUNABLE(uint32_t, gpu_switch_irq, "dadagpu_switch_irq", 0);\n'
        'static int preempt_poller;                      /* the poll thread\'s event */\n'
        'static struct {\n'
        '\tuint64_t since, switching, longest;     /* absolute time */\n'
        '\tuint32_t triggered, completed, observed_by_submit, faulted, submitted[RINGS], full[RINGS];\n'
        '} preempt_stat;\n'
        '\n'
        '/* SM8750 GPU CP interrupt (SPI 300); GMU HFI uses a separate interrupt. */\n'
        '#define GPU_SWITCH_INTID        (32u + 300u)\n'
        '#define RBBM_INT_CP_SW          (1u << 8)\n'
        'extern kern_return_t gic_v3_spi_attach(uint32_t, bool, void (*)(void *, uint32_t), void *);\n'
        'extern void gic_v3_spi_mask(uint32_t);\n'
        'extern void gic_v3_spi_detach(uint32_t);\n'
        '\n'
        'static bool switch_irq_attached;\n'
        'static uint32_t switch_irq_events;\n'
        'static uint32_t switch_irq_disabled;\n'
        'static uint32_t switch_irq_saved_mask;\n'
        'static uint32_t switch_irq_rate;\n'
        'static uint64_t switch_irq_rate_since;\n'
        '\n'
        'static void\n'
        'gpu_switch_irq_handler(__unused void *context, uint32_t intid)\n'
        '{\n'
        '\tconst uint32_t status = G(G8_RBBM_INT_0_STATUS) & RBBM_INT_CP_SW;\n'
        '\tconst uint64_t now = mach_absolute_time();\n'
        '\tuint64_t ns;\n'
        '\n'
        '\tif (status != 0) {\n'
        '\t\tGw(G8_RBBM_INT_CLEAR_CMD, status);\n'
        '\t\t(void)G(G8_RBBM_INT_0_STATUS);\n'
        '\t\t__atomic_add_fetch(&switch_irq_events, 1, __ATOMIC_RELEASE);\n'
        '\t}\n'
        '\tabsolutetime_to_nanoseconds(now - switch_irq_rate_since, &ns);\n'
        '\tif (ns >= 100 * NSEC_PER_MSEC) {\n'
        '\t\tswitch_irq_rate_since = now;\n'
        '\t\tswitch_irq_rate = 0;\n'
        '\t}\n'
        '\t/* Normal compositing produced roughly 250 switch completions per second. */\n'
        '\tif (++switch_irq_rate > 1024) {\n'
        '\t\tGw(G8_RBBM_INT_0_MASK, 0);\n'
        '\t\tgic_v3_spi_mask(intid);\n'
        '\t\t__atomic_store_n(&switch_irq_disabled, 1, __ATOMIC_RELEASE);\n'
        '\t}\n'
        '\tthread_wakeup((event_t)&preempt_poller);\n'
        '}\n'
        '\n'
        'static void\n'
        'gpu_switch_irq_attach(void)\n'
        '{\n'
        '\tif (gpu_switch_irq != 1) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tswitch_irq_saved_mask = G(G8_RBBM_INT_0_MASK);\n'
        '\tGw(G8_RBBM_INT_0_MASK, 0);\n'
        '\tGw(G8_RBBM_INT_CLEAR_CMD, RBBM_INT_CP_SW);\n'
        '\t(void)G(G8_RBBM_INT_0_STATUS);\n'
        '\tconst kern_return_t error = gic_v3_spi_attach(GPU_SWITCH_INTID, false, gpu_switch_irq_handler, NULL);\n'
        '\tif (error != KERN_SUCCESS) {\n'
        '\t\tGw(G8_RBBM_INT_0_MASK, switch_irq_saved_mask);\n'
        '\t\tsay("gpu: CP switch interrupt attach failed: %d, polling active\\n", error);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tswitch_irq_attached = true;\n'
        '\tGw(G8_RBBM_INT_0_MASK, RBBM_INT_CP_SW);\n'
        '\tsay("gpu: CP switch interrupt enabled on INTID %u\\n", GPU_SWITCH_INTID);\n'
        '}\n'
    )
    new_irq = (
        'static TUNABLE(uint32_t, gpu_switch_irq, "dadagpu_switch_irq", 1);\n'
        'static TUNABLE(uint32_t, gpu_fence_irq, "dadagpu_fence_irq", 1);\n'
        'static int preempt_poller;                      /* the poll thread\'s event */\n'
        'static int dada_gpu_fence_event;                /* v68: hardware CP_CACHE_FLUSH_TS wakeup event */\n'
        'static struct {\n'
        '\tuint64_t since, switching, longest;     /* absolute time */\n'
        '\tuint32_t triggered, completed, observed_by_submit, faulted, submitted[RINGS], full[RINGS];\n'
        '} preempt_stat;\n'
        '\n'
        '/* SM8750 GPU CP interrupt (SPI 300); GMU HFI uses a separate interrupt. */\n'
        '#define GPU_SWITCH_INTID           (32u + 300u)\n'
        '#define RBBM_INT_CP_SW             (1u << 8)\n'
        '#define RBBM_INT_CP_CACHE_FLUSH_TS (1u << 20)\n'
        'extern kern_return_t gic_v3_spi_attach(uint32_t, bool, void (*)(void *, uint32_t), void *);\n'
        'extern void gic_v3_spi_mask(uint32_t);\n'
        'extern void gic_v3_spi_detach(uint32_t);\n'
        '\n'
        'static bool switch_irq_attached;\n'
        'static uint32_t gpu_cp_irq_mask;\n'
        'static uint32_t switch_irq_events;\n'
        'static uint32_t fence_irq_events;\n'
        'static uint32_t switch_irq_disabled;\n'
        'static uint32_t switch_irq_saved_mask;\n'
        'static uint32_t switch_irq_rate;\n'
        'static uint64_t switch_irq_rate_since;\n'
        '\n'
        'bool hakios_dada_gpu_fence_irq_active(void);\n'
        'bool\n'
        'hakios_dada_gpu_fence_irq_active(void)\n'
        '{\n'
        '\treturn switch_irq_attached && (gpu_cp_irq_mask & RBBM_INT_CP_CACHE_FLUSH_TS) != 0u &&\n'
        '\t    __atomic_load_n(&switch_irq_disabled, __ATOMIC_ACQUIRE) == 0u;\n'
        '}\n'
        '\n'
        'bool hakios_dada_gpu_wait_fence_irq(uint32_t ticket, uint64_t timeout_us);\n'
        'bool\n'
        'hakios_dada_gpu_wait_fence_irq(uint32_t ticket, uint64_t timeout_us)\n'
        '{\n'
        '\tif (ticket == 0 || dada_gpu_done(ticket)) {\n'
        '\t\treturn true;\n'
        '\t}\n'
        '\tif (!hakios_dada_gpu_fence_irq_active() || timeout_us == 0) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tuint64_t slice_us = MIN(timeout_us, 2000ULL);\n'
        '\tassert_wait_timeout((event_t)&dada_gpu_fence_event, THREAD_UNINT, (uint32_t)slice_us, NSEC_PER_USEC);\n'
        '\tif (dada_gpu_done(ticket)) {\n'
        '\t\tclear_wait(current_thread(), THREAD_AWAKENED);\n'
        '\t\treturn true;\n'
        '\t}\n'
        '\tthread_block(THREAD_CONTINUE_NULL);\n'
        '\treturn dada_gpu_done(ticket);\n'
        '}\n'
        '\n'
        'static void\n'
        'gpu_switch_irq_handler(__unused void *context, uint32_t intid)\n'
        '{\n'
        '\tconst uint32_t mask = gpu_cp_irq_mask;\n'
        '\tconst uint32_t status = G(G8_RBBM_INT_0_STATUS) & mask;\n'
        '\tconst uint64_t now = mach_absolute_time();\n'
        '\tuint64_t ns;\n'
        '\n'
        '\tif (status != 0) {\n'
        '\t\tGw(G8_RBBM_INT_CLEAR_CMD, status);\n'
        '\t\t(void)G(G8_RBBM_INT_0_STATUS);\n'
        '\t\tif (status & RBBM_INT_CP_SW) {\n'
        '\t\t\t__atomic_add_fetch(&switch_irq_events, 1, __ATOMIC_RELEASE);\n'
        '\t\t}\n'
        '\t\tif (status & RBBM_INT_CP_CACHE_FLUSH_TS) {\n'
        '\t\t\t__atomic_add_fetch(&fence_irq_events, 1, __ATOMIC_RELEASE);\n'
        '\t\t}\n'
        '\t}\n'
        '\tabsolutetime_to_nanoseconds(now - switch_irq_rate_since, &ns);\n'
        '\tif (ns >= 100 * NSEC_PER_MSEC) {\n'
        '\t\tswitch_irq_rate_since = now;\n'
        '\t\tswitch_irq_rate = 0;\n'
        '\t}\n'
        '\t/* Storm guard: >32768 IRQs per 100 ms falls back cleanly to polling. */\n'
        '\tif (++switch_irq_rate > 32768u) {\n'
        '\t\tGw(G8_RBBM_INT_0_MASK, 0);\n'
        '\t\tgic_v3_spi_mask(intid);\n'
        '\t\t__atomic_store_n(&switch_irq_disabled, 1, __ATOMIC_RELEASE);\n'
        '\t}\n'
        '\tif (status & RBBM_INT_CP_CACHE_FLUSH_TS) {\n'
        '\t\tthread_wakeup((event_t)&dada_gpu_fence_event);\n'
        '\t}\n'
        '\tif ((status & RBBM_INT_CP_SW) || (status == 0)) {\n'
        '\t\tthread_wakeup((event_t)&preempt_poller);\n'
        '\t}\n'
        '}\n'
        '\n'
        'static void\n'
        'gpu_switch_irq_attach(void)\n'
        '{\n'
        '\tuint32_t want_mask = (gpu_switch_irq != 0 ? RBBM_INT_CP_SW : 0u) |\n'
        '\t    (gpu_fence_irq != 0 ? RBBM_INT_CP_CACHE_FLUSH_TS : 0u);\n'
        '\tif (want_mask == 0u) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tswitch_irq_saved_mask = G(G8_RBBM_INT_0_MASK);\n'
        '\tGw(G8_RBBM_INT_0_MASK, 0);\n'
        '\tGw(G8_RBBM_INT_CLEAR_CMD, want_mask);\n'
        '\t(void)G(G8_RBBM_INT_0_STATUS);\n'
        '\tgpu_cp_irq_mask = want_mask;\n'
        '\tconst kern_return_t error = gic_v3_spi_attach(GPU_SWITCH_INTID, false, gpu_switch_irq_handler, NULL);\n'
        '\tif (error != KERN_SUCCESS) {\n'
        '\t\tgpu_cp_irq_mask = 0;\n'
        '\t\tGw(G8_RBBM_INT_0_MASK, switch_irq_saved_mask);\n'
        '\t\tsay("gpu: CP interrupt attach failed: %d, polling active\\n", error);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tswitch_irq_attached = true;\n'
        '\tGw(G8_RBBM_INT_0_MASK, want_mask);\n'
        '\tsay("gpu: CP interrupts enabled on INTID %u (mask %#x: sw=%u fence=%u)\\n",\n'
        '\t    GPU_SWITCH_INTID, want_mask, gpu_switch_irq != 0, gpu_fence_irq != 0);\n'
        '}\n'
    )
    src = replace_once(src, old_irq, new_irq, "gpu CP_CACHE_FLUSH_TS + CP_SW IRQ")

    # 3. Emit IRQ bit (bit 31) on final BR CACHE_CLEAN fence write in submit_rings() and dada_gpu_submit().
    old_ring_fence = (
        '\tring_command(CP_EVENT_WRITE7, 4);\n'
        '\tring(CACHE_CLEAN | 1u << 27);\n'
        '\tring(CORE_SCRATCH_ADDRESS + RING_FENCE_AT(r));\n'
        '\tring(0);\n'
        '\tring(ticket);\n'
    )
    new_ring_fence = (
        '\tring_command(CP_EVENT_WRITE7, 4);\n'
        '\tring(CACHE_CLEAN | (1u << 27) | (hakios_dada_gpu_fence_irq_active() ? (1u << 31) : 0u));\n'
        '\tring(CORE_SCRATCH_ADDRESS + RING_FENCE_AT(r));\n'
        '\tring(0);\n'
        '\tring(ticket);\n'
    )
    src = replace_once(src, old_ring_fence, new_ring_fence, "gpu submit_rings fence IRQ bit")

    old_single_fence = (
        '\tring_command(CP_EVENT_WRITE7, 4);\n'
        '\tring(CACHE_CLEAN | 1u << 27);\n'
        '\tring(CORE_SCRATCH_ADDRESS + FENCE_AT);\n'
        '\tring(0);\n'
        '\tring(fence);\n'
    )
    new_single_fence = (
        '\tring_command(CP_EVENT_WRITE7, 4);\n'
        '\tring(CACHE_CLEAN | (1u << 27) | (hakios_dada_gpu_fence_irq_active() ? (1u << 31) : 0u));\n'
        '\tring(CORE_SCRATCH_ADDRESS + FENCE_AT);\n'
        '\tring(0);\n'
        '\tring(fence);\n'
    )
    src = replace_once(src, old_single_fence, new_single_fence, "gpu dada_gpu_submit fence IRQ bit")
    return src


def patch_redwood_gpu(src: str) -> str:
    # 1. Declare IRQ wait helpers + tunable for coherent IOSurface/RW_HOST (default ON when gGPUCoherent).
    old_ext = "bool hakios_dada_gpu_coherent_ready(void);\n"
    new_ext = (
        "bool hakios_dada_gpu_coherent_ready(void);\n"
        "bool hakios_dada_gpu_fence_irq_active(void);\n"
        "bool hakios_dada_gpu_wait_fence_irq(uint32_t ticket, uint64_t timeout_us);\n"
    )
    src = replace_once(src, old_ext, new_ext, "RedwoodGPU extern IRQ decls")

    old_spin = 'static TUNABLE(uint32_t, gGPUWaitSpinUs, "gpu_wait_spin_us", 250);\n'
    new_spin = (
        'static TUNABLE(uint32_t, gGPUWaitSpinUs, "gpu_wait_spin_us", 250);\n'
        'static TUNABLE(uint32_t, gGPUSurfaceCoherent, "gpu_surface_coherent", 1);\n'
        'static TUNABLE(uint32_t, gGPUHostCoherent, "gpu_host_coherent", 1);\n'
    )
    src = replace_once(src, old_spin, new_spin, "RedwoodGPU coherent tunables")

    # 2. Use hardware-IRQ wait in gpuWaitLockFree after a brief 60us fast-spin for ultra-short kernels.
    old_wait = (
        '\tuint32_t spin_us = MIN(gGPUWaitSpinUs, 500u);\n'
        '\tif (spin_us != 0) {\n'
        '\t\tnanoseconds_to_absolutetime((uint64_t) spin_us * NSEC_PER_USEC, &spin_limit);\n'
        '\t\tif (spin_limit > patience) {\n'
        '\t\t\tspin_limit = patience;\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (spin_limit != 0) {\n'
        '\t\twhile (!__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE) && redwood_gpu_ready()) {\n'
        '\t\t\tif (redwood_gpu_done(fence)) {\n'
        '\t\t\t\tdone = true;\n'
        '\t\t\t\tbreak;\n'
        '\t\t\t}\n'
        '\t\t\tif (mach_absolute_time() - began >= spin_limit) {\n'
        '\t\t\t\tbreak;\n'
        '\t\t\t}\n'
        '\t\t\t__asm__ volatile ("yield" ::: "memory");\n'
        '\t\t}\n'
        '\t}\n'
        '\tfor (uint32_t attempt = 0; !done && !__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE) && redwood_gpu_ready(); attempt++) {\n'
        '\t\tuint64_t elapsed = mach_absolute_time() - began;\n'
        '\t\tif (elapsed >= patience) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tuint64_t rem_ns = 0;\n'
        '\t\tabsolutetime_to_nanoseconds(patience - elapsed, &rem_ns);\n'
        '\t\tuint64_t rem_us = (rem_ns + NSEC_PER_USEC - 1u) / NSEC_PER_USEC;\n'
        '\t\tif (rem_us == 0u) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tuint32_t sleep_us = redwood_gpu_wait_sleep_us(attempt);\n'
        '\t\tif ((uint64_t) sleep_us > rem_us) {\n'
        '\t\t\tsleep_us = (uint32_t) rem_us;\n'
        '\t\t}\n'
        '\t\tdelay_for_interval(sleep_us, NSEC_PER_USEC);\n'
        '\t\tif (redwood_gpu_done(fence)) {\n'
        '\t\t\tdone = true;\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t}\n'
    )
    new_wait = (
        '\tconst bool irq_wait = hakios_dada_gpu_fence_irq_active();\n'
        '\tuint32_t spin_us = MIN(gGPUWaitSpinUs, irq_wait ? 60u : 500u);\n'
        '\tif (spin_us != 0) {\n'
        '\t\tnanoseconds_to_absolutetime((uint64_t) spin_us * NSEC_PER_USEC, &spin_limit);\n'
        '\t\tif (spin_limit > patience) {\n'
        '\t\t\tspin_limit = patience;\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (spin_limit != 0) {\n'
        '\t\twhile (!__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE) && redwood_gpu_ready()) {\n'
        '\t\t\tif (redwood_gpu_done(fence)) {\n'
        '\t\t\t\tdone = true;\n'
        '\t\t\t\tbreak;\n'
        '\t\t\t}\n'
        '\t\t\tif (mach_absolute_time() - began >= spin_limit) {\n'
        '\t\t\t\tbreak;\n'
        '\t\t\t}\n'
        '\t\t\t__asm__ volatile ("yield" ::: "memory");\n'
        '\t\t}\n'
        '\t}\n'
        '\tfor (uint32_t attempt = 0; !done && !__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE) && redwood_gpu_ready(); attempt++) {\n'
        '\t\tuint64_t elapsed = mach_absolute_time() - began;\n'
        '\t\tif (elapsed >= patience) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tuint64_t rem_ns = 0;\n'
        '\t\tabsolutetime_to_nanoseconds(patience - elapsed, &rem_ns);\n'
        '\t\tuint64_t rem_us = (rem_ns + NSEC_PER_USEC - 1u) / NSEC_PER_USEC;\n'
        '\t\tif (rem_us == 0u) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tif (hakios_dada_gpu_fence_irq_active()) {\n'
        '\t\t\tif (hakios_dada_gpu_wait_fence_irq(fence, rem_us)) {\n'
        '\t\t\t\tdone = true;\n'
        '\t\t\t\tbreak;\n'
        '\t\t\t}\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tuint32_t sleep_us = redwood_gpu_wait_sleep_us(attempt);\n'
        '\t\tif ((uint64_t) sleep_us > rem_us) {\n'
        '\t\t\tsleep_us = (uint32_t) rem_us;\n'
        '\t\t}\n'
        '\t\tdelay_for_interval(sleep_us, NSEC_PER_USEC);\n'
        '\t\tif (redwood_gpu_done(fence)) {\n'
        '\t\t\tdone = true;\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t}\n'
    )
    src = replace_once(src, old_wait, new_wait, "RedwoodGPU IRQ wait in gpuWaitLockFree")

    # 3. Map RW_HOST and non-splash normal copy-back IOSurface with GPU_BUFFER_COHERENT (PTE_CORE_COHERENT -> GPU LLCC slice 9!).
    old_host = (
        '\t/* Clean all host imports once before exposure so selective GPU_SUBMIT_BO_TRACK is coherent on first use. */\n'
        '\tredwood_gpu_to_memory((uint8_t *) map->getVirtualAddress() + from, request->bytes);\n'
        '\tredwood_gpu_to_memory(NULL, 0);\n'
        '\tIOLockLock(gGPULock);\n'
        '\tb = newBuffer(memory, from, size, GPU_BUFFER_HOST | (readOnly ? MSM_BO_GPU_READONLY : 0), &request->handle);\n'
    )
    new_host = (
        '\tconst bool hostCoherent = gGPUCoherent && gGPUHostCoherent != 0;\n'
        '\tif (!hostCoherent) {\n'
        '\t\t/* Clean all host imports once before exposure so selective GPU_SUBMIT_BO_TRACK is coherent on first use. */\n'
        '\t\tredwood_gpu_to_memory((uint8_t *) map->getVirtualAddress() + from, request->bytes);\n'
        '\t\tredwood_gpu_to_memory(NULL, 0);\n'
        '\t}\n'
        '\tIOLockLock(gGPULock);\n'
        '\tb = newBuffer(memory, from, size,\n'
        '\t    GPU_BUFFER_HOST | (readOnly ? MSM_BO_GPU_READONLY : 0) | (hostCoherent ? GPU_BUFFER_COHERENT : 0),\n'
        '\t    &request->handle);\n'
    )
    src = replace_once(src, old_host, new_host, "RedwoodGPU coherent RW_HOST")

    old_surf = (
        '\t} else if ((b = newBuffer(s->memory, PAGE_SIZE, mapped, 0, &request->handle, 0, size)) != NULL) {\n'
    )
    new_surf = (
        '\t} else if ((b = newBuffer(s->memory, PAGE_SIZE, mapped,\n'
        '\t    (gGPUCoherent && gGPUSurfaceCoherent != 0) ? GPU_BUFFER_COHERENT : 0, &request->handle, 0, size)) != NULL) {\n'
    )
    src = replace_once(src, old_surf, new_surf, "RedwoodGPU coherent IOSurface")

    # 4. Skip redundant CPU cache flush in submit() for hardware-coherent buffers/surfaces.
    old_flush_check = (
        '\t\tconst bool host = (b->flags & GPU_BUFFER_HOST) != 0;\n'
        '\t\tconst uint64_t bytes = b->flushSize ? b->flushSize : b->size;\n'
        '\t\tif (bos[i].flags & GPU_SUBMIT_BO_TRACK) {\n'
    )
    new_flush_check = (
        '\t\tconst bool host = (b->flags & GPU_BUFFER_HOST) != 0;\n'
        '\t\tconst uint64_t bytes = b->flushSize ? b->flushSize : b->size;\n'
        '\t\tif ((b->flags & GPU_BUFFER_COHERENT) != 0) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tif (bos[i].flags & GPU_SUBMIT_BO_TRACK) {\n'
    )
    src = replace_once(src, old_flush_check, new_flush_check, "RedwoodGPU skip cache flush on coherent BOs")
    return src


def normalize_lf(text: str) -> str:
    return text.replace("\r\n", "\n")


def compile_unit(item):
    name, rel_path = item
    if rel_path.endswith("hakios_dada_gpu.c"):
        raw = normalize_lf((v66 / "gpu-submit.c").read_text())
    else:
        raw = normalize_lf((root / "src" / rel_path).read_text())

    if rel_path.endswith("locore.s"):
        patched = patch_locore(raw)
    elif rel_path.endswith("machine_routines.c"):
        patched = patch_machine_routines(raw)
    elif rel_path.endswith("hakios_dada_wifi.c"):
        patched = patch_wifi(raw)
    elif rel_path.endswith("redwood_adsp.c"):
        patched = patch_adsp(raw)
    elif rel_path.endswith("hakios_dada_cpu.c"):
        patched = patch_cpu(raw)
    elif rel_path.endswith("hakios_dada_gpu.c"):
        patched = patch_gpu(raw)
    elif rel_path.endswith("RedwoodGPU.cpp"):
        patched = patch_redwood_gpu(raw)
    else:
        raise RuntimeError(f"Unhandled source: {rel_path}")

    source = work / Path(rel_path).name
    source.write_text(patched)
    output = work / Path(name).name
    rec = json.loads((obj / (name + ".json")).read_text().strip().rstrip(","))
    args = list(rec["arguments"])
    args[0] = "/usr/bin/clang-21"
    args[1:1] = ["-iquote", str((root / "src" / rel_path).parent)]
    if rel_path.endswith("locore.s"):
        args.insert(1, "-DDADA_CPU_BASE_TIMEBASE=88")
    args[args.index(rec["file"])] = str(source)
    args[args.index("-o") + 1] = str(output)
    for dep in ("-MF", "-MJ"):
        if dep in args:
            args[args.index(dep) + 1] = str(output) + dep
    result = subprocess.run(args, cwd=rec["directory"])
    if result.returncode:
        raise RuntimeError(f"Compilation failed for {name}: {result.returncode}")
    return str(obj / name), str(output)


def main() -> None:
    import os
    work.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rebuilt = dict(pool.map(compile_unit, SOURCES.items()))

    names = (base / "link.filelist").read_text().splitlines()
    for p in rebuilt:
        if names.count(p) != 1:
            raise RuntimeError(f"Object {p} appears {names.count(p)} times in link.filelist")
    manifest = work / "link.filelist"
    manifest.write_text("\n".join(rebuilt.get(p, p) for p in names) + "\n")

    flags = shlex.split((obj / ".LDFLAGS").read_text().strip("\x00\n"))
    kernel = work / "dada-v68-kernel"
    env = dict(os.environ)
    env["DADA_XNU_CLANG"] = "/usr/bin/clang-21"
    subprocess.run(
        [
            *flags,
            "-Wl,-filelist," + str(manifest),
            str(merge / "v53/ios26-firehose.a"),
            str(merge / "v53/ios26-pthread.a"),
            "-o",
            str(kernel),
        ],
        cwd=obj,
        env=env,
        check=True,
    )
    print(f"BUILT {kernel} ({kernel.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
