# Fix34 调研与补丁方案：桌面小组件黑屏/闪退消失 + 启动中期 `+18.6–42.2 s` 墙钟前跳

> 范围：Xiaomi 15 (`dada`, SM8750, iOS 26.6.2 `23G90`, `xnu-dada-v97i` + `audio21-fix27`)  
> 严格隔离：未修改任何现有 `build_fix*.py`、`*.xnup`、`*.apfs`、`out/waveC/*`，未执行 `fastboot`，未触碰 FairPlay/NAC/Apple ID 认证相关代码。

---

## 一、核心根因（日志与源码实证）

### 1. 启动中期 `+18.6–42.2 s` 墙钟前跳（`CLOCK_REALTIME` 跃变，非卡死）

通过对比 `launchd` 日志墙钟时间戳、`launchd` 内建单调存活时间 `ran for Xms` 以及内核 `dcpu: D96 ms=`（来自 `mach_absolute_time` 的 `span96`，见 `xnu-dada-v97i/bsd/dev/hakios_dada_cpu.c:5805`），**100% 实证墙钟前跳而单调时钟未跳**：

| 日志 | 跳变行号与区间 | 墙钟跳变 | 同期 `dcpu: D96` 单调耗时 vs 墙钟 | 紧接其后的 `0x3e9` (`ChronodWidgetExtensionWatchdog`) 杀进程 |
|---|---|---:|---|---|
| `logs/boot-fix32-fix24-95s.log` | `L3350`：`11:46:37.742 -> 10:29:00.023`（紧跟 `tzlinkd[171]` `L3349`，秒数 **`:00`**）<br>`L7477 -> L7478`：`10:29:14.206908 -> 10:29:56.448687` | **`+42.242 s`** | `L6400 -> L8605`: `9844 ms` vs `51.987 s`（差 `+42.143 s`） | `10:29:57.97–58.86` 连杀 5 个：`WeatherWidget[216]` (`ran 12.38s` / `wall 54.41s`), `NewsTag[234]` (`ran 11.52s`), `Magnifier[259]` (`ran 6.75s`), `GeneralMaps[260]` (`ran 5.01s`), `Reminders[269]` (`ran 4.29s`)，差值全为 **`+42.04 s`** |
| `logs/boot-fix33-fix25-95s.log` | `L6456 -> L6457`：`10:43:18.694938 -> 10:43:37.286818` | **`+18.592 s`** | `L6058 -> L8193`: `9838 ms` vs `28.472 s`（差 `+18.634 s`） | `10:43:37.45–38.58` 连杀 4 个：`GeneralMaps[217]` (`ran 9.13s`), `Books[219]` (`ran 9.29s`), `ScreenTime[250]` (`ran 5.11s`), `AdaptiveMusicControl[269]` (`ran 1.64s` / `wall 20.21s`)，差值全为 **`+18.57 s`** |
| `logs/boot-fix33-fix26-95s.log`（及 `-after.log`） | Jump #1 `L3533 -> L3548`：`10:54:08.392673 -> 10:54:34.241128`<br>Jump #2 `L7494 -> L7503`：`10:54:49.004581 -> 10:55:18.727740` | **`+25.848 s`**<br>**`+29.723 s`** | `L5962 -> L8872`: `13656 ms` vs `43.774 s`（差 `+30.118 s`） | Jump #1：`cloudd[182]` (`ran 0.51s` / `wall 26.24s`), `ctcategories[179]` (`ran 8.27s` / `wall 34.00s`) 差值全为 **`+25.73 s`**。<br>Jump #2：`10:55:18.76–18.82` 连杀 4 个：`Reminders[273]` (`ran 2.39s`), `Podcasts[277]` (`ran 2.02s`), `GCWidgets[285]` (`ran 0.84s`), `TypeToSiri[286]` (`ran 0.66s` / `wall 30.19s`)，差值全为 **`+29.53 s`** |

**跳变来源追踪：**
- 历史未发生 ring-buffer 覆盖的日志直接证实 `com.apple.timed` 在 PID 103–108 按 `ipc (mach)` 按需拉起，并在 `tzlinkd` 启动、`CommCenter` 完成 NAS 注册（`klte`/`knr`）后立即把墙钟跳到 **`:00` 整分钟边界**：
  - `logs/boot-fix4d-now.log`: `L4203 timed[103]` → `L6660 tzlinkd[159]` → `L6663 klte` → `L6670`: **`01:36:03.461 -> 09:37:00.344`**（`+28856.88 s`；即使当时 `epoch=1798248940` 是新的，也是 UTC 对本地 CST `+08:00`）。
  - `logs/boot-en3f-audio21-dsu-30s.log`: `L4460 timed[108]` → `L6607 tzlinkd[164]` → `L6611`: **`12-23 09:51:48.254 -> 12-25 22:17:00.022`**（`+217511.77 s`）。
  - `logs/boot-fix32-fix24-95s.log`: `L3349 tzlinkd[171]` → `L3350`: **`12-26 11:46:37.742 -> 12-27 10:29:00.023`**。
- **机制**：
  1. `fix24`/`fix25`/`fix26` 启动参数都沿用了过期的 `epoch=1798285568`（`2026-12-26 11:46:08`，见各自日志 `L36` 与 `L294`）。
  2. `timed` 在 `fix24`–`fix26` 中于被 ring-buffer 覆盖的 PID `55–171` 窗口内被按需拉起；收到基站 **NITZ**（按整分钟 `:00` 量化）后调用 `settimeofday(2)`，使墙钟落后真实秒数最多 ~55 s。
  3. 随后 NTP/二次校正再次调用 `settimeofday(2)` 把墙钟向前补齐 `+18.6 s` / `+25.85 s + +29.72 s` / `+42.24 s`，恰好落在 `chronod` 并发启动桌面小组件的窗口。
  4. **双重打击**：
     - `ChronodWidgetExtensionWatchdog (0x3e9)` 的 ~10 s 超时判定受到墙钟跃变影响，把仅运行 `0.66–2.39 s`（单调时间）的小组件一次性批量强杀。
     - `audio21-fix27.apfs` 的 `/LaunchDaemons/com.apple.chronod.plist` 监听了 `SignificantTimeChangeNotification`（`LaunchEvents.com.apple.notifyd.matching.significant-time-changed`），每次 `settimeofday()` 跳变都会触发 `chronod` / `CalendarWidgetExtension` 重建时间线——这解释了 **`CalendarWidget` 刚亮起就消失**的现象。
- **内核可观测性缺口**：`cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/kern/kern_time.c:171–236` 中的 `settimeofday()` 无任何日志，导致无法在实时串口中确认每次跳变的准确 `pid`/`comm`/前后时间戳。

### 2. `out/waveC/dada_widget_lsfix.m` 阻塞 15 s 导致必触发 10 s 看门狗（及 5 s Poster 超时）

- `out/waveC/dada_widget_lsfix.m:57–83`：注释写着 `retry up to 3 s (30x100ms)`，但实际循环写成了 **`150 × 100 ms = 15 s`**，且阻塞在主线程上直到 15 s 结束才尝试 `[[LSApplicationExtensionRecord alloc] initWithURL:url error:&err]` 回退！
- 日志实证：
  - `logs/boot-fix33-fix25-95s.log:6941`：`lsfix[WeatherWidget:277]: nil on first call ... retrying up to 15s` → `L9213` 在 `10:43:48.83`（**仅 9.6 s 后**）被 `runningboardd[9]` 以 `0x3e9` 强杀，回退分支从未执行。
  - `fix24`/`fix25`/`fix26` 每次启动：`ClockPosterExtension`（PID `240/232/228`）均命中 `nil on first call ... retrying up to 15s`，并在 **`5.00 s`**（`reason namespace 7 code 0x3`）被 `launchd` 强杀。

### 3. `audio21-fix27.apfs` 小组件守护进程配置缺口（对比 `patches-overnight/09-widgets/patch_widgets.py`）

直接盘点 `statusbar-telephony-firmware-wave76-net-hap-audio21-fix27.apfs` 得到：
- `/LaunchDaemons/com.apple.chronod.plist`：**缺少** `KeepAlive={'Crashed': True}`、**缺少** `JetsamProperties`（应设 `ActiveSoft=198`, `InactiveHard=64`, `JetsamMemoryLimit=198`, `JetsamPriority=150`）、**缺少** `EnvironmentVariables.RW_CHRONO_RETRY_COOLDOWN_SEC`（`inject_chrono26_dada_v2.c` 已内置支持）。
- `/LaunchDaemons/com.apple.lsd.plist`：已有 `JetsamMemoryLimit=128, JetsamPriority=140`，**缺少** `ActiveSoftMemoryLimit=128` 与 `InactiveHardMemoryLimit=96`。
- `/LaunchDaemons/com.apple.timed.plist`：仍为懒加载（`_LimitLoadFromBootMode=fvunlock`，无 `RunAtLoad`），导致 `timed` 延迟到 `t=30–40 s` 才与 `chronod` 并发跳时。
- `/etc/inject.conf`：当前 **`3935 / 4095 B`（仅剩 `160 B` 余量）**，不能继续大幅追加进程名单。`libdada-widget-lsfix.dylib` 已注入 `WidgetRenderer_Default` / `WidgetRenderer_Activities` / `CalendarWidgetExtension` / `WeatherWidget` / `StocksWidget` / `TipsWidget`，因此可在 `lsfix` 内零字节开销地补充 `setenv("CA_DISABLE_FILTER_MERGING", "1", 0)`（对齐 `backboardd`/`SpringBoard`/`PosterBoard` 的 `libdada-ca-filter.dylib`）。
- 已有项确认良好：
  - `/etc/var.skel` 已含 `/private/var/mobile/Library/CoreDuet`、`CoreDuet/Knowledge` 和 `/private/var/db/timed`。
  - `/lib/libredwood26_chrono.dylib` 已包含全部 12 个确定性损坏后端的 watchdog 黑名单（含 `PassbookLockedWidgets`、`TrackingUIServiceWidget`），且未误杀 `Calendar`/`Weather`/`Stocks`/`Tips`/`Reminders`/`Podcasts`/`GCWidgets`/`TypeToSiri`/`Magnifier`。
  - `/lib/libdada-widget-spotlight.dylib` 已包含 `NB_SINGLE_SAMPLE`、`FORCE_SOFTWARE_RENDERER`、`PRSModelManager`。
- 非跳变真超时：`fix26` 中 `WeatherWidget[212]`（`ran 10.55s`）和 `MagnifierWidgetExtension[291]`（`ran 10.32s`）未跨跳变仍触及 10 s 看门狗，原因是冷启动并发拉起 30+ 个扩展导致 CPU/IPC 争抢；设置 `RW_CHRONO_RETRY_COOLDOWN_SEC=30` 可抑制重复风暴。

---

## 二、参考仓库核查（`pandora-ios` / `nx789j` / `k90`）

| 仓库 | 相关发现 | 当前 `dada` 状态 |
|---|---|---|
| `k90-userland` | `userland/mkjobs.py:369,446`：对 `com.apple.timed` 显式设 `RunAtLoad=True`、`KeepAlive={'SuccessfulExit': False}`，让时间同步提前完成 | **未移植**（推荐合入 `fix28`） |
| `pandora-ios` | `init/init.c:1786–1864`：`clock_rtc()` 持久化 `/private/var/db/rtc-offset`；`darwin/userland/root26-darwin.sh:824`：`CoreDuet/Knowledge` 目录；`render.cpp:2885`：chronod uber-shader 空采样槽绑定 null texture | `CoreDuet/Knowledge` 已有；`rtc-offset` 属 `init` 级可选长期改进 |
| `nx789j-hakios-ios26` | `userland/rtc_sync.c`：离线墙钟偏移持久化；`userland/inject_chrono26.c`：与 `fix27` 同源 | `inject_chrono26` 已在用 |
| `k90-userland` (`inject_mescal.m`) | 涉及 WeatherKit 认证签名 | **明确排除，未触碰** |

---

## 三、补丁助手与集成步骤（`fix34` / `audio21-fix28.apfs`）

已生成并验证锚点脚本：[patch_fix34_widgets_clock.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/patch_fix34_widgets_clock.py)

1. **验证锚点（只读，零副作用）**：
   ```bash
   python3 v97i-dsu-fixed/patch_fix34_widgets_clock.py --verify-anchors
   ```
2. **内核侧（`fix34`）**：
   - 在 `build_fix34_kernel.py` 中对 `bsd/kern/kern_time.c` 应用 `patch_kern_time_source()`：在 `settimeofday()` 内调用 `setthetime(&atv)` 前打印一条 `hakios: settimeofday pid=%d(%s) %ld.%06d -> %ld.%06d (delta=%+lds)`（仅在 `|delta| >= 2s` 或前 8 次打印，零性能开销、绝不拦截合法校时）。
   - **同时在打包 `xnup` 时务必刷新 `epoch=`**（保持与宿主机当前时间一致，避免从过期时间跃变 23h）。
3. **Ramdisk 侧（`audio21-fix28.apfs`）**：
   - 在 `build_fix28_ramdisk.py` 中：
     1. 调用 `patch_lsfix_source()` 产出临时 `.m` 并重编签名 `/lib/libdada-widget-lsfix.dylib`（**重试上限 15 s → 1.5 s 再走 `initWithURL:error:` 回退**，总阻塞 < 2.5 s；并在 `WidgetRenderer_*` / `*Widget*` 中零 `inject.conf` 字节开销补设 `CA_DISABLE_FILTER_MERGING=1`）。
     2. 调用 `patch_ramdisk_files(files)`：
        - `com.apple.timed.plist`：`RunAtLoad=True`、`KeepAlive={'SuccessfulExit': False}`（提前完成 NITZ/NTP，避开 `chronod` 启动窗口）。
        - `com.apple.chronod.plist`：`KeepAlive={'Crashed': True}`、`JetsamProperties`（`198/64 MB`, prio `150`）、`EnvironmentVariables.RW_CHRONO_RETRY_COOLDOWN_SEC='30'`。
        - `com.apple.lsd.plist`：补齐 `ActiveSoftMemoryLimit=128`、`InactiveHardMemoryLimit=96`。
   - 保持 `inject.conf` 字节数不变（`3935 / 4095 B`）。
4. **验收指标**：
   - 串口出现 `hakios: settimeofday ...` 确认精确调用者与跳变幅度。
   - `chronod` 窗口（`t=35–60 s`）内不再出现 `>2 s` 的 `CLOCK_REALTIME` 前跳与批量 `0x3e9` 杀进程。
   - `lsfix[WeatherWidget:*]` 与 `lsfix[ClockPosterExtension:*]` 在 `≤1.5 s` 后触发 `url-fallback` 而非卡死 15 s。
   - `CalendarWidget` 渲染后保持常驻不消失，`WeatherWidget`/`StocksWidget`/`TipsWidget` 正常出图。
