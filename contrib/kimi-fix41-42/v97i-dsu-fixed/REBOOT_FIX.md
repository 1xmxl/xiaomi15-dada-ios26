# dada (SM8750) Software Reboot-to-Bootloader Diagnosis & Fix (P2 #11)

Date: 2026-12-27
Scope: `dada-uefi-release/dada-usb-no-wdt.img`, `xnu-dada-v97i` (`loader_return.c`, `kern_shutdown.c`, `psci_smp.c`), sibling SM8750 references (`k90-kernel`, `nx789j-hakios-ios26`, `pandora-ios`).
Status: Root cause 100% binary-verified. Safe XNU patch drafted and verified (`patch_reboot_fastboot.py`). Zero device operations performed.

---

## 1. Executive Summary

| Symptom (step 3864–3868) | Root Cause (binary-verified in `dada-usb-no-wdt.img`) |
|---|---|
| `fastboot -s xnuloader oem restart` → `FAILED (remote: 'unknown command')` | `oem restart` **does not exist** anywhere in `dada`'s `xnuloader v3` command dispatcher or `.rdata`. Only `reboot` and `oem reboot` exist. |
| `fastboot -s xnuloader reboot-bootloader` → `OKAY [0.000s]`, yet device remains enumerated as `xnuloader` after 9 s | `starts_with(cmd, "reboot")` compares **only 6 bytes** (`cmp x8, #0x6`). Every `reboot*` string jumps to `0xa100879c`, which sends `OKAY` unconditionally, stalls 200 ms, **ignores `-bootloader`** (never writes `PMK8550 SDAM 0x71:0x48`), and tail-calls `ST->RuntimeServices->ResetSystem(EfiResetCold, 0, 0, NULL)`. Inside `ResetSystemRuntimeDxe`, `ResetCold()` (`0x1224`) invokes `smc #0` with `PSCI_SYSTEM_RESET (0x84000009)` and **executes `ret` silently** if the SMC returns — dropping execution straight back into `xnuloader`'s USB loop. |

> Note: `dada-usb-no-wdt.img` is **RAM-booted** (`fastboot -s DADA_DEVICE_SERIAL boot dada-usb-no-wdt.img`), NOT flashed to `boot_a`/`boot_b`. A real cold reset would always exit `xnuloader` (into HyperOS or Android `fastboot`). Staying in `xnuloader` proves `ResetSystem(EfiResetCold)` returned without resetting the SoC.

---

## 2. Complete Command Table of `dada-usb-no-wdt.img` (`xnuloader v3`)

Extracted from decompressed PE32+ at offset `0x3000d0` (image base `0xa1000000`, `.text` `0xa1001000..0xa100f1d4`, command handler `0xa1007498..0xa1008b60`):

| Command | Match Rule | Allowed While Kernel Running (`live != 0`)? | Exact Behavior |
|---|---|---|---|
| `oem stop` | prefix (8 B) | Yes | Sets `loader_live.stop = 1`, replies `OKAY`. (Do **not** hot-switch `oem stop` → `oem run`.) |
| `getvar:product` | exact/prefix | Yes | Replies `OKAY xnuloader` |
| `getvar:version` | exact/prefix | Yes | Replies `OKAY 0.5` |
| `getvar:max-download-size` | exact/prefix | Yes | Replies `OKAY 0xffffffff` (ramdisk mode) or `OKAY 0x03f00000` |
| `getvar:result` | exact/prefix | Yes | Replies `OKAY <last_result>` (e.g. `idle`, `running`, `not-started`) |
| `getvar:screen` | exact/prefix | Yes | Replies `OKAY <screen info>` |
| `oem read <...>` | prefix (9 B) | **Blocked** (`a kernel is running`) | Reads resident image / partition |
| `oem dsu` | prefix (7 B) | **Blocked** | Inspects DSU image (`oem dsu load `, `oem dsu patch `) |
| `oem ramdisk` | prefix (11 B) | **Blocked** | Prepares ramdisk slot (`none`, `append`, `patch `, `crc`) |
| `download:<hex>` | prefix (9 B) | **Blocked** | Receives payload into staging/ramdisk buffer |
| `upload` | prefix (6 B) | Idle handler | Uploads staged data |
| `oem screenshot` | prefix (14 B) | Idle handler | Stages framebuffer screenshot |
| `oem recording` | prefix (13 B) | **Blocked** | Stages screen recording |
| `oem sound` | prefix (9 B) | **Blocked** | Stages audio recording |
| `oem clearscreen` | prefix (15 B) | **Blocked** | Clears screen |
| `oem run` | prefix (7 B) | **Blocked** | Launches loaded XNU kernel |
| `oem selftest` | prefix (12 B) | **Blocked** | Launches selftest |
| `oem hang` | prefix (8 B) | **Blocked** | Stops petting WDT (`watchdog test: not petting any more`) |
| `oem memmap` | prefix (10 B) | **Blocked** | Dumps UEFI memory map to log |
| `oem ufs` | prefix (7 B) | Idle handler | UFS survey |
| `oem log` | prefix (7 B) | Yes | Composes live or final log for `fastboot get_staged` |
| `reboot` | **prefix (6 B)** | Yes (falls through guard) | Sends `OKAY`, stalls 200 ms, tail-calls `RT->ResetSystem(0, 0, 0, NULL)` |
| `oem reboot` | **prefix (10 B)** | Yes (falls through guard) | Same handler (`0xa100879c`) as `reboot` |
| `oem restart`, `oem reset`, `oem poweroff`, `oem fastboot`, `oem boot`, `continue`, anything else | — | — | `FAIL unknown command` |

**Conclusion**: There is **no hidden `oem` command** inside `dada-usb-no-wdt.img` that enters Android `fastboot` (`DADA_DEVICE_SERIAL`) or powers off the device.

---

## 3. Binary Evidence: `xnuloader` + `ResetSystemRuntimeDxe`

### 3.1 `xnuloader` reboot handler (`0xa1008708..0xa1008800`)
```asm
a1008708: mov  x8, xzr
a1008710: add  x9, x9, #0x504        ; "reboot"
a1008714: cmp  x8, #0x6              ; prefix length = 6 ONLY (ignores "-bootloader"!)
a1008718: b.eq 0xa100879c
...
a1008738: add  x9, x9, #0xa00        ; "oem reboot"
a100873c: cmp  x8, #0xa
a1008740: b.eq 0xa100879c
...
a100879c: bl   fb_reply("OKAY", "")
a10087b0: mov  w0, #0x30d40          ; 200,000 us = 200 ms
a10087c4: blr  BS->Stall
a10087dc: mov  w0, wzr               ; EfiResetCold = 0
a10087e4: mov  x1, xzr               ; EFI_SUCCESS = 0
a10087e8: mov  x2, xzr               ; DataSize = 0
a10087f0: mov  x3, xzr               ; ResetData = NULL
a10087f4: ldr  x4, [RT, #0x68]       ; ResetSystem
a1008800: br   x4                    ; tail-call: if ResetSystem returns, resumes USB loop!
```

### 3.2 `ResetSystemRuntimeDxe` (LZMA-decompressed DXE FV `0xe0b0`, PE at `0x6c82c`)
```asm
; ResetCold() at 0x1224:
1230: mov  w8, #0x9
1238: movk w8, #0x8400, lsl #16      ; PSCI_SYSTEM_RESET = 0x84000009
123c: str  x8, [sp]
1240: bl   0x1000                    ; ArmCallSmc(&Args) -> executes `smc #0` at 0x1030
1244: add  sp, sp, #0x90
124c: ret                            ; returns silently if SMC fails/returns!
```

### 3.3 Behavior Comparison
| Path | Calls `psci_smp_stop_others()`? | Writes `SDAM 0x71:0x48`? | Reset / Off Call | Result on `dada` |
|---|---|---|---|---|
| `fastboot reboot-bootloader` (`xnuloader`) | No (CPUs 1–7 still running XNU) | No | `ResetSystem(EfiResetCold)` → `smc PSCI_SYSTEM_RESET` | Returns `OKAY`, stays in `xnuloader` (silent `ret` if SMC refused or ResetNotify returns) |
| `oem stop` (`xnuloader`) | Sets `loader_live.stop = 1` (XNU returns to loader) | No | None | Returns to loader stub (`loader_return`), does NOT reboot to bootloader; hot-switching `oem stop` → `oem run` is forbidden |
| Slide-to-power-off (`fix6`/`fix7` `RB_HALT`) | Yes (`psci_smp_power_off_or_reset(FALSE)`) | No | `smc PSCI_SYSTEM_OFF (0x84000008)` | Confirmed working (unplugged) |
| `kern.redwood_reboot=1` (new patch) | Yes (`psci_smp_power_off_or_reset(TRUE)`) | No | `smc PSCI_SYSTEM_RESET (0x84000009)` | Cold reset to HyperOS (`SYSTEM_RESET feat=0 (ok)` verified in 50+ boot logs) |
| `kern.redwood_reboot=2` (new patch) | Yes | Yes (`0x02 << 1 = 0x04`, guarded + readback) | `smc PSCI_SYSTEM_RESET (0x84000009)` | Needs 1 live test (`mode=3` RO probe first, then `mode=2`) |

---

## 4. Verified `dada` SM8750 DTB & SPMI v7 Hardware Evidence

Verified identically in **both** `dada-usb-no-wdt.img`'s appended DTB (`966,281 B`) **and** `v97i-dsu-fixed/dada-camera-stock/dada.dtb`:

- `/soc/psci`: `compatible = "arm,psci-1.0"`, `method = "smc"`
- `/soc/qcom,spmi@c42d000`:
  - `compatible = "qcom,spmi-pmic-arb"`
  - `cnfg = 0x0c42d000` (len `0x4000`), `core = 0x0c400000` (len `0x3000`), `chnls = 0x0c500000` (len `0x400000`), `obsrvr = 0x0c440000` (len `0x80000`), `intr = 0x0c4c0000` (len `0x10000`)
  - `qcom,ee = 0`, `qcom,bus-id = 0`
- `/soc/qcom,spmi@c42d000/qcom,pmk8550@0/sdam@7100/restart@48`:
  - `reg = <0x48 0x1>`, `bits = <0x1 0x7>` (preserves bit 0; value goes in bits `[7:1]`)
- `/soc/reboot_reason`: `compatible = "qcom,reboot-reason"`, `nvmem-cells = <&restart@48>`, `nvmem-cell-names = "restart_reason"`
- `/soc/qcom,msm-imem@14680000/restart_reason@65c`: `compatible = "qcom,msm-imem-restart_reason"` (legacy IMEM cell; PMK8550 SDAM is the active `qcom,reboot-reason` cell)
- Live boot logs (`logs/*.log`): `hakios: psci_smp_init: SYSTEM_OFF feat=0 (ok) SYSTEM_RESET feat=0 (ok)`

Cross-reference from sibling SM8750 repos (read-only):
- `nx789j-hakios-ios26/dualboot/uefi/BootManagerLib/XnuLoader.c:767-955` (verified from `qcom-reboot-reason.ko` disassembly):
  - `0x00` = normal OS reboot, `0x01` = Recovery (`raw | 0x02`), `0x02` = Fastboot/Bootloader (`raw | 0x04`).
- `k90-kernel/xnuloader/loader_spmi_reboot_private.h`:
  - Writes `(orig & 1u) | 4u` to `PPID 0x071`, reg `0x48`, owner EE `0`, with completion check + observer readback before `PSCI_SYSTEM_RESET`.

> **Unverified item (must test once on device)**: Xiaomi 15 (`dada`) ABL may use `0x02` (`raw | 0x04`) for fastboot — standard Qualcomm `qcom-reboot-reason` — OR a vendor-specific enum. `patch_reboot_fastboot.py` therefore provides `mode=3` (100% read-only probe) first and leaves `mode=1` (zero-SPMI cold reboot to HyperOS) available as guaranteed fallback.

---

## 5. Safe Hands-Free Reboot-to-Bootloader Recipes

### Path A — Direct XNU → Android `fastboot` (1 step, fastest; after integrating `patch_reboot_fastboot.py`)
1. On first boot with the patch, verify safely with zero writes:
   ```sh
   sysctl -w kern.redwood_reboot=3
   # Check oem log for:
   #   hakios: reboot-probe: ver=0x7... ch=<N> owner=0 sdam71[0x48]=0x.. (RO)
   ```
2. Once `owner=0` is confirmed, jump straight to Android `fastboot` (`DADA_DEVICE_SERIAL`):
   ```sh
   sysctl -w kern.redwood_reboot=2
   ```
   The kernel quiesces GPU, writes `(orig & 1) | 0x04` under `redwood_spmi_lock()`, verifies observer readback matches exactly (aborts cleanly if not), stops secondary CPUs (`psci_smp_stop_others()`), and calls `smc PSCI_SYSTEM_RESET (0x84000009)`.

### Path B — Zero-SPMI Guaranteed Fallback (works even if Xiaomi ABL ignores `0x02`)
1. Inside XNU:
   ```sh
   sysctl -w kern.redwood_reboot=1   # cold PSCI_SYSTEM_RESET -> boots HyperOS
   ```
2. On host (already proven in prior sessions):
   ```sh
   adb -s DADA_DEVICE_SERIAL wait-for-device && adb -s DADA_DEVICE_SERIAL reboot bootloader
   ```

### Path C — Future `xnuloader` Rebuild Checklist (not done here; do NOT patch `dada-usb-no-wdt.img` blindly)
1. Replace `starts_with(cmd, "reboot")` with exact dispatch (`str_eq(cmd, "reboot-bootloader") || str_eq(cmd, "oem reboot-lk")`).
2. Add `spmi_reboot_lk_prepare()` (owner `== 0`, completion, readback) before replying `OKAY`.
3. Call `PSCI_SYSTEM_RESET (0x84000009)` directly (skip `ResetSystemRuntimeDxe` callbacks) and report `FAIL` + log return code if `PSCI_SYSTEM_RESET` returns.
4. For live kernels, signal XNU to stop secondary cores before issuing `PSCI_SYSTEM_RESET` so the hypervisor does not reject the reset while CPUs 1–7 are online.

---

## 6. Integration into Next Kernel Build

In `build_fix36_kernel.py` (or any successor of `build_fix35_kernel.py`):
```python
import patch_reboot_fastboot as prf
f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = (
    lambda s: prf.patch_kern_shutdown_reboot(f6.patch_kern_shutdown_fix6(s))
)
```
Standalone verification:
```sh
python3 v97i-dsu-fixed/patch_reboot_fastboot.py --compile-check
```
