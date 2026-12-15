"""Summarize the counters emitted by a Xiaomi 15 performance run."""
import argparse
from pathlib import Path
import re
from statistics import median
import sys


FRAME = re.compile(
    r'MiniIOMobileFramebuffer: (\d+) frames in (\d+) ms .*?'
    r'(\d+) us each in the driver, after (\d+) us waiting for the GPU'
)
QUEUE = re.compile(r'; (\d+) swaps waited for the frame before, (\d+) gave up; (\d+) swaps came [^\n]*?late')
LATENCY = re.compile(r'half under (\d+) ms, 95 in 100 under (\d+) ms; (\d+) pauses')
STALE = re.compile(r'(\d+) swaps came before the GPU work of their surface, (\d+) of them shown without it')
SCANOUT = re.compile(r'MiniIOMobileFramebuffer: scanout copied-to-dpu=(\d+) legacy=(\d+) of (\d+) frames')
DPU_EXIT = re.compile(r'ddpu: the run ends: .*?\((\d+) frames flipped\)')
SUBMISSION = re.compile(
    r'RedwoodGPU: (\d+) submissions in (\d+) ms: .*?, (\d+) KB out of the cache in (\d+) us a submission'
)
HOST_CACHE = re.compile(r'host-cache/sub: rw_flushed=(\d+) KB ro_skipped=(\d+) KB track_skipped=(\d+) KB')
CPU = re.compile(r'cpu_test: one thread took (\d+) ms; (\d+) threads at once took (\d+) ms')
VAR_PACK = re.compile(r'var\.pack: (\d+) of (\d+) files, (\d+) KB')
DISPLAY_PIPELINE = re.compile(
    r'backboardd\[\d+:\d+\] redwood-metal T(\d+) T pipeline n=(\d+) total=(\d+)ms max=(\d+)ms'
)
M2V_THREADS = re.compile(r'backboardd\[\d+:\d+\] redwood-metal T(\d+) TH cpu (\d+)ms in (\d+)ms \|([^\r\n]*)')
TURNIP_METHODS = re.compile(r'^gpu2-rwtime\[backboardd \d+\]: ([^\r\n]+)', re.M)
GPU_CHECK = re.compile(r'VKTEST: (PASS|FAIL) \((\d+) failures\)')
SUBMIT_INPUT = re.compile(r'RedwoodGPU: submit input: (\d+)/(\d+) inline, (\d+) ns per submission before lock')
FENCE_WAIT = re.compile(
    r'RedwoodGPU: fence waits (backboardd|other): old=(\d+)/(\d+) poll=(\d+)/(\d+) '
    r'short=(\d+)/(\d+) long=(\d+)/(\d+)'
)
DPU_LATCH = re.compile(r'ddpu: latch: flip=(\d+) observed_us=(\d+) age_us=(\d+) frame=(\d+) line=(\d+)')
DPU_SKIPPED = re.compile(r'tl: scanout skipped swap (\d+) while flip pending')
COPY_AUDIT = re.compile(r'tl: copyaudit (\d+) at (\d+) pixels (\d+) bad (\d+) rows (\d+):(\d+)')
IDLE_FLIP = re.compile(r'ddpu: idle flip: flip=(\d+) at_us=(\d+) pending=(0|1) mask=(0x[0-9a-f]+|0)')
GPU_AGE = re.compile(r'RedwoodGPU: kept-age guard=(0|1) concurrent=(\d+) matching=(\d+)')
GPU_EXPIRY = re.compile(r'RedwoodGPU: kept-expiry inline=(\d+) deferred=(\d+)')
GPU_MAP = re.compile(r'RedwoodGPU: physical-segments enabled=(0|1) pages=(\d+) lookups=(\d+) map_us=(\d+)')
PARALLEL = re.compile(r'MiniIOMobileFramebuffer: (\d+) parallel display copies \((\d+) workers\)')
GOVERNOR = re.compile(
    r"dcpu: governor: cpu (\d+) kHz .*?prime (\d+) kHz .*?GPU (\d+) MHz "
    r"\(cap (\d+) MHz.*?hottest (-?\d+\.\d+) C \(sensor \d+\), the GPU's (-?\d+) C"
)
BANDWIDTH_VOTE = re.compile(r'dgpu: .*?the 3D core at \d+ MHz \(speed \d+\), bus level (\d+) \((\d+) KB/s\)')
DADA_DDR = re.compile(r'dcpu: memory bandwidth: MC0 (voted|NOT voted), SH0 (voted|NOT voted) \(vote (0x[0-9a-f]+)\)')
STREAM_PHASE = re.compile(r'argv\[1\] = STREAM_BEGIN\b(.*?)argv\[1\] = STREAM_END\b', re.S)
STREAM_RATE = re.compile(r'^(Copy|Scale|Add|Triad):[ \t]+([\d.]+)[ \t]+([\d.]+)[ \t]+([\d.]+)[ \t]+([\d.]+)', re.M)
# Kernel console output can prefix an entire intact userland sample on one line.
MEM_LATENCY = re.compile(r'MEM_LATENCY_SAMPLE bytes=(\d+) index=(\d+) loads=(\d+) elapsed_ns=(\d+)\b')
MEM_SIZES = (32 << 10, 256 << 10, 2 << 20, 16 << 20, 64 << 20)
MESH_PHASE = re.compile(r'argv\[1\] = DPU_OFFSCREEN_BEGIN\b(.*?)argv\[1\] = DPU_OFFSCREEN_END\b', re.S)
MESH_1440P_PHASE = re.compile(r'argv\[1\] = GPU_1440P_BEGIN\b(.*?)argv\[1\] = GPU_1440P_END\b', re.S)
MESH_HEAVY_PHASE = re.compile(r'argv\[1\] = GPU_HEAVY_BEGIN\b(.*?)argv\[1\] = GPU_HEAVY_END\b', re.S)
MESH_HEAVY_PASS = re.compile(r'\bMESH_HEAVY_PASS windows=(\d+) pixel_replays=2\b')
MESH_WINDOW = re.compile(
    r'MESH_WINDOW draws=(64|256|864) window=(\d+) frames=(\d+) seconds=([\d.]+)[^\r\n]*?'
    r'encode_p95_us=([\d.]+)[^\r\n]*?wait_p95_us=([\d.]+)[^\r\n]*?'
    r'total_p95_us=([\d.]+)[^\r\n]*?gpu_p95_us=([\d.]+)'
)


def values(pattern, log):
    return [tuple(map(int, match.groups())) for match in pattern.finditer(log)]


def memory_latency(log):
    if 'MEM_LATENCY_PASS' not in log or 'MEM_LATENCY_FAIL' in log:
        return {}
    samples = {}
    for size, index, loads, elapsed in set(values(MEM_LATENCY, log)):
        if loads <= 0 or elapsed <= 0 or (size, index) in samples:
            return {}
        samples[size, index] = elapsed / loads
    if set(samples) != {(size, index) for size in MEM_SIZES for index in range(5)}:
        return {}
    return {size: round(median(samples[size, index] for index in range(5)), 2) for size in MEM_SIZES}


def summarize(log):
    frame = values(FRAME, log)
    queue = values(QUEUE, log)
    latency = values(LATENCY, log)
    stale = values(STALE, log)
    scanout = values(SCANOUT, log)
    flipped_at_exit = values(DPU_EXIT, log)
    submit = values(SUBMISSION, log)
    cache = values(HOST_CACHE, log)
    result = {'frame_windows': len(frame), 'gpu_windows': len(submit)}
    result.update({f'memory_{size >> 10}KiB_ns_per_load': latency
                   for size, latency in memory_latency(log).items()})
    ddr_votes = set(DADA_DDR.findall(log))
    if len(ddr_votes) == 1:
        mc0, sh0, word = next(iter(ddr_votes))
        result.update(ddr_vote_units=int(word, 16) & 0x3fff,
                      ddr_mc0_accepted=int(mc0 == 'voted'), ddr_sh0_accepted=int(sh0 == 'voted'))
    thread_windows = set(M2V_THREADS.findall(log))
    completion_cpu = []
    for _, _, window_ms, threads in thread_windows:
        match = re.search(r'\bm2v-complete:(\d+)', threads)
        if match and int(window_ms):
            completion_cpu.append(100 * int(match[1]) / int(window_ms))
    if completion_cpu:
        result.update(m2v_complete_windows=len(completion_cpu),
                      m2v_complete_cpu_pct_median=round(median(completion_cpu), 2),
                      m2v_complete_cpu_pct_max=round(max(completion_cpu), 2))
    # NativeAdreno method 6 is WaitFence and is excluded from rw_time.
    # The timing report exposes Submit (5), GetTimestamp (7), GetStatus (8).
    method_windows = [dict((int(method), (int(count), int(maximum))) for method, count, maximum in
                           re.findall(r'\bm(5|7|8) (\d+)/\d+ms max (\d+)us', line))
                      for line in TURNIP_METHODS.findall(log)]
    if method_windows:
        submits = sum(window.get(5, (0, 0))[0] for window in method_windows)
        if submits:
            result.update(turnip_backboardd_method_windows=len(method_windows),
                          turnip_backboardd_status_calls_per_submit=round(
                              sum(window.get(8, (0, 0))[0] for window in method_windows) / submits, 3),
                          turnip_backboardd_timestamp_calls_per_submit=round(
                              sum(window.get(7, (0, 0))[0] for window in method_windows) / submits, 3),
                          turnip_backboardd_max_submit_us=max(window.get(5, (0, 0))[1] for window in method_windows))
    if frame:
        frames = sum(row[0] for row in frame)
        milliseconds = sum(row[1] for row in frame)
        if milliseconds:
            result['fps'] = round(1000 * frames / milliseconds, 2)
        result.update(
            driver_us_median=median(row[2] for row in frame),
            gpu_wait_us_median=median(row[3] for row in frame),
        )
    if queue:
        result.update(
            queue_windows=len(queue),
            queue_waits=sum(row[0] for row in queue),
            dropped_swaps=sum(row[1] for row in queue),
            late_swaps=sum(row[2] for row in queue),
        )
    if latency:
        result['frame_p95_ms_median_of_windows'] = median(row[1] for row in latency)
        result['frame_p95_ms_worst_window'] = max(row[1] for row in latency)
        result['frame_pauses'] = sum(row[2] for row in latency)
    if stale:
        result['stale_swaps'] = sum(row[0] for row in stale)
        result['stale_presented'] = sum(row[1] for row in stale)
    if scanout:
        result.update(
            scanout_windows=len(scanout),
            scanout_dpu_frames=sum(dpu for dpu, _, _ in scanout),
            scanout_legacy_frames=sum(legacy for _, legacy, _ in scanout),
        )
    if flipped_at_exit:
        result['dpu_flips_at_exit'] = flipped_at_exit[-1][0]
    if submit:
        result['gpu_submissions'] = sum(row[0] for row in submit)
        result['submit_cache_us_median'] = median(row[3] for row in submit)
    if cache:
        result['host_flushed_kb_median'] = median(row[0] for row in cache)
        result['host_readonly_skipped_kb_median'] = median(row[1] for row in cache)
        result['host_track_skipped_kb_median'] = median(row[2] for row in cache)
    if inputs := values(SUBMIT_INPUT, log):
        result['submit_input_inline'] = sum(row[0] for row in inputs)
        result['submit_input_total'] = sum(row[1] for row in inputs)
        result['submit_input_ns_median_of_windows'] = median(row[2] for row in inputs)
    if fence_waits := FENCE_WAIT.findall(log):
        for client in ('backboardd', 'other'):
            rows = [tuple(map(int, counters)) for name, *counters in fence_waits if name == client]
            result[f'fence_{client}_windows'] = len(rows)
            for index, kind in enumerate(('old', 'poll', 'short', 'long')):
                result[f'fence_{client}_{kind}_timeouts'] = sum(row[2 * index] for row in rows)
                result[f'fence_{client}_{kind}_requests'] = sum(row[2 * index + 1] for row in rows)
    if latches := {row[0]: row for row in values(DPU_LATCH, log)}:
        previous, *later = sorted(latches.values())
        steps = []
        for current in later:
            flip_distance = current[0] - previous[0]
            frame_distance = (current[3] - previous[3]) & 0xffffffff
            if flip_distance and frame_distance < 1 << 31:
                steps.append(frame_distance / flip_distance)
            previous = current
        result['dpu_latch_samples'] = len(latches)
        result['dpu_latch_observed_age_us_median'] = median(row[2] for row in latches.values())
        result['dpu_latch_max_observed_age_us'] = max(row[2] for row in latches.values())
        if steps:
            result['dpu_sampled_panel_counts_per_flip_median'] = round(median(steps), 3)
    if skips := set(DPU_SKIPPED.findall(log)):
        result['dpu_flip_timeout_skips'] = len(skips)
    if audits := set(values(COPY_AUDIT, log)):
        result['dpu_copy_audit_samples'] = len(audits)
        result['dpu_copy_audit_pixels'] = sum(row[2] for row in audits)
        result['dpu_copy_audit_differing_pixels'] = sum(row[3] for row in audits)
        result['dpu_copy_audit_affected_swaps'] = len({swap for swap, _, _, bad, _, _ in audits if bad})
    if idle := set(IDLE_FLIP.findall(log)):
        result['dpu_idle_probes'] = len(idle)
        result['dpu_idle_pending'] = sum(int(row[2]) for row in idle)
    if age := values(GPU_AGE, log):
        result['gpu_kept_age_policy'] = age[-1][0]
        result['gpu_kept_age_races'] = sum(row[1] for row in age)
        result['gpu_kept_age_matching'] = sum(row[2] for row in age)
    if expired := values(GPU_EXPIRY, log):
        result['gpu_kept_expired_released_inline'] = sum(row[0] for row in expired)
        result['gpu_kept_expired_released_outside_lock'] = sum(row[1] for row in expired)
    if mapping := values(GPU_MAP, log):
        result['gpu_map_segment_policy'] = mapping[-1][0]
        result['gpu_map_4k_pages'] = sum(row[1] for row in mapping)
        result['gpu_map_segment_lookups'] = sum(row[2] for row in mapping)
        result['gpu_map_total_us'] = sum(row[3] for row in mapping)
    if parallel := values(PARALLEL, log):
        result['dpu_parallel_copies_logged'] = max(row[0] for row in parallel)
        result['dpu_parallel_workers'] = parallel[-1][1]
    if cpu := values(CPU, log):
        result['cpu_single_ms'], result['cpu_threads'], result['cpu_parallel_ms'] = cpu[-1]
        result['cpu_samples'] = len(cpu)
        result['cpu_single_ms_median'] = median(row[0] for row in cpu)
        result['cpu_parallel_ms_median'] = median(row[2] for row in cpu)
    if governor := GOVERNOR.findall(log):
        rows = [tuple(map(float, values)) for values in governor]
        result['governor_samples'] = len(rows)
        for index, name in enumerate(('cpu_KHz', 'prime_KHz', 'gpu_MHz', 'gpu_cap_MHz')):
            result[f'governor_{name}_median'] = median(int(row[index]) for row in rows)
        result['governor_hottest_C'] = max(row[4] for row in rows)
        result['governor_gpu_max_C'] = max(row[5] for row in rows)
    if vote := values(BANDWIDTH_VOTE, log):
        result['gpu_bus_index_max'], result['gpu_bus_requested_max_KBps'] = max(vote)
    if packs := values(VAR_PACK, log):
        result['var_pack_imported'], result['var_pack_expected'], result['var_pack_KiB'] = packs[-1]
    if display_pipelines := values(DISPLAY_PIPELINE, log):
        for label, row in (('first', min(display_pipelines)), ('latest', max(display_pipelines))):
            for field, value in zip(('window', 'calls', 'total_ms', 'max_ms'), row):
                result[f'display_pipeline_{label}_{field}'] = value
    if memory := STREAM_PHASE.search(log):
        result['stream_validated'] = 'Solution Validates:' in memory[1]
        for operation, best, average_s, best_s, _ in STREAM_RATE.findall(memory[1]):
            prefix = f'stream_{operation.lower()}'
            result[f'{prefix}_best_MBps'] = float(best)
            if float(average_s):
                result[f'{prefix}_average_MBps'] = round(float(best) * float(best_s) / float(average_s), 1)
    if checks := GPU_CHECK.findall(log):
        result['vulkan_check'], result['vulkan_failures'] = checks[-1]
    for pattern, prefix, sizes in ((MESH_PHASE, 'mesh', ('64', '256')),
                                   (MESH_1440P_PHASE, 'mesh_1440p', ('64', '256')),
                                   (MESH_HEAVY_PHASE, 'mesh_heavy', ('864',))):
        phase = pattern.search(log)
        if not phase:
            continue
        mesh_log = phase[1]
        heavy = pattern is MESH_HEAVY_PHASE
        finish = MESH_HEAVY_PASS.search(mesh_log) if heavy else None
        result[f'{prefix}_pixel_check'] = (bool(finish) and 'MESH_HEAVY_FAIL' not in mesh_log
                                           if heavy else 'PASS: indexed textured depth mesh' in mesh_log)
        by_draws = {size: {} for size in sizes}
        for draws, window, frames, seconds, *stages in MESH_WINDOW.findall(mesh_log):
            if draws in by_draws:
                by_draws[draws][int(window)] = (int(frames), float(seconds), *map(float, stages))
        phase_governor = [tuple(map(float, sample)) for sample in GOVERNOR.findall(mesh_log)]
        if phase_governor:
            result[f'{prefix}_gpu_MHz_min'] = min(int(row[2]) for row in phase_governor)
            result[f'{prefix}_gpu_cap_MHz_min'] = min(int(row[3]) for row in phase_governor)
            result[f'{prefix}_gpu_C_start'] = phase_governor[0][5]
            result[f'{prefix}_gpu_C_end'] = phase_governor[-1][5]
            result[f'{prefix}_gpu_C_max'] = max(row[5] for row in phase_governor)
        for draws, windows in by_draws.items():
            if not windows:
                continue
            draw_prefix = f'{prefix}_{draws}'
            result[f'{draw_prefix}_observed_frames'] = sum(row[0] for row in windows.values())
            result[f'{draw_prefix}_observed_seconds'] = round(sum(row[1] for row in windows.values()), 3)
            result[f'{draw_prefix}_windows'] = len(windows)
            expected_windows = max(max(windows), int(finish[1])) if finish else max(windows)
            result[f'{draw_prefix}_missing_windows'] = expected_windows - len(windows)
            for index, label in enumerate(('encode', 'wait', 'total', 'gpu'), 2):
                result[f'{draw_prefix}_{label}_p95_us_median_of_windows'] = round(median(row[index] for row in windows.values()), 2)
            if (len(windows) >= 4 and not result[f'{draw_prefix}_missing_windows'] and
                result[f'{draw_prefix}_observed_seconds'] >= 30 and
                (not heavy or result[f'{prefix}_pixel_check'])):
                ordered = [windows[number] for number in sorted(windows)]
                total_seconds = result[f'{draw_prefix}_observed_seconds']
                head, tail = [], []
                elapsed = 0
                for row in ordered:
                    if elapsed + row[1] <= total_seconds / 3:
                        head.append(row)
                    if elapsed >= (2 * total_seconds) / 3:
                        tail.append(row)
                    elapsed += row[1]
                if head and tail:
                    for label, rows in (('early', head), ('late', tail)):
                        duration = sum(row[1] for row in rows)
                        if duration > 0:
                            result[f'{draw_prefix}_{label}_fps'] = round(sum(row[0] for row in rows) / duration, 2)
                            result[f'{draw_prefix}_{label}_gpu_p95_us'] = round(median(row[5] for row in rows), 2)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', nargs='+', help='loader log files, or - for stdin')
    args = parser.parse_args()
    results = []
    columns = set()
    for name in args.logs:
        raw = sys.stdin.buffer.read() if name == '-' else Path(name).read_bytes()
        result = summarize(raw.decode('utf-8', errors='replace').replace('\0', '\n'))
        results.append((name, result))
        columns.update(result)
    columns = sorted(columns)
    print('\t'.join(['log', *columns]))
    for name, result in results:
        print('\t'.join([name, *(str(result.get(column, '')) for column in columns)]))


if __name__ == '__main__':
    main()

