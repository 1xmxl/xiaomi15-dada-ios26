# dada (SM8750) Deep Reboot Root-Cause Analysis & Permanent Fix Recipe

Date: 2026-12-27  
Scope: `dada-uefi-release/dada-usb-no-wdt.img` (decompressed `xnuloader.pe` + inner DXE FV `ResetSystemRuntimeDxe`), `xnu-dada-v97i` (`osfmk/arm64/psci_smp.c`, `bsd/dev/redwood_buttons.c`), `v97i-dsu-fixed/dada_torch.c`, `v97i-dsu-fixed/patch_reboot_fastboot.py`, `xnu-dada-v97i-cell-en3f-fix36.macho`, `v97i-dsu-fixed/dada-camera-stock/dada.dtb`, live boot logs.  
Safety: Zero device operations performed. Zero modifications to `cache/` or existing `.apfs`/`.xnup`/`.img` files.

---

## 1. Executive Verdict

1. **`fastboot -s xnuloader oem restart`** fails with `unknown command` because `oem restart` does not exist in `xnuloader.pe`.
2. **`fastboot -s xnuloader reboot-bootloader`** returns `OKAY [0.000s]` and stays in `xnuloader` due to **four stacked defects** across `xnuloader.pe` and `ResetSystemRuntimeDxe` (all binary-verified below):
   - **Defect A (uninitialized `x1..x17` in `ResetCold()`)**: `ResetCold()` (`0x10224`) reserves `0x90` bytes on the stack, writes **only** `Args.Arg0 = 0x84000009` (`PSCI_SYSTEM_RESET`), and calls `ArmCallSmc(&Args)` (`0x10000`), which loads **all 18 registers `x0..x17`** from uninitialized stack garbage before executing `smc #0`. By contrast, XNU's `psci_smp_system_reset()` explicitly zeroes `x1=x2=x3=0`.
   - **Defect B (no CPU parking when XNU is live)**: `xnuloader`'s `reboot` handler (`0xa100879c`) skips `loader_live.stop` and never asks XNU to run `psci_smp_stop_others()` (`PSCI_CPU_OFF` on secondary cores). Compare with XNU's working `slide-to-power-off` (`RB_HALT`) and `kern.redwood_reboot`, both of which park secondary CPUs on the boot core first.
   - **Defect C (silent `ret` + tail-call `br x4`)**: `ArmCallSmc` writes SMC return registers back to `[sp]`, then zeroes `x0..x17` and returns `void`. `ResetCold()` discards `[sp]` and executes `ret` with no error check, no `PS_HOLD` fallback, and no halt loop. `xnuloader` has **already sent `OKAY`** and **tail-calls `br x4` (`0xa1008800`)**, returning silently straight into its USB fastboot command loop. (By contrast, `xnuloader`'s fatal-error call sites at `0xa10027e8` and `0xa1006c60` at least spin with `b .`.)
   - **Defect D (`-bootloader` suffix ignored)**: `xnuloader` compares only **6 bytes** (`cmp x8, #0x6` at `0xa1008714`), so even if `PSCI_SYSTEM_RESET` succeeded, it never writes `PMK8550 SDAM 0x71:0x48` (`bits<1:7> = 0x02`) and would boot HyperOS instead of Android `fastboot`.
3. **What cannot be proven statically without logging `x0` on device**: Static disassembly proves *every* failure-masking path and isolates the two concrete `smc #0` call differences vs XNU (`x1..x17` garbage and unparked CPUs 1–7), but cannot distinguish whether Gunyah/TZ returned `INVALID_PARAMETERS (-3)`, `DENIED (-2)`, or `INTERNAL_FAILURE (-6)` inside `xnuloader` without reading back `Args.Arg0` after `smc #0`.
4. **`fix36` (`xnu-dada-v97i-cell-en3f-fix36.macho`) already has `kern.redwood_reboot` correctly linked and wired**, using the **verified SM8750 PMIC Arbiter v7 owner offset (`cnfg + 4 * ch`)**. One real robustness gap was caught in `hk_spmi_sdam_find()` (see Section 5.3): it stops at the first channel matching `PPID 0x0071` instead of preferring `owner == 0`.

> Correction to `REBOOT_FIX.md`: `ResetSystemRuntimeDxe` has PE `ImageBase = 0x0` and `.text` RVA `0x10000`, so the true virtual addresses are `ArmCallSmc = 0x10000` (`smc #0` at `0x10030`), `ResetCold = 0x10224`, `ResetWarm = 0x10250`, `ResetShutdown = 0x102a8`, `ResetPlatformSpecific = 0x102d4`, `ResetSystem = 0x1052c` (not `0x1000`/`0x1030`/`0x1224`).

---

## 2. Binary Disassembly Proof (`dada-usb-no-wdt.img`)

### 2.1 Image & Firmware Volume Layout
- `dada-usb-no-wdt.img`: `2,240,512 B` (`0x223000`), Android boot header v4, `kernel_size = 2,224,176 B` (`0x21f030`), gzip stream at `0x1000`, appended DTB at `0x1341a7` (`978,521 B` tail).
- Decompressed payload: `3,235,088 B` (`0x315d10`):
  - Outer FV at `0xb0` (`len = 0x300000`), containing SEC (`0x48`, `57,000 B`, **0** `smc`/`hvc` byte patterns) and LZMA section (`0xe000`, `1,189,298 -> 7,618,568 B`).
  - Inner FV contains **44 PE32+ AArch64 DXE modules**. Only **two** DXE modules contain `smc #0`:
    - `ResetSystemRuntimeDxe` (`inner@0x6c82c`, `4,608 B`, 1× `smc #0`)
    - `CapsuleRuntimeDxe` (`inner@0x624fc`, `5,632 B`, 1× `smc #0` inside its own `ArmCallSmc` copy)
  - The 4 unnamed PE32+ modules (`0x5b6090`, `0x60d1dc`, `0x61d61c`, `0x66b454`) contain **0** `smc`/`hvc` byte patterns.
  - `xnuloader.pe` at `0x3000d0` (`89,152 B`, `ImageBase = 0xa1000000`, `.text = 0xa1001000..0xa100f1d4`, `ep = 0xa1002158`): contains 27× `smc #0` and 14× `hvc #0` (all for PSCI `VERSION`/`CPU_OFF`/`FEATURES`/`SET_SUSPEND_MODE`/`CPU_SUSPEND`/`CPU_ON`/`AFFINITY_INFO` and Gunyah WDT `0x86000005..0x86000008`).

### 2.2 `xnuloader.pe` `reboot` / `oem reboot` Handler (`0xa1008708..0xa1008800`)
```asm
a1008708: mov  x8, xzr
a100870c: adrp x9, #0xa1011000
a1008710: add  x9, x9, #0x504        ; "reboot"
a1008714: cmp  x8, #0x6              ; prefix length = 6 ONLY (ignores "-bootloader")
a1008718: b.eq #0xa100879c
...
a1008730: mov  x8, xzr
a1008734: adrp x9, #0xa1011000
a1008738: add  x9, x9, #0xa00        ; "oem reboot"
a100873c: cmp  x8, #0xa              ; prefix length = 10
a1008740: b.eq #0xa100879c
a1008758: ; else: FAIL "unknown command"

a100879c: adrp x0, #0xa1011000
a10087a0: add  x0, x0, #0x608        ; "OKAY"
a10087a4: adrp x1, #0xa1011000
a10087a8: add  x1, x1, #0x4e0        ; ""
a10087ac: bl   #0xa1008814           ; fb_reply("OKAY", "")
a10087b0: adrp x8, #0xa101a000
a10087b4: mov  w0, #0xd40
a10087b8: ldr  x8, [x8, #8]          ; gBS
a10087bc: movk w0, #3, lsl #16       ; 0x30d40 = 200,000 us (200 ms)
a10087c0: ldr  x8, [x8, #0xf8]       ; gBS->Stall
a10087c4: blr  x8
a10087c8: adrp x8, #0xa101a000
a10087d0: ldr  x8, [x8]              ; gST
a10087dc: mov  w0, wzr               ; EfiResetCold = 0
a10087e0: ldr  x8, [x8, #0x58]       ; gST->RuntimeServices
a10087e4: mov  x1, xzr               ; EFI_SUCCESS = 0
a10087e8: mov  x2, xzr               ; DataSize = 0
a10087f0: mov  x3, xzr               ; ResetData = NULL
a10087f4: ldr  x4, [x8, #0x68]       ; gRT->ResetSystem
a10087f8: ldr  x30, [sp, #0x70]
a10087fc: add  sp, sp, #0xc0
a1008800: br   x4                    ; TAIL-CALL: returns straight into USB loop!
```

Verified:
- No instruction in `xnuloader.pe` overwrites `gRT->ResetSystem`. The only non-stack `str ..., [..., #0x68]` is `0xa1001064` (context-save stub saving `cntkctl_el1`).
- The two other `gRT->ResetSystem(0, 0, 0, NULL)` sites (`0xa10027e4`, `0xa1006c5c`) follow `blr x8` with `b .` (infinite spin). Only `0xa1008800` tail-calls and resumes USB command handling.
- `oem hang` (`0xa1007a80 -> 0xa100869c`) sends `OKAY "watchdog test: not petting any more"` and spins at `0xa10086b0: b 0xa10086b0`. Because `dada-usb-no-wdt.img` is built without WDT petting/reset, this is a deliberate hang, not a fastboot reboot.
- `oem stop` (`0xa100761c -> 0xa1007708`) only writes `1` to `[loader_live + 0x48]` and replies `OKAY`. (Do **not** hot-switch `oem stop` → `oem run`.)

### 2.3 `ResetSystemRuntimeDxe` (`inner@0x6c82c`, `.text = 0x10000..0x1075c`)
```asm
; ResetSystem() at 0x1052c:
10548: ldr  x9, [x8, #0x188]         ; mResetNotifyDepth
1054c: add  x9, x9, #1
10550: cmp  x9, #0xa
10554: str  x9, [x8, #0x188]
10558: b.hi #0x10568                 ; skip notify lists if depth > 10
10560: ldrb w8, [x8, #0x158]         ; mEfiAtRuntime
10564: tbz  w8, #0, #0x105a0         ; walk lists at 0x20090, 0x20068, 0x200b8
10568: cmp  w19, #3                  ; EfiResetCold=0, Warm=1, Shutdown=2, Platform=3
1056c: b.hi #0x106cc                 ; return silently if > 3
10574: ; jump table at 0x200c8: [0x00, 0x4b, 0x41, 0x46]
       ;   0 (Cold)     -> 0x1058c -> b 0x10224 (ResetCold)
       ;   1 (Warm)     -> 0x106b8 -> b 0x10250 (ResetWarm)
       ;   2 (Shutdown) -> 0x10690 -> b 0x102a8 (ResetShutdown)
       ;   3 (Platform) -> 0x106a4 -> b 0x102d4 -> b 0x10224 (ResetCold)

; ResetCold() at 0x10224:
1022c: sub  sp, sp, #0x90            ; 18 x 8B ARM_SMC_ARGS struct (UNINITIALIZED!)
10230: mov  w8, #9
10234: mov  x0, sp
10238: movk w8, #0x8400, lsl #16     ; x8 = 0x0000000084000009 (PSCI_SYSTEM_RESET)
1023c: str  x8, [sp]                 ; Args.Arg0 ONLY; Arg1..Arg17 = stack garbage!
10240: bl   #0x10000                 ; ArmCallSmc(&Args)
10244: add  sp, sp, #0x90            ; discards Args.Arg0 return code!
10248: ldp  x29, x30, [sp], #0x10
1024c: ret                           ; silent return to caller!

; ArmCallSmc() at 0x10000:
1000c..1002c: ldp x0..x17, [x30, #0..#0x80]  ; loads ALL 18 regs from stack!
10030:        smc #0
10034..10054: stp x0..x17, [x30, #0..#0x80]
10058..1009c: mov x0..x17, xzr               ; zeroes return regs!
100a4:        ret

; ResetWarm() at 0x10250 (for completeness):
;   Calls PSCI_FEATURES(0x8400000a, 0xc4000012=PSCI_SYSTEM_RESET2) with Arg2..17 uninit.
;   If x0==0 calls PSCI_SYSTEM_RESET2(0xc4000012, 0, ...), else calls ResetCold().
; ResetShutdown() at 0x102a8 (for completeness):
;   Calls PSCI_SYSTEM_OFF(0x84000008) with Arg1..17 uninit; discards return and `ret`.
```

### 2.4 Ruled-Out Hypotheses (Binary-Verified)
- **Hooked/blocking `ResetNotification` callback**: Scanned all 44 extracted DXE PE32+ modules for `gEfiResetNotificationProtocolGuid` (`9da34ae0-...`), `gEfiResetArchProtocolGuid` (`27cfac88-...`), `gEdkiiPlatformSpecificResetFilterProtocolGuid` (`695d7835-...`), and `gEdkiiPlatformSpecificResetHandlerProtocolGuid` (`2df6ba0b-...`). **Zero** modules outside `ResetSystemRuntimeDxe` (and `DxeCore` for `ResetArch`) reference them. All 3 notification lists are empty.
- **Wrong PSCI conduit (`hvc` vs `smc`)**: `dada.dtb` sets `/soc/psci` `method = "smc"`. Live boot logs confirm `smc #0` succeeds (`SYSTEM_OFF feat=0 (ok) SYSTEM_RESET feat=0 (ok)`). Both `ResetSystemRuntimeDxe` and XNU use `smc #0`.
- **`xnuloader` replacing `gRT->ResetSystem`**: No writes to `[gRT + 0x68]` exist in `xnuloader.pe`.
- **Hidden `oem` reboot/reset/fastboot command**: Not present in `xnuloader.pe`.
- **`dada-uefi-release` source in workspace**: **No.** Only the compiled `dada-usb-no-wdt.img` exists under `dada-uefi-release/`.

---

## 3. Side-by-Side Comparison: `xnuloader` vs XNU (`fix6` / `fix36`)

| Property | `xnuloader` `reboot-bootloader` | XNU slide-to-power-off (`RB_HALT`) | XNU `kern.redwood_reboot=1` / `2` |
|---|---|---|---|
| Entry point | `0xa100879c` → `ResetSystem(0,0,0,NULL)` → `ResetCold()` (`0x10224`) | `kern_shutdown.c` → `force_reboot` → `halt_all_cpus(FALSE)` → `psci_smp_power_off_or_reset(FALSE)` | `sysctl_kern_redwood_reboot` (`0xfffffff007853424`) → `psci_smp_power_off_or_reset(TRUE)` |
| Routes to boot CPU first? | No (runs on loader CPU; XNU may be active) | Yes (`cpu_xcall(boot_cpu, psci_smp_power_xcall)`) | Yes (`psci_smp_power_off_or_reset(TRUE)`) |
| Parks secondary CPUs 1–7 (`PSCI_CPU_OFF`)? | **No** | **Yes** (`psci_smp_stop_others()`) | **Yes** (`psci_smp_stop_others()`) |
| Quiesces Adreno GPU? | No | Yes (`redwood_adreno_stop()`) | Yes (`redwood_adreno_stop()`) |
| `smc #0` `x0` | `0x84000009` (`PSCI_SYSTEM_RESET`) | `0x84000008` (`PSCI_SYSTEM_OFF`) | `0x84000009` (`PSCI_SYSTEM_RESET`) |
| `smc #0` `x1..x17` | **`x1..x17` = uninitialized stack garbage** | **`x1=x2=x3=0`** (explicitly zeroed) | **`x1=x2=x3=0`** (`0xfffffff00749f4bc..4c4`) |
| Checks `PSCI_FEATURES` first? | No | Yes (`feat=0 (ok)` logged at boot) | Yes (`feat=0 (ok)` logged at boot) |
| Logs/reports return code? | **No** (discards `[sp]`, tail-calls back to USB loop) | Yes (`psci_smp_system_off: returned ...`) | Yes (`psci_smp_system_reset: returned ...` + returns `EIO`) |
| Writes `PMK8550 SDAM 0x71:0x48`? | **No** (ignores `-bootloader`) | No | `mode=1`: No; `mode=2`: `0x02<<1` (`0x04`), guarded + readback |
| Observed result on `dada` | `OKAY`, stays in `xnuloader` | **Confirmed clean power-off** | Compiled in `fix36`; ready for live `mode=3` → `mode=2` test |

---

## 4. `dada.dtb` & Sibling Repo Verification

### 4.1 Exact `dada.dtb` Properties (`v97i-dsu-fixed/dada-camera-stock/dada.dtb`, `961,588 B`)
- `/soc/psci`: `compatible = "arm,psci-1.0"`, `method = "smc"`
- `/soc/qcom,spmi@c42d000`:
  - `compatible = "qcom,spmi-pmic-arb"`
  - `reg-names = "cnfg", "core", "chnls", "obsrvr", "intr"`
  - `reg = <0x0c42d000 0x4000  0x0c400000 0x3000  0x0c500000 0x400000  0x0c440000 0x80000  0x0c4c0000 0x10000>`
  - `qcom,ee = <0x0>`, `qcom,bus-id = <0x0>`
- `/soc/qcom,spmi@c42d000/qcom,pmk8550@0/sdam@7100/restart@48`: `reg = <0x48 0x1>`, `bits = <0x1 0x7>`, `phandle = <0x673>`
- `/soc/reboot_reason`: `compatible = "qcom,reboot-reason"`, `nvmem-cells = <0x673>`, `nvmem-cell-names = "restart_reason"`
- `/soc/qcom,msm-imem@14680000/restart_reason@65c`: `compatible = "qcom,msm-imem-restart_reason"`, `reg = <0x65c 0x4>` (legacy IMEM cell)
- `/hypervisor/qcom,gh-watchdog`: `compatible = "qcom,gh-watchdog"`, `interrupts = <0x0 0x0 0x4>`
- **Absent (`0` occurrences in both `dada.dtb` and `dada-usb-no-wdt.img`'s appended DTB)**: `ps-hold`, `pshold`, `qcom,pshold`, `qcom,wdt`. There is no direct `PS_HOLD` MMIO node to bypass PSCI.

### 4.2 Sibling Repos Note
Full checkouts of `k90-kernel`, `nx789j-hakios-ios26`, and `pandora-ios` are **not** present on this filesystem (only `hackios-redmi-k90-annibale/hackios-xnu-userland/userland`, `hackios-pkr110-ios26/scripts`, and `xnu-dada-v97i/bsd/dev/annibale_haptic_data.h`). Therefore, `qcom-reboot-reason` values (`0x01`=Recovery, `0x02`=Fastboot in `bits<1:7>`) are taken from `REBOOT_FIX.md`'s existing cross-references and **still require 1 live verification on `dada` ABL**.

---

## 5. Verification of `xnu-dada-v97i-cell-en3f-fix36.macho`

### 5.1 Symbols & Wiring (`nm` + `objdump -d` + strings)
All required symbols are linked into `fix36`:
- `0xfffffff0072052c0 s _sysctl__kern_redwood_reboot`
- `0xfffffff008223810 s ___startup_SYSCTL_entry_sysctl__kern__redwood_reboot`
- `0xfffffff007853424 s _sysctl_kern_redwood_reboot`
- `0xfffffff007853afc s _hk_sdam71_access`
- `0xfffffff007853e8c s _hk_spmi_obs_read1`
- `0xfffffff007853f34 s _hk_spmi_ch_write1`
- `0xfffffff00749f3ac S _psci_smp_system_reset`
- `0xfffffff00749f548 S _psci_smp_power_off_or_reset`
- `0xfffffff0074ecda8 S _redwood_spmi_lock`

Disassembly confirms:
- `sysctl_kern_redwood_reboot`: root-only (`_suser`), modes `0` (noop), `1` (cold reset, zero SPMI writes), `2` (`reason=0x02`, write+readback then reset), `3` (read-only probe, zero writes, never resets), `4` (`reason=0x01`, write+readback then reset). Calls `_redwood_adreno_stop()` → `_psci_smp_power_off_or_reset(1)`. If `PSCI_SYSTEM_RESET` returns, sets status `-5` (`-EIO`) and returns `EIO` (`5`).
- `psci_smp_system_reset`: checks `PSCI_FEATURES(0x84000009)` via `smc #0` (when `psci_smp_hvc == 0`), zeroes `x1=x2=x3=0`, executes `smc #0` with `x0 = 0x84000009`, and logs any return code via `_loader_log_line`.
- `hk_sdam71_access`: maps `core=0x0c400000 (0x3000)`, `cnfg=0x0c42d000 (0x4000)`, `obs=0x0c440000 (0x8000)`, `chnls=0x0c500000 + 0x1000*ch (0x1000)`. Checks `ARB_VERSION >= 0x70000000` (live `dada` is `0x70020000`, `896` channels), scans `core + 0x2000 + 4*ch` for `((map >> 8) & 0xfff) == 0x0071`, reads `owner = *(cnfg + 4*ch) & 7`, writes `(orig & 1) | ((reason & 0x7f) << 1)` only if `do_write && owner == 0`, and verifies observer readback `== target` before returning `0`.
- All 5 log/description strings (`redwood_reboot`, `hakios: reboot-probe:`, `hakios: reboot-sdam:`, `hakios: kern.redwood_reboot=%d -> PSCI_SYSTEM_RESET`, `dada reboot: 1=HyperOS`) are present in the Mach-O binary.

### 5.2 Confirmed: PMIC Arbiter v7 `owner` Offset Is Correct
Cross-checked against live `dada` boot logs and all SPMI drivers in `xnu-dada-v97i`:
- `annibale_haptic_data.h:33`: `#define APID_OWNER(n) (4 * (n))`
- `v97i-dsu-fixed/dada_torch.c:25`: `#define ARB_OWNER(channel) (4UL * (channel))`
- Live `boot-fix36-fix27h-95s.log` (`arbiter 0x70020000`, `896` channels):
  ```
  haptic: channel 577 is haptics function 0xf0, written by system 3
  haptic: channel 648 is haptics function 0xf0, written by system 0
  ```
- **Conclusion**: `cnfg + 4 * ch` in `patch_reboot_fastboot.py` / `fix36` is **exact** for SM8750 PMIC Arbiter v7. (Note: `redwood_buttons.c:118` still carries the older v5 offset `0x700 + 4 * n`, which should not be copied into v7 code.)

### 5.3 Real Robustness Gap Caught in `fix36`'s `hk_spmi_sdam_find()`
Look at the live `haptic:` lines above: **SM8750 PMIC Arbiter v7 can map multiple APIDs to the same PPID under different EEs** (e.g., `ch 577` owned by `EE 3`, `ch 648` owned by `EE 0`).  
- `dada_torch.c:106-117` handles this correctly by continuing the scan until it finds `channel_owned(ch) == true`.
- `fix36`'s `hk_spmi_sdam_find()` (`0xfffffff007853c24..0xfffffff007853cac`) **stops on the first matching `PPID 0x0071`** regardless of `owner`.
- **Impact**: Completely **safe** (if the first match is owned by another EE, `mode=2` refuses to write and returns `EACCES`), but if `sdam@7100` has a lower-numbered non-EE0 channel, `mode=2` will fail with `EACCES` until `hk_spmi_sdam_find()` is updated to prefer `owner == 0`.

---

## 6. Concrete Permanent Fix Recipe

### Step 1 — Immediate (zero rebuild, uses existing `fix36` kernel)
Run inside XNU as root (after booting a known-good `fix36` pair):
```sh
# 1. Read-only probe (zero writes, never resets):
sysctl -w kern.redwood_reboot=3
# Expect in oem log:
#   hakios: reboot-probe: ver=0x70020000 ch=<N> owner=0 sdam71[0x48]=0x.. (RO)

# 2a. If owner=0 -> test direct reboot to Android fastboot (DADA_DEVICE_SERIAL):
sysctl -w kern.redwood_reboot=2

# 2b. Guaranteed fallback (zero SPMI writes -> cold reset to HyperOS, then adb):
sysctl -w kern.redwood_reboot=1
# host: adb -s DADA_DEVICE_SERIAL wait-for-device && adb -s DADA_DEVICE_SERIAL reboot bootloader
```

### Step 2 — Next Kernel Build (`patch_reboot_fastboot.py` hardening)
1. Update `hk_spmi_sdam_find()` to match `dada_torch.c:106-117` — record the first `PPID 0x0071` hit as fallback for `mode=3` reporting, and keep scanning until `owner == 0`.
2. Inside `hk_spmi_ch_write1()` (under `redwood_spmi_lock()`), re-verify `channel_ppid(ch) == 0x0071` and `owner == 0` right before writing, and retry up to 3× on `SPMI_DROPPED (0x08)` just like `dada_torch.c:123-153`.

### Step 3 — Future `xnuloader` Rebuild (when source is available; do NOT patch `dada-usb-no-wdt.img` in place)
1. Replace `starts_with(cmd, "reboot")` (`cmp x8, #6`) with exact commands: `reboot`, `reboot-bootloader`, `oem reboot-bootloader`, `oem fastboot`, `oem poweroff`.
2. For `reboot-bootloader` / `oem fastboot`, write `PMK8550 SDAM 0x71:0x48` (`(orig & 1) | 0x04`, preferring `owner == 0`, with completion + readback verification) **before** replying `OKAY`.
3. If a kernel is live, signal XNU to quiesce and park secondary cores (`PSCI_CPU_OFF`) before invoking `PSCI_SYSTEM_RESET`.
4. Call `smc #0` with `x0 = 0x84000009` and **`x1 = x2 = x3 = 0` explicitly** (do not go through `ResetSystemRuntimeDxe`'s uninitialized-stack `ResetCold()`).
5. If `smc #0` returns, log the exact signed `x0` return code and reply `FAIL <psci_err>` instead of silently resuming the USB loop after `OKAY`.
