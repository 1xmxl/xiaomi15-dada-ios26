# Wave B: Power/Thermal & Sensors/Auto-Rotation (`dada`, SM8750, iOS 26.6.2 `23G90`)

Static, compile-checked patch package and prebuilt `arm64e` userland binaries. No `cache/` sources or active `fix7`/`fix8` build artifacts were modified, and no `fastboot`/`adb` commands were run.

---

## 1. Compiled Binaries (`${DADA_WORKSPACE}/out/waveB/`)

All compiled with `clang -arch arm64e -isysroot dada-ios26-23G90/tools/iPhoneOS16.5.sdk -miphoneos-version-min=16.0 -fno-ptrauth-function-pointer-type-discrimination -O2 -Wall` and ad-hoc signed via `codesign -f -s -`:

| Binary | Size | SHA-256 | Source | Notes |
| --- | --- | --- | --- | --- |
| `thermald` | 68,400 B | `88c626d7839d7ad11270d60cae2c822f404a878c1155893f29f4e18ef7f02939` | [thermald_dada.c](file://${DADA_WORKSPACE}/patches-waveB/sensors-power/thermald_dada.c) (adapted from `pandora-ios/userland/userland/src/thermald.c`) | Links `libSystem.B.dylib` only. **Adapted for `dada`**: queries `kern.redwood.{thermal_running,thermal_pressure,thermal}` first and falls back to `kern.hakios.*`. Default `kern.redwood.thermal_running=0` avoids 1 Hz dark standby wakeups until opted in. |
| `libhakios-motion.dylib` | 124,864 B | `907259151a2905f394a06f16b16f1e5d5dd3d40ce0658406dda86a66f9dad60d` | `pandora-ios/components/sensors/motion.m` | Links `Foundation`, `CoreMotion`, `CoreLocation`, `CoreFoundation`, `libobjc`, `libSystem.B`. Install name `/hakios/lib/libhakios-motion.dylib`. **Zero errors** (only benign duplicate `-lobjc` linker warning). See §4 for iOS 27 offset note. |
| `libhakios-lowpower.dylib` | 85,184 B | `61dfc7285959d78ed4bf8e895ff975974597af9839166b8940de5172e47b2d7a` | `pandora-ios/components/power/sb_lowpower.c` | Links `libSystem.B.dylib` only. Install name `/hakios/lib/libhakios-lowpower.dylib`. **Kernel caveat**: writes `kern.hakios.low_power`, which `dada`'s `hakios_dada_cpu.c` does not yet expose (logs `errno 2` cleanly until wired). |

> Note: `pandora-ios/components/power/` contains `battery_health.m`, `battery_health_core.h`, `battery_page.m`, and `sb_lowpower.c`; `thermald.c` lives in `pandora-ios/userland/userland/src/thermald.c`.

---

## 2. Power & Thermal Kernel Patch ([patch_power_waveb.py](file://${DADA_WORKSPACE}/patches-waveB/sensors-power/patch_power_waveb.py))

Composes cleanly **on top of `build_fix4_kernel.py`** (`patch_gpu_fix4()` and `patch_cpu_fix4()`) using strict single-match `r1()` assertions. All logic is **pure integer (0 FP/NEON)** and uses **no SM8850 MMIO/GPIO/RPMh IDs**.

### Exported Patch Functions

1. **`patch_gpu_waveb(src)`** (`bsd/dev/hakios_dada_gpu.c`, diff: [hakios_dada_gpu.waveb.patch](file://${DADA_WORKSPACE}/patches-waveB/sensors-power/diffs/hakios_dada_gpu.waveb.patch), 1,429 B):
   - Tracks `gpu_ease_longest_ticks` (max `eff_ticks` in `time_taken()` at 19.2 MHz, lock-free CAS).
   - Exports `uint64_t hakios_dada_gpu_take_longest_us(void)` (atomic exchange to `0`, `ticks * 10 / 192`).
   - Referenced weakly by `hakios_dada_cpu.c` so `gov_ease.h`'s `longest_us` parameter works without introducing a hard link dependency.

2. **`patch_cpu_waveb(src)`** (`bsd/dev/hakios_dada_cpu.c`, diff: [hakios_dada_cpu.waveb.patch](file://${DADA_WORKSPACE}/patches-waveB/sensors-power/diffs/hakios_dada_cpu.waveb.patch), 13,524 B):
   - **`prime_rest.h`** (`prime_rest=0` default; `1` enables):
     - Computes `main_least_busy` across online cluster-0 (Perf) CPUs on full sample windows.
     - Calls `prime_rest_next()` (`PRIME_REST_FULL=90%`, `FULL_LOOKS=2`, `ALL=75%`, `FITS=60%`, `CALM_LOOKS=50` = 1 s).
     - When resting: holds Prime domain (`eff_cap[1] = 0`) at its floor OPP and ORs `pr_resting` into `hakios_cpu_idle_set_quiet_light(quiet_light || pr_resting)`.
     - *Scheduler note*: `dada`'s `hakios_cpu_idle.c` steers low-pri hints away from Prime under `quiet_light`, but does not yet have a hard `sched_set_prime_parked(bool)` override for high-priority threads (unlike `pandora-ios`'s `board/thermal.c`).
   - **`gov_ease.h`** (`gov_ease=0` default; `1` eases while untouched ≥ 3000 ms, `2` always):
     - Disabled during `panel_dark`, `cold_boot_boost`, `compute_burst`, or active touch (`boosted`).
     - CPU: clamps `want_khz` downward only using `ease_cpu_khz(cur_khz, busy_pct, &ease_cpu_full[d])` (`EASE_LOAD=70%`, `EASE_FULL=90%`).
     - GPU: clamps `want` downward only using `ease_gpu_mhz(&ease_gpu_st, gpu_mhz[gpu], window_us, took_us, longest_us, 8333)` (`EASE_LOOKS=8`, `EASE_FRAME_US=6000`).
   - **`thermal_core.h`** (`dadatherm_latch=1` default):
     - Replaces `d96_scan()`'s non-`d96_measure` plausibility test (`-2000..1500`) with `th_tsens_tenths(v)` (`TH_PLAUSIBLE_LOW=-400`, `TH_PLAUSIBLE_HIGH=1500`, `TSENS_VALID=(1u<<21)`).
     - Tracks `th_cpu_step[d]` / `th_gpu_step` via `th_next_step()` and enforces **silent-sensor latch** for *all* CPU domains and GPU: when a domain/controller reads `TH_NONE` / `INT32_MIN`, `cap[d]` / `gpu_cap` cannot increase above its prior value, and `g_stat_therm_silent_holds` increments.
     - (`dada` already had `d96_measure()` 200 ms reuse + `top_sustained / 2` clamp for `d < 2 && therm_split`; this closes the gap for `!therm_split`, `d >= 2`, GPU, and `-199.9..-40.1 C` bogus readings.)
   - **Telemetry**: appends `waveb_diag: pr=%u/%u/%llu ease=%u(c=%llu,g=%llu) th_latch=%u(h=%llu)` right after `fix4`'s `cl5_diag:` line.

### Verification Results ([compile-check-summary.json](file://${DADA_WORKSPACE}/patches-waveB/sensors-power/compile-check-summary.json))

Run with `python3 patch_power_waveb.py --export-diffs --compile-check` against exact XNU `arm64e` clang flags (`-fno-ptrauth-function-pointer-type-discrimination`), disassembled with `xcrun llvm-objdump` (Apple LLVM 21.0.0):

| Object | Size | SHA-256 | Warnings | Errors | FP/NEON Insns |
| --- | --- | --- | --- | --- | --- |
| `hakios_dada_gpu.o` | 822,464 B | `a7b4c9577de10bfb1bf45d3c79b9880521e4783b5ef039ee84ad3055d2d666cf` | 0 | 0 | **0** |
| `hakios_dada_cpu.o` | 346,600 B | `9c9d5fe9f4989ce8cbc9a52c1426748462f5688fb766c0a4cd9210bc600234cb` | 0 | 0 | **0** |

---

## 3. Sensors & Auto-Rotation Gap Analysis (`redwood_sensors.c` vs `pandora-ios`)

`patches-overnight/11-sensors-rotation/redwood_sensors.c` currently implements read-only QRTR (`svc=400`) + FastRPC discovery callbacks, `redwood_sensors_ingest_accel_mg()`, pure-integer orientation hysteresis/debounce (`enum rw_sns_orientation` matching `UIDeviceOrientation` 1:1), and `redwood_sensors_get_status()`.

### Missing in `redwood_sensors.c` to drive `pandora-ios`'s `backboardd` HID feeds & `libhakios-motion.dylib`

| Sysctl | Consumer | Required Format / Semantics | Status in `redwood_sensors.c` |
| --- | --- | --- | --- |
| `hw.sensors.hid` | `hid_orientation.h`, `hid_motion.h`, `hid_gyro.h` | `int` (`1` = kernel tracks sensor for Darwin; `0` = stopped; missing `< 0` = disables thread) | **Missing** (no `SYSCTL_*` registered at all) |
| `hw.sensors.motion` | `hid_motion.h`, `hid_gyro.h` | `int` (`1` = accel samples exported for motion stack) | **Missing** |
| `hw.sensors.gyro` | `hid_gyro.h`, `hid_fusion.h` | `int` (`1` = `hw.sensors.sample` carries 8 fields including `gx gy gz`) | **Missing** |
| `hw.sensors.orientation` | `hid_orientation.h` | `int` (`0` unknown, `1..6` `UIDeviceOrientation`; already matches `g_sns.orient_state.screen_orient`) | **Missing** |
| `hw.sensors.sample` | `hid_motion.h`, `hid_gyro.h`, `hid_fusion.h`, `motion.m` | string `"%u %llu %d %d %d"` (accel only: `number mach_abs_time ax_mg ay_mg az_mg`) or 8 fields adding `"%d %d %d"` (`gx_mrad gy_mrad gz_mrad`) on Darwin axes (`+x` right, `+y` up, `+z` out of screen; flat face up ≈ `0 0 -1000`) | **Missing** (also needs sample counter `number`, `mach_absolute_time()` stamp, and decoded SSC protobuf accel/gyro feed) |
| `hw.sensors.mag` | `hid_hub.h`, `motion.m` | string `"%d %d %d %d [%d %d %d]"` (calibrated `x y z` in milli-µT, `status` `0..3`, optional raw `rx ry rz` for `motion.m` sphere calibration) | **Missing** (optional for rotation) |
| `hw.sensors.lux` / `hw.sensors.light` | `hid_hub.h` | `int` (milli-lux) / `"%lld %lld"` (lux, kelvin in thousandths) | **Missing** (optional ALS / True Tone) |
| `hw.sensors.proximity` / `hw.sensors.pressure` / `hw.sensors.wake_gestures` | `hid_hub.h`, `motion.m` | `int` (`0`/`1`) / `int` (Pa) / `int` (counter) | **Missing** (optional hub sensors) |

### Axis & Gyro Mounting (`sensor_axes_core.h`)
- Once `dada`'s vendor SSC mounting matrix is verified, validate with `sensor_mount_ok()` (signed permutation check).
- Derive gyroscope mounting strictly via `sensor_gyro_mount(&accel, &gyro)`: verifies `determinant == -1` (since Darwin gravity is `-1 g` down vs chip reaction `+1 g` up) and negates signs for rotation rate; use `sensor_gyro_scale(udps_per_count)` (`udps * 355 / (180 * 113 * 1000)` -> milli-rad/s).
- **Do not** copy SM8850 `ssc_sm8850.h` mounting/registry IDs to SM8750 `dada`.

---

## 4. iOS 27 vs iOS 26.6.2 (`23G90`) Compatibility Notes

1. **`motion.m` `find_crash_getter()` (lines 794–801)**:
   - Hardcodes iOS 27 build `24A437` CoreMotion shared-cache offset: `0x1a8438c5cul - 0x1a8404000ul` (`+0x34c5c` from `CMMotionManager` image base).
   - It is **diagnostic-only** (only logs `"is the getter of the 2nd Compass crash"` inside `stub_rest()`/`stub_data()`, never dereferences or patches the address), so it is safe on iOS 26.6.2 `23G90`, though the logged match should be ignored/updated against the `23G90` DSC if debugging Compass.
2. **`motion.m` `gps_altitude()` (line 898)**:
   - Queries `kern.hakios.gnss_fix`; returns `false` harmlessly if absent on `dada` (relative barometric altitude still works once `hw.sensors.pressure` exists).
3. **`motion.m` startup gate (lines 1103–1112)**:
   - Exits cleanly leaving Apple's CoreMotion untouched when `hw.sensors.sample` is absent or `"0"`.
4. **`thermald` & `libhakios-lowpower.dylib`**:
   - `thermald` is already patched in `thermald_dada.c` to read `kern.redwood.thermal*`.
   - `libhakios-lowpower.dylib` targets `kern.hakios.low_power` (not yet in `dada` kernel).
