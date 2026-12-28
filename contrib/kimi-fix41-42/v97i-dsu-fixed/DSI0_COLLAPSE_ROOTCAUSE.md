# DSI0 Identical-Register Collapse — Exact Root Cause Analysis

## Executive Summary

The three post-`fix33` boots that logged identical 32-bit values across all 7–9 DSI0 registers in `MiniIOMobileFramebuffer: dcs: write #... FAILED in 0 us` did **not** hit a `MiniFramebufferDCS.inc` bug, a format-string bug, or `__ZL3dcs` BSS corruption.

1. **The repeated 32-bit value is the last MDSS AHB bus word accessed by `hakios_dada_dpu.c` (`0x0ae00000..0x0ae94fff`):**
   - `boot-fix34-fix28-95s.log:9095` (`write #155 51 04 6f`): **`0x00020003`** = **`CTL_FLUSH` (`0x0ae16018`)** (`CTL_FLUSH_CTL | vig0 | vig1`, logged at L138: `ctl0 drives pipes 0x3 (flush 0x20003)`).
   - `boot-fix36-fix30b-stuck.log:4356` / `boot-fix36-fix30b-95s.log:5147` (`write #1 51 01 36`): **`0x00002a03`** (`10755`) = **`INTF_FRAME_COUNT` (`0x0ae360ac`)** (`f0 = 6260`, `10755 - 6260 = 4495` frames = **37.46 s @ 120 Hz**).
   - `boot-fix37-fix30d-95s.log:4739` (`write #1 51 01 35`): **`0x000023a0`** (`9120`) = **`INTF_FRAME_COUNT` (`0x0ae360ac`)** (`f0 = 4615`, `9120 - 4615 = 4505` frames = **37.54 s @ 120 Hz**).
   - Boot `intf1` frame count differed by **1645 frames (13.71 s)** between `fix36` and `fix37`, and the collapsed DSI0 readback shifted by **1635 (13.63 s)** — matching `INTF_FRAME_COUNT` to within **10 frames (83 ms)**.

2. **It is an MDSS-wide freeze/collapse that started 3.5–4 seconds *before* `dcs: write` fired — not a DSI0-only failure:**
   - `boot-fix34-fix28-95s.log:8017` (`11:27:21.075`): `ddpu: waiting for a scanout flip timed out (1); buffers still held` (`v74 retire retries=1 done=0 sid=1`), **3.45 s before** `dcs: write #155` (`L9095`, `11:27:24.524`).
   - `boot-fix36-fix30b-95s.log:3351` (`15:23:08.922`): `ddpu: waiting for a scanout flip timed out (64); buffers still held` (`v74 retire retries=64 done=0 sid=4`), **3.91 s before** `dcs: write #1` (`L5147`, `15:23:12.832`).
   - `boot-fix37-fix30d-95s.log`: `backboardd` committed 128 GPU frames with **0** `MiniIOMobileFramebuffer: 601 frames shown` reports, then `dcs: write #1` (`L4739`) failed immediately with `0x000023a0`.

3. **Amplifier bug in `MiniFramebufferDCS.inc`:** A single stale-bus read (`ctrl == status == fifo == dma == trig == ints == timeout == ack`) permanently latches `dcs.state = DCS_FAILED` ("no DCS for the rest of the boot"), which forces `hakios_dada_panel_is_off() == true` → `dcpu: cl5_diag: dark=1` → **`GPU 342 MHz` permanent lock**.

---

## Forensic Evidence Table

| Boot log | Kernel / ramdisk | Boot `intf1` `f0` | First MDSS timeout (`ddpu` / `v74`) | `dcs: write` failure | Read value (all 7–9 DSI0 regs) | Matches MDSS register |
|---|---|---:|---|---|---|---|
| `boot-fix33-fix30d-95s.log` | `fix33` + `fix30d` | `2360` | none (`0`) | none (`#1..#16` OK, `2561+` ZC) | healthy | — |
| `boot-fix36-fix27h-95s.log` | `fix36` + `fix27h` | `4180` | none (`0`) | none (`2561+` ZC) | healthy | — |
| `boot-fix34-fix28-95s.log` (dup: `boot-fix34-fix28-after.log`) | `fix34` + `fix28` | `4860` | `L8017` `11:27:21.075` (`retries=1..128`, `sid=1`) | `L9095` `11:27:24.524` (`#155 51 04 6f`, `0 us`) | **`0x00020003`** | **`CTL_FLUSH` (`0x0ae16018`)** |
| `boot-fix36-fix30b-95s.log` / `boot-fix36-fix30b-stuck.log` | `fix36` + `fix30b` | `6260` | `L3351` `15:23:08.922` (`retries=64`, `sid=4`) | `L5147` / `L4356` `15:23:12.832` (`#1 51 01 36`, `0 us`) | **`0x00002a03`** (`10755`) | **`INTF_FRAME_COUNT` (`0x0ae360ac`)** = `f0 + 4495` (`+37.46 s`) |
| `boot-fix37-fix30d-95s.log` | `fix37` + `fix30d` | `4615` | (stalled before 513 frames; 128 GPU commits, 0 FB 601 reports) | `L4739` `15:58:12.176` (`#1 51 01 35`, `0 us`) | **`0x000023a0`** (`9120`) | **`INTF_FRAME_COUNT` (`0x0ae360ac`)** = `f0 + 4505` (`+37.54 s`) |

Across all `fix30..fix33` 95 s logs checked (`10/10` primary logs including `boot-fix33-fix30d-95s.log`), `waiting for a scanout flip timed out` = **0**, `dcs: write FAILED` = **0**, and `IFPC slumber` = **1** in every boot (both passing and failing).

---

## Disassembly & BSS Check (Ruling Out Software Corruption)

### 1. `__ZL9dcs_writejb` & `__ZL8dcs_sendPKjjj` (`xnu-dada-v97i-cell-en3f-fix37.macho`)
- `__ZL8dcs_sendPKjjj` (`0xfffffff007b5e310`): loads `x8 = dcs.dsi` from `0xfffffff0081ea2a8`, loads `w9 = [x8, #0x4]` (`DSI_CTRL`), tests `bics wzr, #5, w9`, and immediately returns `"DSI_EN or CMD_MODE_EN clear"` (`0 us` elapsed).
- `__ZL9dcs_writejb` (`0xfffffff007b5dbf4`): executes 9 distinct `ldr wN, [x15, #off]` loads for `dcs_snap(&a)` (`0x004, 0x008, 0x00c, 0x03c, 0x084, 0x110, 0x0c0, 0x068, 0x15c`) and then reloads `dcs.dsi` and executes the same 9 distinct `ldr wN, [x9, #off]` loads inside `dcs_fail()`.
- No format-string bug, no compiler aliasing, no cached register reuse: the CPU literally received the same 32-bit word from the MDSS AHB fabric on all 18+ MMIO loads across milliseconds of UART logging.

### 2. `__ZL3dcs` Adjacent BSS (`nm -n`)
In `fix33`, `fix34`, `fix34b`, `fix35`, `fix36`, `fix37`, `__ZL3dcs` sits directly between:
- Preceding: `gSurfaceOOMCount`, `gSurfaceUnheld`, `gSurfaceDrainEvents` (none have any array writes or OOB indexers in `iokit/Kernel/`).
- Following: `dada_blanked`, `gFramebuffer`, `gFBLastPresentAbs`, `gFBVsyncSlowed`.
- In all 3 collapsing boots, `dcs.lock`, `dcs.state` (`DCS_READY == 2`), and `dcs.writes` (`154 -> 155` in `fix34`, `0 -> 1` in `fix36`/`fix37`) are completely intact. `dcs.dsi` corruption is ruled out.

---

## Differential Analysis: `fix33` vs `fix34`, `fix36`, `fix37`

### Ruled Out Directly
1. **The 3 kernel edits common to `fix34`, `fix36`, and `fix37` (absent from `fix33`):**
   - `bsd/dev/hakios_dada_wifi.c` line 3894: `(quiet % 1500) == 1499` → `(quiet % 15000) == 14999`. Changes only a `say()` log interval; zero MMIO/clock/RPMh writes.
   - `bsd/kern/kern_time.c`: `settimeofday` logger (`snprintf` + `loader_log_line`). Zero MMIO/clock/RPMh writes. In `fix36` and `fix37`, `timed` jumped **after** collapse (`L4719` vs `L3351`/`L4356`, `L7914` vs `L4739`); in `fix34`, `exec: settimeofday` never even fired.
   - `iokit/Kernel/MiniAppleARMBacklight.cpp` (`sub-1-nit` guard): only runs when `from_service && bl.service_off && !plain_nits && n16 < 65536ULL`. Never fired before collapse (`fix34`: 0 hits; `fix36`: `L5599`, after collapse; `fix37`: `L8057`, after collapse).
2. **`fix30b`/`fix30d` ramdisk & `libdada-camera-media.dylib`:**
   - `boot-fix34-fix28-95s.log` collapsed on `fix28` (no `libdada-camera-media.dylib`).
   - `boot-fix33-fix30d-95s.log` (16:04) **passed cleanly** (`fail=0 tmo=0`, `2561+` ZC frames) on `fix30d`.
3. **`fix36` kernel unconditionally:**
   - `boot-fix36-fix27h-95s.log` **passed cleanly** (`fail=0 tmo=0`, `2561+` ZC frames) on the exact same `fix36` binary.

### What Actually Happens in MDSS (`hakios_dada_dpu.c`)
- `clocks()` (`hakios_dada_dpu.c:159-191`) runs **once** at early boot:
  - `gcc_disp_ahb_clk` (`0x127004`): `88000003 -> 88000003` (HW-CG enabled, bit 1 set)
  - `mdss_gdsc` (`0x0af09000`): `fa22f800` (on)
  - `disp_cc_mdss_ahb_clk` (`0x0af080b0`): **`88000000 -> 08000001`** (forced SW enable)
  - `disp_cc_mdss_non_gdsc_ahb_clk` (`0x0af0c004`): `08000000 -> 08000000`
  - `disp_cc_mdss_ahb1_clk` (`0x0af0a028`): `88000001 -> 88000001`
  - `disp_cc_mdss_mdp_clk` (`0x0af08010`): `08000001 -> 08000001`
  - `disp_cc_mdss_vsync_clk` (`0x0af08030`): `08000001 -> 08000001`
- After boot, **nothing** in `hakios_dada_dpu.c` holds an RPMh vote (`mmcx.lvl`/`xo.lvl`), re-checks `disp_cc_mdss_*` / `mdss_gdsc` / `gcc_disp_ahb_clk`, or dumps them on timeout.
- In **`boot-fix34-fix28-95s.log:7997..8017`**, `dcam: m1: idprobe` explicitly ran `xo.lvl=3`, `mmcx.lvl=128`, `bobb2`, `GCC_CAM_*`, `titan_top_gdsc`, and then `m1_quiesce()` **dropped `mmcx.lvl=0` and `xo.lvl=0`** at `L8014` — **immediately** before `L8017` (`ddpu: waiting for a scanout flip timed out (1)`)!
- In **`boot-fix36-fix30b-95s.log`** and **`boot-fix37-fix30d-95s.log`**, `dcam: m1: idprobe` is **not** compiled in, yet the exact same MDSS AHB freeze happened at **`+37.46 s`** / **`+37.54 s`** after `ddpu: intf1:` (`0x00002a03` and `0x000023a0`). This proves **`dcam: m1` was at most one trigger** (dropping `mmcx.lvl`/`xo.lvl`), while **unverified boot/runtime MDSS clock/power/AHB state** is the underlying vulnerability.

### Honest Attribution Gap (Cannot Prove Offline)
Because none of the three collapsing logs captured `gcc_disp_ahb_clk`, `mdss_gdsc`, `disp_cc_mdss_ahb_clk`, `disp_cc_mdss_mdp_clk`, `disp_cc_mdss_ahb1_clk`, or `INTF_FRAME_COUNT` **at the instant `flush_taken()` timed out or `dcs_send()` saw the stale bus word**, offline analysis cannot distinguish between:
- (A) `disp_cc_mdss_ahb_clk` / `disp_cc_mdss_mdp_clk` / `mdss_gdsc` actually dropping off at ~37.5 s (e.g. via HW idle/RPMh/AOP transition when `mmcx`/`xo` isn't voted), vs.
- (B) a DPU/AHB fabric hang inside MDSS (causing both `CTL_FLUSH` to stop clearing and DSI0 reads to echo the last AHB bus word).

---

## Mitigation & Next-Boot Diagnostics

A clean, standalone, idempotent patch helper is provided at [patch_mdss_dcs_guard.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/patch_mdss_dcs_guard.py) (self-tested in memory; no images or `cache/` modified):

1. **`hakios_dada_dpu.c` — `hakios_dada_mdss_diag_recover()`**:
   - On `await_scanout_flush()` timeout (1, 2, 3, 4, 64, 128) and when called from `MiniFramebufferDCS.inc` on a collapsed/stale-bus DSI0 read, snapshots and logs:
     - `gcc_disp_ahb_clk` (`0x127004`), `mdss_gdsc` (`0x0af09000`), `disp_cc_mdss_ahb_clk` (`0x0af080b0`), `disp_cc_mdss_non_gdsc_ahb_clk` (`0x0af0c004`), `disp_cc_mdss_ahb1_clk` (`0x0af0a028`), `disp_cc_mdss_mdp_clk` (`0x0af08010`), `disp_cc_mdss_vsync_clk` (`0x0af08030`), `ctl_flush`, `intf_frame`, `intf_line`, and `dd.cb` `FSR`/`SGFSR` (if mapped).
   - If `mdss_gdsc` is still powered on (`bit 31 == 1`) and any required CBCR (`disp_cc_mdss_ahb_clk`, `disp_cc_mdss_mdp_clk`, `gcc_disp_ahb_clk`) lost `bit 0` (enable) or reads `CLK_OFF` (`bit 31 == 1`), safely re-asserts `bit 0` and waits up to 1 ms for `CLK_OFF` to clear.
2. **`MiniFramebufferDCS.inc` — stale-bus detection & bounded retry instead of latching `DCS_FAILED`**:
   - Detects the exact collapsed-bus signature (`ctrl == status && status == fifo && fifo == dma && dma == trig && trig == ints && ints == timeout && timeout == ack`).
   - Calls `hakios_dada_mdss_diag_recover("dcs_stale_bus")`, retries after backoff (up to 5 consecutive stale-bus hits) before giving up, and avoids latching `DCS_FAILED` / `dark=1` / `GPU 342 MHz` on a transient stale-bus hit.
   - Note: `patch_mdss_dcs_guard.py` does **not** blindly vote an unverified `mmcx.lvl` voltage; if the next live reproduction logs `mdss_gdsc` off or `disp_cc_mdss_ahb_clk` stuck `CLK_OFF`, adding a persistent `HAKIOS_RPMH_CLIENT_DISPLAY` `mmcx.lvl`/`xo.lvl` vote becomes the immediate confirmed fix.
