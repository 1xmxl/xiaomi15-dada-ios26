# Wave B: App Store Backend + Widget Diagnostics + GPS (`dada`, SM8750, iOS 26.6.2 `23G90`)

> No active `fix7`/`fix8` artifacts modified, no `fastboot`/`adb` run, zero SM8850 MMIO/GPIO/RPMh IDs copied, and `bsd/dev/redwood_gps.h` ABI untouched (`73a37796aea0491525f7d88e4e927579b6f66319fa55fd44940db7ac1a1a847c`).

## Compiled & Verified Artifacts

All newly built binaries use `-arch arm64e -isysroot iPhoneOS16.5.sdk -miphoneos-version-min=16.0 -O2 -fno-ptrauth-function-pointer-type-discrimination`, `-install_name /redwood/lib/<name>.dylib` (matching `out/waveA/`), and ad-hoc `codesign -f -s -`.

### Newly compiled in `${DADA_WORKSPACE}/out/waveB/`

| Artifact | Size | SHA-256 | Purpose / Notes |
| --- | --- | --- | --- |
| `libhakios-console.dylib` | 66K | `9955cf5c525641a647d12bebb390ce5c30efdb9f73c6b60d29150033aee96fb3` | Redirects stderr to `/dev/console` for `chronod`, `WeatherWidget`, `CalendarWidget`, `WidgetRenderer_Default` |
| `libhakios-assistantd.dylib` | 83K | `09c025f1a8c0e5f1f987e2af97abf1b6eb879acd942453678ee4b37de878a2de` | Interposes `bootstrap_look_up` / `mach_msg` in `assistantd` to fail fast on `com.apple.fairplayd*` and cap MIG 1200–1299 timeout to 5 s |
| `libhakios-mad.dylib` | 84K | `b4a8e21d1e882ff6dd40004eb97d9df9cf7ec0a033a65ba051d746bd5940e2a8` | Optional: `mobileactivationd` hactivation (`should_hactivate` -> YES, `getActivationState` -> `"Activated"`); uses `-undefined dynamic_lookup` for `MGCopyAnswer` |
| `libhakios-appleaccount.dylib` | 67K | `edda3db401e69e685fafec1a6387950131b6607b453fafa1005d9c7bffca9a6f` | Optional: suppresses stale iCloud CFU modals/notifications in `appleaccountd` |
| `libhakios-followup.dylib` | 89K | `b52369030df7df3064923fb19c017206b0d79bcc92677f5a3dd1ddad1623e368` | Optional: suppresses `"Update Apple Account Settings"` follow-up items & badge |
| `liblocationd-silo.dylib` | 86K | `94ac2aae67261845c5c1530da6bb6ea807423626a83ef099df13cc2848212aa8` | Prevents `locationd` `CLMescalSigner initInSilo:` deadlock on `fairplayd` + broken symlink bundle-path guard |
| `hakios-locsim` | 86K | `192f7b5406e1841ef175d9089ec9b348531f815f32c041f91410198905298437` | Signed with entitlement `com.apple.locationd.simulation=true`; feeds `kern.hakios.gnss_fix` to `CLSimulationManager` |

### Reused from `${DADA_WORKSPACE}/out/waveA/`

| Artifact | Size | SHA-256 | Purpose / Notes |
| --- | --- | --- | --- |
| `libhakios-store.dylib` | 278K | `f38006f9e8d031f00fffcdb0b53cd7b1f7613b43b19753a9c53ac6328ceca6bf` | Reads `/var/hakios-store.conf`; `HAKIOS_NO_FAIRPLAYD=1` refuses `com.apple.fairplayd*` via `bootstrap_look_up3` (`BOOTSTRAP_UNKNOWN_SERVICE`) |
| `libhakios-mescal.dylib` | 89K | `f99dedb0da694b73743b9dd832141c3f03adde3b2fb648263b24631da4388209` | Posts to `http://127.0.0.1:8099/sign` with exponential backoff (`rw_sapd_backoff_bounds_ms`) |
| `libhakios-assistantd.dylib` | 83K | `e9cbd083e249c97c24d372dadec8465bdca894dedc5066b2d24a47678451170d` | Earlier Wave A build (same source; Wave B build above also verified) |

## Config & Diagnostic Files (`patches-waveB/store-gps-widgets/`)

| File | SHA-256 | Purpose |
| --- | --- | --- |
| `hakios-store.conf` | `6e2da9c75e0c92ae69943f83ffa7ad4daa097dc398e8588f9cd5aff3c534f364` | `/private/var/hakios-store.conf` switches (`HAKIOS_STOREFRONT=143465-19,29` CN Simplified; US alternative `143441-1,29`; `HAKIOS_NO_FAIRPLAYD=1`, `HAKIOS_MAKE_TYPES=1`, `HAKIOS_FAKE_MEDIA_TOKEN=1`, `HAKIOS_FORCE_REACHABLE=1`, etc.; omits `HAKIOS_HOST` so `sink_send` stays disabled) |
| `com.apple.system.logging.plist` | `3190b0a64bd5a2888e11746a449557e7a5534fd0778c57c30f0b6b61f4d0fbca` | Binary plist `{'Enable-Private-Data': True}` for `/private/var/preferences/Logging/com.apple.system.logging.plist` |
| `inject.conf.waveB` | `02d7ac6ac351f825d5e8e9947a123a8412d9f95c87b62a114e6fbe76ad367b00` | Isolated `inject.conf` entries — **omits global `libhakios-applecompat.dylib`** so `CommCenter` baseband (`clients=0`) is not regressed |
| `var.skel.waveB` | `57f360f623a518b2ad4e9b4965a25d331f86cdd3924bd1525ff40da5b489ed22` | `var.skel` entries for `hakios-store.conf`, `com.apple.system.logging.plist`, and `CoreDuet/Knowledge` |
| `patch_gps_waveb.py` | `47ba3d9216b399aa41d3741c4b690c8af6974483e90bb93263edc3c3ba6967da` | Dry-run-by-default patcher for `patches-overnight/07-gps/out/redwood_gps.c` (58-line diff emitted to `out/redwood_gps.c.patch`) |
| `out/redwood_gps.c.patch` | `cd114b69f9e704964e8aec21b0e83771730df769853cb419c18916bfa6bca15f` | Adds `gps_encode_reg_events_mhal_req()` fallback (`TLV 0x10="MHAL"`, `0x11=u32(1)`, `0x12=u8(0)`) triggered only after SM8750 MPSS rejects mask-only `0x0021 REG_EVENTS` |

## GPS Verification (`patch_gps_waveb.py`)

- `pandora-ios/drivers/board/mpss.c` (`gnsscap1`) sends `0x0021 REG_EVENTS` with `TLV 0x10="MHAL"`, `TLV 0x11=u32(1)`, `TLV 0x12=u8(0)` because HyperOS's LOC service rejects mask-only `REG_EVENTS` with QMI error 48 (`INVALID_ARG`).
- `dada`'s `redwood_gps.c` currently sends `TLV 0x01` only (`18` bytes) and on rejection retries only with the smaller core 5-event mask (still without the client TLVs).
- `patch_gps_waveb.py` preserves the standard `18`-byte first attempt and only uses the `36`-byte MHAL encoder when `st->reg_events_fallback` becomes `true` after a non-zero `REG_EVENTS_RESP`.
- Verified:
  - `redwood_gps.h` SHA-256 unchanged (`73a37796...847c`)
  - `clang -Wall -Wextra -Werror -O2 -mgeneral-regs-only -c out/redwood_gps.c` — OK (zero warnings, zero FP/NEON)
  - `test_redwood_gps.c -DTEST_PATCHED` — `ALL GPS TESTS PASSED (lun5_touched=0)`
  - MHAL fallback wire test — `[PASS] MHAL fallback wire bytes (18B -> err48 -> 36B MHAL)`

## Integration Notes

- Pair `libhakios-console.dylib` on `chronod WeatherWidget CalendarWidget WidgetRenderer_Default` with `com.apple.system.logging.plist` (and optional boot-arg `exec_env=chronod,WeatherWidget,CalendarWidget,WidgetRenderer_Default:OS_ACTIVITY_DT_MODE=1`) to expose `"等待中"` widget failures on console.
- Stage `libhakios-store.dylib` **without** global `libhakios-applecompat.dylib` first to confirm `com.apple.fairplayd` lookup warnings clear without breaking `CommCenter` or `cloudd`.
- `hakios-locsim` listens on `kern.hakios.gnss_fix` / `kern.hakios.gnss_fixes` (note: `dada`'s `redwood_gnssd` uses `/dev/redwood-gps` instead, so `hakios-locsim` is ready if those sysctls are bridged or for manual `hakios-locsim LAT LON` testing).
