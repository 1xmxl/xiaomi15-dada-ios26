"""Check that the GPU pass and tail meet the command-buffer timestamp on both API paths."""

import argparse
import csv
from pathlib import Path
import re
import sys

from summarize_mesh_trilayer import ADRENO, DETAIL, HEADER, P95, PIXELS, THERMAL, phase_rows, text, unique_rows
from summarize_gpu_probes import load_paired_phases

SPLIT = re.compile(
    r"MESH_SPLIT draws=(64|256) window=(\d+) samples=(\d+) pass_ns=(\d+) tail_ns=(\d+)\b"
)
PRIVATE = re.compile(r"argv\[1\] = SPLIT_PRIVATE_BEGIN\b(.*?)argv\[1\] = SPLIT_PRIVATE_END\b", re.S)
META = re.compile(r"MESH_TARGET mode=(shared|private) bind=rebind readback=blit bytes=(\d+) depth=store\b")
AUTOTUNE = re.compile(r"TU_AUTOTUNE: Algorithm: ([A-Z_]+),")
FEEDBACK_ROUTE = re.compile(r"^DADA_FEEDBACK_ROUTE (\w+)\b", re.M)
ROUTE_WINDOW = re.compile(
    r"^MESH_TURNIP_WINDOW draws=(64|256) window=(\d+) gmem=(\d+) "
    r"auto_sysmem=(\d+) other_sysmem=(\d+)\b", re.M
)
FETCH_PIXELS = re.compile(r"^FB_FETCH_PIXELS draws=(\d+) pixels=(\d+) values=([\d,]+)\s*$", re.M)


def measure(api, body, target, dimensions, dynamic=False):
    rows = {row[0]: row for row in phase_rows(api, body, dimensions)}
    if api == "VULKAN" and not ADRENO.search(body):
        raise ValueError("Vulkan did not report Adreno")
    if api == "VULKAN":
        rendering = re.findall(r"MESH_VK_RENDERING mode=(dynamic|render-pass)\b", body)
        if dynamic and rendering != ["dynamic"]:
            raise ValueError("Direct Vulkan did not confirm dynamic rendering")
        if not dynamic and rendering not in ([], ["render-pass"]):
            raise ValueError("Unexpected direct Vulkan rendering mode")
    target_bytes = dimensions[0] * dimensions[1] * 4
    if api == "METAL" and META.findall(body) != [(target, str(target_bytes))]:
        raise ValueError(f"Metal did not report the requested {target} render target")
    split = unique_rows(SPLIT, body, "GPU split timestamp")
    details = unique_rows(DETAIL, body, "frame detail")
    if split.keys() != details.keys() or "MESH_SPLIT_FAIL" in body:
        raise ValueError(f"{api}: missing a GPU split window")
    heat = THERMAL.findall(body)
    if not heat:
        raise ValueError(f"{api}: no GPU thermal telemetry")
    clocks = tuple(sorted({int(fields[2]) for fields in heat}))
    caps = tuple(sorted({int(fields[3]) for fields in heat}))
    hot = max(float(fields[4]) for fields in heat)
    for draws, row in sorted(rows.items()):
        totals = [0, 0, 0]
        for key, fields in details.items():
            if key[0] != draws:
                continue
            frames, _, _, _, gpu_samples, gpu_ns, *_ = map(int, fields)
            samples, render_ns, tail_ns = map(int, split[key])
            if samples != frames or samples != gpu_samples or not render_ns:
                raise ValueError(f"{api} {key}: incomplete GPU timestamp coverage")
            if abs(render_ns + tail_ns - gpu_ns) > 8 * samples:
                raise ValueError(f"{api} {key}: GPU split does not sum to the full timestamp")
            totals[0] += samples
            totals[1] += render_ns
            totals[2] += tail_ns
        samples, render_ns, tail_ns = totals
        yield draws, (
            samples, render_ns / samples / 1000, tail_ns / samples / 1000,
            row[10], row[6], row[13], row[16], row[5], row[-4:], clocks, caps, hot,
        )


def read_order(prefix, order, dimensions=(2560, 1440), dynamic=False):
    boot = f"{prefix}-{order.lower()}-first"
    apis = (order, "VULKAN" if order == "METAL" else "METAL")
    logs = [Path(f"{boot}-checkpoint-layer_{api.lower()}_end.log") for api in apis]
    (_, phases), = load_paired_phases(logs, True)
    private = PRIVATE.findall(text(Path(f"{boot}-checkpoint-split_private_end.log")))
    if len(private) != 1:
        raise ValueError("Missing complete private-target Metal phase")
    levels = {
        api.lower(): dict(measure(api, body, "shared", dimensions, dynamic)) for api, body in phases
    }
    levels["metal-private"] = dict(measure("METAL", private[0], "private", dimensions))
    return levels


def turnip_rows(prefix):
    by_order = {}
    fingerprints = {64: set(), 256: set()}
    for order in ("metal-first", "vulkan-first"):
        rows = []
        for label in ("AUTO_A", "GMEM", "SYSMEM", "AUTO_B"):
            checkpoint = Path(f"{prefix}-{order}-checkpoint-turnip_{label.lower()}_end.log")
            pattern = rf"argv\[1\] = TURNIP_{label}_BEGIN\b(.*?)argv\[1\] = TURNIP_{label}_END\b"
            bodies = re.findall(pattern, text(checkpoint), re.S)
            if len(bodies) != 1:
                raise ValueError(f"{order}: missing unique {label} phase")
            body = bodies[0]
            expected = "auto" if label.startswith("AUTO_") else label.lower()
            if re.findall(r"MESH_TURNIP_MODE mode=(\w+)\b", body) != [expected]:
                raise ValueError(f"{order}: unexpected Turnip launch mode for {label}")
            flags = set(re.findall(r"TU_DEBUG=0x([a-fA-F0-9]+)", body))
            if len(flags) != 1:
                raise ValueError(f"{order}: missing unique driver flag evidence for {label}")
            for draws, measure_row in measure("METAL", body, "shared", (2560, 1440)):
                samples, gpu_pass, gpu_tail, _, encode, _, _, wall, pixel, clocks, caps, hot = measure_row
                fingerprints[draws].add(pixel)
                rows.append((order, label, draws, next(iter(flags)),
                             samples, gpu_pass, gpu_tail, encode, wall, ",".join(map(str, clocks)),
                             ",".join(map(str, caps)), hot, pixel[0]))
        flag_by_mode = {row[1]: row[3] for row in rows}
        if (flag_by_mode["AUTO_A"] != flag_by_mode["AUTO_B"]
                or len(set(flag_by_mode.values())) != 3):
            raise ValueError(f"{order}: requested modes did not produce three distinct driver flags")
        by_order[order] = rows
    if any(len(values) != 1 for values in fingerprints.values()):
        raise ValueError("Pixel fingerprints differ across Turnip modes or execution orders")
    return [row for rows in by_order.values() for row in rows]


def fragment_rows(prefix, early=False):
    fingerprints = {64: set(), 256: set()}
    rows = []
    for order in ("metal-first", "vulkan-first"):
        for label in ("OFF_A", "ON_A", "ON_B", "OFF_B"):
            checkpoint = Path(f"{prefix}-{order}-checkpoint-frag_{label.lower()}_end.log")
            pattern = rf"argv\[1\] = FRAG_{label}_BEGIN\b(.*?)argv\[1\] = FRAG_{label}_END\b"
            bodies = re.findall(pattern, text(checkpoint), re.S)
            if len(bodies) != 1:
                raise ValueError(f"{order}: missing unique {label} phase")
            body, = bodies
            enabled = label.startswith("ON_")
            activation = re.findall(r"MESH_FRAGMENT_FOLD active=1(?: variant=(early))?", body)
            expected = ["early" if early else ""] if enabled else []
            if activation != expected:
                raise ValueError(f"{order}: unexpected shader optimization activation for {label}")
            for draws, values in measure("METAL", body, "shared", (2560, 1440)):
                samples, gpu_pass, gpu_tail, _, encode, _, _, wall, pixel, clocks, caps, hot = values
                fingerprints[draws].add(pixel)
                rows.append((order, label, draws, int(enabled), samples, gpu_pass, gpu_tail,
                             encode, wall, ",".join(map(str, clocks)), ",".join(map(str, caps)), hot, pixel[0]))
    if any(len(values) != 1 for values in fingerprints.values()):
        raise ValueError("Pixel fingerprints differ across fragment shaders")
    return rows


def vulkan_state_rows(prefix, depth=False):
    dimensions = {"720P": (1280, 720), "1440P": (2560, 1440)}
    fingerprints = {}
    rows = []
    for order in ("metal-first", "vulkan-first"):
        cases = (
            ("720P", "fixed", 0), ("720P", "dynamic", 0),
            ("1440P", "fixed", 0), ("1440P", "dynamic", 0),
            ("720P", "dynamic-slot1", 1),
        )
        if depth:
            cases = [(res, mode, 0) for res in dimensions for mode in ("static", "dynamic")]
        for resolution, mode, slot in cases:
            if depth:
                label = f"DEPTH_{resolution}_{mode.upper()}"
            else:
                label = "DESCRIPTOR_SLOT1" if slot else f"DESCRIPTOR_{resolution}_{mode.upper()}"
            checkpoint = Path(f"{prefix}-{order}-checkpoint-{label.lower()}_end.log")
            pattern = rf"argv\[1\] = {label}_BEGIN\b(.*?)argv\[1\] = {label}_END\b"
            bodies = re.findall(pattern, text(checkpoint), re.S)
            if len(bodies) != 1:
                raise ValueError(f"{order}: missing unique {label} phase")
            body, = bodies
            if depth:
                if re.findall(r"MESH_VK_DEPTH mode=(static|dynamic)\b", body) != [mode]:
                    raise ValueError(f"{order}: wrong depth state for {label}")
            elif re.findall(r"MESH_VK_DESCRIPTOR_INDEX mode=([\w-]+) slot=(\d+)\b", body) != [(mode, str(slot))]:
                raise ValueError(f"{order}: wrong descriptor mode for {label}")
            if slot:
                # The one-second slot-1 run checks pixels without supplying a timed sample.
                images = PIXELS.findall(body)
                if ({int(image[0]) for image in images} != {64, 256} or len(images) != 2
                        or "PASS: indexed textured depth mesh" not in body or not ADRENO.search(body)):
                    raise ValueError(f"{order}: incomplete descriptor slot-1 image check")
                for draws, width, height, black, dark, bright, other, digest in images:
                    counts = tuple(map(int, (black, dark, bright, other)))
                    if ((int(width), int(height)) != dimensions[resolution]
                            or sum(counts) != int(width) * int(height) or counts[3] or min(counts[:3]) <= 0):
                        raise ValueError(f"{order}: invalid slot-1 image for {draws} draws")
                    fingerprints.setdefault((resolution, int(draws)), set()).add((digest, *counts[:3]))
                continue
            for draws, values in measure("VULKAN", body, "shared", dimensions[resolution], dynamic=depth):
                samples, gpu_pass, gpu_tail, _, encode, _, _, wall, pixel, clocks, caps, hot = values
                fingerprints.setdefault((resolution, draws), set()).add(pixel)
                rows.append((order, resolution, mode, draws, samples, gpu_pass, gpu_tail, encode,
                             wall, ",".join(map(str, clocks)), ",".join(map(str, caps)), hot, pixel[0]))
    if any(len(values) != 1 for values in fingerprints.values()):
        raise ValueError("Pixel fingerprints differ across Vulkan modes or execution orders")
    return rows


def turnip_counter_rows(prefix, render_memory=False):
    rows = []
    fingerprints = {64: set(), 256: set()}
    modes = {"METAL": ("auto", "gmem"), "VULKAN": ("auto", "sysmem")} if render_memory else {
        api: ("auto", "nolrz") for api in ("METAL", "VULKAN")
    }
    flags_by_mode = {mode: set() for pair in modes.values() for mode in pair}
    suffix = "MEMORY" if render_memory else "LRZ"
    for order in ("metal-first", "vulkan-first"):
        for api, api_modes in modes.items():
            for mode in api_modes:
                label = f"{suffix}_{api}_{mode.upper()}"
                checkpoint = Path(f"{prefix}-{order}-checkpoint-{label.lower()}_end.log")
                pattern = rf"argv\[1\] = {label}_BEGIN\b(.*?)argv\[1\] = {label}_END\b"
                bodies = re.findall(pattern, text(checkpoint), re.S)
                if len(bodies) != 1:
                    raise ValueError(f"{order}: missing unique {label} phase")
                body, = bodies
                if re.findall(r"MESH_TURNIP_MODE mode=(\w+)\b", body) != [mode]:
                    raise ValueError(f"{order}: wrong activation marker for {label}")
                flags = {int(flag, 16) for flag in re.findall(r"TU_DEBUG=0x([0-9a-fA-F]+)", body)}
                if len(flags) != 1:
                    raise ValueError(f"{order}: missing unique Turnip flags for {label}")
                flags_by_mode[mode].update(flags)
                counters = dict(unique_rows(re.compile(
                    r"MESH_TURNIP_RENDER draws=(64|256) gmem=(\d+) auto_sysmem=(\d+) "
                    r"other_sysmem=(\d+) unpadded_gmem=(\d+)\b"
                ), body, "Turnip render mode"))
                modes_by_draw = {}
                for (draws, gmem), fields in counters.items():
                    if draws in modes_by_draw:
                        raise ValueError(f"{order}: duplicate render mode counts for {label}")
                    modes_by_draw[draws] = (gmem, *map(int, fields))
                if modes_by_draw.keys() != {64, 256}:
                    raise ValueError(f"{order}: incomplete render mode counts for {label}")
                reasons = {}
                if render_memory:
                    reason_records = re.findall(r"MESH_TURNIP_REASONS draws=(64|256) ([^\r\n]+)", body)
                    reasons = {int(draw_count): detail for draw_count, detail in reason_records}
                    if len(reason_records) != 2 or reasons.keys() != {64, 256}:
                        raise ValueError(f"{order}: incomplete Turnip reason counts for {label}")
                for draws, values in measure(api, body, "shared", (2560, 1440), dynamic=api == "VULKAN"):
                    samples, gpu_pass, gpu_tail, _, encode, _, _, wall, pixel, clocks, caps, hot = values
                    fingerprints[draws].add(pixel)
                    gmem, auto_sysmem, other_sysmem, unpadded = modes_by_draw[draws]
                    if gmem + auto_sysmem + other_sysmem < samples or unpadded > gmem:
                        raise ValueError(f"{order}: inconsistent render mode counts for {label}, {draws} draws")
                    rows.append((order, api.lower(), mode, draws, samples, gpu_pass, gpu_tail,
                                 encode, wall, ",".join(map(str, clocks)), ",".join(map(str, caps)), hot, pixel[0],
                                 gmem, auto_sysmem, other_sysmem, unpadded, reasons.get(draws, "")))
    if any(len(values) != 1 for values in fingerprints.values()):
        raise ValueError("Pixel fingerprints differ across Turnip modes or APIs")
    if any(len(flags) != 1 for flags in flags_by_mode.values()) or len({*map(frozenset, flags_by_mode.values())}) != len(flags_by_mode):
        raise ValueError("Turnip launch flags did not change consistently")
    return rows


def feedback_rows(prefix, candidate, profiled=False, fixed=False):
    modes = ("auto", candidate, "profiled") if profiled else ("auto", candidate)
    dimensions_by_resolution = (("720P", (1280, 720)), ("1440P", (2560, 1440)))
    if fixed:
        modes = ("auto", "sysmem", "gmem")
        dimensions_by_resolution = dimensions_by_resolution[-1:]
    rows = []
    paired_pixels = {}
    for order in ("metal-first", "vulkan-first"):
        for res, dimensions in dimensions_by_resolution:
            fingerprints = {64: set(), 256: set()}
            for mode in modes:
                label = f"FEEDBACK_{res}_{mode.upper()}"
                checkpoint = Path(f"{prefix}-{order}-checkpoint-{label.lower()}_end.log")
                pattern = rf"argv\[1\] = {label}_BEGIN\b(.*?)argv\[1\] = {label}_END\b"
                bodies = re.findall(pattern, text(checkpoint), re.S)
                if len(bodies) != 1:
                    raise ValueError(f"{order}: missing unique {label} phase")
                body, = bodies
                expected_route = [] if mode == "auto" else [candidate]
                if FEEDBACK_ROUTE.findall(body) != expected_route:
                    raise ValueError(f"{order}: wrong feedback route for {label}")
                algorithm = "PROFILED" if mode == "profiled" else "BANDWIDTH"
                if (profiled or fixed) and set(AUTOTUNE.findall(body)) != {algorithm}:
                    raise ValueError(f"{order}: Turnip did not confirm {algorithm} for {label}")
                if fixed and re.findall(r"^MESH_TURNIP_MODE mode=(\w+)\b", body, re.M) != [mode]:
                    raise ValueError(f"{order}: Turnip did not confirm requested mode for {label}")
                counters = re.findall(
                    r"MESH_TURNIP_RENDER draws=(64|256) gmem=(\d+) auto_sysmem=(\d+) "
                    r"other_sysmem=(\d+) unpadded_gmem=(\d+)\b", body
                )
                counts = {int(draws): tuple(map(int, counts)) for draws, *counts in counters}
                if len(counters) != 2 or counts.keys() != {64, 256}:
                    raise ValueError(f"{order}: missing render counters for {label}")
                reason_records = re.findall(r"MESH_TURNIP_REASONS draws=(64|256) ([^\r\n]+)", body)
                reasons = {int(draws): detail for draws, detail in reason_records}
                if len(reason_records) != 2 or reasons.keys() != {64, 256}:
                    raise ValueError(f"{order}: missing render reasons for {label}")
                for draws, values in measure("METAL", body, "shared", dimensions):
                    samples, gpu_pass, gpu_tail, _, encode, _, _, wall, pixel, clocks, caps, hot = values
                    fingerprints[draws].add(pixel)
                    if (profiled or fixed) and pixel != paired_pixels.setdefault((res, draws), pixel):
                        raise ValueError(f"{order}: paired boot pixel mismatch at {res}, {draws} draws")
                    gmem, auto_sysmem, other_sysmem, unpadded = counts[draws]
                    if gmem + auto_sysmem + other_sysmem < samples or unpadded > gmem:
                        raise ValueError(f"{order}: inconsistent render counters for {label}, {draws} draws")
                    row = (order, res, mode, draws, samples, gpu_pass, gpu_tail, encode, wall,
                           ",".join(map(str, clocks)), ",".join(map(str, caps)), hot,
                           pixel[0], gmem, auto_sysmem, other_sysmem, unpadded, reasons[draws])
                    if profiled or fixed:
                        required = mode if fixed and mode != "auto" else None
                        row += (algorithm, *feedback_window_timing(body, draws, counts[draws], required))
                    rows.append(row)
            if any(len(values) != 1 for values in fingerprints.values()):
                raise ValueError(f"{order}: pixel fingerprints differ across feedback paths at {res}")
    return rows


def feedback_window_timing(body, draws, total_counts, required_mode=None):
    routes = unique_rows(ROUTE_WINDOW, body, "Turnip render window")
    split = unique_rows(SPLIT, body, "GPU split timestamp")
    headers = unique_rows(HEADER, body, "frame timing percentiles")
    if split.keys() != routes.keys():
        raise ValueError("Missing Turnip route counts for a measured window")
    keys = sorted(key for key in split if key[0] == draws)
    samples = [int(split[key][0]) for key in keys]
    means = [int(split[key][1]) / count / 1000 for key, count in zip(keys, samples)]
    per_window = [tuple(map(int, routes[key])) for key in keys]
    if any(sum(counts) != count for counts, count in zip(per_window, samples)):
        raise ValueError(f"{draws} draws: expected one GPU render route per measured frame")
    if required_mode == "gmem" and any(gmem != frames for (gmem, _, _), frames in zip(per_window, samples)):
        raise ValueError(f"{draws} draws: forced GMEM phase used system memory")
    if required_mode == "sysmem" and any(gmem for gmem, _, _ in per_window):
        raise ValueError(f"{draws} draws: forced system-memory phase used GMEM")
    if any(sum(route) > total for route, total in zip(zip(*per_window), total_counts[:3])):
        raise ValueError(f"{draws} draws: window route totals exceed phase totals")
    gpu_p95 = [float(P95["gpu"].search(headers[key][1])[3]) for key in keys]
    return (means[0], means[-1], max(means), max(gpu_p95), per_window[0][0],
            per_window[-1][0], sum(0 < gmem < frames for (gmem, _, _), frames in zip(per_window, samples)))


def attachment_fetch_rows(prefix):
    reference = [("1", "1024", "1,2,3,7"), ("4", "1024", "40,80,120,241")]
    for order in ("metal-first", "vulkan-first"):
        for mode in ("auto", "specialized", "profiled"):
            tag = f"ATTACHMENT_FETCH_{mode.upper()}"
            checkpoint = Path(f"{prefix}-{order}-checkpoint-{tag.lower()}_end.log")
            pattern = rf"argv\[1\] = {tag}_BEGIN\b(.*?)argv\[1\] = {tag}_END\b"
            spans = re.findall(pattern, text(checkpoint), re.S)
            if len(spans) != 1:
                raise ValueError(f"{order}: missing unique {tag} phase")
            body, = spans
            if "FB_FETCH_FAIL" in body or body.count("FB_FETCH_PASS") != 1 or FETCH_PIXELS.findall(body) != reference:
                raise ValueError(f"{order}: framebuffer fetch failed in {mode}")
            if FEEDBACK_ROUTE.findall(body) != ([] if mode == "auto" else ["specialized"]):
                raise ValueError(f"{order}: unexpected feedback route in {tag}")
            if mode == "profiled" and set(AUTOTUNE.findall(body)) != {"PROFILED"}:
                raise ValueError(f"{order}: profiled autotuner did not activate in {tag}")
            for draws, pixels, rgba in reference:
                yield order, mode, draws, pixels, rgba


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    parser.add_argument('--720p', dest='low_resolution', action='store_true')
    parser.add_argument('--dynamic', action='store_true')
    parser.add_argument('--turnip', action='store_true')
    parser.add_argument('--fragment-fold', action='store_true')
    parser.add_argument('--fragment-early', action='store_true')
    parser.add_argument('--descriptor-index', action='store_true')
    parser.add_argument('--depth-state', action='store_true')
    parser.add_argument('--lrz', action='store_true')
    parser.add_argument('--render-memory', action='store_true')
    parser.add_argument('--feedback-shadow', action='store_true')
    parser.add_argument('--feedback-specialized', action='store_true')
    parser.add_argument('--feedback-profiled', action='store_true')
    parser.add_argument('--feedback-fixed', action='store_true')
    parser.add_argument('--attachment-fetch', action='store_true')
    args = parser.parse_args()
    if args.attachment_fetch:
        try:
            rows = list(attachment_fetch_rows(args.prefix))
        except (OSError, ValueError) as error:
            parser.exit(2, str(error) + "\n")
        writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        writer.writerow(("order", "mode", "draws", "pixels", "rgba"))
        writer.writerows(rows)
        return
    dimensions = (1280, 720) if args.low_resolution else (2560, 1440)
    feedback = args.feedback_shadow or args.feedback_specialized or args.feedback_profiled or args.feedback_fixed
    if args.lrz or args.render_memory or feedback:
        try:
            candidate = "specialized" if args.feedback_specialized or args.feedback_profiled or args.feedback_fixed else "shadow"
            rows = feedback_rows(args.prefix, candidate, args.feedback_profiled, args.feedback_fixed) if feedback else turnip_counter_rows(args.prefix, args.render_memory)
        except (OSError, ValueError) as error:
            parser.exit(2, str(error) + "\n")
        writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        writer.writerow(("order", "resolution" if feedback else "api", "mode", "draws", "samples", "gpu_through_pass_us",
                         "gpu_after_pass_us", "host_encode_us", "render_wall_us", "gpu_mhz",
                         "gpu_cap_mhz", "max_soc_c", "pixel_hash", "gmem", "auto_sysmem",
                         "other_sysmem", "unpadded_gmem", "render_reasons",
                         *(("autotune", "first_window_gpu_pass_us", "last_window_gpu_pass_us",
                            "slowest_window_gpu_pass_us", "max_window_gpu_p95_us", "first_window_gmem_frames",
                            "last_window_gmem_frames", "mixed_route_windows") if args.feedback_profiled or args.feedback_fixed else ())))
        writer.writerows(rows)
        return
    if args.descriptor_index or args.depth_state:
        try:
            rows = vulkan_state_rows(args.prefix, depth=args.depth_state)
        except (OSError, ValueError) as error:
            parser.exit(2, str(error) + "\n")
        writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        writer.writerow(("order", "resolution", "mode", "draws", "samples", "gpu_through_pass_us",
                         "gpu_after_pass_us", "host_encode_us", "render_wall_us", "gpu_mhz",
                         "gpu_cap_mhz", "max_soc_c", "pixel_hash"))
        writer.writerows(rows)
        return
    if args.turnip or args.fragment_fold or args.fragment_early:
        try:
            rows = turnip_rows(args.prefix) if args.turnip else fragment_rows(args.prefix, args.fragment_early)
        except (OSError, ValueError) as error:
            parser.exit(2, str(error) + "\n")
        writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        writer.writerow(("order", "phase", "draws", "driver_flags" if args.turnip else "enabled", "samples", "gpu_through_pass_us",
                         "gpu_after_pass_us", "host_encode_us", "render_wall_us", "gpu_mhz",
                         "gpu_cap_mhz", "max_soc_c", "pixel_hash"))
        writer.writerows(rows)
        return
    try:
        orders = {order: read_order(args.prefix, order, dimensions, args.dynamic) for order in ("METAL", "VULKAN")}
        rows = []
        fingerprints = {64: set(), 256: set()}
        for order, paths in orders.items():
            for api, values in paths.items():
                for draws, fields in values.items():
                    samples, gpu_pass, gpu_tail, gpu_full, encode, cpu, readback, render, pixels, clocks, caps, hot = fields
                    fingerprints[draws].add(pixels)
                    controls = [by_draw[draws] for by_draw in paths.values()]
                    matched = len(clocks) == len(caps) == 1 and all(item[-3:-1] == (clocks, caps) for item in controls)
                    direct = paths["vulkan"][draws]
                    rows.append((order, api, draws, samples, pixels[0], gpu_pass, gpu_tail, gpu_full, encode, cpu,
                                 readback, render, gpu_pass - direct[1], gpu_tail - direct[2],
                                 ",".join(map(str, clocks)), ",".join(map(str, caps)), hot,
                                 "matched" if matched else "mixed"))
        if any(len(values) != 1 for values in fingerprints.values()):
            raise ValueError("Pixel fingerprints differ between paths or execution orders")
    except (OSError, ValueError) as error:
        parser.exit(2, str(error) + "\n")
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("first_api", "path", "draws", "samples", "pixel_hash", "gpu_through_pass_us",
                     "gpu_after_pass_us", "gpu_full_us", "host_encode_us", "caller_cpu_us", "readback_us",
                     "render_wall_us", "gpu_pass_vs_direct_us", "gpu_tail_vs_direct_us", "gpu_mhz",
                     "gpu_cap_mhz", "max_soc_c", "clocks"))
    writer.writerows(tuple(f"{value:.3f}" if isinstance(value, float) else value for value in row) for row in rows)


if __name__ == "__main__":
    main()
