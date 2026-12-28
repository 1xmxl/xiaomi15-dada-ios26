# Dada (`SM8750`, iOS 26.6.2 `23G90`) App Layout / Aspect-Ratio Investigation

> Scope: investigation & ready-to-apply surgical patches only. Active build outputs (`kernel-stage-cell-en3f-fix7.xnup`, `audio21-fix8.apfs`) were **NOT** modified, and no `fastboot`/`adb` commands were run.

## 1. Visual Evidence (rotated upright)

| Evidence | Clock / Boot | Observed UI |
|---|---|---|
| `fix7-fix8-screen.png` (`1200x2670`) | `11:39`, `5G`, `95%⚡` (`fix7`+`fix8`) | Home screen icons, dock, and status bar are crisp and well-proportioned. User explicitly likes this status bar size (`我喜欢现在的状态栏大小`). |
| `IMG_1738.png` (`MobileNotes`) | `11:40`, `5G`, `95%⚡` (`fix7`+`fix8`) | iOS 26 `OBWelcomeController` modal sheet: gray rounded background peeking behind the camera punch-hole is **expected** page-sheet presentation chrome. However, the title (`欢迎使用“备忘录”`) is small (~compact body-like scale), the 3 feature rows are tightly stacked at the top, and there is a large empty vertical gap above the bottom-pinned yellow `继续` button. |
| `IMG_1735.png` (`MobilePhone`) | `10:34`, `5G`, `100%` (earlier boot) | Status bar and bottom tab bar (`通话 / 通讯录 / 拨号键盘 / 🔍`) are crisp and symmetric. Keypad sits vertically centered-high with generous whitespace above `1 2 3` and below the green Call button (expected on tall displays). Slight apparent left/right asymmetry in photo is minor perspective angle + `-2 pt` canvas width delta. |
| `IMG_1736.png` (`TrollStore`) | `10:34`, `5G`, `100%` (earlier boot) | Card margins and bottom tab bar (`Apps / Settings`) are symmetric and properly scaled. Top `Settings` title sits slightly close to the punch-hole because the physical punch-hole reaches lower (`~46.7 pt` bottom edge) than a classic notch without `fb_island` offset. |

## 2. Verified Root Cause Findings (Code + Active Boot Config)

### A. Active framebuffer geometry & `MiniIOMobileFramebuffer.cpp`
Active `kernel-stage-cell-en3f-fix7.xnup` cmdline:
```
fbwidth=1200 fbheight=2670 fb_island=0
```
Confirmed in `logs/boot-fix7-fix8-after.log:114`:
```
MiniIOMobileFramebuffer: display 1200x2670 on a panel of 1200x2670 (4800 bytes per row)
```
In `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/iokit/Kernel/MiniIOMobileFramebuffer.cpp` (with `v97i-dsu-fixed/rebuild_display_kernel.py` + `v97i-dsu-fixed/build_fix4_kernel.py`):

| Property / Selector | Current Value (`1200x2670`) | `iPhone18,1` / `V53OS` Native | Note |
|---|---|---|---|
| Logical canvas (`fWidth x fHeight`) | `1200 x 2670` (`400 x 890 pt @3x`) | `1206 x 2622` (`402 x 874 pt @3x`) | `-2 pt` narrower, `+16 pt` taller (`+48 px` height, `-6 px` width). |
| Aspect ratio (`w / h`) | `0.4494` (`PreciseAspectRatio = 29454`) | `0.4600` (`30147`) | `-2.3%` narrower/taller ratio. |
| `kFBMethodGetDisplaySize` (sel 8) | `1200, 2670` | `1206, 2622` | Exact match to `fWidth/fHeight`. |
| `kFBMethodGetDotPitch` (sel 28) | **`460` ppi** | `460` ppi | Already fixed by `build_fix4_kernel.py:129-134` (`fix4f`). Without it, `458 * 1200 / 1125 = 488 ppi`. |
| `kFBMethodGetDisplayArea` (sel 29) | **Unimplemented (returns 0s)** | Physical size | Enum declared at line 77; missing from `switch (selector)`. |
| `DisplayAttributes.ProductAttributes` | **Empty `OSDictionary`** | Physical dimensions | Line 782/864 in `publishModes()`. |
| `fDadaStatusBarLayout` | `false` | `true` (only for `1206x2622`) | Zero-copy `scanout()` works in **both** modes after `build_fix4_kernel.py:117-121` removed `&& !fDadaStatusBarLayout`. |
| `fb_island` | `0` | Dynamic Island (`14..50.7 pt`) | Physical punch-hole sits around bottom edge `140 px ≈ 46.7 pt` (`MiniFramebufferIsland.h:100`). |
| DT `/chosen/display-scale`, `/product/artwork-scale-factor` | Left at loader default (`3`) | `3` | `MiniIOMobileFramebuffer.cpp:942-957` only writes these when `gFBScale != 0 && gFBScale != 3`. |

### B. Userspace dylibs (verified inside `audio21-fix8.apfs`)
- **`libredwood26.dylib`** (`xiaomi15-dada-ios26/base-dada/userland/userland/src/inject26.c`): No `MobileGestalt`, `UIScreen`, `safeAreaInsets`, or layout hooks at all. Only minor constant mismatch: `EDGE_SIDE = 16.0/402`, `EDGE_TOP = 16.0/874`, `EDGE_BOTTOM = 34.0/874` (lines 134–136).
- **`libredwood26_settings.dylib`** (`/s`): No screen/MG/layout hooks.
- **`libdada-statusbar-clock.dylib`** (`v97i-dsu-fixed/dada_statusbar_clock.c`):
  - Only injected into **`SpringBoard`** (never into `MobileNotes`, `MobilePhone`, or `TrollStore`).
  - Both `layout_aperture` (line 89) and `pin_status_items` (line 170) guard on `width >= 401 && width <= 403`.
  - **At `fbwidth=1200` (`400.0 pt`), those layout offsets are completely inactive** (confirmed in `boot-fix7-fix8-after.log`: zero `D126`/`D127`/`D134` lines). This is why the user's `1200x2670` status bar looks native and clean.

### C. `pandora-ios` reference
- `pandora-ios/darwin/userland/mg_extra.c`: Shows how `pandora-ios` aligns MobileGestalt by updating only `CacheExtra["oPeik/9e8lQWMszEjbPzng"]["ArtworkDeviceSubType"]` (e.g. `2622` / `2868`) and `DeviceSupportsDynamicIsland` (`YlEtTtHlNesRBMal1CqRaA`) inside `com.apple.MobileGestalt.plist`, preserving the rest of the artwork dictionary so `backboardd` does not abort.
- `pandora-ios/components/statusbar/inject_statusbar.c`: Shifts `leadingCenteringOffset` for top-left punch-holes and substitutes `Split828` / 3x icon sizes for `fbscale=2`. Not needed for Dada's already-crisp 3x status bar.
- `pandora-ios/drivers/iokit/MiniIOMobileFramebuffer.cpp:966-1005`: Also leaves `kFBMethodGetDisplayArea` unimplemented and `ProductAttributes` empty; reads `/chosen/display-size` and `/chosen/display-scale`.

### D. Why `IMG_1738` (Notes) specifically looks cramped with a large bottom gap
1. **Confirmed contributor**: `1200x2670` (`400x890 pt`) is **not** a known Apple display class (`main-screen-height=2670` is `+16 pt` taller than `2622`, `width=1200` is `-2 pt` narrower than `1206`). Top-pinned welcome stacks (`OBWelcomeController` header + 3 feature rows) sit at the top while the yellow `继续` button pins to the bottom safe area — adding extra vertical slack above the button.
2. **Unconfirmed / must measure on-device before blind-patching**: The unusually **small title (`欢迎使用“备忘录”`) and zero spacing between bullet rows** in `IMG_1738` is characteristic of either:
   - `OnBoardingKit` (`OBWelcomeController`) falling into a compact/unknown-screen-height layout path (or wrong `safeAreaInsets` / `ArtworkDeviceSubType` mismatch), OR
   - unexpected `UIContentSizeCategory` / `UIFont` metrics reported to `MobileNotes`.
   `boot-fix7-fix8-after.log` does not print `MGCopyAnswer` or `OBWelcomeController` metrics, so this directory ships a zero-risk read-only probe (`libdada-layout-probe.dylib`) to confirm exact values in one boot.

## 3. Option A vs Option B

| Criterion | **Option A: Keep `fbwidth=1200 fbheight=2670` + DT/IOMFB/MG probe & alignment** | **Option B: Switch cmdline to `fbwidth=1206 fbheight=2622` (exact `iPhone18,1` ratio)** |
|---|---|---|
| Status bar size & look | **Preserves exact status bar user loves** (`400 pt`, zero `D126`/`D127`/`D134` shift). | Changes logical width `400 -> 402 pt`, **re-enabling `dada_statusbar_clock.c` `D126`/`D127`/`D134` shifts** (`left=-27 pt, right=+13 pt, lift=-8 pt`) in SpringBoard unless that dylib is disabled! |
| Full panel utilization | Uses all `1200x2670` physical pixels (0 black borders). | Centered unscaled by `hakios_dada_scanout_present_slot()` (`cx=3, dy=24, rows=2622`): **crops 3 px left/right** and leaves **24 px black bars top/bottom**. |
| `iPhone18,1` / `V53` layout match | Still non-Apple `400x890 pt` canvas; relies on `ArtworkDeviceSubType` / `GetDisplayArea` / `main-screen-class` matching cleanly. | Exact native `1206x2622` (`402x874 pt`, `ArtworkDeviceSubType=2622`) — eliminates unknown-screen-class layout fallbacks in `OnBoardingKit`, `UIKit`, and third-party apps. |
| Risk / Effort | Low risk, incremental (run probe first, then apply `patch_fb_layout.py` / targeted MG fix if needed). | Immediate 1-line cmdline test via `set_option_b_1206x2622.py` (writes a **new** `.xnup`, leaves `fix7.xnup` untouched), but clips 3 px horizontally and adds 24 px top/bottom letterbox. |
| Recommendation | **Start here** if keeping full-screen `1200x2670` and current status bar is priority #1. Boot with `libdada-layout-probe.dylib` injected into `MobileNotes MobilePhone TrollStore` to confirm exact `MGCopyAnswer` + `OBWelcomeController` metrics. | Best A/B test to **immediately prove** whether `IMG_1738` cramped text is caused solely by `1200x2670` vs `1206x2622` (note: check SpringBoard status bar shift from `dada_statusbar_clock.c` if comparing). |

## 4. Files in this directory

- `dada_layout_probe.m`: Read-only arm64e diagnostic dylib logging `MGCopyAnswer`, `UIScreen`, `UIWindow.safeAreaInsets`, `preferredContentSizeCategory`, and (in `MobileNotes`) `OBWelcomeController` / label / stack frames & fonts to `/dev/console`.
- `build_layout_probe.sh`: Compiles `out/libdada-layout-probe.dylib` (`arm64e`, iOS 16.5..26.5).
- `patch_fb_layout.py`: Ready-to-apply `MiniIOMobileFramebuffer.cpp` patcher adding `kFBMethodGetDisplayArea` (selector 29, physical display area in 16.16 mm derived from `fWidth/fHeight` and `460 ppi`) + one-shot DeviceTree logging (`display-scale`, `artwork-scale-factor`, `artwork-device-subtype`). **Never touches active build outputs unless explicitly run against a staging copy.**
- `set_option_b_1206x2622.py`: Ready-to-apply Option B helper that copies an existing `.xnup` to a **new** output path with `fbwidth=1206 fbheight=2622` (and prints the `dada_statusbar_clock.c` caveat).
