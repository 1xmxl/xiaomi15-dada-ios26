# dada (SM8750) `fastboot -s xnuloader oem log` Timeout / USB Wedge Root Cause

Date: 2026-12-27
Scope:
- `dada-uefi-release/dada-usb-no-wdt.img` (`xnuloader v3` PE32+ at gzip-decompressed offset `0x3000d0`, `ImageBase=0xa1000000`, `.text 0xa1001000..0xa100f1d4`)
- DXE FV inside `dada-usb-no-wdt.img` (`LZMA @0xe0e0 -> 0x744008 B`): `UsbDeviceDxe.dll` (`0x425194`, `ImageBase=0x0`), `UsbfnDwc3Dxe.dll` (`0x3d18d0`)
- `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/osfmk/arm64/loader_return.c`, `osfmk/arm64/psci_smp.c`, `bsd/dev/redwood_ufs.c`, `bsd/dev/redwood_adsp.c`
- Live logs (`logs/boot-fix36-fix27h-95s.log`, `logs/boot-fix36-fix27h-after.log`, `logs/boot-fix36-fix30b-95s.log`, `logs/boot-fix33-fix27g-95s.log`, `logs/boot-fix33-fix27h-95s.log`, `codex-port/logs/fix33-27e-start.log`)

Status: Binary-verified root causes in `xnuloader v3` + `UsbDeviceDxe.dll` (NO XNU lock deadlock; NO DWC3 driver clash inside XNU). Zero device operations performed. Zero existing images / `cache/` modified.

> **Sibling-repo note**: Only `hackios-redmi-k90-annibale/hackios-xnu-userland` and `hackios-pkr110-ios26/scripts` exist inside this workspace; `k90-kernel`, `nx789j-hakios-ios26`, and `pandora-ios` kernel/loader trees are **not** present locally on disk.

---

## 1. Executive Summary (Ranked by Probability & Evidence)

| Rank | Root Cause | Where (binary-verified) | Matches Observed Symptoms? |
|---|---|---|---|
| **#1 (HIGH — Permanent Wedge)** | **`usb_wait_ep()` times out at 3.0 s (`live != 0`) WITHOUT calling `UsbDevice->AbortXfer(0x81)`** — `xnuloader` **never** calls `AbortXfer` anywhere (only vtable offsets `+0x10` `Send`, `+0x18` `HandleEvent`, `+0x20` `AllocateTransferBuffer`, `+0x48` `StartEx`). Inside `UsbDeviceDxe`, `IssueXfer()` (`0x1e54..0x1e8c`) permanently keeps `ep->XferState = 2` (`ACTIVE`) and returns `EFI_DEVICE_ERROR` (`0x8000000000000007`, `"Transfer on EP 0x%02x active, not submitting"`) on every subsequent `Send(0x81, ...)`. `xnuloader` silently ignores the error (`tbnz x0, #63, ret`), so host `fastboot` hangs forever (`SIGALRM 142`). | `xnuloader.efi` `0xa1007338..0xa1007358`, `0xa10088a4`, `0xa10096d4`; `UsbDeviceDxe.efi` `0x1e54..0x1e8c` | **Explains `fix36+fix27i` (`SIGALRM 142` ×3 permanently), `fix36+fix27g` (`SIGALRM 142` ×2), AND `fix33+fix26` (`get_staged` without `oem log` wedging USB).** |
| **#2 (HIGH — Silent Lost Command)** | **`usb_wait_ep(0x81)` silently drops `EndpointTransferComplete` events for EP `0x01` (OUT) without clearing `rx_armed` (`[0xa1624020]`)**. If the host sends a command while EP `0x81` is still completing an earlier reply/data packet (or right around `upload`/`OKAY`), `0xa100736c` checks `ep == 0x81`, ignores EP `0x01`, leaves `rx_armed = 1`, and `usb_poll()` (`0xa100eee4`) **never re-arms EP `0x01` OUT** again until a USB bus state change (`msg == 1`). | `xnuloader.efi` `0xa100735c..0xa1007388`, `0xa100eee4..0xa100ef14` | **Explains random per-boot / race-dependent permanent hangs even when XNU is healthy or hung at Apple logo.** |
| **#3 (HIGH — 24 s Transition Trigger)** | **At uptime `t = 24.0 s` (`cmp x8, #0x18`), `xnuloader` on Core 0 unconditionally executes `msr DAIFSet, #0xf` and `msr ICC_IGRPEN1_EL1, xzr` — EVEN when USB is attached AND EVEN if `core0_idle=0`!** It also enables `CNTKCTL_EL1 |= 0xf4` (`EVNTEN=1, EVNTI=15` -> event every 1.7–3.4 ms) and enters a **25× `wfe` loop** (`0xa100d274..0xa100d2e0`, up to **42.7–85.3 ms** between `usb_poll()` calls when quiet) while `DWC3` hardware interrupts are disabled. | `xnuloader.efi` `0xa100c898..0xa100c9b0`, `0xa100d270..0xa100d2e4` | **Directly matches `codex-port/HANDOFF.md`: `"USB 在第一份内核日志的第 24 秒后采集超时"`!** (`fix33-27e-start.log` = 12,099 B pulled before `t=24s`, then timed out!) |
| **#4 (LOW/MEDIUM — `upload` / `get_staged` desync)** | `upload` (`0xa10080f8..0xa1008144`) sends `DATA%08x` and 1 MB chunks; if any chunk fails (`usb_send() < 0`, e.g. 3 s timeout or disconnect), it falls through to `0xa1008494` which tries to send `OKAY` on the wedged EP `0x81`. | `xnuloader.efi` `0xa10080f8..0xa1008144`, `0xa1008494` | **Explains `fix33+fix26` (`get_staged` without `oem log` wedging EP `0x81` if `staged_len` held stale data or host aborted).** |
| **#5 (Ruled Out as Hang Cause; Hardened Anyway)** | `loader_return.c` `loader_log_lock` / `loader_log_ring_at` / `loader_log_len`: Core 0 **never** acquires `loader_log_lock` — it snapshots `{log_len, log_ring_at, log_wrapped}` locklessly and clamps copy sizes to `0x1fe000` (2,088,960 B). Thus XNU cannot deadlock `oem log`. However, `loader_log_put_locked()` can transiently expose `ring_at == LOADER_LOG_RING` and lacks release barriers, and lock-timeout bypass can walk `ring_at` past `LOADER_LOG_RING` with IRQs/FIQs masked for 10M spin iterations. | `osfmk/arm64/loader_return.c:232-323`; `xnuloader.efi` `0xa100a708..0xa100abb8` | Cannot directly cause `SIGALRM 142`, **but** worth fixing via `patch_usb_log_reliable.py` for clean lock-free snapshots & lower IRQ-off spin latency. |
| **#6 (Ruled Out)** | `PSCI_CPU_SUSPEND` (C4/CL5) on Core 0 starving USB: `xnuloader` explicitly checks `gUsbDeviceProtocol != NULL` (`0xa100c900` and `0xa100d228`), sets `core0_fallback = 1`, and **never** calls `PSCI_CPU_SUSPEND` when USB is attached. | `xnuloader.efi` `0xa100c8f8..0xa100c900`, `0xa100d220..0xa100d228`, `0xa100c9a8..0xa100c9ac` | Ruled out. (Core 0 only runs `wfe` × 25, not C4/CL5.) |
| **#7 (Ruled Out)** | XNU touching DWC3 registers/clocks/PHY: grep across `xnu-dada-v97i` (`bsd/`, `iokit/`, `osfmk/`) finds **zero** DWC3 (`0x0a600000`) / eUSB2 / QMP USB PHY accesses. `redwood_adsp.c` only reads `BATTMGR_USB_GET` properties unless `battmgr_icl=` is set (absent from `fix33`/`fix36` cmdline). | `xnu-dada-v97i/bsd/dev/redwood_adsp.c:4576-4869` | Ruled out. |

---

## 2. Why It Works on Some Boots and Hangs on Others

Confirmed from live boot logs:

| Boot | Reached SB? | `oem log` Result | Log Evidence |
|---|---|---|---|
| `fix33 + fix27e` | Yes | First log OK (12 KB), then USB timed out after 24 s | `codex-port/logs/fix33-27e-start.log`: `live=True`, `12,099 B`, ended right after `MiniIOMobileFramebuffer: dcs: brightness goes to the panel` |
| `fix33 + fix26` | Yes | `get_staged` without `oem log` wedged USB | Bug #1 / #4 |
| `fix33 + fix27g` | Yes | OK (`0.004s`, `get_staged` `0.032s`) | `1,318,327 B`, `up_ms=124852` |
| `fix33 + fix27h` | Yes | OK (`0.002s`, `0.016s`) | `1,318,323 B`, `up_ms=158242` |
| `fix36 + fix30` | Apple logo hang | HUNG (killed at 30 s) | Bug #1 / #2 / #3 |
| `fix36 + fix30b` | Apple logo hang | OK (`0.003s`, `0.013s`) | `1,318,323 B`, `up_ms=160949` and `221401` |
| `fix36 + fix27g` | SpringBoard | HUNG (`SIGALRM 142` ×2) | Bug #1 / #2 |
| `fix36 + fix27h` | SpringBoard | OK (`0.002s`, `0.025s`) | `1,318,327 B`, `up_ms=133087` and `200731` |
| `fix36 + fix27i` | ? | HUNG (`SIGALRM 142` ×3) | Bug #1 (permanent EP `0x81` wedge) |

All five full logs share the **exact same** `cmdline` (`core0_idle=2`, `bootcpu=2`, `psci_idle=2`), identical `core0_idle: req=2 feat=3 gicr0=16080000 osi_state=1 osi_rc=0`, and identical `hakios: psci_smp_init: CPU_SUSPEND feat=3 (0x3) psci_idle=2 osi=0(ldr=1) cl5=1 core0_idle=0 cl5_bright=2`. Notice `fix36 + fix27h` succeeded cleanly at **`up_ms = 200,731 ms` (200.7 s)** — proving that `DAIFSet #0xf` + `ICC_IGRPEN1_EL1 = 0` at `t = 24 s` does **not** deterministically kill USB on every boot because `UsbDeviceDxe` / `UsbfnDwc3Dxe` polls `GEVNTCOUNT` synchronously inside `HandleEvent()` (`UsbfnDwcCorePoll()`).

Instead, `oem log` hangs **probabilistically** whenever:
1. A **single** host-side delay, cable glitch, `SIGALRM` abort, or `get_staged` race causes `usb_wait_ep(0x81)` to hit its 3.0 s timeout — **permanently** wedging EP `0x81` in `XferState = 2` (`EFI_DEVICE_ERROR`) because `AbortXfer` is never called; **OR**
2. An OUT transfer (`0x01`) completes while `usb_wait_ep(0x81)` is spinning, silently dropping the event with `rx_armed = 1` forever; **OR**
3. At `t = 24 s`, masking `DAIF` + `ICC_IGRPEN1_EL1` slows polling down to 25× `wfe` (`43–85 ms` when XNU is quiet / hung) without draining the DWC3 event buffer between `wfe`s — increasing the window for `EVENT BUFFER OVERFLOW!! Some events may have been dropped` (`UsbfnDwc3Dxe` `0x1328b`) or a 3 s stall on `0x81`.

---

## 3. Disassembly Evidence (`dada-usb-no-wdt.img`)

### 3.1 `xnuloader` only calls 4 methods on `gUsbDeviceProtocol` (`[0xa1022420]`)
Verified by scanning every `ldr xN, [xM, #0x420]` across `.text`:
- `+0x10` (`Send`): `a10025c0`, `a1007454`, `a1007754`, `a1008068`, `a1008894`, `a1008d3c`, `a1008e0c`, `a1008f28`, `a100906c`, `a10093e4`, `a10096c8`
- `+0x18` (`HandleEvent`): `a100730c`, `a10076fc`, `a100ef18`
- `+0x20` (`AllocateTransferBuffer`): `a1002528`, `a1002544`
- `+0x48` (`StartEx`): `a1002500`
- **`AbortXfer` is NEVER called anywhere in `xnuloader.efi`.**

### 3.2 `usb_wait_ep()` (`0xa10072ac..0xa1007388`): 3 s timeout without `AbortXfer` + dropped EP `0x01`
```asm
a10072e0: mrs  x20, CNTFRQ_EL0
a10072e4: add  x24, x20, x20, lsl #1   ; 3 * CNTFRQ_EL0 = 3.0 s
a10072e8: mrs  x21, CNTVCT_EL0
...
a1007338: ldr  x8, [0xa1624018]        ; live_running
a100733c: cbz  x8, 0xa100735c
a1007340: mrs  x8, CNTVCT_EL0
a1007344: sub  x8, x8, x21
a1007348: cmp  x8, x24                 ; > 3.0 s?
a100734c: b.ls 0xa100735c
a1007354: mov  x19, #-1                ; returns -1 WITHOUT AbortXfer(ep)!
...
a100735c: ldr  w8, [sp, #0x5c]         ; msg == 2 (TransferNotification)
a1007368: ldrb w8, [sp, #0xc]          ; EndpointIndex | (Dir << 7)
a100736c: cmp  w8, w23                 ; != 0x81? SILENTLY DROPS EP 0x01 without clearing rx_armed!
a1007370: b.ne 0xa100738c
```

### 3.3 `UsbDeviceDxe` `IssueXfer()` (`0x1e54..0x1e8c`): permanent wedge once `XferState == 2`
```asm
1e54: ldr  w8, [x19, #0x8]             ; ep->XferState
1e58: cmp  w8, #2                      ; XFER_ACTIVE?
1e5c: b.ne 0x1eb8
; logs "%a: Transfer on EP 0x%02x active, not submitting\n"
1e8c: mov  x20, #-0x7ffffffffffffff9   ; EFI_DEVICE_ERROR (0x8000000000000007)
```
And `xnuloader` (`0xa10088a4: tbnz x0, #0x3f, 0xa10088b4`) ignores `Send()` failure and never retries or aborts.

### 3.4 `t = 24 s` unconditional `DAIFSet #0xf` + `ICC_IGRPEN1_EL1 = 0` (`0xa100c898..0xa100c9b0`)
```asm
a100c8ac: cmp  x8, #0x18               ; 24 seconds!
a100c8b0: b.lo 0xa100c9b4
a100c8bc: msr  DAIFSet, #0xf           ; masks ALL IRQ/FIQ/SError/Debug on Core 0
a100c8d0: msr  ICC_IGRPEN1_EL1, xzr    ; disables ALL Group 1 IRQs on Core 0
a100c8c8: mov  w9, #0xf4               ; EVNTEN=1, EVNTI=15 (~1.71 ms edge / 3.41 ms period)
a100c8e8: msr  CNTKCTL_EL1, x8
a100c8f0: ldr  w8, [sp, #0x108]        ; core0_idle_mode checked AFTER DAIF/IGRPEN1 are killed!
a100c900: cbnz x8, 0xa100c9a0          ; gUsbDeviceProtocol != NULL -> core0_fallback=1 (skips C4/CL5)
```
`DAIF` and `ICC_IGRPEN1_EL1` are **never** restored until the kernel returns (`0xa100dbe0..0xa100dbe8`).

### 3.5 `oem log` live snapshot (`0xa100a708..0xa100abb8`)
- Copies `loader_log` directly using `loader_live` (`log_len`, `log_ring_at`, `log_wrapped`).
- Zeroes **2,097,152 B (`0x200000`) byte-by-byte** (`0xa100a7ec: strb wzr`) on every `oem log` before copying ~1.3 MB.
- Properly checks `log_ring > log_ring_at` (`0xa100a91c`) and clamps all copies to `0x1fe000` (2,088,960 B). Cannot hang on its own.

### 3.6 `usb_poll()` (`0xa100eebc..0xa100ef88`) and `DeviceStateChange`
- `UsbDeviceDxe` (`0x18e0..0x1924`) emits `msg == 1` with `data.DeviceState == 0` when entering `DEV_STATE_CONFIGURED (3)`, and `data.DeviceState == 1` when leaving `CONFIGURED`.
- `usb_poll()` resets `rx_armed = 0` and sets `usb_configured = (state == 0)` on `msg == 1`.

---

## 4. Immediate Host-Side Mitigation (Works Today Without Flashing/Rebuilding UEFI)

1. **Always use a tight timeout (e.g. `5 s`, NOT `30 s`) and strictly serialize `oem log` → `get_staged`:**
   - Never run `get_staged` without a preceding `oem log` (avoids stale `staged_len` uploads).
   - Never send a second `fastboot` command in parallel or immediately after killing a timed-out one (prevents Bug #2).
   - If `oem log` hangs once (especially >5 s), **wait 1 s and retry at most once** (only transient stalls recover); if the retry also hangs for 5 s, EP `0x81` is permanently wedged (`XferState = 2`) — **do not waste time retrying 3× at 30 s**.
2. **Wait for `t < 24 s` or pull logs promptly in short bursts:**
   - First log at `t ≈ 10–20 s` (before the `t = 24 s` `DAIFSet #0xf` / `ICC_IGRPEN1_EL1 = 0` transition) catches early boot/Apple-logo hangs reliably.
   - Wait 2–3 s between pulls rather than hammering `oem log` back-to-back.
3. **Avoid `core0_idle=0` expecting it to fix USB:**
   - As proven at `0xa100c8bc..0xa100c8f0`, `DAIFSet #0xf` and `ICC_IGRPEN1_EL1 = 0` still run at `t = 24 s` regardless of `core0_idle`.
4. **Resetting the USB endpoint on macOS (`fastboot 37.0.1`):**
   - Because `fastboot` uses `IOUSBHost`/libusb on macOS without a dedicated `--reset-ep` flag, note that a **host-side USB bus reset** triggers `msg == 1` (`DeviceStateChange` -> `CONFIGURED` -> `DETACHED`), which clears `rx_armed = 0` (fixes Bug #2!), though `UsbDeviceDxe` only clears `ep->XferState = 2` on a real USB Reset event handled by `UsbfnDwc3Dxe` (`USM_RESET_EV`). When EP `0x81` is wedged, a **USB port/device reset** (e.g. `pyusb`/`libusb` `dev.reset()` or replugging the cable) is much faster than rebooting the phone — test once before assuming a cold reboot is required.
   - Use **`kern.redwood_reboot=1`** or **`=2`** (from `patch_reboot_fastboot.py`) when a clean reboot is needed, rather than waiting on `SIGALRM 142`.

---

## 5. Permanent Fixes

### 5.1 Kernel-side (`v97i-dsu-fixed/patch_usb_log_reliable.py` — drafted & verified)
`loader_return.c` cannot fix the `xnuloader` EP `0x81` wedge, **but** it does have three genuine hardening bugs we fix cleanly in `patch_usb_log_reliable.py`:
1. **Bounds-safe, release-ordered ring updates in `loader_log_put_locked()`**: never publishes `loader_log_ring_at == LOADER_LOG_RING` (computes `next = at + 1; if (next >= LOADER_LOG_RING) next = 0;`), clamps `at >= LOADER_LOG_RING` if lock bypass ever raced, writes the byte before `__atomic_store_n(&loader_log_ring_at, next, __ATOMIC_RELEASE)`, and guarantees `loader_log_len <= LOADER_LOG_SIZE`.
2. **Bounds-safe `loader_log_linearize()`**: clamps `at = loader_log_ring_at` before computing `older = LOADER_LOG_RING - at`.
3. **Reduced IRQ/FIQ-off spin + `yield`**: cuts `loader_log_lock` spin cap from `10,000,000` to `500,000` iterations with `__builtin_arm_yield()` in both `loader_log_putc()` and `loader_log_line()`, reducing XNU stall latency during concurrent logging / panic.

### 5.2 Loader-side (`xnuloader` rebuild checklist — the TRUE permanent fix; do NOT binary-patch `dada-usb-no-wdt.img` blindly)
1. **Call `UsbDevice->AbortXfer(ep)` on timeout**: in `usb_wait_ep()` (`0xa1007348`), when `now - t0 > 3 * CNTFRQ`, call `UsbDevice->AbortXfer(ep)` (and wait up to 50 ms for completion) before returning `-1`. Also call `AbortXfer(0x81)` before sending `OKAY` if `upload` exits with `< 0`.
2. **Do not drop EP `0x01` completions inside `usb_wait_ep(0x81)`**: queue or process incoming `0x01` OUT completions (or at minimum clear `rx_armed = 0` and save the command buffer) instead of discarding them at `0xa100736c`.
3. **Skip `DAIFSet #0xf` / `ICC_IGRPEN1_EL1 = 0` when `gUsbDeviceProtocol != NULL`** (at `0xa100c8b4`): USB debug boots already skip `PSCI_CPU_SUSPEND` (`core0_fallback = 1`), so masking Core 0 interrupts provides zero power benefit while hurting USB responsiveness.
4. **Poll `usb_poll()` on every `wfe` iteration** (remove the 25× `wfe` blind loop at `0xa100d274..0xa100d2e0`) and use `wfi` or a short `CNTKCTL_EL1` event interval (~1–2 ms).
5. **Clear only `staged_len` bytes (or use 64-bit `memset`) in `live_log_compose()` (`0xa100a7ec`)** instead of writing 2,097,152 individual bytes on every `oem log`.
6. **Reset `staged_len = 0` after `upload` finishes** (prevents accidental stale-payload `get_staged` from trying to dump 19 MB).

---

## 6. Verification Command

```sh
python3 v97i-dsu-fixed/patch_usb_log_reliable.py --compile-check
```
Integration into a future `build_fix37_kernel.py`:
```python
import patch_usb_log_reliable as pulr
f4.PATCHERS[Path('osfmk/arm64/loader_return.c')] = (
    lambda s: pulr.patch_loader_return_reliable(patch_loader_return_fix36(s))
)
```
