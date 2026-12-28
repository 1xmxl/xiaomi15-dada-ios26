# Camera Milestone 2 Integration Checklist (`fix35` — Xiaomi 15 `dada`, SM8750)

## 1. M1 Baseline (Verified on Real Silicon in `fix34`)
- Wide `OVX9100`: `chip_id=0x5650 (MATCH 0x5650) 300c=0x46(1) 302a=0x10(1) 0100=0(1)` (`MCLK1 497/1000`, `gpio90`, `gpio6` RST, `gpio127` VANA, `ldob10=1800 mV`, `ldoi1=1200 mV`)
- Front `OV32B40`: `chip_id=0x3242 (MATCH 0x3242) 300a=0x56(1) 302a=0(1) 0100=0(1)` (`MCLK4 480/1000`, `gpio93`, `gpio7` RST, `ldom3=2800 mV`, `ldom5=1800 mV`, **`ldom1=1104 mV`**)
- `dada.dtb` cross-check:
  - `msm_cam_smmu_ife`: SID **`0x1c00`** (`iommus = <0x7c 0x1c00 0x0>`) — matches K90
  - `csiphy3@adaf000`: `ldog3` 1200 mV + `ldof1` 880 mV — matches K90
  - `csiphy4@adb1000`: `ldog3` 1200 mV + `ldoi3` 880 mV — matches K90
  - `cam-sensor0` / `actuator0`: `cam_vaf-supply` = **`ldob2` (3304 mV, `0x00326a40`)** — **NOT** K90 `ldob8` (3104 mV)

## 2. Prepared Patch Builder
- Script: [dada_camera_m2_fix35.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/dada_camera_m2_fix35.py)
- Verified command:
  ```bash
  python3 v97i-dsu-fixed/dada_camera_m2_fix35.py --dry-run
  ```
- Profiles generated & SHA-256 verified from stock `dada-camera-stock/com.qti.sensormodule.*`:
  - `wide_ofilm.tab` (`camera-ovx9100-ofilm-mode24.tab`): **20,696 B**, 2560×1920 RAW10, stride 3200, C-PHY 3-trio, `settle=20`, `vc=1`, `dt=0x2b`, `30.067 fps`, `hts=900`, `vts=2774`, `line_ns=11990` (`init=1229, mode=447, on=13, off=11`)
  - `wide_sunny.tab` (`camera-ovx9100-sunny-mode24.tab`): **20,696 B** (same mode/on/off tables)
  - `front_ov32b40.tab` (`camera-ov32b40-front-mode5.tab`): **9,656 B**, 3264×1836 RAW10, stride 4080 (`7,490,880 B < 8 MiB`), D-PHY 4-lane, `settle=30`, `vc=1`, `dt=0x2b`, `60.0 fps`, `hts=720`, `vts=2662`, `line_ns=6261` (`init=578, mode=202, on=1, off=1`; `ofilm` & `sunny` byte-identical across all 8 modes!)

## 3. All Mismatches Fixed vs Draft `dada_camera_k90.py`
| Item | Old `dada_camera_k90.py` | Fixed `dada_camera_m2_fix35.py` |
|---|---|---|
| `K90_ROOT` | stale `hackios-redmi-k90-annibale` | `scratch/k90-kernel` & `scratch/k90-userland` (env-overridable) |
| Rear wide VAF rail | `ldob8` 3104 mV | **`ldob2` 3304 mV** (on-demand only) |
| Front `OV32B40` | skipped, ID `0x2042`, `ldom1` 1200 mV | enabled probe, ID **`0x3242`**, **`ldom1` 1104 mV**, `MCLK4` (`gpio93`, `0x4070/74/88`), `RST=gpio7`, `QUP2_SE1` (`0x00884000`, `gpio4/5`), `csiphy4` |
| Shared `bobb2` | could be turned off on down | preserved (never disabled on power-down) |
| `annibale_busy` | missing | shimmed in `annibale_rest.h` |
| `annibale_gcc_vote1_update` | missing | shimmed in `annibale_gcc_vote_private.h` (IRQ-masked RMW + DSB) |
| `annibale_rpmh_multimedia` | missing | shimmed in `annibale_rpmh.h` (guarded by `hakios_rpmh_cmd_db_exists`) |
| `annibale_boot_args.h` | missing | copied from `k90-userland/userland/src/` |
| `media_video_caps.inc` + `camera_pool_policy.h` | missing | copied; obsolete `inject_media_mg.inc` dropped |
| `camera_device.c` `OUTPUTS` | patched `6 -> 7` (failed on new K90) | verified already `OUTPUTS 7` |
| `inject_media.c` `kern.annibale.say` | single replace failed (2 occurrences) | both replaced cleanly (`fputs(..., stderr)`) |
| Front DVDD `case 2` value | expected K90 `1200000u` | accepts `1u` from `OV32B40` `POWER_UP` |
| Front `OV32B40` exposure | K90 OV20B Q4 (`<< 4`) | whole lines (`0x0a30=2608` vs `vts=2662`) |
| `bobb2` `case 14` | rejected front (`back && ...`) | allowed for both back and front |

## 4. `fix35` Kernel + `audio21-fix29.apfs` Integration Checklist
1. **Kernel (`build_fix35_kernel.py`, new file — do NOT overwrite `build_fix34_kernel.py`)**:
   - Stage sources via `prepare_kernel_sources(work)` and add `work` to `-I` include path.
   - Replace/compile `annibale_camera.c` into the kernel link list alongside existing `hakios_dada_camera.c` (disable `dadacam_probe=1` M1 thread if M2 `/dev/dada-camera` owns the buses, or keep M1 probe mutually excluded!).
   - Call `hakios_dada_camera_init()` in `bsd_init.c` (only after RPMh/SMMU init).
   - Patch `osfmk/arm64/loader_return.c` via the returned `loader_return_source()` helper so `hakios_dada_camera_quiesce()` runs before HyperOS return.
   - Verify `kernel` binary contains `/dev/dada-camera`, `hakios_dada_camera_quiesce`, `OVX9100`, `OV32B40`, `ldob2`.
   - Keep `cmdline` ≤ 920 B (avoid adding extra camera boot-args unless needed; defaults are `cam_hw=1 cam_pdaf=0 cam_keep_stream=1`).
2. **Ramdisk / Userland (`audio21-fix29.apfs` or successor APFS)**:
   - Compile & sign `libdada-camera-media.dylib` via `build_media_library(work, enable_front=False)` (default rear wide first; pass `--enable-front` once CSIPHY4 is verified).
   - Install into APFS:
     - `/lib/libdada-camera-media.dylib` (`0755`)
     - `/fw/camera-ovx9100-ofilm-mode24.tab` (20,696 B, `0644`)
     - `/fw/camera-ovx9100-sunny-mode24.tab` (20,696 B, `0644`)
     - `/fw/camera-ov32b40-front-mode5.tab` (9,656 B, `0644`)
   - Update `/etc/inject.conf` (same pattern as [build_en3g_ramdisk.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/build_en3g_ramdisk.py#L243-L257)):
     - Ensure `/redwood/lib/libdada-camera-media.dylib mediaserverd cameracaptured` is listed.
     - Remove legacy `/redwood/lib/libredwood-torch26.dylib cameracaptured` if present.
   - **Note**: `audio21-fix29.apfs` was not found in `v97i-dsu-fixed/` or `dada-wave76-baseband/out/statusbar-firmware-wave76/` during this check; supply its exact path when building the `fix35` APFS overlay.

## 5. Remaining Items to Verify on Silicon Before Turning Everything On
1. **Rear Wide `OVX9100` (`sensor=1`, test FIRST)**:
   - `0x3506` register: `OVX9100` mode 24 initializes `0x3506=0xf8`, while K90's `cam_native_apply_exposure_regs()` writes `0xf9`/`0xfb` (from `OVX8000`). Check brightness at ≥ 4× gain and adjust if needed.
   - **VCM Actuator (`actuator0`)**: `ldob2` (3304 mV) is verified, but `OVX9100`'s actuator slave address / init sequence on `dada` was not confirmed to match K90's GT9764V @ `0x0c` (non-fatal if absent; driver continues without AF).
   - **PDAF**: `boot_cam_pdaf=0` by default. `OVX9100` mode 24 `stream[1]` uses **`dt=0x19`** (2560×480), whereas K90 `annibale_camera_pdaf.inc` hardcodes `dt=0x2b`. Update `CAM980_RDI1_PATH_CFG0` before enabling `cam_pdaf=1`.
   - **Sunny vs Ofilm**: `camera_device_native.inc` currently opens `camera-ovx9100-ofilm-mode24.tab`. Confirm which vendor module is populated on this unit or select dynamically via EEPROM/vendor byte.
2. **Front `OV32B40` (`sensor=2`, keep `--enable-front` off until rear wide streams)**:
   - **`cam_phy4_dphy` lane/rate registers**: copied verbatim from K90's `OV20B40` D-PHY v2.3.0 table. `dada`'s `OV32B40` mode 5 runs at `opclk=673.92 MHz`, `settle=30`, `0x4837=0x09`; verify CSIPHY4 HS lock / no RX errors on silicon, or capture the exact `OV32B40` `csiphy4` register dump from HyperOS if HS sync fails.
   - **VTS mismatch**: mode 5 metadata reports `frame_length=2662`, while register table writes `0x380e..0f = 0x0a50` (`2640`). Monitor actual frame rate and adjust `OV20B_M4_FLL_MIN` if needed.
   - **Alternate mode 6**: `1632×918@120` (`vc=1, dt=0x2b, 1,872,720 B, 9,656 B RWCTAB03`) is also single-stream and fits comfortably in the 8 MiB slot if lower bandwidth / easier bring-up is desired.
   - **Analog gain / exposure tuning**: `0x3508/0x3509` limits and black level (`64` assumed) should be verified from live frames.
