# `com.apple.InputUI` Jetsam Kill Loop — Root Cause Analysis

## Executive Summary

`com.apple.InputUI` is killed **60–120× per session** in **27–116 ms** (median **35–38 ms**) with `JETSAM_REASON_MEMORY_PERPROCESSLIMIT` (namespace `1`, code `0x7`) **even after** `fix27h` raised `Version4.Angel.Override['com.apple.InputUI']` to `256 / 220 / 220 / 220 / prio 140` and `com.apple.InputUI.plist` had inline `JetsamProperties = {JetsamMemoryLimit: 256, JetsamPriority: 140}`.

**Root cause (100% proven from `/sbin/launchd` disassembly, iOS 26.6.2 / 23G90, `libxpc_executables-3102.160.5~128`):**

1. In stock iOS 23G90 (`ipsw-work/os-jetsam.apfs`), `com.apple.InputUI.plist` lives in `/System/Library/LaunchAngels/com.apple.InputUI.plist`.
2. In the DSU/redwood userland (`xiaomi15-dada-ios26/base-dada/userland/userland/mkjobs.py`), LaunchAngels are copied into `/redwood/LaunchDaemons/` (mounted at `/System/Library/LaunchDaemons/`), stripping the LaunchAngel directory context and leaving **no `__Angel` key**.
3. `launchd` selects the JetsamProperties category strictly by checking `__Angel` (not `ProcessType` or `com.apple.jetsamproperties.V53.plist` membership). Because `/redwood/LaunchDaemons/com.apple.InputUI.plist` has `__Angel = false`, `launchd` classifies it as **category `0` (`Daemon`)**, NOT category `1` (`Angel`).
4. `Version4.Daemon.Override['com.apple.InputUI']` **does not exist** in `com.apple.jetsamproperties.V53.plist` (neither stock nor `fix27h`).
5. `launchd`'s merge precedence places `Override.Global` **above** a job plist's inline `JetsamProperties` — and `JetsamMemoryLimit` is not even in `launchd`'s 36-key merge table (`0x10007c190`).
6. Therefore `com.apple.InputUI` silently inherits **`Version4.Daemon.Override.Global`**:
   - **`InactiveHardMemoryLimit = 6` MB (FATAL)**
   - `ActiveSoftMemoryLimit = 6` MB (non-fatal)
   - `JetsamPriority = 40` (NOT 140)
   - `ThreadLimit = 32` (NOT 512)
7. On spawn (`launch job demand`), `InputUI` starts inactive, crosses **6 MB `phys_footprint` in ~35 ms** during dyld/UIKit startup, and is killed synchronously by XNU with `SIGKILL` / `JETSAM_REASON_MEMORY_PERPROCESSLIMIT`.

---

## 1. Evidence from Boot Logs

| Log | `InputUI` exits | Reason | Min (ms) | Median (ms) | p90 (ms) | Max (ms) | Runs > 200 ms |
|---|---:|---|---:|---:|---:|---:|---|
| `logs/boot-fix33-fix27h-after.log` | **120** | `1 / 0x7` `PERPROCESSLIMIT` | 27 | 35 | 47 | 1,275 | `[1275]` |
| `logs/boot-fix36-fix27h-after.log` | **60** | `1 / 0x7` `PERPROCESSLIMIT` | 33 | 38 | 69 | 3,018 | `[3018]` |
| `logs/boot-fix33-fix27-after.log` | **47** | `1 / 0x7` `PERPROCESSLIMIT` | 31 | 37 | 42 | 61,868 | `[61868]` |
| `logs/boot-fix33-fix27g-after.log` | **16** | `1 / 0x7` `PERPROCESSLIMIT` | 31 | 36 | 61 | 682 | `[569, 682]` |
| `logs/boot-fix33-fix25-after.log` | **30** | `1 / 0x7` `PERPROCESSLIMIT` | 35 | 60 | 618 | 38,243 | `[618, 1114, 1227, 38243]` |
| `logs/live-codex-27f.log` | **26** | `1 / 0x7` `PERPROCESSLIMIT` | 45 | — | — | 307 | — |

Representative kill lines (`logs/boot-fix33-fix27h-after.log:4518-4519`):
```text
exec: InputUI[391] ends by signal 9, reason namespace 1 code 0x7, from 0xfffffff00786197c
com.apple.xpc.launchd|2026-12-27 15:30:38.181292 (user/501/com.apple.InputUI [391]) <Notice>: exited with exit reason (namespace: 1 code: 0x7) - JETSAM_REASON_MEMORY_PERPROCESSLIMIT, ran for 51ms
```

Confirming `fix27h` was actually loaded:
- `logs/boot-fix33-fix27h-after.log:572`: `/redwood/LaunchDaemons/com.apple.jetsamproperties.V53.plist` = **53,148 B** (exact `fix27h` binary plist, vs 53,136 B in `fix27`/`fix27g`).
- `logs/boot-fix33-fix27h-after.log:872`: `/redwood/LaunchDaemons/com.apple.InputUI.plist` = **718 B**.

### Why `InputUI[303]` survived 61.8 s while `InputUI[391]` died in 51 ms

- `Daemon.Override.Global` sets **`ActiveSoftMemoryLimit = 6` (non-fatal)** and **`InactiveHardMemoryLimit = 6` (FATAL)**.
- When `RunningBoard` asserts `InputUI` active *before* it crosses 6 MB, XNU keeps the task on the non-fatal active soft limit — so it can stay alive for seconds (e.g., `61,868 ms` in `fix27`, `38,243 ms` in `fix25`, `3,018 ms` in `fix36`, `1,275 ms` in `fix27h`).
- The moment `RunningBoard` drops the assertion (or on a respawn where `InputUI` crosses 6 MB while still inactive), `memstat_update_memlimit_locked()` (`kern_memorystatus.c:192`) switches the task ledger to **`InactiveHardMemoryLimit = 6 MB` (fatal)** and XNU immediately kills it. Every immediate `launch job demand` respawn then loses the race and dies in **27–51 ms**.

---

## 2. Binary Proof from `/sbin/launchd` (23G90)

Extracted read-only from `ipsw-work/os-jetsam.apfs:/sbin/launchd` (`620,432 B`, `arm64e`).

### A. Category table at `0x1000815b8` (stride `0x20`, initialized/iterated for 8 entries at `0x10000d148..0x10000d17c`)

| Index | Offset | Name pointer (`+0x18`) | Category string |
|---:|---|---|---|
| `0` | `0x1000815b8` | `0x1000815d0` | **`Daemon`** |
| `1` | `0x1000815d8` | `0x1000815f0` | **`Angel`** |
| `2` | `0x1000815f8` | `0x100081610` | `App` |
| `3` | `0x100081618` | `0x100081630` | `DriverKit` |
| `4` | `0x100081638` | `0x100081650` | `Extension` |
| `5` | `0x100081658` | `0x100081670` | `XPCService` |
| `6` | `0x100081678` | `0x100081690` | `SystemXPCService` |
| `7` | `0x100081698` | `0x1000816b0` | `SystemApp` |

### B. Category selector at `0x10000dc40..0x10000dd20`

Decompiled directly from the ARM64 disassembly:
```c
const char *proc_type = xpc_dictionary_get_string(job, "ProcessType"); // 0x10000dc40
if (xpc_dictionary_get_bool(job, "__Angel")) {                           // 0x10000dc50
    cat = 1; // "Angel"
} else if (eq(proc_type, "Driver")) {                                    // 0x10000dc6c
    cat = 3; // "DriverKit"
} else if (has_prefix(label, "lockdown.")) {                             // 0x10000dc98
    cat = 0; // "Daemon"
} else if (has_prefix(label, "UIKitApplication:") ||                     // 0x10000dcc0
           has_prefix(label, "AlternateSystemApplication:")) {           // 0x10000dce0
    cat = eq(proc_type, "SystemApp") ? 7 : 2; // "SystemApp" : "App"
} else {
    cat = 0; // "Daemon"  <-- com.apple.InputUI lands here!
}
```
- `com.apple.InputUI` has `Label = "com.apple.InputUI"`, `ProcessType = "App"`, and **no `__Angel` key**.
- Neither `ProcessType = "App"` nor `_AdditionalProperties.RunningBoard.Managed = True` affects the category.
- `launchd` therefore selects **`cat = 0` (`Daemon`)**.

### C. Why inline `JetsamProperties` in `com.apple.InputUI.plist` was ignored

Merge function at `0x10000de38..0x10000dfe8` iterates the 36-key table at `0x10007c190..0x10007c2a8` (`0x120 / 8 = 36` keys):
- `x21` (`[sp + 0x18]`) = `Version4[cat].Override[label]`
- `x22` (`[sp + 0x10]`) = `Version4[cat].Override["Global"]`
- `x19` = inline `JetsamProperties` dictionary copied via `0x10000eca0`
- `x23` (`[sp + 0x08]`) = `Version4[cat].Default[label]`
- `x24` (`[sp + 0x00]`) = `Version4[cat].Default["Global"]`

For every key `k` in `0x10007c190` (`0x10000df54..0x10000dfd4`):
```c
val = Override[label][k];           // 1st priority (NULL for InputUI in Daemon!)
if (!val) val = Override.Global[k]; // 2nd priority (Daemon.Override.Global!)
if (!val) val = inline_plist[k];    // 3rd priority (BEATEN by Override.Global!)
if (!val) val = Default[label][k];  // 4th priority
if (!val) val = Default.Global[k];  // 5th priority
```
Two independent reasons the inline plist failed:
1. **`JetsamPriority: 140`** is overwritten by `Daemon.Override.Global['JetsamPriority'] = 40`.
2. **`JetsamMemoryLimit: 256`** is a legacy key **not present** in the 36-key table `0x10007c190` (the importer at `0x100009598` treats it as deprecated in favor of `JetsamProperties` active/inactive keys).

### D. Effective `com.apple.InputUI` properties in `audio21-fix27h.apfs`

| Key | `Angel.Override.Global` (stock expected) | `Daemon.Override.Global` (actually used!) | `Angel.Override['com.apple.InputUI']` (`fix27h`, unused!) | Inline `InputUI.plist` | **Effective value** |
|---|---:|---:|---:|---:|---:|
| `ActiveSoftMemoryLimit` | 6 | **6** | 220 | — | **6 MB** |
| `ActiveHardMemoryLimit` | unset | unset | 256 | — | unset (-1) |
| `InactiveSoftMemoryLimit` | 6 | unset | 220 | — | unset (-1) |
| `InactiveHardMemoryLimit` | **unset** | **6 (FATAL)** | 220 | — | **6 MB (FATAL)** |
| `JetsamPriority` | unset | **40** | 140 | 140 (beaten) | **40** |
| `EnablePressuredExit` | `False` | unset | unset | `False` | `False` |
| `ThreadLimit` | 512 | **32** | unset | — | **32** |

---

## 3. XNU Kill Path

- `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/osfmk/kern/task.c:7499` -> `memorystatus_on_ledger_footprint_exceeded(is_warning, is_active, is_fatal)`
- `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/kern/kern_memorystatus.c:5151-5166`:
  ```c
  if (memlimit_is_fatal) {
      jetsam_reason = os_reason_create(OS_REASON_JETSAM, JETSAM_REASON_MEMORY_PERPROCESSLIMIT);
      ...
      memstat_kill_process_sync(proc_getpid(p), kMemorystatusKilledPerProcessLimit, jetsam_reason);
  }
  ```
- `kern_exit.c:1668` emits: `exec: InputUI[391] ends by signal 9, reason namespace 1 code 0x7, from 0xfffffff00786197c`.

---

## 4. Precedent & Related LaunchAngels in `/redwood/LaunchDaemons/`

Two other relocated LaunchAngels **already** have `Version4.Daemon.Override` entries in `fix27h` (which is why they stopped looping):
- `com.apple.PosterBoard`: `Daemon.Override` = `ActiveHard=1024, ActiveSoft=768, InactiveHard=1024, InactiveSoft=768`
- `com.apple.AccessibilityUIServer`: `Daemon.Override` = `ActiveHard=96, ActiveSoft=96, InactiveHard=64` (added in `build_fix24_ramdisk.py`)

**25 other** `Angel.Override` entries (including `com.apple.ScreenContinuityShell`, which spawns right alongside `InputUI` in `fix27h` and `fix36`) are also present in `/redwood/LaunchDaemons/` without a matching `Version4.Daemon.Override` entry and therefore inherit `Daemon.Override.Global` (`6 MB` fatal `InactiveHard`, `JetsamPriority=40`, `ThreadLimit=32`). `patch_inputui_jetsam.py` fixes `com.apple.InputUI` strictly by default to avoid unintended memory pinning; `--mirror-all-angels` is available if needed later.

*(Separate note: `com.apple.ctcategories.service` had 1× kill in `fix27h` despite `Daemon.Override` `64/64/48`; it is not in `/LaunchDaemons/` and is outside this InputUI fix.)*

---

## 5. Fix

Add `Version4.Daemon.Override['com.apple.InputUI']` in `/LaunchDaemons/com.apple.jetsamproperties.V53.plist` (single-file surgical patch, matching `PosterBoard` and `AccessibilityUIServer`):

```python
{
    'ActiveSoftMemoryLimit': 220,
    'ActiveHardMemoryLimit': 256,
    'InactiveSoftMemoryLimit': 220,
    'InactiveHardMemoryLimit': 220,  # MUST be explicit to override Daemon.Override.Global=6!
    'JetsamPriority': 140,           # MUST be explicit to override Daemon.Override.Global=40!
    'EnablePressuredExit': False,    # Matches Angel.Override.Global & InputUI.plist
    'ThreadLimit': 512,              # Overrides Daemon.Override.Global=32 to match Angel.Override.Global
}
```

Standalone patcher: [`patch_inputui_jetsam.py`](file://${DADA_WORKSPACE}/v97i-dsu-fixed/patch_inputui_jetsam.py).
