# Clock Jump (`+39–44 s`) Root Cause & P2 #9 Daemon/Widget Audit

> Strictly read-only forensic analysis across `logs/boot-fix34-fix28-{95s,after}.log`,
> `codex-port/logs/fix33-27f-boot.log`, `logs/boot-fix33-fix27g-{95s,after}.log`,
> and XNU source `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i`.

---

## Executive Summary

1. **P2 #8 — The `+39–44 s` jump is a real wall-clock step, NOT a serial log stall or CPU sleep.**
   Proven independently by `launchd` `ran for Xms` and `D110`/`D112` monotonic `up_ms`.
2. **Why `0` `hakios: settimeofday pid=` lines appeared even in `fix34`:**
   `xnu-dada-v97i-cell-en3f-fix34.macho` **does** contain the patched `_settimeofday` logger,
   but it calls `printf()`, which writes only to `msgbufp` (`conslog_putc()` → `log_putc()`).
   Live captures read the `loader_log` RAM ring only; `loader_log_append_msgbuf()` executes solely
   inside `loader_return()` on exit/panic. In addition, `loader_keep_wanted()` drops the
   `"hakios: settimeofday "` prefix on ring rollover.
3. **Only runtime clock setter in XNU:**
   `clock_set_calendar_microtime()` (`osfmk/kern/clock.c:730`) has **one** runtime caller in the
   entire tree: `setthetime()` (`bsd/kern/kern_time.c:233`) ← `settimeofday()` (`bsd/kern/kern_time.c:222`).
   No `redwood_*` / `hakios_*` driver calls it. `adjtime()` / `ntp_adjtime()` slews at max `5000 us/s` (0.5%).
4. **Widget watchdogs are directly triggered by the jump:**
   In `fix33-27f-boot.log`, `BatteriesWidgetExtension[266]` was killed by
   `ChronodWidgetExtensionWatchdog` after only **`915 ms`** of monotonic life (`ran_for=915ms`),
   immediately after the `+39.140 s` wall-clock step.
5. **P2 #9 — Why `fix28`'s `cloudd` fix failed & why `fix27g` regressed:**
   - `boot-fix34-fix28-95s.log:1902`: `launchd` lint rejected `EnableTransactions=false` +
     `EnablePressuredExit=true` and silently forced `EnableTransactions=true` back on, causing
     the same 3× dirty incomplete-work `SIGTRAP` respawn loop at unslid `0x188b3d9e4`.
     Setting **both** `EnableTransactions=False` and `EnablePressuredExit=False` eliminates the lint error.
   - `fix27g` was built on `codex-port/audio21-fix27f.apfs` (not `fix28`), so `lsfix` still used
     `retrying up to 15s` and `ctcategories.service` still hit 1× Jetsam (`14:56:32.206`).

---

## 1. Monotonic vs Wall-Clock Proof (P2 #8)

### A. `logs/boot-fix34-fix28-after.log` (`+44.438 s` raw / `+44.31–44.35 s` vs `ran_for`)

Jump location: `L9212` → `L9219` (same ring snapshot as `boot-fix34-fix28-95s.log` `L11213` → `L11220`):
- `L9212`: `2026-12-27 11:27:34.591596 <Notice>: Remove subscription with token 503`
- `L9213–L9218`: `exec: SIGKILL` (no wall timestamp) to `JournalWidgetsSecure[260]`,
  `ScreenTimeWidgetExtension[267]`, `GCWidgets[265]` (reason namespace `20` code `0x3e9`).
- `L9219`: `2026-12-27 11:28:19.029445 ... ScreenTimeWidgetExtension [267] ... ChronodWidgetExtensionWatchdog, ran for 13535ms`

| Process (PID) | Spawn Line / Time | Exit Line / Time | Wall Elapsed | `ran_for` | `wall - ran_for` |
|---|---|---|---:|---:|---:|
| `ScreenTimeWidgetExtension[267]` | `L6080` `11:27:21.175` | `L9219` `11:28:19.029` | `57.854 s` | `13.535 s` | **`+44.319 s`** |
| `JournalWidgetsSecure[260]` | `L5682` `11:27:17.319` | `L9231` `11:28:19.040` | `61.721 s` | `17.387 s` | **`+44.334 s`** |
| `GCWidgets[265]` | `L6008` `11:27:21.004` | `L9255` `11:28:19.045` | `58.041 s` | `13.709 s` | **`+44.332 s`** |
| 12 Poster extensions (`pid 294..332`) | `L6996..L9145` | `L10284..L10431` | `58.9–68.1 s` | `14.6–23.8 s` | **`+44.306..+44.350 s`** |

Independent check via `D110`/`D112` monotonic `up_ms`:
- `L9042`: `up_ms=128887`, `wall=1798342051.794` (`11:27:31.794 +08:00`)
- `L10080`: `up_ms=139100`, near `L10077` `11:28:26.136`
- `Δup_ms = +10.213 s`, `Δwall = +54.342 s` → **`Δwall - Δup_ms = +44.129 s`**

Notice the 3 widgets died **simultaneously** within `7 ms` (`spawn + ran_for` = `11:27:34.706`,
`11:27:34.710`, `11:27:34.713`), right after `L9212` (`11:27:34.591`).

Earlier in the same boot (`boot-fix34-fix28-95s.log` `L4352` → `L4421`):
- `03:25:24.068387` (`pid/162 [tzlinkd] created`) → `11:27:07.626831` (`+28903.558 s`)
- Composed of `+28800 s` (UTC → UTC+8 timezone) + **`+95.943 s` UTC wall-clock step** + `~7.6 s` elapsed.
- Confirmed by `D110`: `L2469` (`up_ms=76276`, `wall=1798341903.239`) → `L10386` (`up_ms=127337`, `wall=1798342050.243`):
  `Δwall = +147.004 s`, `Δup_ms = +51.061 s` → **`Δwall - Δup_ms = +95.943 s`**.
- Log file `mtime` (`2026-12-27T11:28:27`) matches post-jump wall clock (`11:28:19–24`).

### B. `codex-port/logs/fix33-27f-boot.log` (`+39.178 s` raw / `+39.136–39.140 s` vs `ran_for`)

Jump location: `L7400` → `L7422`:
- `L7400`: `2026-12-27 13:59:10.314210 <Notice>: Flushed 34 logs [limit: 20]`
- `L7422`: `2026-12-27 13:59:49.492544 (pid/266 [BatteriesWidget]) <Notice>: uncorking exec source upfront`

| Process (PID) | Spawn Line / Time | Exit Line / Time | Wall Elapsed | `ran_for` | `wall - ran_for` |
|---|---|---|---:|---:|---:|
| `ShortcutsWidgetExtension[220]` | `L5435` `13:59:01.983` | `L7481` `13:59:49.672` | `47.689 s` | `8.553 s` | **`+39.136 s`** |
| `FitnessWidget[216]` | `L5335` `13:59:01.904` | `L7516` `13:59:49.735` | `47.831 s` | `8.695 s` | **`+39.136 s`** |
| `JournalWidgetsSecure[260]` | `L6803` `13:59:07.626` | `L7589` `13:59:49.998` | `42.372 s` | `3.232 s` | **`+39.140 s`** |
| `BatteriesWidgetExtension[266]` | `L7294` `13:59:09.944` | `L7600` `13:59:49.999` | `40.055 s` | **`0.915 s`** | **`+39.140 s`** |

Independent check via `D110`/`D112` monotonic `up_ms`:
- `L7330`: `up_ms=154787`, `wall=1798351150.078` (`13:59:10.078`)
- `L7430`: `up_ms=155207`, near `L7426` `13:59:49.529`
- `Δup_ms = +0.420 s`, `Δwall = +39.451 s` → **`Δwall - Δup_ms = +39.031 s`**

`BatteriesWidgetExtension[266]` ran for only **`915 ms`** yet was killed by
`ChronodWidgetExtensionWatchdog`, proving that `chronod`'s widget watchdog uses a
**wall-clock-sensitive deadline** rather than pure monotonic uptime.

### C. `logs/boot-fix33-fix27g-after.log` (NO mid-boot `+39–44 s` jump)

- Initial jump only: `2026-12-26 11:46:12` → `2026-12-27 14:56:12` (stale `epoch=1798285568`).
- `D110`/`D112` check after boot: `L4085` (`up_ms=95272`, `14:56:18.115`) → `L10701` (`up_ms=216801`, `~14:58:19.67`):
  `Δup_ms = +121.529 s`, `Δwall = +121.556 s` (consistent within `27 ms`).
- `stocks.widget` exits (`pid 345, 401, 403`) all show `wall - ran_for = +0.001..+0.013 s`.

---

## 2. XNU Source Verification & Why `settimeofday` Logger Was Silent

### Only Calendar-Stepping Path in `xnu-dada-v97i`

| Function | File:Line | Role |
|---|---|---|
| `settimeofday()` | `bsd/kern/kern_time.c:171,222` | Only runtime syscall path that calls `setthetime(&atv)` |
| `setthetime()` | `bsd/kern/kern_time.c:233,236` | Sole caller of `clock_set_calendar_microtime()` (other caller `inittodr()` runs only if `tv_sec < 0`) |
| `clock_set_calendar_microtime()` | `osfmk/kern/clock.c:730` | Updates `clock_calend`, commpage, calls `PESetUTCTimeOfDay()` and `host_notify_calendar_*()` |
| `GenericARMPE::findBootEpoch()` | `iokit/Kernel/GenericARMPE.cpp:364-388` | One-shot init from `epoch=` boot-arg on first `getGMTTimeOfDay()`; `gBootEpochKnown` stays `true` thereafter |
| `GenericARMPE::setGMTTimeOfDay()` | `iokit/Kernel/GenericARMPE.cpp:405-413` | Called only via `PESetUTCTimeOfDay()` |
| `clock_wakeup_calendar()` | `osfmk/kern/clock.c:1444` | Called only from `IOPMrootDomain.cpp:3256` on system sleep/wake (0 wake events occurred) |
| `adjtime()` / `ntp_adjtime()` | `bsd/kern/kern_ntptime.c:558-573,672,710` | Max slew `5000 us/s` (0.5%); cannot jump `39–44 s` in `< 1 s` |

Zero `bsd/dev/redwood_*`, `bsd/dev/hakios_*`, or `iokit/Kernel/*` drivers call `setthetime()`,
`clock_set_calendar_microtime()`, `PESetUTCTimeOfDay()`, or `setGMTTimeOfDay()`.

### Why `0` `hakios: settimeofday pid=` Lines Appeared

Binary check of `dada-wave76-baseband/out/statusbar-firmware-wave76/xnu-dada-v97i-cell-en3f-fix34.macho`:
- Symbol `_settimeofday` at `0xfffffff007870300` **contains** the logger string
  `"hakios: settimeofday pid=%d(%s) %ld.%06d -> %ld.%06d (delta=%+lds)\n"`.
- Disassembly at `0xfffffff00787049c` calls `bl _printf` (`0xfffffff0073191a0`).
- `printf()` (`osfmk/kern/printf.c:858`) calls `conslog_putc()` → `console_write_char()` + `log_putc()`
  (into `msgbufp` / `dmesg`). It does **not** call `loader_log_line()` / `loader_log_putc()`
  (`osfmk/arm64/loader_return.c:232,259`).
- All captured logs (`boot-fix34-fix28-{95s,after}.log`) are live `loader_log` RAM-ring dumps
  (`1,318,326 B`, no `--- kernel message buffer ---` section), because `loader_log_append_msgbuf()`
  (`loader_return.c:489`) runs only inside `loader_return()`.
- In addition, `loader_keep_wanted()` (`loader_return.c:105-106`) only keeps prefixes
  `{ "dtouch: ", "dgpu: ", "redwood26: ", "exec: ", "hakios: crash ", "hakios:   x0 ", "hakios:   frame " }`,
  so `"hakios: settimeofday "` is not preserved across ring rollover even on `loader_return()`.
- Note: `kernel-stage-cell-en3f-fix33.xnup` (used by `fix33-27f` and `fix33-27g`) did not include the
  logger at all (`settimeofday_log=False`).

### Mechanism Summary

1. `GenericARMPE::findBootEpoch()` locks `wall = epoch=` when `clock_initialize_calendar()` runs
   (already ~1–2 min behind host wall time due to flashing + kernel boot, or ~19h behind when stale).
2. First coarse time/TZ sync (`timed` / `tzlinkd` / NITZ or cached clock) switches UTC → UTC+8
   (`+28800 s`) and steps wall clock forward (`+95.94 s` in `fix34-fix28`, `+65540 s` in `fix33-27f`).
3. Seconds later, after `CommCenter` / IMS / data comes up, a second `settimeofday(2)` call
   (consistent with NTP snapping to true wall time) jumps `+39.14 s` (`fix33-27f`) / `+44.33 s`
   (`fix34-fix28`), immediately tripping `ChronodWidgetExtensionWatchdog` on active widgets.

---

## 3. P2 #9 — Daemons & Widget Watchdog Audit

### `cloudd` `SIGTRAP` (`0x188b3d9e4` unslid, `esr=0xf2000001`)

| Log | Crashed PIDs | Slid PC | Slide | Unslid PC |
|---|---|---|---|---|
| `boot-fix33-fix27g-95s.log` | `58, 177, 188` | `0x1a38059e4` | `0x1acc8000` | **`0x188b3d9e4`** |
| `boot-fix34-fix28-95s.log` | `60, 177, 188` | `0x19d6c19e4` | `0x14b84000` | **`0x188b3d9e4`** |

Why `patch_fix28_daemons.py` still saw 3× respawns in `boot-fix34-fix28-95s.log`:
```text
L1902: com.apple.xpc.launchd|2026-12-27 03:25:01.687566 (user/501/com.apple.cloudd) <Error>:
  (lint): Service sets EnableTransactions=false and EnablePressuredExit=true, which makes no sense.
  Enabling Transactions.
```
`launchd` silently re-enabled `EnableTransactions=true`, so `cloudd` continued to hit
`process exited in a dirty state` → `launching: incomplete work` (bypassing `ThrottleInterval=300`)
until hitting the 3-crash limit (`service spawn deferred by 297 seconds`).

**Fix:** Set **both** `EnableTransactions=False` **and** `EnablePressuredExit=False` (with
`ThrottleInterval=300`). Unslid callers (`0x188d77150 → 0x188d773ac → 0x188b54958 →
0x22a8a5824..0x22ac219d4 → 0x180121c1c`) are not symbolicated in this workspace; avoiding the
dirty-respawn loop is the safe non-auth mitigation.

### Jetsam Audit: `fix27g` vs `fix28`

| Daemon | `fix27g-95s` / `fix27g-after` | `fix34-fix28-95s` / `after` | Reason |
|---|---:|---:|---|
| `com.apple.deviceaccessd` | 0 | 0 | `fix27g` is based on `fix27f` (no `fix28` bump yet) |
| `com.apple.nehelper` | 0 | 0 | `fix27g` is based on `fix27f` (no `fix28` bump yet) |
| `com.apple.ctcategories.service` | **1** (`L10039`/`L7613` at `14:56:32.206`) | **0** | `fix27g` lacks `fix28`'s `96/96/64 MB` prio `80` bump |
| `com.apple.InputUI` | **16** (`fix27g-after`) | — | Separate `Angel.Override` issue (not modified) |
| `com.apple.modelmanagerd` | **1** (`fix27g-after`) | — | Unmodified |

### Widget / `lsfix` Audit

- **`fix27g` (`boot-fix33-fix27g-95s.log`):** Built from `codex-port/audio21-fix27f.apfs`
  (`v97i-dsu-fixed/fix27g/build_fix27g_ramdisk.py:24`), so it did **not** have `lsfix` 1.5s:
  - `ClockPosterExtension[225]`: `lsfix` logged `retrying up to 15s` (`L4582`) → killed at
    `ran for 5015ms` by `XPC_EXIT_REASON_EXTENSION_CHECK_IN_TIMEOUT` (`namespace 7 code 0x3`).
  - `MagnifierWidgetExtension[216]`: `ChronodWidgetExtensionWatchdog` at monotonic `10669ms`
    (`DIFF=+0.5ms`, genuine slow startup); respawned `[320]` checked in `ok immediate`.
  - `CalendarWidgetExtension[296]`: `SIGKILL` from `launchd[1]` at `ran for 9897ms`
    (`namespace 0 code 0`); respawned `[363]` checked in `ok immediate`.
- **`fix34-fix28` (`boot-fix34-fix28-after.log`):** `lsfix` 1.5s + `url-fallback` was active:
  - `BatteriesAvocadoWidgetExtension[274]` and `MagnifierWidgetExtension[275]`: `ok immediate`.
  - `ClockPosterExtension[212,248]`, `RemindersWidgetExtension[277]`, `PodcastsWidget[281]`:
    failed `url-fallback` with `NSOSStatusErrorDomain code=-10814` (`kLSApplicationNotFoundErr`),
    then `SIGTRAP` at unslid `0x1803e4878` (`0x194f68878 - 0x14b84000`).

---

## 4. Recommended Next Steps

1. Use `v97i-dsu-fixed/patch_clockjump_daemons.py` on the next ramdisk/kernel build:
   - Ramdisk: `timed` early start + `chronod`/`lsd` floors + `deviceaccessd`/`nehelper`/`ctcategories`
     Jetsam bumps + `cloudd` `EnableTransactions=False` & `EnablePressuredExit=False`.
   - `lsfix`: `1.5s` retry + `CA_DISABLE_FILTER_MERGING=1` for widget processes.
   - Kernel (optional): route `settimeofday()` and `adjtime()` caller logs through
     `loader_log_line()` with `"exec: "` prefix (or add `"hakios: settimeofday "` /
     `"hakios: adjtime "` to `loader_return.c:105`) so they appear in live RAM-ring captures.
2. Refresh `epoch=` right before flashing/booting to minimize initial clock skew.
