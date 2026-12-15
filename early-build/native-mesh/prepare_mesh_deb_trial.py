
"""Rebuild the previously tested RAM payload as a manual app-launch trial."""
import argparse
from hashlib import file_digest, sha1, sha256
import json
from pathlib import Path
import plistlib
import re
import struct
import subprocess
import sys
import tempfile
import time

parser = argparse.ArgumentParser(description=__doc__)
for argument in ('tools', 'packer', 'baseline', 'output', 'host'):
    parser.add_argument(argument, type=Path)
parser.add_argument('--performance-source', type=Path)
parser.add_argument('--session-probe', action='store_true')
parser.add_argument('--session-metadata', type=Path)
parser.add_argument('--display-replay', choices=('async', 'sync'))
parser.add_argument('--independent-display-replay', action='store_true',
                    help='Run display checks without registering a foreground application')
parser.add_argument('--ca-dirty-regions', type=int, choices=(0, 1),
                    help='Set whether CoreAnimation can use partial redraws')
parser.add_argument('--app-open', action='store_true')
parser.add_argument('--app-frontboard', type=Path)
parser.add_argument('--swipe-open', action='store_true')
parser.add_argument('--swipe-home', action='store_true')
parser.add_argument('--tap-home-app', action='store_true')
parser.add_argument('--seed-coreduet', action='store_true')
parser.add_argument('--deb-source', type=Path)
parser.add_argument('--no-offscreen', action='store_true')
parser.add_argument('--refresh-hz', type=int, choices=(90, 120), default=120)
parser.add_argument('--boot-seconds', type=int)
parser.add_argument('--record-start', type=int)
parser.add_argument('--record-megabytes', type=int, choices=(16, 24, 32, 48), default=24,
                    help='Cap the temporary screen recording buffer in MiB')
parser.add_argument('--record-step', type=int, choices=range(2, 9), default=8,
                    help='Sample one pixel per step in each screen dimension')
parser.add_argument('--record-interval-ms', type=int, choices=range(1, 10001), metavar='1?10000')
parser.add_argument('--record-seconds', type=int, choices=range(1, 301), default=3, metavar='1–300')
parser.add_argument('--aquarium-source', type=Path)
parser.add_argument('--aquarium-webview', action='store_true')
parser.add_argument('--aquarium-manual', action='store_true')
parser.add_argument('--fast-install', action='store_true')
parser.add_argument('--desktop-then-tap', action='store_true')
parser.add_argument('--interaction-replay', action='store_true',
                    help='Capture cold and warm search, Control Center and app launch in the user session')
parser.add_argument('--quiet-display', action='store_true',
                    help='Measure with composed samples while skipping hot-path tracing')
parser.add_argument('--interaction-touch-marker', type=Path,
                    help='Arm64e rwtouch with a monotonic gesture marker to use in quiet mode')
parser.add_argument('--turnip-wait-once', action='store_true',
                    help='Use the trial-121 driver with a single fence check per wait-any pass')
parser.add_argument('--turnip-wait-backoff', action='store_true',
                    help='Also sleep 100 us between incomplete, infinite Mesa wait-any polls')
parser.add_argument('--turnip-no-rw-timing', action='store_true',
                    help='Remove per-call transport timing and its process-wide statistics lock')
parser.add_argument('--foreground-hardware-suite', action='store_true',
                    help='Run CPU, memory and GPU probes before the existing foreground scene')
parser.add_argument('--session-delay', type=int, choices=range(25, 121), metavar='25–120')
parser.add_argument('--interaction-start-delay', type=int, default=0, choices=range(0, 61), metavar='0–60',
                    help='Wait before the marked UI replay in a render trace trial')
parser.add_argument('--foreground-delay', type=int, choices=range(0, 91), default=0, metavar='0–90')
parser.add_argument('--memlat', action='store_true')
parser.add_argument('--dada-ddr-vote', type=int, choices=(0, 4096),
                    help='Compare the existing fabric policy and a bounded Dada RPMh vote')
parser.add_argument('--warm-replay', action='store_true')
parser.add_argument('--repeat-vertical-replay', action='store_true',
                    help='Collect a second set of vertical gestures on the same screen')
parser.add_argument('--skip-unsupported-uwb', action='store_true')
parser.add_argument('--scanout-kernel', type=Path)
parser.add_argument('--parallel-scanout', action='store_true')
parser.add_argument('--scanout-cache-batch', type=int, choices=(0, 1),
                    help='Batch the existing cache maintenance instructions for each parallel display slice')
parser.add_argument('--scanout-timing-stride', type=int, choices=range(1, 1025), metavar='1–1024',
                    help='Measure the buffer wait, copy and flip in one out of every N scanout frames')
parser.add_argument('--scanout-workers', type=int, choices=(1, 2, 3, 4, 6),
                    help='Set the number of display copy and scaling workers')
parser.add_argument('--vsync-touch-trace', action='store_true')
parser.add_argument('--interaction-cpu-trace', action='store_true')
parser.add_argument('--export-render-trace', type=Path, help='Provide the render trace snapshot tool')
parser.add_argument('--renderer-trace-ram', action='store_true',
                    help='Enable trace in the pinned Metal plugin without changing the System volume')
parser.add_argument('--renderer-pipeline-journal', action='store_true')
parser.add_argument('--renderer-pipeline-descriptors', action='store_true',
                    help='Include complete pipeline descriptors with the diagnostic export')
parser.add_argument('--renderer-pipeline-metrics', action='store_true',
                    help='Include the runtime cache counters in the pinned pipeline journal')
parser.add_argument('--scanout-gpu-timeout-guard', type=int, choices=(0, 1))
parser.add_argument('--scanout-idle-probe', action='store_true')
parser.add_argument('--scanout-copy-audit-stride', type=int, choices=range(16, 1025), metavar='16?1024')
parser.add_argument('--gpu-attachment-load-probe', type=Path)
parser.add_argument('--scanout-latch-stride', type=int, choices=range(1, 1025), metavar='1–1024')
parser.add_argument('--gpu-submit-inline', choices=(0, 1), type=int)
parser.add_argument('--gpu-wait-precision', choices=(0, 1), type=int)
parser.add_argument('--gpu-completion-page', choices=(0, 1), type=int)
parser.add_argument('--gpu-bandwidth-floor', choices=(0, 8, 9), type=int)
parser.add_argument('--cpu-governor', action='store_true')
parser.add_argument('--work-interval-observation', action='store_true',
                    help='Sample render work interval deadlines without changing clock policy')
parser.add_argument('--cpu-policy', choices=('fixed', 'dynamic'))
parser.add_argument('--gpu-policy', choices=('fixed', 'dynamic'))
parser.add_argument('--cpu-samples', type=int, choices=range(1, 11), default=1, metavar='1?10')
parser.add_argument('--memory-probe', type=Path)
parser.add_argument('--memory-latency', type=Path,
                    help='Measure serialized loads after the STREAM bandwidth check')
parser.add_argument('--offscreen-seconds', type=int, choices=range(20, 91), metavar='20?90',
                    help='Run each offscreen mesh load for this many seconds')
parser.add_argument('--resolution-probe', type=Path, help='Replace offscreen test with a 720p and 1440p pair')
parser.add_argument('--foreground-1440p', action='store_true',
                    help='Run the validated 1440p mesh after the foreground test window')
parser.add_argument('--metal-target-trials', choices=('private-first', 'offset-first'),
                    help='Run matched Metal storage, depth store and vertex binding probes in either order')
parser.add_argument('--sponza', nargs=3, type=Path, metavar=('BIN', 'SCENE', 'METALLIB'),
                    help='Run the Sponza Metal workload after the validated foreground suite')
parser.add_argument('--foreground-settle-seconds', type=int, choices=range(105, 376),
                    metavar='105–375', default=105, help='Wait for the selected foreground scene to finish')
parser.add_argument('--interaction-home-first', action='store_true',
                    help='Open Settings before changing Home pages or invoking Spotlight')
parser.add_argument('--repeat-search', action='store_true',
                    help='Add four marked Spotlight open/close pairs before the 3D app')
parser.add_argument('--scanout-background-clear', action='store_true',
                    help='Keep cached IOSurface zeroing off the display presenter in the pinned kernel')
parser.add_argument('--heavy-offscreen-probe', type=Path, help='Use the uncapped 1440p Aquarium scene for the offscreen phase')
parser.add_argument('--vulkan-layer-probe', type=Path,
                    help='Compare direct Turnip and Metal in the same iOS boot')
parser.add_argument('--vulkan-first', action='store_true', help='Reverse the order of the Metal and Vulkan probes')
parser.add_argument('--vulkan-shaders', type=Path, help='Use matching SPIR-V for the offscreen graphics comparison')
VULKAN_MESH_PROFILE = {
    'vulkan-query': b'--mesh-profile',
    'vulkan-no-query': b'--mesh-profile-no-timestamps',
    'vulkan-cached-readback': b'--mesh-profile-cached-readback',
    'vulkan-rerecord': b'--mesh-profile-rerecord',
    'vulkan-reuse': b'--mesh-profile-reuse',
}
parser.add_argument('--mesh-wall-profile', choices=VULKAN_MESH_PROFILE,
                    help='Account for render, timing, readback and validation in paired 1440p tests')
parser.add_argument('--mesh-wall-legacy-metal', action='store_true',
                    help='Keep the verified Metal executable and profile only Vulkan')
parser.add_argument('--mesh-wall-geometry-only', action='store_true',
                    help='Run paired timed mesh before the shared CPU and memory probes')
parser.add_argument('--export-shaders', action='store_true')
shader_input = parser.add_mutually_exclusive_group()
shader_input.add_argument('--shader-pack', type=Path)
shader_input.add_argument('--shader-store', type=Path, help='Automatically reuse a verified exact-build snapshot')
parser.add_argument('--inline-renderer-encode', action='store_true',
                    help='Use the pinned renderer diagnostic flag to run encoding on the caller')
parser.add_argument('--shader-coverage', action='store_true',
                    help='Exercise additional system UI after the standard replay and export the resulting cache')
parser.add_argument('--shader-identity', type=Path)
parser.add_argument('--shader-system', type=Path, help='Verify the system disk used by the shader replay')
parser.add_argument('--gpu-copy-probe', action='store_true', help='Run GPU buffer copy before offscreen rendering')
parser.add_argument('--gpu-compute-library', type=Path, help='Add a validated Metal compute probe')
parser.add_argument('--gpu-probe-only', action='store_true', help='Skip other workloads in isolated GPU tests')
parser.add_argument('--cpu-max-khz', type=int, choices=(2400000, 2745600))
parser.add_argument('--cpu-touch-boost-ms', type=int, choices=(0, 350, 1500),
                    help='Set the existing physical-touch boost duration for an isolated Android-to-iOS trial')
parser.add_argument('--cpu-fast-ramp', type=int, choices=(0, 1))
parser.add_argument('--cpu-touch-wake', type=int, choices=(0, 1))
parser.add_argument('--cpu-touch-replay', action='store_true')
parser.add_argument('--k90-gpu-governor', type=int, choices=(0, 1))
parser.add_argument('--dada-audio-firmware', type=Path)
parser.add_argument('--dada-bluetooth-firmware', type=Path)
parser.add_argument('--dada-wifi-firmware', type=Path)
parser.add_argument('--dada-audio-check', action='store_true')
parser.add_argument('--ca-tile-shaders', action='store_true')
parser.add_argument('--gpu-defer-release', type=int, choices=(0, 1))
parser.add_argument('--gpu-compositor-pool', type=int, choices=(0, 1))
parser.add_argument('--gpu-kept-age-guard', type=int, choices=(0, 1))
parser.add_argument('--gpu-kept-best-fit', type=int, choices=(0, 1))
parser.add_argument('--gpu-map-segments', type=int, choices=(0, 1))
parser.add_argument('--gpu-expiry-unlock', type=int, choices=(0, 1))
parser.add_argument('--gpu-va-reclaim', type=int, choices=(0, 1))
options = parser.parse_args()
if options.renderer_pipeline_journal and not (options.renderer_trace_ram and options.interaction_replay):
    parser.error('--renderer-pipeline-journal needs RAM tracing and the interaction replay')
if options.renderer_pipeline_metrics and not options.renderer_pipeline_journal:
    parser.error('--renderer-pipeline-metrics needs the RAM pipeline journal')
if options.renderer_pipeline_descriptors and not options.renderer_pipeline_journal:
    parser.error('--renderer-pipeline-descriptors needs the RAM pipeline journal')
if options.inline_renderer_encode and not (options.shader_pack and options.renderer_pipeline_descriptors):
    parser.error('--inline-renderer-encode needs an explicit cache and complete pipeline tracing')
if options.renderer_trace_ram and not options.export_render_trace:
    parser.error('--renderer-trace-ram needs trace export')
if options.renderer_trace_ram and (options.shader_pack or options.shader_store) and not options.shader_system:
    parser.error('A cache replay with RAM renderer tracing requires full base-system identity verification')
if options.independent_display_replay:
    if not options.display_replay or not options.performance_source or options.no_offscreen:
        parser.error('--independent-display-replay needs a display replay with offscreen checks')
    if options.session_probe or options.session_metadata or options.fast_install or options.deb_source:
        parser.error('--independent-display-replay cannot register a foreground test app')
    if (options.boot_seconds or 0) < 260:
        parser.error('--independent-display-replay needs at least 260 seconds')
if options.ca_dirty_regions is not None and not options.display_replay:
    parser.error('--ca-dirty-regions needs an observable display replay')
if (options.turnip_wait_once or options.turnip_no_rw_timing) and not (options.interaction_replay or options.export_shaders):
    parser.error('Turnip driver trials need an interaction replay or shader cache collection')
if options.turnip_wait_backoff and not options.turnip_wait_once:
    parser.error('--turnip-wait-backoff requires --turnip-wait-once')
if (options.app_open or options.app_frontboard or options.swipe_home) and not options.session_metadata:
    parser.error('app launch options need --session-metadata')
if options.app_open and options.app_frontboard:
    parser.error('choose one app launch option')
if options.swipe_open and not options.app_frontboard:
    parser.error('--swipe-open needs --app-frontboard')
if options.swipe_home and (options.app_open or options.app_frontboard):
    parser.error('--swipe-home is for a home-screen-only run')
if options.tap_home_app and not options.swipe_home:
    parser.error('--tap-home-app needs --swipe-home')
if options.boot_seconds is not None and not 175 <= options.boot_seconds <= 600:
    parser.error('--boot-seconds must be within 175–600')
if options.record_start is not None and options.record_start < 0:
    parser.error('--record-start must be nonnegative')
if options.record_interval_ms and (options.record_start is None or not options.scanout_kernel):
    parser.error('--record-interval-ms requires recording and the patched kernel')
if options.record_seconds != 3 and options.record_start is None:
    parser.error('--record-seconds needs --record-start')
if (options.record_megabytes != 24 or options.record_step != 8) and options.record_start is None:
    parser.error('Recording size and pixel step need --record-start')
if options.aquarium_source and not (options.app_frontboard or options.aquarium_manual):
    parser.error('--aquarium-source needs a foreground launch tool or manual mode')
if options.aquarium_webview and not options.aquarium_source:
    parser.error('--aquarium-webview needs --aquarium-source')
if options.aquarium_manual and (not options.aquarium_source or not options.fast_install or options.app_frontboard):
    parser.error('--aquarium-manual needs the Aquarium source and fast install, with manual launch')
if options.fast_install and (not options.session_metadata or not options.no_offscreen):
    parser.error('--fast-install needs --session-metadata and --no-offscreen')
if options.desktop_then_tap and (
    not options.fast_install or not options.display_replay or options.aquarium_source or
    options.app_open or options.app_frontboard or options.swipe_home or options.foreground_delay or
    not options.boot_seconds or options.boot_seconds < 230
):
    parser.error('--desktop-then-tap needs fast install, display tracing and at least 230 seconds')
if options.interaction_replay and (
    not options.fast_install or not options.display_replay or not options.performance_source or
    not options.scanout_kernel or not (options.record_interval_ms or options.export_shaders or options.export_render_trace) or
    options.desktop_then_tap or options.swipe_home or options.app_open or options.app_frontboard or
    options.aquarium_source or options.dada_audio_check or options.foreground_delay or
    options.session_delay is not None or (options.boot_seconds or 0) < 240
):
    parser.error('--interaction-replay needs a dedicated fast-install session with display replay, '
                 'sampled recording or shader export, and at least 240 seconds')
if options.interaction_start_delay and (
    not options.interaction_replay or not options.export_render_trace or
    (options.boot_seconds or 0) < 430 + options.interaction_start_delay
):
    parser.error('--interaction-start-delay requires render trace replay and extra boot time')
if options.quiet_display and (
    not options.interaction_replay or not options.interaction_touch_marker or
    options.vsync_touch_trace or options.interaction_cpu_trace
):
    parser.error('--quiet-display needs an interaction touch marker and replay without display tracing')
if options.interaction_touch_marker and not options.interaction_replay:
    parser.error('--interaction-touch-marker is only used with --interaction-replay')
if options.interaction_home_first and not options.interaction_replay:
    parser.error('--interaction-home-first needs the interaction replay')
if options.repeat_search and (
    not options.interaction_home_first or not options.foreground_hardware_suite or
    not (options.export_shaders or options.renderer_pipeline_descriptors) or (options.boot_seconds or 0) < 430
):
    parser.error('--repeat-search needs the home-first hardware suite, pipeline descriptors or shader export, and 430 seconds')
if options.scanout_background_clear and not (options.scanout_kernel and options.interaction_replay):
    parser.error('--scanout-background-clear needs a scanout kernel and interaction replay')
if options.foreground_hardware_suite and (
    not (options.desktop_then_tap or options.interaction_replay) or
    not options.resolution_probe or not options.gpu_copy_probe or
    not options.gpu_compute_library or not options.memory_probe or
    (options.boot_seconds or 0) < (330 if options.interaction_replay else 260)
):
    parser.error('--foreground-hardware-suite needs a foreground replay, CPU, memory and GPU probes, '
                 'and enough time for the selected replay')
if options.foreground_1440p and (not options.foreground_hardware_suite or options.vulkan_layer_probe):
    parser.error('--foreground-1440p needs the foreground suite without the paired Vulkan probe')
if options.metal_target_trials and (not options.foreground_1440p or (options.boot_seconds or 0) < 450):
    parser.error('--metal-target-trials needs the 1440p foreground suite and at least 450 seconds')
if options.sponza and (not options.foreground_1440p or (options.boot_seconds or 0) < 450):
    parser.error('--sponza needs the foreground and hardware suite and at least 450 seconds')
if options.foreground_settle_seconds != 105 and (
    not options.foreground_hardware_suite or (options.boot_seconds or 0) < 225 + options.foreground_settle_seconds
):
    parser.error('--foreground-settle-seconds requires enough boot time for the foreground suite')
if options.repeat_vertical_replay and not options.warm_replay:
    parser.error('--repeat-vertical-replay needs the warm replay sequence')
if options.warm_replay and (not options.display_replay or options.no_offscreen):
    parser.error('--warm-replay needs --display-replay with the performance checks enabled')
if options.export_shaders and options.record_start is not None:
    parser.error('the boot loader has one slot for screen recordings or shader exports')
if options.export_shaders and (options.shader_pack or options.shader_store) and not (
    options.shader_coverage or options.interaction_replay
):
    parser.error('exporting an imported shader cache requires a coverage or interaction replay')
if options.shader_coverage and (not options.independent_display_replay or not options.export_shaders or
                                (options.boot_seconds or 0) < 350):
    parser.error('--shader-coverage needs an independent replay, shader export and at least 350 seconds')
if options.export_shaders and not (options.session_probe or options.session_metadata or
                                   options.independent_display_replay):
    parser.error('--export-shaders needs the existing user session job')
if options.shader_system and not (options.export_shaders or options.shader_pack or options.shader_store):
    parser.error('--shader-system needs a shader-cache collection or replay')
if (options.export_shaders or options.shader_pack or options.shader_store) and not options.shader_identity:
    parser.error('shader experiments need the build identity file')
if options.shader_store and not options.shader_system:
    parser.error('--shader-store requires the system disk to verify exact cache identity')
if options.export_shaders and (not (options.warm_replay or options.interaction_replay) or
                               (options.boot_seconds or 0) < 285):
    parser.error('shader export needs the replay and a boot window of at least 285 seconds')
if options.scanout_kernel and not options.display_replay:
    parser.error('--scanout-kernel needs --display-replay')
if options.interaction_cpu_trace and not (
    options.vsync_touch_trace and (options.independent_display_replay or options.interaction_replay)
):
    parser.error('--interaction-cpu-trace needs tracing around desktop gestures')
if options.export_render_trace and not (options.independent_display_replay or options.interaction_replay):
    parser.error('--export-render-trace needs a desktop or interaction replay')
if options.export_render_trace and (options.export_shaders or options.record_start is not None or
                                    (options.boot_seconds or 0) < 325):
    parser.error('--export-render-trace needs the export slot and at least 325 seconds')
if options.gpu_expiry_unlock is not None and not (options.scanout_kernel and options.display_replay):
    parser.error('--gpu-expiry-unlock needs the patched kernel and display replay')
if options.gpu_map_segments is not None and not (options.scanout_kernel and options.display_replay):
    parser.error('--gpu-map-segments needs the patched kernel and display replay')
if options.gpu_kept_best_fit is not None and not (options.scanout_kernel and options.display_replay):
    parser.error('--gpu-kept-best-fit needs the patched kernel and display replay')
if options.gpu_kept_age_guard is not None and not (options.scanout_kernel and options.display_replay):
    parser.error('--gpu-kept-age-guard needs the patched kernel and display replay')
if options.scanout_idle_probe and not (options.vsync_touch_trace and options.parallel_scanout):
    parser.error('--scanout-idle-probe needs parallel scanout and display tracing')
if options.scanout_copy_audit_stride and not (options.vsync_touch_trace and options.parallel_scanout):
    parser.error('--scanout-copy-audit-stride needs parallel scanout and display tracing')
if options.scanout_gpu_timeout_guard is not None and not options.vsync_touch_trace:
    parser.error('--scanout-gpu-timeout-guard needs --vsync-touch-trace')
if options.gpu_attachment_load_probe and (not options.performance_source or options.no_offscreen or
                                          options.resolution_probe or options.heavy_offscreen_probe or
                                          not options.independent_display_replay):
    parser.error('--gpu-attachment-load-probe needs independent replay and the standard offscreen checks')
if options.heavy_offscreen_probe and (not options.independent_display_replay or options.resolution_probe or
                                     options.gpu_probe_only or not options.offscreen_seconds or
                                     (options.boot_seconds or 0) < 240 + options.offscreen_seconds):
    parser.error('--heavy-offscreen-probe needs an independent replay, explicit duration and time to finish CPU and memory checks')
if options.vsync_touch_trace and not options.scanout_kernel:
    parser.error('--vsync-touch-trace needs the patched kernel')
if options.parallel_scanout and not options.scanout_kernel:
    parser.error('--parallel-scanout needs the tested scanout kernel')
if options.scanout_workers is not None and not options.parallel_scanout:
    parser.error('--scanout-workers needs parallel scanout')
if options.scanout_cache_batch is not None and not options.parallel_scanout:
    parser.error('--scanout-cache-batch requires --parallel-scanout')
if options.scanout_timing_stride is not None and options.scanout_cache_batch is None:
    parser.error('--scanout-timing-stride needs an explicit scanout cache batching mode')
if options.scanout_latch_stride and not options.scanout_kernel:
    parser.error('--scanout-latch-stride needs the patched kernel')
if options.gpu_submit_inline is not None and not options.scanout_kernel:
    parser.error('--gpu-submit-inline needs the patched kernel')
if options.gpu_completion_page is not None and not options.scanout_kernel:
    parser.error('--gpu-completion-page needs the patched kernel')
if options.gpu_wait_precision is not None and not options.scanout_kernel:
    parser.error('--gpu-wait-precision needs the patched kernel')
if (options.gpu_defer_release is not None or options.gpu_compositor_pool is not None) and not options.scanout_kernel:
    parser.error('GPU release and pool options need the patched kernel')
if options.gpu_va_reclaim is not None and not options.scanout_kernel:
    parser.error('--gpu-va-reclaim needs the patched kernel')
if options.gpu_bandwidth_floor is not None and not options.scanout_kernel:
    parser.error('--gpu-bandwidth-floor needs the patched kernel')
if (options.cpu_policy or options.gpu_policy) and (not options.cpu_governor or not options.scanout_kernel):
    parser.error('independent CPU/GPU policies need --cpu-governor and the patched kernel')
if options.cpu_samples > 1 and (not options.display_replay or
                                (options.no_offscreen and not options.foreground_hardware_suite)):
    parser.error('--cpu-samples needs the CPU replay phase')
if options.offscreen_seconds is not None:
    if not options.independent_display_replay or options.no_offscreen or options.gpu_probe_only:
        parser.error('--offscreen-seconds needs the independent desktop and GPU replay')
    loads = 1 if options.heavy_offscreen_probe else 2
    if (options.boot_seconds or 0) < 240 + loads * options.offscreen_seconds:
        parser.error('--boot-seconds must allow for the offscreen loads and the other replay phases')
if options.memory_probe and (not options.performance_source or not options.display_replay or
                             (options.no_offscreen and not options.foreground_hardware_suite)
                             or (options.boot_seconds or 0) < 240):
    parser.error('--memory-probe needs display and 3D replay and at least 240 seconds')
if options.memory_latency and not options.foreground_hardware_suite:
    parser.error('--memory-latency needs the foreground hardware suite')
if options.resolution_probe and (not options.performance_source or
                                 (options.no_offscreen and not options.foreground_hardware_suite)
                                 or (options.boot_seconds or 0) < (190 if options.gpu_probe_only else 245)):
    parser.error('--resolution-probe needs enabled offscreen checks and a sufficient boot window')
if (options.gpu_copy_probe or options.gpu_compute_library) and not (options.resolution_probe or options.heavy_offscreen_probe):
    parser.error('GPU extra probes need a resolution or heavy scene binary')
if options.gpu_probe_only and not (options.gpu_copy_probe or options.gpu_compute_library):
    parser.error('--gpu-probe-only needs at least one GPU probe')
if options.vulkan_first and not options.vulkan_layer_probe:
    parser.error('--vulkan-first needs --vulkan-layer-probe')
if options.vulkan_shaders and not options.vulkan_layer_probe:
    parser.error('--vulkan-shaders needs --vulkan-layer-probe')
if options.mesh_wall_profile and not (options.vulkan_layer_probe and options.vulkan_shaders):
    parser.error('--mesh-wall-profile needs both Vulkan probes and matching 1440p shaders')
if options.mesh_wall_legacy_metal and not options.mesh_wall_profile:
    parser.error('--mesh-wall-legacy-metal requires --mesh-wall-profile')
if options.mesh_wall_geometry_only and not options.mesh_wall_profile:
    parser.error('--mesh-wall-geometry-only requires --mesh-wall-profile')
if options.vulkan_layer_probe and (
    not options.foreground_hardware_suite or not options.interaction_replay or
    options.export_shaders or options.turnip_wait_once or options.turnip_no_rw_timing or
    (options.boot_seconds or 0) < 360
):
    parser.error('--vulkan-layer-probe needs the foreground suite, the original driver and a longer boot window')
if options.cpu_fast_ramp is not None and options.cpu_policy != 'dynamic':
    parser.error('--cpu-fast-ramp needs the dynamic CPU policy')
if options.cpu_touch_wake is not None and options.cpu_policy != 'dynamic':
    parser.error('--cpu-touch-wake needs the dynamic CPU policy')
if options.cpu_touch_replay and (options.cpu_touch_wake is None or not options.display_replay):
    parser.error('--cpu-touch-replay needs a touch wake experiment and display replay')
if options.k90_gpu_governor is not None and options.gpu_policy != 'dynamic':
    parser.error('--k90-gpu-governor needs the dynamic GPU policy')
if options.dada_audio_check and not (options.dada_audio_firmware and options.fast_install):
    parser.error('--dada-audio-check requires audio firmware and --fast-install')
if options.dada_wifi_firmware and options.dada_bluetooth_firmware:
    parser.error('Test Wi-Fi independently from Bluetooth until the radio is stable')
if options.cpu_max_khz is not None and not options.cpu_governor:
    parser.error('--cpu-max-khz needs the CPU governor')
if options.work_interval_observation and not (options.cpu_governor and options.scanout_kernel):
    parser.error('--work-interval-observation needs a matching kernel and CPU governor')
if options.cpu_touch_boost_ms is not None and not options.cpu_touch_replay:
    parser.error('--cpu-touch-boost-ms requires the matching physical and replay touch path')
if options.dada_ddr_vote is not None and (
    not options.scanout_kernel or not options.cpu_governor or not options.foreground_hardware_suite or
    options.memlat or options.dada_audio_firmware or options.dada_bluetooth_firmware or options.dada_wifi_firmware
):
    parser.error('--dada-ddr-vote needs the independent RPMh build and an otherwise identical hardware suite')
tools, packer, baseline, output, host = (getattr(options, name) for name in
                                         ('tools', 'packer', 'baseline', 'output', 'host'))
sys.path.insert(0, str(tools))
import apfs
import mkapfs
sys.path.insert(0, str(host / 'build/native-mesh'))
from interaction_replay import interaction_script
from stage_mesh_registration import verify_executable
from stage_mesh_deb_trial import stage
from shader_cache_pack import (CACHE_PREFIX, MAX_EXPORT_MIB, RENDER_TRACE_PATH,
                               best_snapshot, cache_stream, identity_key, read_files, read_identity, validate_pack)
from turnip_wait_once import patch_driver
from scanout_background_clear import move_clear_off_presenter

DESKTOP_REPLAY_BEGIN = (
    b"/redwood/bin/hello_dyn DESKTOP_REPLAY_BEGIN\n"
    b"/redwood/bin/rwtouch swipe 0.5 0.985 0.5 0.3 250 wait 5\n"
)
DESKTOP_HORIZONTAL = (
    b"/redwood/bin/rwtouch swipe 0.85 0.5 0.15 0.5 300 wait 3 swipe 0.15 0.5 0.85 0.5 300 wait 3\n"
)
DESKTOP_VERTICAL = (
    b"/redwood/bin/rwtouch swipe 0.5 0.30 0.5 0.75 300 wait 3 swipe 0.5 0.75 0.5 0.30 300 wait 3\n"
)
SHADER_COVERAGE = (
    b"/redwood/bin/hello_dyn SHADER_COVERAGE_BEGIN\n"
    b"/redwood/bin/rwtouch swipe 0.5 0.994 0.5 0.44 250 wait 4 "
    b"swipe 0.94 0.01 0.94 0.48 300 wait 4 swipe 0.5 0.994 0.5 0.45 250 wait 3\n"
    b"/redwood/bin/hello_dyn SHADER_COVERAGE_END\n"
)


class RawImage:
    def __init__(self, path):
        self.path = path
        self.file = path.open("rb")
        self.size = self.file.seek(0, 2)

    def read(self, offset, length):
        self.file.seek(offset)
        return self.file.read(length)

    def close(self):
        self.file.close()


apfs.RawImage = RawImage


def read_payload(path):
    blob = path.read_bytes()
    magic, length = struct.unpack_from("<4sI", blob)
    assert magic == b"XNUP" and length == len(blob) - 8
    cursor = 8
    items = {}
    while cursor + 24 <= len(blob):
        tag, size, reserved = struct.unpack_from("<16sII", blob, cursor)
        cursor += 24
        assert reserved == 0
        if not tag.strip(b"\0"):
            assert not size and cursor == len(blob)
            return items
        name = tag.rstrip(b"\0").decode("ascii")
        assert name not in items and cursor + size <= len(blob)
        items[name] = blob[cursor:cursor + size]
        cursor += (size + 15) & ~15
    raise ValueError("missing payload terminator")


def inventory(volume):
    result = {}
    for path, _, oid, _ in apfs.walk(volume, apfs.ROOT_DIR_INO_NUM):
        inode = volume.inode(oid)
        assert inode.is_dir or inode.is_reg or inode.is_link, path
        assert inode.bsd_flags in (0, 0x20) and not inode.protection_class, path
        assert not set(inode.xattrs).difference({
            "com.apple.decmpfs", "com.apple.ResourceFork", "com.apple.fs.symlink",
        }), path
        data = inode.contents() if inode.is_reg or inode.is_link else None
        result[path] = (inode.mode, inode.owner, inode.group, data)
    return result


def install_firmware(nodes, directory, accept, required):
    manifest = json.loads((directory / 'SHA256SUMS.json').read_text(encoding='ascii'))
    if not isinstance(manifest, dict) or not required <= manifest.keys():
        raise ValueError(f'Incomplete Xiaomi 15 firmware manifest in {directory}')
    for name, expected_sha in manifest.items():
        if not accept.fullmatch(name):
            raise ValueError(f'Unexpected firmware filename: {name}')
        image_path = f'/fw/{name}'
        data = (directory / name).read_bytes()
        if not data or sha256(data).hexdigest() != expected_sha:
            raise ValueError(f'Firmware checksum mismatch: {name}')
        if image_path in nodes:
            raise ValueError(f'The base payload already carries {image_path}')
        nodes[image_path] = (0o100644, 0, 0, data)
    return len(manifest)


def main():
    items = read_payload(baseline)
    assert set(items) == {"kernel", "ramdisk", "cmdline"}
    arguments = items["cmdline"].rstrip(b"\0").decode("ascii").split()
    assert "loader_return_after=300" in arguments and "ufs=2" in arguments
    assert not any(k.startswith("ufs_write=") for k in arguments)
    arguments = [f"epoch={int(time.time())}" if arg.startswith("epoch=") else arg for arg in arguments]
    if options.ca_tile_shaders:
        arguments.remove("caenv=CA_DISABLE_TILE_SHADERS=1")
    if options.ca_dirty_regions is not None:
        if any(arg.startswith("caenv=CA_DISABLE_DIRTY_REGIONS=") for arg in arguments):
            raise ValueError("The base already decides whether CoreAnimation uses dirty regions")
        arguments.append(f"caenv=CA_DISABLE_DIRTY_REGIONS={1 - options.ca_dirty_regions}")

    with tempfile.TemporaryDirectory(prefix="dada-mesh-register-", dir=output.parent) as tmp:
        work = Path(tmp)
        original_image = work / "original.apfs"
        original_image.write_bytes(items["ramdisk"])
        container = apfs.Container(original_image)
        old_volume, = container.volumes()
        original_nodes = inventory(old_volume)
        root = old_volume.inode(apfs.ROOT_DIR_INO_NUM)
        assert not root.xattrs
        stamp = root.mod_time
        name = old_volume.volname
        container.close()
        rc = original_nodes["/etc/rc"][3]
        assert rc == (b"/redwood/bin/metal_props on RedwoodMetal NativeAdrenoMetalDevice\n"
                      b"exec /sbin/launchd.ios\n")
        assert "/etc/rc.desktop-bench" not in original_nodes

        overlay = work / "overlay"
        overlay.mkdir()
        source = output.parent / "mesh-deb-trial"
        if options.metal_target_trials and not source.is_dir():
            source = output.parent.parent / "mesh-deb-trial"
        if not options.independent_display_replay:
            stage(source, overlay, options.deb_source)
        if options.session_metadata:
            verify_executable(options.session_metadata)
            (overlay / "bin/mesh-deb-register").write_bytes(options.session_metadata.read_bytes())
        nodes = original_nodes.copy()
        mask = set() if options.independent_display_replay else {"mesh-deb-install", "mesh-deb-register"}
        for path in sorted(overlay.rglob("*")):
            image_path = "/" + path.relative_to(overlay).as_posix()
            if path.is_dir():
                nodes.setdefault(image_path, (0o40755, 0, 0, None))
            else:
                mode = 0o100755 if path.name in mask else 0o100644
                owner_mode = nodes.get(image_path, (mode, 0, 0, None))[:3]
                nodes[image_path] = (*owner_mode, path.read_bytes())
        replay_script = "/etc/rc.display-replay" if options.independent_display_replay else "/etc/rc.mesh-deb"
        if options.performance_source:
            donor = read_payload(options.performance_source)
            assert donor["kernel"] == items["kernel"]
            assert "dadascan=1" in donor["cmdline"].rstrip(b"\0").decode("ascii").split()
            assert "fb_hz=120" in arguments and not any(arg.startswith("dadascan=") for arg in arguments)
            arguments.append("dadascan=1")
            arguments[arguments.index("fb_hz=120")] = f"fb_hz={options.refresh_hz}"
            if options.display_replay:
                arguments[arguments.index("loader_return_after=300")] = "loader_return_after=215"
                arguments.append(f"dadascan_async={int(options.display_replay == 'async')}")
            donor_image = work / "performance.apfs"
            donor_image.write_bytes(donor["ramdisk"])
            donor_container = apfs.Container(donor_image)
            try:
                donor_volume, = donor_container.volumes()
                for path, mode in (("/bin/metal_mesh", 0o100755), ("/share/mesh.metallib", 0o100644)):
                    assert path not in nodes
                    inode = donor_volume.inode(donor_volume.lookup(path)[0])
                    assert (inode.mode, inode.owner, inode.group) == (mode, 0, 0)
                    nodes[path] = (inode.mode, inode.owner, inode.group, inode.contents())
            finally:
                donor_container.close()
            mesh_probe = options.resolution_probe or options.heavy_offscreen_probe
            if mesh_probe:
                verify_executable(mesh_probe)
                path = '/bin/metal_mesh'
                nodes[path] = (*nodes[path][:3], mesh_probe.read_bytes())
            if options.gpu_attachment_load_probe:
                verify_executable(options.gpu_attachment_load_probe)
                path = '/bin/metal_mesh'
                nodes[path] = (*nodes[path][:3], options.gpu_attachment_load_probe.read_bytes())
            pause = b"sleep 110\n"
            if options.display_replay:
                delay = 130 if options.independent_display_replay else 25
                pause = b"sleep %d\n" % delay + DESKTOP_REPLAY_BEGIN + DESKTOP_HORIZONTAL
                if options.warm_replay:
                    # Repeat on the same screen before the vertical gestures open other UI.
                    pause += (b"sleep 8\n"
                              b"/redwood/bin/hello_dyn DESKTOP_HORIZONTAL_WARM_BEGIN\n" + DESKTOP_HORIZONTAL +
                              b"/redwood/bin/hello_dyn DESKTOP_HORIZONTAL_WARM_END\n")
                pause += DESKTOP_VERTICAL + b"/redwood/bin/hello_dyn DESKTOP_REPLAY_END\n"
                if options.repeat_vertical_replay:
                    pause += (b"sleep 6\n"
                              b"/redwood/bin/hello_dyn DESKTOP_VERTICAL_WARM_BEGIN\n" + DESKTOP_VERTICAL +
                              b"/redwood/bin/hello_dyn DESKTOP_VERTICAL_WARM_END\n")
            seconds = options.offscreen_seconds or (20 if options.display_replay else 25)
            checks = (
                b"/redwood/bin/hello_dyn DPU_OFFSCREEN_BEGIN\n"
                b"/redwood/bin/metal_mesh /redwood/share/mesh.metallib 8 %d\n"
                b"/redwood/bin/hello_dyn DPU_OFFSCREEN_END\n"
                b"/redwood/bin/metal_mesh /redwood/share/mesh.metallib --drawable\n"
                b"/redwood/bin/hello_dyn DPU_DRAWABLE_END\n"
            ) % seconds
            if options.heavy_offscreen_probe:
                checks = (b"/redwood/bin/hello_dyn GPU_HEAVY_BEGIN\n"
                          b"/redwood/bin/metal_mesh /redwood/share/mesh.metallib --heavy-offscreen %d\n"
                          b"/redwood/bin/hello_dyn GPU_HEAVY_END\n") % seconds
            if options.resolution_probe:
                checks += (b"/redwood/bin/hello_dyn GPU_1440P_BEGIN\n"
                           b"/redwood/bin/metal_mesh /redwood/share/mesh.metallib 8 12 --1440p\n"
                           b"/redwood/bin/hello_dyn GPU_1440P_END\n")
            if options.display_replay:
                checks += (b"/redwood/bin/cpu_test 1\n" * options.cpu_samples +
                           b"/redwood/bin/hello_dyn CPU_REPLAY_END\n")
            if options.memory_probe:
                path = "/bin/stream-dada"
                verify_executable(options.memory_probe)
                assert path not in nodes
                nodes[path] = (0o100755, 0, 0, options.memory_probe.read_bytes())
                checks += (b"/redwood/bin/hello_dyn STREAM_BEGIN\n"
                           b"/redwood/bin/stream-dada\n"
                           b"/redwood/bin/hello_dyn STREAM_END\n")
            if options.memory_latency:
                path = "/bin/memory-latency"
                verify_executable(options.memory_latency)
                if path in nodes:
                    raise ValueError("Unexpected memory latency probe")
                nodes[path] = (0o100755, 0, 0, options.memory_latency.read_bytes())
            gpu_copy = b''
            if options.gpu_copy_probe:
                if b"GPU_COPY_PASS\x00" not in nodes["/bin/metal_mesh"][3]:
                    raise ValueError("The selected Metal binary does not implement --gpu-copy")
                gpu_copy = (b"/redwood/bin/hello_dyn GPU_COPY_BEGIN\n"
                            b"/redwood/bin/metal_mesh --gpu-copy\n"
                            b"/redwood/bin/hello_dyn GPU_COPY_END\n")
            gpu_compute = b''
            if options.gpu_compute_library:
                if b"GPU_COMPUTE_PASS\x00" not in nodes["/bin/metal_mesh"][3]:
                    raise ValueError("The selected Metal binary does not implement --gpu-compute")
                path = "/share/gpu-mix.metallib"
                library = options.gpu_compute_library.read_bytes()
                if path in nodes or not library.startswith(b"MTLB"):
                    raise ValueError("Unexpected Metal compute library")
                nodes[path] = (0o100644, 0, 0, library)
                gpu_compute = (b"/redwood/bin/hello_dyn GPU_COMPUTE_BEGIN\n"
                               b"/redwood/bin/metal_mesh --gpu-compute /redwood/share/gpu-mix.metallib\n"
                               b"/redwood/bin/hello_dyn GPU_COMPUTE_END\n")
            if options.vulkan_layer_probe:
                path = "/bin/mesh-vulkan"
                verify_executable(options.vulkan_layer_probe)
                if path in nodes:
                    raise ValueError("Unexpected direct Vulkan diagnostic")
                probe = options.vulkan_layer_probe.read_bytes()
                if b"/redwood/share/gpu-mix.spv\0" not in probe:
                    raise ValueError("Direct Vulkan probe needs an absolute compute shader path")
                if options.mesh_wall_profile:
                    metal = nodes['/bin/metal_mesh'][3]
                    if not options.mesh_wall_legacy_metal and b'--mesh-profile\0' not in metal:
                        raise ValueError('Selected Metal probe lacks wall-clock measurements')
                    if VULKAN_MESH_PROFILE[options.mesh_wall_profile] + b'\0' not in probe:
                        raise ValueError('Selected Vulkan probe lacks the requested wall-clock measurements')
                nodes[path] = (0o100755, 0, 0, probe)
                names = ("gpu-mix.spv", "mesh.vert.spv", "mesh.frag.spv") if options.vulkan_shaders else ("gpu-mix.spv",)
                shader_dir = options.vulkan_shaders or (host / "artifacts/android-baseline")
                for name in names:
                    path = f"/share/{name}"
                    binary = (shader_dir / name).read_bytes()
                    if path in nodes or not 20 <= len(binary) <= 65536 or len(binary) % 4 or \
                            not binary.startswith(b"\x03\x02\x23\x07"):
                        raise ValueError(f"Invalid direct Vulkan shader {name}")
                    nodes[path] = (0o100644, 0, 0, binary)
            if options.gpu_probe_only:
                checks = gpu_compute + gpu_copy
            elif options.heavy_offscreen_probe:
                checks += gpu_copy + gpu_compute
            else:
                checks = gpu_compute + gpu_copy + checks
            if options.gpu_attachment_load_probe:
                checks += (b"/redwood/bin/hello_dyn GPU_LOAD_BEGIN\n"
                           b"/redwood/bin/metal_mesh /redwood/share/mesh.metallib --attachment-load\n"
                           b"/redwood/bin/hello_dyn GPU_LOAD_END\n")
            if options.independent_display_replay:
                if options.shader_coverage:
                    checks += SHADER_COVERAGE
                if options.export_shaders:
                    checks += (b"/redwood/bin/hello_dyn SHADER_EXPORT_BEGIN\n"
                               b"/redwood/bin/stateexport\n")
                if options.export_render_trace:
                    checks += (b"sleep 2\n"
                               b"/redwood/bin/save-frame-trace\n"
                               b"/redwood/bin/stateexport\n")
                nodes[replay_script] = (0o100644, 0, 0, pause + checks)
            elif not options.no_offscreen:
                nodes[replay_script] = (*nodes[replay_script][:3], nodes[replay_script][3] + pause + checks)
        if options.boot_seconds is not None:
            arguments = [f"loader_return_after={options.boot_seconds}" if arg.startswith("loader_return_after=") else arg
                         for arg in arguments]
        if options.scanout_kernel:
            kernel = options.scanout_kernel.read_bytes()
            if options.scanout_background_clear:
                kernel = move_clear_off_presenter(kernel)
            if kernel[:12] != items["kernel"][:12] or b"fb_scanout_parallel\0" not in kernel:
                raise ValueError("Expected the arm64e kernel with parallel scanout support")
            items["kernel"] = kernel
            arguments.append(f"fb_scanout_parallel={int(options.parallel_scanout)}")
            if options.scanout_cache_batch is not None:
                if b"fb_scanout_cache_batch\0" not in kernel:
                    raise ValueError("The chosen kernel does not support scanout cache batching")
                arguments.append(f"fb_scanout_cache_batch={options.scanout_cache_batch}")
            if options.scanout_timing_stride is not None:
                if b"fb_scanout_timing_stride\0" not in kernel:
                    raise ValueError("The chosen kernel does not support scanout step timing")
                arguments.append(f"fb_scanout_timing_stride={options.scanout_timing_stride}")
            if options.scanout_workers is not None:
                if b"fb_threads\0" not in kernel:
                    raise ValueError("The selected kernel cannot configure display workers")
                arguments.append(f"fb_threads={options.scanout_workers}")
            if options.vsync_touch_trace:
                if b"fb_vsync_trace\0" not in kernel:
                    raise ValueError("Selected kernel cannot trace touch vsync")
                arguments.append("fb_vsync_trace=1")
            if options.interaction_cpu_trace:
                if b"cputop_interaction\0" not in kernel:
                    raise ValueError("The selected kernel lacks interaction CPU tracing")
                arguments.append("cputop_interaction=1")
            if options.scanout_gpu_timeout_guard is not None:
                if b"fb_hold_on_gpu_timeout\0" not in kernel:
                    raise ValueError("The selected kernel lacks the scanout GPU timeout guard")
                arguments.append(f"fb_hold_on_gpu_timeout={options.scanout_gpu_timeout_guard}")
            if options.scanout_copy_audit_stride:
                if b"fb_copy_audit_stride\0" not in kernel:
                    raise ValueError("The selected kernel lacks scanout copy auditing")
                arguments.append(f"fb_copy_audit_stride={options.scanout_copy_audit_stride}")
            if options.scanout_idle_probe:
                if b"fb_probe_idle_flip\0" not in kernel:
                    raise ValueError("The selected kernel lacks idle flip observations")
                arguments.append("fb_probe_idle_flip=1")
            if options.scanout_latch_stride:
                if b"dadascan_latch_stride\0" not in kernel:
                    raise ValueError("The selected kernel does not have scanout latch sampling")
                arguments.append(f"dadascan_latch_stride={options.scanout_latch_stride}")
            if options.gpu_submit_inline is not None:
                if b"gpu_submit_inline\0" not in kernel:
                    raise ValueError("The selected kernel does not have the inline submit path")
                arguments.append(f"gpu_submit_inline={options.gpu_submit_inline}")
            if options.gpu_completion_page is not None:
                if b"dadagpu_fence_uncached\0" not in kernel:
                    raise ValueError("The selected kernel does not have the GPU completion page")
                arguments.append(f"dadagpu_fence_uncached={options.gpu_completion_page}")
            if options.gpu_wait_precision is not None:
                if b"gpu_wait_precision\0" not in kernel:
                    raise ValueError("The selected kernel does not have precise GPU wait support")
                arguments.append(f"gpu_wait_precision={options.gpu_wait_precision}")
            if options.gpu_defer_release is not None:
                if b'gpu_defer_release\0' not in kernel:
                    raise ValueError('The selected kernel lacks the GPU release option')
                arguments.append(f'gpu_defer_release={options.gpu_defer_release}')
            if options.gpu_compositor_pool is not None:
                if b'gpu_compositor_pool_256\0' not in kernel:
                    raise ValueError('The selected kernel lacks the compositor pool option')
                arguments.append(f'gpu_compositor_pool_256={options.gpu_compositor_pool}')
            if options.gpu_expiry_unlock is not None:
                if b'gpu_kept_expiry_outside_lock\0' not in kernel:
                    raise ValueError('The selected kernel lacks deferred expired buffer release')
                arguments.append(f'gpu_kept_expiry_outside_lock={options.gpu_expiry_unlock}')
            if options.gpu_map_segments is not None:
                if b'gpu_map_segments\0' not in kernel:
                    raise ValueError('The selected kernel lacks physical segment reuse')
                arguments.append(f'gpu_map_segments={options.gpu_map_segments}')
            if options.gpu_kept_age_guard is not None:
                if b'gpu_kept_age_guard\0' not in kernel:
                    raise ValueError('The selected kernel lacks the GPU buffer age guard')
                arguments.append(f'gpu_kept_age_guard={options.gpu_kept_age_guard}')
            if options.gpu_kept_best_fit is not None:
                if b'gpu_kept_best_fit\0' not in kernel:
                    raise ValueError('The selected kernel lacks the best-fit buffer option')
                arguments.append(f'gpu_kept_best_fit={options.gpu_kept_best_fit}')
            if options.gpu_va_reclaim is not None:
                if b'gpu_reclaim_va\0' not in kernel:
                    raise ValueError('The selected kernel lacks the GPU VA recovery option')
                arguments.append(f'gpu_reclaim_va={options.gpu_va_reclaim}')
            if options.gpu_bandwidth_floor is not None:
                if b"dadagpu_bus_floor\0" not in kernel:
                    raise ValueError("The selected kernel does not have a GPU bandwidth floor")
                arguments.append(f"dadagpu_bus_floor={options.gpu_bandwidth_floor}")
        daily_args = []
        if options.dada_audio_firmware:
            if not nodes.get('/lib/RedwoodAudio.driver/RedwoodAudio', (0,))[0] & 0o111:
                raise ValueError('The selected RAM volume lacks the audio HAL')
            daily_args.extend(('adsp=1', 'dadaadsp=1', 'dadagauge=1', 'dadaamp=1',
                               'dadaaudio=2', 'dadamic=3'))
            count = install_firmware(nodes, options.dada_audio_firmware,
                                     re.compile(r'adsp(?:_dtb)?\.(?:mdt|b[0-9]{2})'),
                                     {'adsp.mdt', 'adsp_dtb.mdt'})
            print(f'Dada ADSP: {count} verified files')
        if options.dada_bluetooth_firmware:
            if not nodes.get('/bin/bluetool', (0,))[0] & 0o111:
                raise ValueError('The selected RAM volume lacks the Bluetooth transport helper')
            daily_args.extend((
                'dadawifi=1', 'dadabt=4',
                'dadabt_fake=0x2074,0x207d,0x2031,0x2024,0x204a',
                'exec_env=bluetoothd:BT_HCI_TRANSPORT=H4:POSIX;BT_CHIP=ACI~BT',
                'exec_swap=BlueTool:/redwood/bin/bluetool',
            ))
            count = install_firmware(
                nodes, options.dada_bluetooth_firmware,
                re.compile(r'gng(?:btfw(?:10|20)\.(?:tlv|mbn)|btnv(?:10|20)\.(?:bin|b[0-9a-f]{2}))'),
                {'gngbtfw10.tlv', 'gngbtnv10.bin', 'gngbtfw20.mbn', 'gngbtnv20.bin'},
            )
            print(f'Dada Bluetooth: {count} verified files')
        if options.dada_wifi_firmware:
            required = {
                'amss.bin', 'amss20.bin', 'aux_ucode.elf', 'aux_ucode20.elf',
                'phy_ucode.elf', 'phy_ucode20.elf', 'bd_o3.elf',
                'qdss_trace_config_v2.cfg', 'regdb_xiaomi.bin',
            }
            names = re.compile('|'.join(re.escape(name) for name in sorted(required)))
            count = install_firmware(nodes, options.dada_wifi_firmware, names, required)
            daily_args.append('dadawifi=4')
            if not options.dada_audio_firmware:
                if b'dada_rpmh_without_adsp\n\0' not in items['kernel']:
                    raise ValueError('Wi-Fi alone requires the standalone Xiaomi 15 RPMh initialization')
                daily_args.append('dadaadsp=1')
            print(f'Dada Wi-Fi: {count} verified files')
        if daily_args:
            existing_keys = {arg.split('=', 1)[0] for arg in arguments}
            for arg in daily_args:
                option = arg.split('=', 1)[0]
                if option in existing_keys:
                    raise ValueError(f'The base payload already sets {option}')
                if option.encode() + b'\0' not in items['kernel']:
                    raise ValueError(f'The selected kernel lacks the {option} option')
            arguments.extend(daily_args)
        if options.cpu_governor:
            arguments.append("dadacpu=3")
            if options.work_interval_observation:
                if b"dadacpu_work_interval_trace\0" not in items["kernel"]:
                    raise ValueError("The selected kernel cannot observe work intervals")
                arguments.append("dadacpu_work_interval_trace=1")
            if options.k90_gpu_governor is not None:
                if b"dadagpu_k90\0" not in items["kernel"]:
                    raise ValueError("The selected kernel lacks the K90 demand policy")
                arguments.append(f"dadagpu_k90={options.k90_gpu_governor}")
            if options.cpu_fast_ramp is not None:
                if b"dadacpu_fast_ramp\0" not in items["kernel"]:
                    raise ValueError("The selected kernel lacks the CPU fast ramp option")
                arguments.append(f"dadacpu_fast_ramp={options.cpu_fast_ramp}")
            if options.cpu_touch_wake is not None:
                if b"dadacpu_touch_wake\0" not in items["kernel"]:
                    raise ValueError("The selected kernel lacks CPU touch wake control")
                arguments.append(f"dadacpu_touch_wake={options.cpu_touch_wake}")
                if options.cpu_touch_replay:
                    if b"dadacpu_touch_replay\0" not in items["kernel"]:
                        raise ValueError("The selected kernel lacks synthetic CPU touch wake support")
                    arguments.append("dadacpu_touch_replay=1")
            if options.cpu_touch_boost_ms is not None:
                if b"dadaboost\0" not in items["kernel"]:
                    raise ValueError("The selected kernel lacks the touch boost duration control")
                arguments.append(f"dadaboost={options.cpu_touch_boost_ms}")
            if options.cpu_max_khz is not None:
                if b"dadacpu_khz\0" not in items["kernel"]:
                    raise ValueError("The selected kernel lacks the CPU limit control")
                arguments.append(f"dadacpu_khz={options.cpu_max_khz}")
            for domain, policy in (("cpu", options.cpu_policy), ("gpu", options.gpu_policy)):
                if policy:
                    flag = f"dada{domain}_dynamic"
                    if flag.encode("ascii") + b"\0" not in items["kernel"]:
                        raise ValueError(f"The selected kernel lacks the {domain.upper()} policy control")
                    arguments.append(f"{flag}={int(policy == 'dynamic')}")
        if options.record_start is not None:
            arguments.extend((f"rec_secs={options.record_seconds}", f"rec_start={options.record_start}",
                              f"rec_mb={options.record_megabytes}", f"rec_step={options.record_step}", "rec_ring=1"))
            if options.record_interval_ms:
                if b"rec_interval_ms\0" not in items["kernel"]:
                    raise ValueError("The selected kernel does not support sampled recordings")
                arguments.append(f"rec_interval_ms={options.record_interval_ms}")
        if options.memlat:
            arguments.append("dadamemlat=1")
        if options.dada_ddr_vote is not None:
            kernel = items["kernel"]
            if any(tag not in kernel for tag in (b"dada_rpmh_without_adsp\n\0", b"dadaddr\0", b"dadaadsp\0")):
                raise ValueError("The selected kernel lacks standalone Dada RPMh initialization")
            arguments.extend(("dadaadsp=1", f"dadaddr={options.dada_ddr_vote}"))
        if options.interaction_touch_marker:
            if options.quiet_display:
                arguments[arguments.index("touch_lat=1")] = "touch_lat=0"
                arguments[arguments.index("dadagpu_latency_stride=97")] = "dadagpu_latency_stride=0"
                if options.scanout_latch_stride:
                    arguments.remove(f"dadascan_latch_stride={options.scanout_latch_stride}")
            verify_executable(options.interaction_touch_marker)
            marker = options.interaction_touch_marker.read_bytes()
            path = "/bin/rwtouch-mark"
            if path in nodes or b"RWT_UI name=%s" not in marker:
                raise ValueError("Unexpected interaction binary")
            nodes[path] = (0o100755, 0, 0, marker)
        turnip_changes = []
        if options.turnip_wait_once or options.turnip_no_rw_timing:
            bundle = "/lib/RedwoodMetal.bundle/"
            name = "libvulkan_freedreno.dylib"
            library = bundle + name
            manifest = bundle + "_CodeSignature/CodeResources"
            patched = patch_driver(nodes[library][3], wait_once=options.turnip_wait_once,
                                   backoff=options.turnip_wait_backoff, no_rw_timing=options.turnip_no_rw_timing)
            resources = plistlib.loads(nodes[manifest][3])
            resources["files"][name] = sha1(patched).digest()
            resources["files2"][name]["hash2"] = sha256(patched).digest()
            nodes[library] = (*nodes[library][:3], patched)
            nodes[manifest] = (*nodes[manifest][:3], plistlib.dumps(resources))
            turnip_changes = [library, manifest]
            print("Turnip driver candidate:", sha256(patched).hexdigest())
        if options.sponza:
            component_paths = ("/bin/sponza-metal", "/share/sponza-scene.bin", "/share/sponza.metallib")
            component_limits = (1 << 20, 48 << 20, 1 << 20)
            verify_executable(options.sponza[0])
            if any(path in nodes for path in component_paths):
                raise ValueError("Unexpected existing Sponza components")
            for index, (path, file, limit) in enumerate(zip(component_paths, options.sponza, component_limits)):
                payload = file.read_bytes()
                if not 0 < len(payload) < limit:
                    raise ValueError(f"Unexpected Sponza component size: {file}")
                nodes[path] = (0o100755 if index == 0 else 0o100644, 0, 0, payload)
            slot = next(index for index, arg in enumerate(arguments) if arg.startswith("metal_procs="))
            arguments[slot] += ",sponza-metal"
        if options.export_shaders or options.shader_pack or options.shader_store:
            recorded = read_identity(options.shader_identity)
            actual = {"kernel_sha256": sha256(items["kernel"]).hexdigest()}
            if options.shader_system:
                with options.shader_system.open("rb") as system:
                    actual["system_sha256"] = file_digest(system, 'sha256').hexdigest()
            bundle = "/lib/RedwoodMetal.bundle/"
            for name, field in (("RedwoodMetal", "metal_sha256"), ("libvulkan_freedreno.dylib", "turnip_sha256")):
                actual[field] = sha256(nodes[bundle + name][3]).hexdigest()
            if any(recorded[key] != digest for key, digest in actual.items()):
                raise ValueError("Shader experiment identity differs from the selected kernel or renderer")
            if options.export_shaders and options.shader_system:
                arguments.append(f"dada_shader_build={identity_key(recorded)}")
        if options.export_render_trace:
            path = "/bin/save-frame-trace"
            verify_executable(options.export_render_trace)
            if path in nodes or "/etc/stateexport.list" in nodes or not nodes["/bin/stateexport"][0] & 0o111:
                raise ValueError("Unexpected existing render trace export files")
            renderer = "/lib/RedwoodMetal.bundle/RedwoodMetal"
            engine = nodes[renderer][3]
            if options.renderer_trace_ram:
                from redwood_renderer_trace import enable_renderer_trace
                # Cache input was verified against the pristine renderer above.
                # The pinned diagnostic patch changes reporting and timestamps.
                engine = enable_renderer_trace(engine, journal=options.renderer_pipeline_journal,
                                               runtime_metrics=options.renderer_pipeline_metrics)
                nodes[renderer] = (*nodes[renderer][:3], engine)
            trace_flag_missing = not options.renderer_trace_ram and b"SHENG_DIAG\0" not in engine
            if trace_flag_missing or b"NativeAdrenoMetal.trace/frames.trace\0" not in engine:
                raise ValueError("The loaded Metal runtime has no frame trace")
            exporter = options.export_render_trace.read_bytes()
            if options.renderer_pipeline_descriptors and b'--pipeline-journal-full\0' not in exporter:
                raise ValueError('The trace exporter cannot stage pipeline descriptors')
            nodes[path] = (0o100755, 0, 0, exporter)
            nodes["/etc/stateexport.list"] = (0o100644, 0, 0, RENDER_TRACE_PATH.rsplit(b"/", 1)[0] + b"\n")
            arguments.append(f"gpu_export_mb={MAX_EXPORT_MIB}")
        if options.export_shaders:
            assert nodes["/bin/stateexport"][0] & 0o111
            path = "/etc/stateexport.list"
            assert path not in nodes
            nodes[path] = (0o100644, 0, 0, CACHE_PREFIX.rstrip(b"/") + b"\n")
            arguments.append(f"gpu_export_mb={MAX_EXPORT_MIB}")
        packed = None
        if options.shader_pack:
            packed = validate_pack(options.shader_pack, options.shader_pack.with_suffix(".json"), options.shader_identity)
            if options.inline_renderer_encode:
                marker = b"ngpu/debug/no-encode-thread"
                runtime = nodes["/lib/RedwoodMetal.bundle/RedwoodMetal"][3]
                if b"/private/var/" + marker + b"\0" not in runtime:
                    raise ValueError("The renderer lacks its encoding-thread switch")
                entries = read_files(packed)
                entries[marker] = (0o100600, 501, 501, b"inline\n")
                packed = cache_stream(entries)
        if options.shader_store:
            packed = best_snapshot(options.shader_store, options.shader_identity)
            print("Shader store:", "no matching snapshot; cold boot" if packed is None else sha256(packed).hexdigest())
        if packed is not None:
            path = "/etc/var.pack"
            assert path not in nodes
            nodes[path] = (0o100644, 0, 0, packed)
        assert not any(arg.startswith("ufs_write=") for arg in arguments)
        assert len(" ".join(arguments)) + 1 < 900
        launch = b"exec /sbin/launchd.ios\n"
        kickoff = f"/redwood/sbin/init /redwood{replay_script} &\n".encode("ascii")
        if not options.fast_install:
            nodes["/etc/rc"] = (*nodes["/etc/rc"][:3], rc.replace(launch, kickoff + launch))
            assert nodes["/etc/rc"][3].count(kickoff) == 1
        assert not any(k.startswith("/Applications/MeshPresent.app") for k in nodes)
        expected_changes = [] if options.fast_install else ["/etc/rc"]
        expected_changes.extend(turnip_changes)
        if options.renderer_trace_ram:
            expected_changes.append(renderer)
        if options.export_render_trace and options.independent_display_replay:
            path = "/LaunchDaemons/com.apple.backboardd.plist"
            job = plistlib.loads(nodes[path][3])
            assert job["Label"] == "com.apple.backboardd"
            # The renderer caches getenv() on first access, which may precede
            # the injected library's constructor. Set the flag before exec.
            job.setdefault("EnvironmentVariables", {})["SHENG_DIAG"] = "1"
            nodes[path] = (*nodes[path][:3], plistlib.dumps(job, fmt=plistlib.FMT_BINARY))
            expected_changes.append(path)
        if options.app_frontboard:
            path = "/bin/mesh-launch"
            verify_executable(options.app_frontboard)
            nodes[path] = (*original_nodes[path][:3], options.app_frontboard.read_bytes())
            expected_changes.append(path)
        if options.aquarium_source:
            archive = work / "aquarium.apfs"
            archive.write_bytes(read_payload(options.aquarium_source)["ramdisk"])
            container = apfs.Container(archive)
            try:
                volume, = container.volumes()
                for path, _, oid, _ in apfs.walk(volume, apfs.ROOT_DIR_INO_NUM):
                    if path == "/bin/darkhttpd" or path == "/share/aquarium" or path.startswith("/share/aquarium/"):
                        assert path not in nodes
                        inode = volume.inode(oid)
                        assert inode.is_dir or inode.is_reg
                        nodes[path] = (inode.mode, inode.owner, inode.group, inode.contents() if inode.is_reg else None)
            finally:
                container.close()
            path = "/share/aquarium/aquarium/aquarium.js"
            hook = b"      renderMono();\n"
            js = nodes[path][3]
            assert js.count(hook) == 1
            instrumentation = (Path(__file__).parent / "aquarium_timing.js").read_bytes()
            nodes[path] = (*nodes[path][:3], js.replace(hook, hook + b"      dadaAquariumFrame();\n") + b"\n" + instrumentation)
        if options.seed_coreduet:
            path = "/etc/var.skel"
            template = original_nodes[path][3]
            parent = b"/private/var/mobile/Library"
            assert any(row.startswith(b"d\t") and row.endswith(b"\t" + parent) for row in template.splitlines())
            first = parent + b"/CoreDuet"
            second = first + b"/Knowledge"
            assert not any(row.endswith(b"\t" + target) for row in template.splitlines() for target in (first, second))
            additions = b"".join(b"d\t700\t501\t501\t" + target + b"\n" for target in (first, second))
            nodes[path] = (*nodes[path][:3], template.rstrip(b"\n") + b"\n" + additions)
            expected_changes.append(path)
        if options.skip_unsupported_uwb:
            path = "/LaunchDaemons/com.apple.nearbyd.plist"
            job = plistlib.loads(nodes[path][3])
            assert job["Label"] == "com.apple.nearbyd"
            del nodes[path]
            expected_changes.append(path)
        for binary in mask:
            assert nodes[f"/bin/{binary}"][3] == (overlay / "bin" / binary).read_bytes()
        if not options.independent_display_replay:
            assert nodes["/share/mesh-present.deb"][3] == ((options.deb_source or source) / "mesh-present.deb").read_bytes()
            assert nodes["/etc/rc.mesh-deb"][3].count(b"mesh-deb-register --register\n") == 1
        if options.session_probe or options.session_metadata:
            job = plistlib.loads(original_nodes["/LaunchDaemons/com.redwood.demo.plist"][3])
            assert job["ProgramArguments"] == ["/redwood/sbin/init", "/redwood/etc/rc.jobs"]
            assert job["RunAtLoad"] is True and job["StandardOutPath"] == "/dev/console"
            path = "/etc/rc.jobs"
            assert not any(line.strip() and not line.lstrip().startswith(b"#")
                           for line in original_nodes[path][3].splitlines())
            operation = b"--register-metadata" if options.session_metadata else b"--register"
            script = (
                b"sleep 105\n"
                b"/redwood/bin/hello_dyn MESH_SESSION_BEGIN\n"
                b"/redwood/bin/mesh-deb-register --lookup-error\n"
                b"/redwood/bin/mesh-deb-register %s\n"
                b"sleep 3\n"
                b"/redwood/bin/mesh-deb-register --lookup-error\n"
                b"/redwood/bin/mesh-deb-register --check\n"
                b"/redwood/bin/hello_dyn MESH_SESSION_COMPLETE\n"
            ) % operation
            if options.fast_install:
                install = [line for line in nodes["/etc/rc.mesh-deb"][3].splitlines()
                           if line.startswith(b"/redwood/bin/mesh-deb-install ")
                           and not line.endswith(b"--probe-ramfs")]
                assert len(install) == 1
                script = (b"sleep 25\n"
                          b"/redwood/bin/hello_dyn MESH_SESSION_BEGIN\n" + install[0] + b"\n"
                          b"/redwood/bin/mesh-deb-register --register-when-ready\n"
                          b"/redwood/bin/hello_dyn MESH_SESSION_COMPLETE\n")
                del nodes["/etc/rc.mesh-deb"]
                if options.aquarium_manual:
                    script = script.replace(
                        b"/redwood/bin/mesh-deb-register --register-when-ready\n",
                        b"/redwood/bin/darkhttpd /redwood/share/aquarium --addr 127.0.0.1 --port 8080 --no-listing &\n"
                        b"/redwood/bin/hello_dyn AQUARIUM_MANUAL_READY\n"
                        b"/redwood/bin/mesh-deb-register --register-when-ready\n",
                    )
            if options.dada_audio_check:
                for binary in ('battery_test', 'sound_test', 'record_test'):
                    if not nodes.get(f'/bin/{binary}', (0,))[0] & 0o111:
                        raise ValueError(f'Daily audio check lacks {binary}')
                script += (
                    b"sleep 40\n"
                    b"/redwood/bin/hello_dyn DADA_AUDIO_CHECK_BEGIN\n"
                    b"/redwood/bin/battery_test\n"
                    b"/redwood/bin/sound_test route tone 1 440 660\n"
                    b"/redwood/bin/record_test 2\n"
                    b"/redwood/bin/hello_dyn DADA_AUDIO_CHECK_END\n"
                )
            if options.desktop_then_tap:
                script += (b"/redwood/bin/rwtouch swipe 0.5 0.985 0.5 0.3 250 wait 3\n"
                           b"/redwood/bin/hello_dyn DESKTOP_APP_HOME_BEGIN\n" +
                           DESKTOP_HORIZONTAL + DESKTOP_HORIZONTAL +
                           b"/redwood/bin/hello_dyn DESKTOP_APP_HOME_END\n"
                           b"/redwood/bin/rwtouch tap 0.616 0.261\n"
                           b"/redwood/bin/hello_dyn DESKTOP_APP_TAP_END\n")
            if options.interaction_replay:
                if options.interaction_start_delay:
                    script += f"sleep {options.interaction_start_delay}\n".encode("ascii")
                script += interaction_script(
                    marked_touch=bool(options.interaction_touch_marker),
                    shaders_after_app=options.export_shaders and not options.foreground_hardware_suite,
                    home_first=options.interaction_home_first,
                    repeat_search=options.repeat_search,
                )
            if options.foreground_hardware_suite:
                script += f"sleep {options.foreground_settle_seconds}\n".encode("ascii")
                if options.vulkan_layer_probe:
                    metal_mesh = b""
                    vulkan_mesh = b""
                    if options.vulkan_shaders:
                        metal_mesh = b"/redwood/bin/metal_mesh /redwood/share/mesh.metallib 8 6 --1440p"
                        vulkan_mesh = b"/redwood/bin/mesh-vulkan 8 6 --1440p"
                        if options.mesh_wall_profile:
                            if not options.mesh_wall_legacy_metal:
                                metal_mesh += b" --mesh-profile"
                            vulkan_mesh += b" " + VULKAN_MESH_PROFILE[options.mesh_wall_profile]
                        metal_mesh += b"\n"
                        vulkan_mesh += b"\n"
                    metal_prefix = b"" if options.mesh_wall_geometry_only else gpu_copy + gpu_compute
                    vulkan_prefix = b"" if options.mesh_wall_geometry_only else (
                        b"/redwood/bin/mesh-vulkan --gpu-copy\n"
                        b"/redwood/bin/mesh-vulkan --gpu-compute\n")
                    metal = (b"/redwood/bin/hello_dyn LAYER_METAL_BEGIN\n" + metal_prefix + metal_mesh +
                             b"/redwood/bin/hello_dyn LAYER_METAL_END\n")
                    vulkan = (b"/redwood/bin/hello_dyn LAYER_VULKAN_BEGIN\n" + vulkan_prefix + vulkan_mesh +
                              b"/redwood/bin/hello_dyn LAYER_VULKAN_END\n")
                    first, second = (vulkan, metal) if options.vulkan_first else (metal, vulkan)
                    script += first + b"sleep 8\n" + second
                    if options.mesh_wall_geometry_only:
                        script += gpu_copy + gpu_compute
                else:
                    if options.foreground_1440p:
                        script += b"/redwood/bin/hello_dyn GPU_1440P_BEGIN\n"
                        if options.metal_target_trials:
                            cases = (b"private", b"discard-depth", b"offset")
                            if options.metal_target_trials == "offset-first":
                                cases = cases[::-1]
                            parts = []
                            for n, label in enumerate((b"shared", *cases, b"shared"), 1):
                                parts.append(
                                    b"/redwood/bin/hello_dyn METAL_TARGET_%d_BEGIN\n"
                                    b"/redwood/bin/metal_mesh /redwood/share/mesh.metallib 8 6 --1440p --mesh-target-%s\n"
                                    b"/redwood/bin/hello_dyn METAL_TARGET_%d_END\n" % (n, label, n)
                                )
                            script += b"sleep 4\n".join(parts)
                        else:
                            script += b"/redwood/bin/metal_mesh /redwood/share/mesh.metallib 8 12 --1440p\n"
                        script += b"/redwood/bin/hello_dyn GPU_1440P_END\n"
                    script += gpu_copy + gpu_compute
                script += (b"/redwood/bin/hello_dyn CPU_REPLAY_BEGIN\n" +
                           b"/redwood/bin/cpu_test 1\n" * options.cpu_samples +
                           b"/redwood/bin/hello_dyn CPU_REPLAY_END\n"
                           b"/redwood/bin/hello_dyn STREAM_BEGIN\n"
                           b"/redwood/bin/stream-dada\n"
                           b"/redwood/bin/hello_dyn STREAM_END\n")
                if options.memory_latency:
                    script += b"/redwood/bin/memory-latency\n"
            if options.sponza:
                script += (b"/redwood/bin/hello_dyn SPONZA_BEGIN\n"
                           b"/redwood/bin/sponza-metal /redwood/share/sponza-scene.bin /redwood/share/sponza.metallib\n"
                           b"/redwood/bin/hello_dyn SPONZA_END\n")
            if options.session_delay is not None:
                first, rest = script.split(b"\n", maxsplit=1)
                assert first.startswith(b"sleep ")
                script = f"sleep {options.session_delay}\n".encode("ascii") + rest
            if options.foreground_delay:
                script += f"sleep {options.foreground_delay}\n".encode("ascii")
            if options.app_open:
                script += (b"/redwood/bin/mesh-deb-register --open-verified\n"
                           b"/redwood/bin/hello_dyn MESH_SESSION_OPEN_COMPLETE\n")
            if options.swipe_home:
                script += (b"/redwood/bin/rwtouch swipe 0.5 0.985 0.5 0.3 250 wait 3\n"
                           b"/redwood/bin/hello_dyn MESH_SESSION_HOME_COMPLETE\n")
                if options.tap_home_app:
                    script += (b"/redwood/bin/rwtouch tap 0.616 0.261\n"
                               b"/redwood/bin/hello_dyn MESH_SESSION_TAP_COMPLETE\n")
            if options.app_frontboard:
                if options.swipe_open:
                    script += b"/redwood/bin/rwtouch swipe 0.5 0.985 0.5 0.3 250 wait 3\n"
                if options.aquarium_source:
                    script += (b"/redwood/bin/darkhttpd /redwood/share/aquarium --addr 127.0.0.1 --port 8080 --no-listing &\n"
                               b"sleep 1\n")
                    if options.aquarium_webview:
                        script += (b"/redwood/bin/mesh-launch --deb-audit\n"
                                   b"/redwood/bin/hello_dyn AQUARIUM_VIEW_REQUESTED\n")
                    else:
                        script += (b"/redwood/bin/mesh-launch --aquarium-100\n"
                                   b"/redwood/bin/hello_dyn AQUARIUM_100_REQUEST\n"
                                   b"sleep 55\n"
                                   b"/redwood/bin/mesh-launch --aquarium-500\n"
                                   b"/redwood/bin/hello_dyn AQUARIUM_500_REQUEST\n")
                else:
                    script += (b"/redwood/bin/mesh-launch --deb-audit\n"
                               b"/redwood/bin/hello_dyn MESH_SESSION_OPEN_COMPLETE\n")
            if options.export_shaders:
                if not options.interaction_replay:
                    script += b"sleep 90\n"
                script += (b"/redwood/bin/hello_dyn SHADER_EXPORT_BEGIN\n"
                           b"/redwood/bin/stateexport\n")
            if options.export_render_trace:
                journal_argument = b" --pipeline-journal" if options.renderer_pipeline_journal else b""
                if options.renderer_pipeline_descriptors:
                    journal_argument = b" --pipeline-journal-full"
                script += (b"/redwood/bin/hello_dyn RENDER_TRACE_BEGIN\n"
                           b"/redwood/bin/save-frame-trace" + journal_argument + b"\n"
                           b"/redwood/bin/stateexport\n")
            nodes[path] = (*nodes[path][:3], script)
            expected_changes.append(path)
        differences = sorted(k for k in original_nodes if original_nodes[k] != nodes.get(k))
        assert differences == sorted(expected_changes), differences
        print("Compared to manual base, changed:", differences)
        additions = sorted(set(nodes).difference(original_nodes))
        print(f"New: {len(additions)} entries", additions if len(additions) <= 10 else additions[:10])

        root_node = mkapfs.Node("", root.mode)
        root_node.uid, root_node.gid = root.owner, root.group
        parents = {"": root_node}
        for index, (path, (mode, uid, gid, contents)) in enumerate(nodes.items()):
            parent, name_part = path.rsplit("/", 1)
            node = mkapfs.Node(name_part, mode)
            node.uid, node.gid = uid, gid
            if contents is None:
                parents[path] = node
            elif mode & 0o170000 == 0o120000:
                node.target = contents
            else:
                node.source = str(work / f"data-{index}")
                Path(node.source).write_bytes(contents)
            parents[parent].children[name_part] = node

        ramdisk = work / "manual.apfs"
        with (work / "compression.spool").open("w+b") as spool:
            vol = mkapfs.Volume(0, name, root_node, True, stamp, spool, plain=["fw"])
            image = mkapfs.Container([vol], 256, name)
            image.layout()
            image.write(ramdisk)
        container = apfs.Container(ramdisk)
        actual, = container.volumes()
        assert inventory(actual) == nodes
        for binary in mask:
            readback = work / binary
            readback.write_bytes(actual.inode(actual.lookup(f"/bin/{binary}")[0]).contents())
            verify_executable(readback)
        container.close()

        kernel = work / "kernel"
        kernel.write_bytes(items["kernel"])
        candidate = work / "candidate.bin"
        subprocess.run([sys.executable, str(packer), "-o", str(candidate),
                        f"kernel={kernel}", f"ramdisk={ramdisk}", "--cmdline",
                        " ".join(arguments)], check=True)
        result = read_payload(candidate)
        assert result["kernel"] == items["kernel"]
        assert result["ramdisk"] == ramdisk.read_bytes()
        assert result["cmdline"] == " ".join(arguments).encode("ascii") + b"\0"
        # The verified dada USB loader stages up to 255 MiB. Its co-packaged
        # ADSP and Bluetooth files need one MiB beyond the ordinary trial limit.
        max_mib = 64 if options.dada_audio_firmware and options.dada_bluetooth_firmware else 63
        if packed is not None:
            max_mib += MAX_EXPORT_MIB
        if candidate.stat().st_size >= max_mib * 1024 * 1024:
            raise ValueError(f'Payload of {candidate.stat().st_size} bytes exceeds the {max_mib} MiB trial limit')
        candidate.replace(output)

    digest = sha256(output.read_bytes()).hexdigest()
    print(f"Verified {len(nodes)} APFS entries including modes and ownership, and exact selected kernel")
    print(f"{digest}  {output.name}")


if __name__ == "__main__":
    main()
