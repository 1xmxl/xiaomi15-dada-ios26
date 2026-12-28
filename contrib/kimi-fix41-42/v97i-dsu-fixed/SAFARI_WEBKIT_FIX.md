# Safari / WebKit Blank Webpage Root-Cause Audit (P1 #3)

> **Scope**: Read-only forensic analysis of `MobileSafari[373]` failing to load webpage bodies over working Wi-Fi (`en0`), referencing `logs/boot-fix33-fix27-after.log`, `logs/boot-fix33-fix27g-after.log`, `codex-port/logs/fix33-27f-boot.log`, `audio21-fix27g.apfs` / `audio21-fix27h.apfs`, `xnu-dada-v97i`, and reference ports (`k90-userland` / `hackios-redmi-k90-annibale`, `nx789j-hakios-ios26`, `pandora-ios`). No existing images, `cache/`, or FairPlay/NAC/Apple ID code were modified.

---

## Executive Summary

1. **`exec: abort by MobileSafari[373], namespace 31 code 0: WebView initialized` is NOT a crash — it is a red herring.**
   - `namespace 31` is `OS_REASON_WEBKIT` (`xnu-dada-v97i/bsd/sys/reason.h:176`).
   - WebKitLegacy's `+[WebView initialize]` emits a non-fatal diagnostic fault via `os_fault_with_payload(OS_REASON_WEBKIT, 0, ..., "WebView initialized", ...)`.
   - XNU's `abort_with_payload_internal()` (`xnu-dada-v97i/bsd/kern/kern_exit.c:1525-1538, 1599-1607`) **unconditionally logs `"exec: abort by %s[%d], ..."` BEFORE checking `OS_REASON_IFLAG_USER_FAULT`** — it does **not** send `SIGABRT`; it only queues a lightweight backtrace fault report.
   - Confirmed directly in `logs/boot-fix33-fix27-after.log`: `MobileSafari[373]` stayed alive for **25+ seconds** after line 6698 and spawned `AudioConverterService[509]` at line 10859.
2. **Primary suspect for ZERO `com.apple.WebKit.{WebContent,Networking,GPU}` spawns: LaunchServices (`lsd`) OS-cryptex trust / `FSIOC_GET_GRAFT_INFO` / `bindfs` gap (matching `k90`'s exact `-10814` bug).**
   - In `k90` (`hackios-redmi-k90-annibale/docs/progress/2026-11-21-user-test-issues.md:116-145`), WebKit failed with LaunchServices error **`-10814`** (`kLSApplicationNotFoundErr`) because `lsd`'s `_LSServer_NodeIsOnTrustedCryptex` requires `fsctl(FSIOC_GET_GRAFT_INFO)` (`_IOWR('J', 102, fsioc_get_graft_info_t)`) to report the OS cryptex as grafted. Zero WebKit processes spawned.
   - On `dada`, `xnu-dada-v97i-cell-en3f-fix33.macho` **contains** `apfs_cryptex_graft_info()` (`bsd/miscfs/apfs/apfs_vnops.c:1227-1336`), **yet its log lines NEVER fired once** in `boot-fix33-fix27-after.log`, `boot-fix33-fix27g-after.log`, or `fix33-27f-boot.log`.
   - Two concrete defects exist in `dada`'s cryptex path:
     1. `init` failed the all-in-one DSU cryptex check (`v97i-dsu-fixed/build_v97i_dsu.py:70-75`) and fell back to mounting `/dev/ufs_dsu,c=1` via **`bindfs`** onto `/private/preboot` (`logs/boot-fix33-fix27-after.log:286-290`).
     2. **`bsd/miscfs/bindfs/bind_vnops.c:645-663` has NO `vnop_ioctl` handler** (`bindfs_default` returns `ENOTSUP`/`ENOTTY` for `FSIOC_GET_GRAFT_INFO`), and **`bsd/miscfs/apfs/apfs_vnops.c:1244` skips any APFS mount without `MNT_ROOTFS`**.
3. **Need one boot of runtime confirmation (zero `os_log` visibility today)**: `patch_safari_webkit.py` adds a tiny, safe diagnostic dylib (`libdada-safari-diag.dylib`, `+56 B` in `/etc/inject.conf` -> `3991 / 4095 B`) to verify on `/dev/console` in a single boot:
   - Exact `LSApplicationExtensionRecord` lookup status (`-10814` vs found) for `com.apple.WebKit.{WebContent,Networking,GPU}`.
   - Exact `stat()` / `fsctl(FSIOC_GET_GRAFT_INFO)` result & `errno` on both `/System/Cryptexes/OS/...` and `/private/preboot/Cryptexes/OS/...`.
   - Exact `MGCopyAnswer(CFSTR("HasExtendedColorDisplay"))` value (secondary 10-bit black-tile risk once WebKit spawns).
   - Also includes dry-run-verified XNU patch anchors for `bind_vnops.c` (`bindfs_ioctl`) and `apfs_vnops.c` (`apfs_cryptex_graft_info` non-root `/private/preboot` support).

---

## 1. Evidence Timeline (`logs/boot-fix33-fix27-after.log`)

| Line | Timestamp | Event | Interpretation |
| ---: | :--- | :--- | :--- |
| 33 | — | `cmdline: ... var_store=0 root_apfs=ufs_dsu ...` | Fresh RAM `/private/var` on every boot (`lsd` rebuilds DB each boot). |
| 286 | — | `[ ok ] DSU system as root, RAM disk on /redwood` | Root is `/dev/ufs_dsu` (`c=0`). |
| 290 | — | `[ ok ] DSU support container` | All-in-one check (`build_v97i_dsu.py:70-75`) **failed**; `init` mounted `/dev/ufs_dsu,c=1` and bound `/redwood/dsu-support/private/preboot` onto `/private/preboot` via `bindfs`. |
| 307–308 | — | `var_store: ... cleared 0 stale app/LaunchServices file(s)` / `0 csstore file(s)` | Expected under `var_store=0`. |
| 346 | — | `drwxr-xr-x 2 0 /redwood/dsu-support/private/preboot/Cryptexes` | Empty mountpoint directory in ramdisk listing (before `c=1` mount contents). |
| 1660 | — | `init: library insertion: ...` | Matches `audio21-fix27g.apfs` `/etc/inject.conf` (**3935 B**, limit 4095 B). |
| 2697–2710 | `11:46:12.573` | `lsd[38]` spawned with `/redwood/n` (`hooks um=8 ls=1 mcm=0 rb=0`) | **Zero** `apfs: cryptex graft dirs` or `apfs: FSIOC_GET_GRAFT_INFO` lines anywhere in the log. |
| 6488 | `11:36:44.005` | `exec: MobileSafari gets DYLD_INSERT_LIBRARIES=/redwood/n:/redwood/lib/libhakios-nofp.dylib:/redwood/lib/libdada-mg-layout.dylib` | Expected injection list. |
| 6495–6501 | `11:36:44.013` | `MobileSafari[373]` spawned (`redwood-persona: ... hooks um=8 ls=1 mcm=0 rb=0`) | Note: Wi-Fi (`en0`) had **not joined yet** (joins at line 9143!). |
| 6698 | `~11:36:45` | `exec: abort by MobileSafari[373], namespace 31 code 0: WebView initialized` | **Non-fatal** `os_fault_with_payload(OS_REASON_WEBKIT, 0, ...)`; see §2. |
| 6699 | `11:36:46.177` | `ReportCrash[151]` failed lookup `com.apple.osanalytics.osanalyticshelper` | Lightweight fault report attempt triggered by line 6698. |
| 9143–9669 | `~11:37:00` | `dwlan: join finished: result=0` → DHCP ACK `192.168.50.132` | Wi-Fi `en0` came up ~20 s after Safari launched. |
| 10236 | — | `dwlan: frames: 261 sent, 0 dropped, 224 received` | **0% TX drop** in this boot. |
| 10835–10859 | `11:37:10.493` | `pid/373 [MobileSafari]`: `uncorking domain`, spawned `AudioConverterService[509]` | **Proves `MobileSafari[373]` did NOT die at line 6698.** |
| 10836–10839 | `11:37:10.502` | `Invalid XPCService dictionary` for `VideoConversionService.xpc` / `ImageConversionService.xpc` | Harmless system-wide noise (also on `gamecontrollerd[381]`, `SafariWidgetExtension[202]`, `IMDMessageServicesAgent[382]`, `BooksWidgetExtension[285]`). |

Across all three logs (`logs/boot-fix33-fix27-after.log`, `logs/boot-fix33-fix27g-after.log`, `codex-port/logs/fix33-27f-boot.log`):
- `com.apple.WebKit.WebContent` spawns: **0**
- `com.apple.WebKit.Networking` spawns: **0**
- `com.apple.WebKit.GPU` spawns: **0**
- `apfs: cryptex graft dirs` lines: **0**
- `apfs: FSIOC_GET_GRAFT_INFO` lines: **0**

---

## 2. Why `namespace 31 code 0: WebView initialized` Is Non-Fatal

From `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/kern/kern_exit.c`:

```c
// lines 1525-1538 (runs BEFORE checking OS_REASON_IFLAG_USER_FAULT!)
if (reason_string != USER_ADDR_NULL) {
    (void)copyinstr(reason_string, text, sizeof(text), &got);
}
snprintf(line, sizeof(line), "exec: abort by %s[%d], namespace %u code %#llx: %s\n",
    proc_best_name(p), proc_getpid(p), reason_namespace, reason_code, text);
loader_log_line(line);

// lines 1546-1575
if (internal_flags & OS_REASON_IFLAG_USER_FAULT) {
    ...
    kr = task_violated_guard(code, reason_code, exit_reason, backtrace_only); // NOT SIGABRT!
} else {
    psignal_try_thread_with_reason(p, current_thread(), SIGABRT, exit_reason);
}
```

And `os_fault_with_payload()` (lines 1599–1607) passes `OS_REASON_IFLAG_USER_FAULT`.  
`bsd/sys/reason.h:176` defines `#define OS_REASON_WEBKIT 31`.  
WebKit's `+[WebView initialize]` (`Source/WebKitLegacy/mac/WebView/WebView.mm`) triggers this diagnostic fault on initialization. Because XNU's logger prints `"exec: abort by ..."` for both `abort_with_payload()` and `os_fault_with_payload()`, the line looks like a crash in serial logs even though `MobileSafari[373]` continues running normally.

---

## 3. Root-Cause Comparison vs Reference Repos

### A. `k90` (`hackios-redmi-k90-annibale/docs/progress/2026-11-21-user-test-issues.md:116-145`)
- **Symptom**: Exact match — `MobileSafari` opens, spawns **zero** `com.apple.WebKit.*` processes.
- **Confirmed root cause on k90** (captured with `OSLOG=MobileSafari`):
  - WebKit queried LaunchServices for `com.apple.WebKit.Networking` / `com.apple.WebKit.GPU` extension records and received **`-10814` (`kLSApplicationNotFoundErr`)**.
  - All 5 WebKit extensions were present on disk at `/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/`.
  - `CoreServices`'s `_LSServer_NodeIsOnTrustedCryptex` requires:
    1. Volume `FSNode` matches root or Preboot volume.
    2. `fsctl(FSIOC_GET_GRAFT_INFO)` (`_IOWR('J', 102, fsioc_get_graft_info_t)`) confirms the file is inside a graft.
  - Because `k90` originally mounted Cryptexes separately and returned `ENOTTY` for `FSIOC_GET_GRAFT_INFO`, `lsd` dropped the OS cryptex extensions (`Marking container at /private/preboot/Cryptexes/OS/ for removal`).
- **k90 fix**: `bsd/miscfs/apfs/apfs_graft.inc` + `APFS_IOC_GRAFT` in `k90-userland/userland/src/boot/init_mount.inc:585-610` + one-shot CSStore rebuild (`init_mount.inc:214-240`).

### B. `dada` (`xnu-dada-v97i-cell-en3f-fix33.macho`)
- Strings verified inside `xnu-dada-v97i-cell-en3f-fix33.macho`:
  - `apfs: cryptex graft dirs on "%s": OS=%llu App=%llu` — **present**
  - `apfs: FSIOC_GET_GRAFT_INFO id=%llu in_graft=%u idx=%u count=%u` — **present**
- **Two real gaps found in `dada` kernel source**:
  1. `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/miscfs/bindfs/bind_vnops.c:645-663`:
     `bindfs_vnodeop_entries[]` has **no `vnop_ioctl` entry**. Any `fsctl(FSIOC_GET_GRAFT_INFO)` on `/private/preboot/...` (which is `bindfs`-mounted over `/dev/ufs_dsu,c=1`) hits `bindfs_default()` and fails without ever calling `apfs_vnop_ioctl`.
  2. `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/miscfs/apfs/apfs_vnops.c:1244`:
     `if (cached_am != am && (vfs_flags(am->am_mp) & MNT_ROOTFS) != 0)` — restricts discovery to the root APFS volume only, ignoring `/dev/ufs_dsu,c=1` (`dsu-support`) even after `bindfs_ioctl` forwarding is added!

### C. `pandora-ios` & `k90-userland` Secondary Warning (`HasExtendedColorDisplay`)
- `pandora-ios/arch/arm64/boot/src/devicetree.c:97-103` and `k90-userland/userland/jobs/rc.jobs.safari:3-7` warn that if `MGCopyAnswer("HasExtendedColorDisplay")` returns `true`, WebKit renders page tiles into 10-bit surfaces that display black.
- That is a **post-spawn** rendering risk (cannot cause zero `WebKit.*` spawns), which `libdada-safari-diag.dylib` checks directly via `/dev/console`.

### D. `nx789j-hakios-ios26`
- Uses the same `MobileSafari` + `com.apple.WebKit.{WebContent,GPU,Networking}` injection list; `docs/gpu_g1_t117.md:119` confirms `com.apple.WebKit.GPU` works cleanly with `MiniIOSurface` once spawned. No special Safari-only crash workaround is needed.

---

## 4. Ruled-Out Suspects

| Suspect | Evidence | Verdict |
| :--- | :--- | :--- |
| `libhakios-nofp.dylib` | `out/waveC/hakios_nofp.c:16-55`: only interposes `bootstrap_look_up{,3}` for `com.apple.fairplayd*` -> `1102`. Not injected into `com.apple.WebKit.*`. | **Ruled out** |
| `libdada-mg-layout.dylib` | `out/waveC/dada_mg_layout.m:23-56`: only fills `ArtworkDeviceSubType` -> `2622` when `nil`. Not injected into `com.apple.WebKit.*`. | **Ruled out** |
| `libredwood26_persona.dylib` | `nm` inspection of binary inside `audio21-fix27g.apfs` (`71192 B`): only hooks `UMUserPersonaAttributes`, `_LSPersonaDatabase`, `RBPersonaManager`, `NSFileManager` mkdir, PUI PNG, pthread stack size. | **Ruled out** |
| `Invalid XPCService dictionary` | Lines 10836–10839 (`VideoConversionService.xpc`, `ImageConversionService.xpc`) occur identically on unrelated working daemons/extensions. | **Ruled out** |
| Wi-Fi (`en0`) dead/dropping | `boot-fix33-fix27-after.log:9669,10236`: DHCP `192.168.50.132`, `261 sent, 0 dropped, 224 received`. (Note: separate `ath12k` 128-frame TX drop risk under burst load tracked in `patch_fix34_net_safari.md`.) | **Ruled out as spawn blocker** |
| `necp_signid=1` kernel patch | `patch_fix34_net_safari.md` §A3: `0x08` flag is Darwin 27-only; no-op on iOS 26.6.2 (`23G90`). | **Ruled out** |
| `inject.conf` overflow | `audio21-fix27g.apfs` and `audio21-fix27h.apfs` both have `/etc/inject.conf` = **3935 B** (`160 B` free under 4095 B cap). | **OK** |

---

## 5. Minimal Patch / Diagnostic Plan (`patch_safari_webkit.py`)

`v97i-dsu-fixed/patch_safari_webkit.py` provides:
1. **Ramdisk diagnostic dylib (`/redwood/lib/libdada-safari-diag.dylib`)**:
   - Adds `;/redwood/lib/libdada-safari-diag.dylib MobileSafari lsd` (`+56 B` -> **3991 / 4095 B**, `104 B` headroom).
   - Runs a one-shot delayed check on a detached pthread and writes strictly to `/dev/console` (`safari-diag[...]: ...`):
     - `stat()` + `fsctl(FSIOC_GET_GRAFT_INFO)` (`in_graft`, `idx`, `count`, `errno`) for `/System/Cryptexes/OS`, `/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions`, `/private/preboot/Cryptexes/OS`, and each WebKit `.appex` (`WebContentExtension.appex`, `NetworkingExtension.appex`, `GPUExtension.appex`).
     - `LSApplicationExtensionRecord` init lookup (`error.code`, e.g. **`-10814`**, plus bundle URL) for `com.apple.WebKit.WebContent`, `com.apple.WebKit.Networking`, `com.apple.WebKit.GPU`.
     - `MGCopyAnswer(CFSTR("HasExtendedColorDisplay"))` value in `MobileSafari`.
   - Optional `--fix-extended-color` flag forces `HasExtendedColorDisplay -> NO` inside `MobileSafari` if needed on a follow-up test.
2. **Kernel patch anchor verifier & diff generator (`--print-kernel-patch`)**:
   - Verifies exact single-match anchors (read-only) in:
     - `bsd/miscfs/bindfs/bind_vnops.c` — adds `bindfs_ioctl()` forwarding `FSIOC_GET_GRAFT_INFO` to the backing vnode.
     - `bsd/miscfs/apfs/apfs_vnops.c` — teaches `apfs_cryptex_graft_info()` to recognize `/private/preboot/Cryptexes/{OS,App}` on non-root APFS volumes as well as `/System/Cryptexes/{OS,App}` on `MNT_ROOTFS`.

### Next-Boot Decision Matrix

| Console Output (`safari-diag[...]`) | Meaning & Exact Action |
| :--- | :--- |
| `LSExt com.apple.WebKit.* err=-10814` + `fsctl /private/preboot/Cryptexes/OS ... rc=-1 errno=45/25` | **k90 cryptex/bindfs bug confirmed on dada.** Apply the `bind_vnops.c` + `apfs_vnops.c` kernel patch from `patch_safari_webkit.py --print-kernel-patch`. |
| `LSExt com.apple.WebKit.* err=-10814` + `stat /System/Cryptexes/OS/... errno=2` | WebKit `.appex` path differs or missing on DSU image — inspect actual directory listing in `safari-diag`. |
| `LSExt com.apple.WebKit.* OK` (no error) | LaunchServices already trusts WebKit extensions — inspect `MobileSafari` launchd/RB refusal (next step: hook `WKProcessPool` / `os_log` in `libdada-safari-diag.dylib`). |
| `HasExtendedColorDisplay=1` (once WebKit spawns & renders black) | Re-build with `--fix-extended-color` to avoid 10-bit black tiles. |
