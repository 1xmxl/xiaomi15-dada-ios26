# Camera M2 Userland v2 Checklist (`patch_camera_m2_userland_v2.py`)

Standalone userland overlay ready to layer on top of `audio21-fix27g.apfs` or `audio21-fix27h.apfs` once the Camera M2 kernel (`fix33b-cam.xnup`) is verified.

- Patcher: [patch_camera_m2_userland_v2.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/patch_camera_m2_userland_v2.py)
- Source staging: [dada_camera_m2_fix35.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/dada_camera_m2_fix35.py)
- Base images verified (dry-run, read-only):
  - `statusbar-telephony-firmware-wave76-net-hap-audio21-fix27g.apfs` (208,322,560 B, 1,082 entries)
  - `statusbar-telephony-firmware-wave76-net-hap-audio21-fix27h.apfs` (208,322,560 B, 1,082 entries)
- Preserved 100% (asserted before & after APFS readback):
  - Clock v6 (`/lib/libdada-clock-still.dylib` contains `v6 native iOS26 clock 10:09:30`)
  - Codex Widget fix (`/etc/rc.jobs` does **not** invoke `/redwood/bin/dada-register-apps`)

## 1. `/etc/inject.conf` Bug Fix & Exact Byte Count

`xiaomi15-dada-ios26/base-dada/userland/userland/src/init.c` (`configure_inject()`, lines 1538–1560) reads `/etc/inject.conf` into `char conf[4096]`, trims trailing `\n`/`' '`, converts `\n` → `;`, and passes `n + 1` bytes (including NUL) to `sysctlbyname("kern.exec_inject", ...)`. Safe ceiling: **≤ 4,095 B**.

Both `audio21-fix27g.apfs` and `audio21-fix27h.apfs` store `/etc/inject.conf` as a **single `;`-delimited line** ending in `\n` (3,935 B). Legacy `build_fix29_ramdisk.py` only called `splitlines()`, missing the embedded legacy entry:

| Version | Size (B) | Limit | Delta vs base | Legacy torch26 removed? |
|---|---:|---:|---:|---|
| Base (`fix27g` / `fix27h`) | **3,935** | 4,095 | — | present |
| Buggy `build_fix29_ramdisk.py` | 4,003 | 4,095 | +68 | **NO** (missed `;`-delimited entry) |
| **Fixed `patch_camera_m2_userland_v2.py`** | **3,950** | 4,095 | **+15** | **YES** (cleanly removed) |

Exact entry diff:
- **Dropped (-54 B incl. `;`)**: `/redwood/lib/libredwood-torch26.dylib cameracaptured`
- **Added (+69 B incl. `;`)**: `/redwood/lib/libdada-camera-media.dylib mediaserverd cameracaptured`
- Output keeps `;`-delimited format with trailing `\n`, asserts zero `libredwood-torch26.dylib` `cameracaptured` matches, exactly one `libdada-camera-media.dylib` entry, no empty `;;`, and `len <= 4095`.

## 2. `OVX9100` `ofilm` vs `sunny` Mode 24 Selection

Both vendor sensor binaries exist in [dada-camera-stock](file://${DADA_WORKSPACE}/v97i-dsu-fixed/dada-camera-stock/) and pass pinned SHA-256 verification:

| Profile | APFS Path | Size | SHA-256 | Source Binary |
|---|---|---:|---|---|
| `wide_ofilm` | `/fw/camera-ovx9100-ofilm-mode24.tab` | 20,696 B | `2ee433360acba6291c97ae0be04a006ae1cb8007c6e9e02e37d742aeb7e46610` | `com.qti.sensormodule.dada_ofilm_ovx9100_wide_i.bin` (2,388,927 B) |
| `wide_sunny` | `/fw/camera-ovx9100-sunny-mode24.tab` | 20,696 B | `3c2a396f298b09361b254c6e0575cb29fab39fb5ebc6ac619d3df68181e2bb16` | `com.qti.sensormodule.dada_sunny_ovx9100_wide_ii.bin` (2,388,943 B) |
| `front_ov32b40` | `/fw/camera-ov32b40-front-mode5.tab` | 9,656 B | `0ba97a8156e0f791e3439a4608efe72fc41f619d569f8febc1d0225b3a60c5b6` | `dada_{ofilm,sunny}_ov32b40_front_*.bin` (byte-identical tables) |

- Difference between `wide_ofilm` and `wide_sunny`: 106 bytes total — 30 bytes in the 32-byte `source_hex` header field (offsets 96–127) and **76 bytes inside the `init` register block** (offsets 296–15,043); `mode`, `on`, `off`, `power_up`, and `power_down` are byte-identical.
- **Kernel side (`annibale_camera_profile.inc`)**: accepts **either** `expected_ofilm` or `expected_sunny` SHA-256 digest for `sensor == 1`.
- **Userland side (`camera_device_native.inc`)**: currently **hardcodes** `CAMERA_BACK_PROFILE` to `/redwood/fw/camera-ovx9100-ofilm-mode24.tab` (no runtime EEPROM/vendor-byte auto-selection yet, although `camera_native_read_eeprom()` is present). Both `.tab` files are installed in `/fw/`, so switching vendors later only requires updating userland logic/selection — not adding files.

## 3. Control Center Flashlight / Torch (`/dev/redwood-torch`) Check

`dada_camera_m2_fix35.py` rewrites `/dev/annibale-torch` → `/dev/redwood-torch` in both `inject_media.c` and `camera_device.c`. After removing `libredwood-torch26.dylib cameracaptured`, torch behavior depends on whether `/dev/dada-camera` is present:

- **Path A — M2 kernel active (`/dev/dada-camera` present, e.g. `fix33b-cam.xnup` + `torch=3`)**: **PRESERVED.**
  - `shared_vendor_with_func()` / `shared_vendor()` registers `annibale_camera_device_create()`.
  - `annibale_camera_device_create()` opens `/dev/redwood-torch` (`O_RDWR`) for `cameras[i].sensor == 1` even if `camera_native_open()` fails (`if (fd < 0 && torch_fd < 0) continue;`).
  - `stream_copy_property("TorchLevel")` reads `uint32_t` thousandths and returns `level / 1000.0`; `torch_set()` writes `0..1000` back to `/dev/redwood-torch`.
  - Minor delta vs `libredwood-torch26.dylib`: `camera_device.c` omits `O_CLOEXEC` and a dedicated `torch_io` mutex (acceptable for single-daemon `cameracaptured`, worth tightening if needed).
- **Path B — Non-M2 kernel (`/dev/dada-camera` absent, e.g. plain `fix33`)**: **AT RISK on iOS 26.**
  - `shared_vendor()` falls back to `AnnibaleFlashlightVendor`, but `flashlight_code[]` in `inject_media.c` still hardcodes **iOS 16.5 (20F66) unslid caller addresses** (`0x1a1fb0830..0x1a1fb0c5c`, `0x1a1eee5c0..0x1a1eee6e8`).
  - On iOS 26 (23G90), those return addresses will not match `FigFlashlight`, so Control Center torch will fail if this M2 ramdisk is booted on a kernel without `/dev/dada-camera`.
  - **Action**: Always pair this M2 ramdisk with an M2 kernel (`fix33b-cam.xnup`), or update `inject_media.c` to drop/replace the iOS 16.5 `flashlight_code[]` check before testing torch-only fallback on `fix33`.

## 4. Front Camera (`OV32B40` mode 5) Enable Procedure

`cameras[2]` in `camera_device.c` already defines both sensors:
- `sensor == 1`: Back Camera (`OVX9100`, mode 24)
- `sensor == 2`: Front Camera (`OV32B40`, mode 5)

Gating in `dada_camera_m2_fix35.stage_userland_sources(enable_front=...)`:
- **Default (`enable_front=False`)**: injects `if (cameras[i].sensor != 1) { continue; }` inside `annibale_camera_device_create()`, keeping only rear wide active.
- **With `--enable-front`**: omits that filter so `sensor == 2` opens `/fw/camera-ov32b40-front-mode5.tab` (already installed in `/fw/` even when rear-only).

Flip in one flag once rear wide streams cleanly on `fix33b-cam.xnup`:

```sh
# 1) Rear wide only (default, recommended first M2 boot)
python3 v97i-dsu-fixed/patch_camera_m2_userland_v2.py \
  --base dada-wave76-baseband/out/statusbar-firmware-wave76/statusbar-telephony-firmware-wave76-net-hap-audio21-fix27g.apfs \
  --out dada-wave76-baseband/out/statusbar-firmware-wave76/statusbar-telephony-firmware-wave76-net-hap-audio21-fix27g-cam2.apfs

# 2) Enable front OV32B40 once rear wide is verified
python3 v97i-dsu-fixed/patch_camera_m2_userland_v2.py \
  --base dada-wave76-baseband/out/statusbar-firmware-wave76/statusbar-telephony-firmware-wave76-net-hap-audio21-fix27g.apfs \
  --out dada-wave76-baseband/out/statusbar-firmware-wave76/statusbar-telephony-firmware-wave76-net-hap-audio21-fix27g-cam2-front.apfs \
  --enable-front
```

## 5. Verification Results (Local, No Device Touched)

- `py_compile`: PASSED on `patch_camera_m2_userland_v2.py`.
- `--dry-run` on `audio21-fix27g.apfs` (`enable_front=False`): PASSED — `inject.conf 3935 B -> 3950 B`, compiled/signed/verified `libdada-camera-media.dylib` (**205,360 B**, arm64e, `codesign --verify --strict`, `lipo -verify_arch arm64e`, sha256 `a635e199ac84bca1...`).
- `--dry-run --enable-front` on `audio21-fix27h.apfs`: PASSED — `inject.conf 3935 B -> 3950 B`, compiled/signed/verified `libdada-camera-media.dylib` (**205,360 B**, arm64e, sha256 `855211f9d23cfcff...`).
- No existing `.apfs`, `.xnup`, or `cache/` files were modified.
