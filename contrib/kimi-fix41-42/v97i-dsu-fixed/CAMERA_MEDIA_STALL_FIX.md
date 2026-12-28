# `libdada-camera-media.dylib` Audit & `fix36 + audio21-fix30b` Stall Investigation

## Executive Summary

**`libdada-camera-media.dylib` did NOT cause the `fix36 + audio21-fix30b.apfs` Apple-logo stall, bottom-half garbled screen, `GPU 342 MHz` cap, or `ClockPosterExtension hanging on launch`.**

Three independent facts from the logs prove this:

1. **`libdada-camera-media.dylib` never loaded in `boot-fix36-fix30b-stuck.log` (or `boot-fix36-fix30b-95s.log`).**
   - Neither `mediaserverd` nor `cameracaptured` was spawned at all during the boot capture.
   - Raw byte counts in [boot-fix36-fix30b-stuck.log](file://${DADA_WORKSPACE}/logs/boot-fix36-fix30b-stuck.log):
     - `b'mediaserverd'`: `1` (only `init: library insertion:` at line 1668)
     - `b'cameracaptured'`: `2` (only `com.apple.cameracaptured.plist` listing at line 946 and `init: library insertion:` at line 1668)
     - `b'libdada-camera-media'`: `2` (only file listing at line 1203 and `init: library insertion:` at line 1668)
     - `b'media: loaded'`: `0`
     - `b'pwrite call'`: `0`
     - `b'annibale: camera'`: `0`
     - `b'annibale: media:'`: `0`
   - When `cameracaptured` *does* launch on prior builds, `exec_inject_env()` logs `exec: cameracaptured gets DYLD_INSERT_LIBRARIES=...` (e.g., `boot-fix27-fix21-95s.log:4119`, `boot-fix28-fix22-25s.log:5062`, `boot-fix29-fix22-30s.log:5049`, `boot-fix3-morning-50s.log:4650`), and `launchd` logs `requestor = cameracaptured[129..143]` (`boot-fix33-fix25..28b`, `boot-fix34-fix28`).
2. **The actual failure in `boot-fix36-fix30b-stuck.log` was an MDSS/DSI0 collapse (`0x00002a03`) + `panel_dark=1` forcing `GPU 342 MHz`.**
   - [boot-fix36-fix30b-stuck.log](file://${DADA_WORKSPACE}/logs/boot-fix36-fix30b-stuck.log) LF lines **4356–4357**:
     ```
     MiniIOMobileFramebuffer: dcs: write #1 51 01 36 FAILED in 0 us; status 00002a03 fifo 00002a03 timeout 00002a03 int 00002a03 ack 00002a03
     MiniIOMobileFramebuffer: dcs: DSI_EN or CMD_MODE_EN clear: no DCS for the rest of the boot (ctrl 00002a03 status 00002a03 fifo 00002a03 dma 00002a03 trig 00002a03 int 00002a03 timeout 00002a0...
     ```
   - Every DSI0 register read returned the identical unclocked/collapsed bus word `0x00002a03` on the very first `backboardd[18]` brightness write (`req=1`).
   - Line **5599**: `ignored spurious sleep-floor bounce (sub-1-nit 26, wake dbv=35) (last of 45)` — `bl.service_off` was latched dark.
   - Lines **5723, 10081, 10624, 10814**: `panel_dark=1`.
   - Lines **7481–7482, 10100–10101, 10501–10502, 10751–10752**: `dcpu: governor:` forced `GPU 342 MHz` (`dark=1`, `dinh=1`, `gpu=0/0 -> 1/1`), matching `dada_gpu_next_level_v28()` in [hakios_dada_cpu.c](file://${DADA_WORKSPACE}/cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/hakios_dada_cpu.c#L1611) (`if (panel_dark)` locks GPU to minimum frequency).
   - Lines **5443, 10024, 10797**: `T1 mean=129996us`, `T2 mean=115125us`, `T4 S c554/0 d554` (no new frames after `T2`).
   - **Control evidence:** the exact same class of DSI0 bus collapse occurred on **`boot-fix34-fix28-95s.log` lines 9095–9096** (`write #155 ... status 00020003 ... DSI_EN or CMD_MODE_EN clear: no DCS for the rest of the boot`, **without** `libdada-camera-media.dylib`), and **`boot-fix36-fix27h-after.log`** also hit `sub-1-nit` (`pd1=3 sub1=1`).
3. **`ClockPosterExtension hanging on launch` is pre-existing and unrelated.**
   - [boot-fix36-fix30b-stuck.log](file://${DADA_WORKSPACE}/logs/boot-fix36-fix30b-stuck.log) lines **4751, 5867** match the exact same hang seen on 8+ prior boots **without** `libdada-camera-media.dylib`:
     `fix30-fix23`, `fix31-fix24`, `fix32-fix24`, `fix33-fix25`, `fix33-fix26`, `fix33-fix27`, `fix33-fix27g`, `fix33-fix27h` (each has `hang=1`).

---

## APFS Image Comparisons

### `audio21-fix27h.apfs` vs `audio21-fix30b.apfs`
Verified via full APFS inventory diff — **exact 5-file delta**:
- `/etc/inject.conf`: `3935 -> 3950 B` (replaced `/redwood/lib/libredwood-torch26.dylib cameracaptured` with `/redwood/lib/libdada-camera-media.dylib mediaserverd cameracaptured`)
- `/fw/camera-ov32b40-front-mode5.tab`: added (`9,656 B`)
- `/fw/camera-ovx9100-ofilm-mode24.tab`: added (`20,696 B`)
- `/fw/camera-ovx9100-sunny-mode24.tab`: added (`20,696 B`)
- `/lib/libdada-camera-media.dylib`: added (`205,360 B`)

### `audio21-fix29.apfs` vs `audio21-fix30b.apfs`
- `audio21-fix29.apfs` was built on `audio21-fix28b.apfs` by legacy [build_fix29_ramdisk.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/build_fix29_ramdisk.py#L86), which only called `splitlines()` on `/etc/inject.conf` and therefore **failed to drop the `;`-delimited `libredwood-torch26.dylib cameracaptured` entry** (leaving both `libredwood-torch26.dylib` and `libdada-camera-media.dylib` targeting `cameracaptured`, `4003 B`).
- `audio21-fix30b.apfs` was built on `audio21-fix27h.apfs` by [patch_camera_m2_userland_v2.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/patch_camera_m2_userland_v2.py), properly splitting on both `;` and `\n` (`3950 B`) and preserving Clock v6, `page27h`, Codex Widget `rc.jobs`, `InputUI` Jetsam, and `cloudd EnableTransactions`.

---

## Latent Bugs Found in `libdada-camera-media.dylib` Sources

Although `libdada-camera-media.dylib` did not cause the `fix36 + fix30b` DSI0 collapse, line-by-line inspection of the staged K90 sources under `scratch/k90-userland/userland/src/` uncovered **real latent bugs** that *will* hurt performance, risk deadlocks/re-entrancy, or break features once `cameracaptured` / `mediaserverd` actually load it:

| # | File & Lines | Defect | Severity | Fix in `patch_camera_m2_userland_v3.py` |
|---|---|---|---|---|
| 1 | `inject/inject_media.c:100-199` | Unconditional `__DATA,__interpose` on `CVPixelBufferLockBaseAddress`, `CVPixelBufferGetBaseAddress`, `CVPixelBufferGetBaseAddressOfPlane`, `IOSurfaceLock`, `IOSurfaceGetBaseAddress`, `IOSurfaceGetBaseAddressOfPlane`. On Dada `annibale_surface_writes_wait` does **not** exist, so `wait_pending_writes()` calls `dlsym(RTLD_DEFAULT, "annibale_surface_writes_wait")` on **every** lock/base lookup forever, plus `backtrace(pcs, 8)` + `dladdr()` + `write(2)` on the first 32 calls (overhead + re-entrancy risk). | **High** | Guard `lock_interpose[]` behind `#ifdef ANNIBALE_ENABLE_PWRITE_INTERPOSE` (disabled by default; verified `__interpose` section is absent in built dylib). |
| 2 | `inject/inject_media.c:1038-1042` & `patch_camera_m2_userland_v2.py:56` | Injects into **both `mediaserverd` and `cameracaptured`**. On iOS 26 (23G90), CMCapture runs inside `cameracaptured`, not `mediaserverd`. Injecting `mediaserverd` unnecessarily loads `VCPHEVC.videocodec` / `VideoToolbox`, hooks `BWNodeOutput emitSampleBuffer:`, and can race `cameracaptured` on `/dev/dada-camera`. | **High** | Target **`cameracaptured` only** in `/etc/inject.conf` (`3935 -> 3937 B`, only +2 B over `fix27h`) and skip `mediaserverd` in `annibale_media_init()`. |
| 3 | `inject/inject_media.c:1067-1088` & `inject/vcphevc_register.inc:12-16` | Synchronous `dlopen(VCPHEVC.videocodec, RTLD_NOW)`, `dlopen(VideoToolbox, RTLD_NOW)`, and `dlopen(CMCapture, RTLD_LAZY | RTLD_GLOBAL)` + `align_cmcapture_compression_caps()` + `CFPreferencesSynchronize()` inside `__attribute__((constructor))` before `main()`. | **Medium** | Move `register_hevc_encoder()` to a `dispatch_once` lazy call on first `shared_vendor_with_func()` / `shared_vendor()` call; remove eager `dlopen(CMCapture)` from constructor and run `align_cmcapture_compression_caps()` once inside `image_added()` when `BWFigCaptureDeviceVendor` appears. |
| 4 | `services/camera_device_worker.inc:318, 472` | Leftover unrewritten K90 paths leaked into the compiled `fix30b` binary (confirmed via `strings`): `"/annibale/fw/camera-%s.isp"` and `open("/dev/annibale-torch", O_RDONLY)`. | **Medium** | Rewrite to `"/redwood/fw/camera-%s.isp"` and `open("/dev/redwood-torch", O_RDONLY | O_CLOEXEC)`. |
| 5 | `services/camera_device.c:1155-1160`, `services/camera_device_native.inc:29,61`, `inject/inject_media.c:1061` | Missing `O_CLOEXEC` on `/dev/redwood-torch` and `/dev/dada-camera` opens; nested retry loops (`10 x 100 ms` outer around `20 x 25 ms` inner = up to **5.5 s** blocking inside `annibale_camera_device_create()` on `EBUSY`). | **Medium** | Add `O_CLOEXEC` to all opens and cap outer `EBUSY` retry to `2` attempts (max ~1.2 s). |
| 6 | `inject/media_video_caps.inc:34-76, 128-157` | `source_backing_init()` calls `annibale_vt_has_hw_hevc_encoder()` (`dlopen(VideoToolbox)` + `VTCopyVideoEncoderList`) on every `FigCaptureSourceBacking` init with no caching. | **Low** | Cache result once with `dispatch_once`. |
| 7 | `inject/inject_media.c:657-670` | `emit_sample_buffer()` executes 6 `is_node()` `strcmp(object_getClassName(node), ...)` calls on every `BWNodeOutput` emission even when `camera` is false or after `emit_trace_count >= 32`. | **Low** | Guard the `still` node checks + CPU luminance probe behind `if (camera && emit_trace_count < 32)`. |
| 8 | `inject/inject_media.c:244-246` | Stale iOS 16.5 (20F66) `flashlight_code[]` addresses (`0x1a1fb0830..`, `0x1a1eee5c0..`) in Path B (when `/dev/dada-camera` is absent). Safe on `fix36` (Path A active); non-functional on non-M2 kernels. | **Info** | Documented; unchanged (no fake addresses invented). |

---

## Deliverable Built

- [patch_camera_m2_userland_v3.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/patch_camera_m2_userland_v3.py) — standalone v3 patcher applying all fixes (#1–#7) cleanly on top of `audio21-fix27h.apfs`, verifying Clock v6, `page27h`, Codex Widget `rc.jobs`, `InputUI` Jetsam, and `cloudd EnableTransactions`, checking Mach-O arm64e header + strict codesign + absence of `__interpose` / `/dev/annibale-torch` / `/annibale/fw/`, and performing full APFS inventory readback verification.
- Output image: `dada-wave76-baseband/out/statusbar-firmware-wave76/statusbar-telephony-firmware-wave76-net-hap-audio21-fix30c.apfs` (**never** modifies `fix27h`, `fix30b`, `cache/`, or flashes/reboots any device).

## Recommended Next Step (Out of Scope Here)
To address the actual `fix36` stall seen in `boot-fix36-fix30b-stuck.log`, investigate why MDSS/DSI0 returned `0x00002a03` on the first `dcs: write #1` (`MiniFramebufferDCS.inc:221`) — likely a timing/power-domain collapse triggered by boot race or `panel_dark=1` latching `GPU 342 MHz` — separately from `libdada-camera-media.dylib`.
