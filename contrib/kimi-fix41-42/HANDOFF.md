# Xiaomi 15 (`dada`, SM8750) — iOS 26.6.2 (`23G90`) 完整交接文档 (Handoff)

- **生成时间**：`2026-12-28T18:38+08:00`
- **目标设备**：Xiaomi 15 (`dada`, SM8750, Adreno 830)，Android bootloader/adb 序列号 `DADA_DEVICE_SERIAL`，`xnuloader` 序列号 `xnuloader`
- **系统版本**：iOS 26.6.2 (`23G90`)，HakiOS (`xnu-dada-v97i` + APFS RAM-disk + DSU `system_gsi`)
- **工作区**：`${DADA_WORKSPACE}`
- **宿主机工具**：macOS arm64、`/usr/bin/clang`、`codesign`、`dada-ios26-23G90/tools/iPhoneOS16.5.sdk`、`platform-tools/{fastboot,adb}`、`python3`
- **安全边界**：仅 RAM-boot 启动；严禁刷写或修改 HyperOS、`data`/`userdata` 及生物特征模板；严禁直接改动 `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/`；严禁覆盖已验证基线镜像（`fix33`、`fix30d`、`fix39`、`fix40`、`fix41`）；**不包含任何 DRM / Apple ID 认证绕过组件**。

---

## 1. 当前状态与一键接手操作

- **当前设备运行镜像**：`kernel-stage-cell-en3f-fix41.xnup` + `statusbar-telephony-firmware-wave76-net-hap-audio21-fix30l-safari.apfs`（上轮 `15s/90s/115s` 日志均以 `0.06–0.12s` 抓取成功，`mdss_diag = 0`、`InputUI` 超限退出 `= 0`，全部 hook 已挂载）。
- **标准 RAM-boot 启动顺序**（严禁热切换 `oem stop` → `oem run`）：
  ```sh
  fastboot -s DADA_DEVICE_SERIAL boot artifacts/uefi/dada-usb-no-wdt.img
  # 等待 xnuloader 出现
  fastboot -s xnuloader oem ramdisk
  fastboot -s xnuloader stage artifacts/ramdisks/<TARGET>.apfs
  fastboot -s xnuloader stage artifacts/kernels/<TARGET>.xnup
  fastboot -s xnuloader oem run
  ```
- **自动化脚本（已验证可用）**：
  - `scripts/v97i-dsu-fixed/wait_for_device.py`：每 5s 轮询 `fastboot devices` / `adb devices`（忽略 `xnuloader`）；检测到 HyperOS `adb` 自动执行 `adb reboot bootloader`，无需人工输入 `1`。
  - `scripts/v97i-dsu-fixed/auto_run.py`：基于 `time.monotonic()` 的无抖动启动与抓日志工具，默认 `--offsets 15,90,115`（先在 `t=24s` 中断屏蔽前抓探活日志），超时放宽到 `12s` 并打印精确耗时。
- **体积硬约束**：`cmdline <= 920 B`（当前 `918 B`），`/etc/inject.conf <= 4095 B`（`fix30d` = `3937 B`，`fix30k/30l` = `4026 B`）。
- **所有二进制产物校验清单**：见同级目录 `SHA256SUMS`。

---

## 2. 本会话已修复与已验证的功能总览

### 2.1 核心特色：CPU / GPU 异构调度、DVFS 与功耗温控体系

这套 SM8750 (`dada`) 专属调度栈在 `fix4` → `fix9` → `fix11` → `fix16` → `fix19` → `fix21` → `fix22` → `fix24` → `fix33` 逐代演进，已全部保留在 **`fix41.xnup` / `fix42.xnup`** 中：

| 层次 | 模块 / 文件 | 关键机制与参数 |
|---|---|---|
| **异构核选核 (`fast_pri`)** | `osfmk/kern/sched_prim.c` (`choose_processor()`, `build_fix16_kernel.py`) | 移植 `pandora-ios` 策略：通过 `hakios_cpu_cluster()` 读取 SM8750 真实簇拓扑（**Cluster 0 = Perf 核 0..5，Cluster 1 = Prime 核 6..7**）；默认 `fast_pri = 37` (`BASEPRI_USER_INITIATED`)。UI / SpringBoard / `backboardd` / 触摸 / 前台应用线程优先抢占空闲 **Prime** 核；后台线程 (`sched_pri < 37`) 优先塞到空闲 **Perf** 核，避免污染 Prime 核。 |
| **Prime 低优先级抢占** | `osfmk/kern/sched_prim.c` (`build_fix19_kernel.py`) | **Preempt-Low-on-Prime**：高优先级 UI / 冷启动线程找不到空闲 Prime 核时，会扫描无紧急 AST 挂起的 Prime 核，**抢占其中正在跑后台线程 (`current_pri < fast_pri`) 的核**，而不是被动溢出到 Perf 核（无锁死风险，尊重 `recommended_bitmask` / RT / `change_locked_pset()`）。 |
| **冷启动爆发 + 动态温控** | `bsd/dev/hakios_dada_cpu.c` (`dadacpu_profile=1`, `fix19`/`fix21`/`fix22`/`fix33`) | `eff_arg = 1`：触摸 Stage-1 `1.79 / 2.25 GHz` (`350 ms`)，Stage-2 `1.15 / 1.69 GHz` (`1000 ms`)，Prime 拐点 `2.25 GHz`，`hi_ema = 680`。取消 `cur_khz >= 748800` 迟滞门槛并将 Turbo 门槛从 `70%` 降到 `50%`，实现冷启动瞬间直冲 **Perf `3.07 GHz` / Prime `3.53 GHz`**。被动温控采用甜点曲线 **`82 / 76 / 92 °C`** (`fix22`)，搭配 `govern_held_f21()` 持续峰值回落机制：仅在 **`temp >= 78.0 °C`** 且持续高负载超过 **`3000 ms`** (`fix33` 从 `6000 ms` 下调) 时将频率回落到持续档 (`2.40 / 2.65 GHz`)，直至负载 `< 30%` 恢复。 |
| **GPU 频率与帧追踪** | `bsd/dev/hakios_dada_gpu.c` (`build_fix4`/`fix9`/`fix11_kernel.py`) | 默认 `dadagpu=6`、`dadagpu_keep=1`、`dadagpu_slumber_nopreempt=1`（IFPC GX 休眠无抢占）；**GPU 峰值上限 `900 MHz`**（对齐 `pandora-ios` `gpu8_wake_mhz=902`），空闲自动回落到 **`342 MHz`**；亮屏活跃期 `look` 采样间隔压至 **`16 ms`**（2 帧内跟上 120 Hz 负载起伏）。 |
| **动画缓动与 Prime 休眠** | `gov_ease.h` + `prime_rest.h` + `thermal_core.h` (`patches-waveB/sensors-power/`) | `gov_ease=1`（默认开启）：连续 `3 s` 无触摸（内核导出只读 `sysctl kern.hakios.untouched`）后自动把 CPU/GPU 负载目标缓降至 `70%` / `6 ms` 帧预算。`prime_rest=1` 优化滚动功耗；`dadatherm_latch=1` 锁定静音传感器异常值防误降频。 |
| **实机能效验证** | `logs/fix41-30k-after-safari.log`、`logs/auto-fix41-30d-215s.log` | `fix41 + fix30k-safari` 待机实测：**`cpu 384 MHz` / `prime 1017 MHz`、`GPU 342 MHz (0%)`、最高温仅 `45.9 °C`、各核忙度 `10 9 3 1 1 5 4%`、`psci c4=497310 cl5=35`（`err=0`）**，118s 长周期平均仍仅 `23 12 9 6 4 6 6%`；`fix41-30d` 待机 `48.6 °C`、`24 42 3 2 0 3 2%`、`cl5=3`。 |

### 2.2 显示合成、触控与 `DISPCC`/`MDSS` 全域冻结彻底修复

- **6 槽位动态 Stage-1 SMMU 零拷贝 (`dadascan_dd`, `fix29`)**：
  - 在 SM8750 QSMMU-v500 `cb=2` 上分配 6 个 16 MiB IOVA 槽位 (`0x40000000..0x45ffffff`)，任意 `1200×2670` BGRA `MiniIOSurface` 通过 `kvtophys()` 按页映射，摆脱 43 MiB `splash_region` 限制。
  - 按 SM8750 顺序配置 `CBA2R=1 → CBAR=0x1f300 → TCR2=0x38012 → TCR=39-bit → TTBR0(ASID) → TLBIASID → SCTLR=0x127`，带 LRU 缓存与 SMMU fault 自愈回退。
- **`fScanHold2` 三阶段退役 (`fix32`)**：
  - 去掉每帧耗时 `931 µs` 的无效 `dc cvac` 刷缓存（`dadascan_dd_flush=0`），把单帧 CPU 开销压回 ~`22 µs`。
  - 增加 `live → retiring → hold2 → drop` 三阶段延迟释放（0 CPU / 0 发热），彻底消除快速滑动下半屏闪烁。
- **120 Hz 帧节拍与 4 kHz 触控 (`fix9`/`fix15`/`fix16`)**：
  - `frame_core.h` 实现 selectors 73/74、`kFBNotifyFrameInfo=3` 和真实 `CTL_FLUSH` 锁存时间戳；`dadascan_wait_frame=1`（前 `2000 µs` 以 `150 µs` 紧轮询，尾段 `IOSleep(1)` 防烧核）；触控按下期间 `4 kHz` (`250 µs`) 轮询。
- **`fix38` MDSS/DCS 防护与 `fix41` 冻结根治（重大胜利）**：
  - 通过 `patch_mdss_dcs_guard.py` 抓到 `boot-fix40-fix30e-90s.log` 铁证：`gcc_disp_ahb_clk=0x88000003` 仍存活，但所有 `DISPCC`/`MDSS`/`DSI0` 寄存器全部返回同一过期字 `0x0000490e`（帧号 `18702`）。
  - 单变量硬件二分锁定元凶：`fix40 + P1Camera` 必现冻结并拉出白横线 + 卡 Apple logo + 充电音；`fix40 + P1Keyboard` 零冻结。
  - **根因**：`annibale_rpmh.h` 的 `annibale_rpmh_multimedia(client, 0, true)` 在相机下电时向共享电源域投了 **`mmcx.lvl=0`、`mxc.lvl=0`/`mx.lvl=0`、`MM0=0`、`MM1=0`**，而 `hakios_dada_dpu.c` 未自持 RPMh 显示投票，导致显示域被连带断电。
  - **修复 (`build_fix41_kernel.py`)**：禁止相机下电路径对共享 `mmcx.lvl`/`mxc.lvl`/`mx.lvl`/`MM0`/`MM1` 投 `0`。
  - **实测 (`auto-fix41-p1cam-215s.log`、`auto-fix41-30d-215s.log`、`fix41-30k-after-safari.log`)**：**`mdss_diag count: 0`**，相机与显示完全共存，`OVX9100=0x5650`、`OV32B40=0x3242`、`CSID-lite0`/`VFE-lite0` 在线。
- **背光 `sub-1-nit` 抖动防护 (`fix34b`)**：`patch_backlight_fix34b` 过滤息屏/唤醒斜坡期的伪亚 1-nit 反弹（`from_service && bl.service_off && !plain_nits && n16 < 65536`）。

### 2.3 自动主机重启到 Fastboot (`fix39` + `fix40`) — 已验证稳定

- `patch_reboot_fastboot.py` 优先选择 `owner == 0` 的 SPMI SDAM 通道 (`0x71:0x48`) 并导出 `hakios_redwood_reboot_exec(mode)`。
- `build_fix39_kernel.py` 在 `heartbeat >= 20` (`t ≈ 200 s`) 执行一次性只读探测（实测 `ver=0x70020000 ch=586 owner=0 sdam71[0x48]=0000 (RO)`），收到 `fastboot -s xnuloader oem stop` 后写 `SDAM 0x71:0x48=0x04` → 停副核 → `PSCI_SYSTEM_RESET`，**9–22 s 直回 `DADA_DEVICE_SERIAL fastboot`**（`10+/10` 成功；偶发回 HyperOS 时由 `wait_for_device.py` 自动 `adb reboot bootloader`）。
- `build_fix40_kernel.py` 修复 `dada_adsp_fastrpc_quiesce()` 关机 panic（ADSP 被 TrustZone 关闭后跳过 SMMU MMIO 写入，仅清软件状态）。

### 2.4 USB `oem log` 超时根因实锤与自动化工具链

- **根因（二进制核对 [USB_TIMEOUT_ROOTCAUSE.md](scripts/v97i-dsu-fixed/USB_TIMEOUT_ROOTCAUSE.md) + macOS `IOKit` 实机探测双实锤）**：
  - 探测卡死态 `xnuloader` (`0x18d1:0xd00d`)：`USBDeviceOpen=0x0`、`GetConfiguration=1`、`GetPipeStatus=0x0`、`ClearPipeStallBothEnds=0x0`，且 **`EP0 GET_DESCRIPTOR: rc=0x0 (18 B)` / `EP0 GET_STATUS: rc=0x0 (0000)`** —— 证明 macOS USB 栈、数据线、Core 0 与 EP0 **全部活着**。
  - 仅 bulk 双向超时（`0xe0004051` = `kIOUSBTransactionTimeout`）：`pre-read EP 0x81`、`write EP 0x01`、`post-read EP 0x81` 全超时。
  - 通过 EP0 发送 **`SetConfiguration(0 → 1)`** 触发 `msg == 1` 清掉 `rx_armed` 后，**`write EP 0x01` 立即从 `0xe0004051` 恢复为 `0x0`**，而 **`EP 0x81` IN 仍为 `0xe0004051`** —— 直接坐实 `xnuloader v3` 缺陷：
    1. `usb_wait_ep()` 3 s 超时不调用 `AbortXfer(0x81)`，导致 `UsbDeviceDxe` 永久锁死在 `XferState=2` (`EFI_DEVICE_ERROR`)。
    2. `usb_wait_ep(0x81)` 静默丢弃 `EP 0x01` 完成事件且不清 `rx_armed`。
    3. `t=24.0 s` 无条件执行 `DAIFSet #0xf` + `ICC_IGRPEN1_EL1=0` + `25× wfe`（即使插着 USB）。
  - 另查明 `live-oem-stop-diag.log` 尾段“乱码”源于 `build_fix3_kernel.py` 的 `FIX3 RETURN TAIL` 在回退路径里对未线性化 `loader_log_len` 拷贝越界片段。
- **已落地缓解与工具**：
  - `scripts/v97i-dsu-fixed/auto_run.py`：默认 `--offsets 15,90,115`，超时 `12s`（避免过早 `SIGKILL` 触发缺陷 #1）；升级后实测连续 6 份日志全部 **`0.06–0.12 s`** 拉回。
  - `scripts/v97i-dsu-fixed/wait_for_device.py`：每 5s 轮询 `fastboot`/`adb` 自动接续测试。
  - `tools/usb_diag/*.c`：原生 macOS `IOKit` 探测/重配置工具源码（`usb_ep0_check.c`、`usb_ep_probe.c`、`usb_reconfig.c`、`usb_reset.c`、`usb_send_stop.c`）。

### 2.5 用户态、外设与系统稳定性修复

- **键盘 `InputUI` 零 Jetsam 回收**：`V53.plist` 补 `Version4.Daemon.Override.com.apple.InputUI`（220/256 MB，pri 140，512 线程），从 `120` 次超限退出降为 **`0` 次**。
- **后台 `cloudd` 崩溃抑制**：双 `false` plist，稳态无崩溃循环。
- **原生 iOS 26 时钟图标 v6 (`10:09:30`) + 日历/短信图标**：静态标准渲染且透明通道正常（`iconflat cal/sms 192x192 a=(255,255,255,255,255) fix=0`）。
- **翻页流畅度与小组件**：合入 `page27h`（平滑第 1 屏 ↔ 负一屏）与 Codex Widget 修复（移除开机重复跑 23 宿主的 `dada-register-apps`），`PosterBoard: prewarm answered`。
- **震动马达 (`fix11`)**：`vmax_ios_mv = 2800 mV`、开机 `tap = 0x48`、`6 ms direct_stop()`。
- **蜂窝 5G SA + IMS (`fix42` 集成 `ipa-flush`)**：`NR5G_SA bars=2..3`、`pdp_ip0` 双栈（IPv4 + IPv6）默认路由、`pdp_ip1` IMS IPv6（5060 双向通信）；`build_fix42_kernel.py` 已把 Codex `P1Cellular/flush` 的 2 处批尾无条件 `ipa_tx_flush_ul_batch_locked()` 合入，并通过 `fix42-30h/30i` 启动验证（`mdss_diag = 0`、`InputUI = 0`）。
- **指纹基础设施 (`fix35` + `P1Fingerprint`)**：`MiniAppleKeyStore` S33 软件 passcode + `sls=7` 状态机；离线核验 `dada.dtb` 补齐 Goodix 引脚：`reset_high=GPIO111(gpi111)`、`reset_low=GPIO111(gpio)`、`irq_default=GPIO85(pull-down)`、`ldob9=3300 mV`、`GPIO76=1.8V`，并标记了 `GPIO111` 与 `cam_sensor_*_rst6` / `cci_i2c_sda3_*` 复用风险。
- **快充 / USB 采样 (`fix4`)**：5V PD 最高 `3000 mA`（受 `pdo_ma` 与 `<4.6V` sag 退避、40/45/48 °C 降额约束），稳态实测 `1500 mA` 正常充电。
- **WebKit 扩展发现根因修复（已完成 2/3）**：
  - 实锤 `fix27aa`：`MIDaemonConfiguration.deviceHasPersonas == YES` 导致 `MILaunchServicesDatabaseGatherer entryForBundle:` 静默丢弃全部 5 个 OS-cryptex WebKit `.appex`（`p=nil → NIL`；`noPers → ICLAppExtensionRecord keys=24 err=0`）。
  - 实锤 `fix30g`/`30h`/`30i`：注入 `deviceHasPersonas -> NO` 后，`lsd` 成功返回 5/5 `ICLAppExtensionRecord`，`enum total=854 wk=5`，`LSPlugInKitProxy(GPU)` 命中；但 `LSApplicationExtensionRecord initWithBundleIdentifier:error:` 仍报 `-10814`（`initWithURL:` 返回 `OK` 且 `ru.extensionPointRecord = nil`）。
  - 实锤 `fix30k`（`libdada-wk.dylib`）：在 `MobileSafari[386]` 内 **`WebContent`/`Networking`/`GPU` 全部 `FALLBACK URL OK (orig=-10814)`**，但 `MobileSafari` 仍未向 `launchd`/`runningboardd` 发起 spawn（且连续查询 `WebContent` 8 次）。

---

## 3. 正在修复的功能 (IN PROGRESS)

1. **P0 — Safari / WebKit 网页白屏（只差最后一跳日志！）**
   - **当前状态**：手机正运行 **`fix41.xnup + audio21-fix30l-safari.apfs`**（含 `libdada-wk.dylib` v2，挂了 `dladdr` 调用栈、`extensionPointRecord`、`RBSLaunchRequest` 与 `NSError` 钩子）。
   - **下一步唯一动作**：在手机上点开一次 Safari（打开 `https://example.com`），立即执行：
     ```sh
     perl -e 'alarm 12; exec @ARGV' fastboot -s xnuloader oem log && \
     perl -e 'alarm 12; exec @ARGV' fastboot -s xnuloader get_staged logs/fix41-30l-after-safari.log
     grep -a "wk-fix" logs/fix41-30l-after-safari.log | grep -v "library insertion:"
     ```
   - **重点核查方向**：`fix30i` 已观察到 `ru.extensionPointRecord = nil`、`ru.containingBundleRecord = nil`、`ru.SDKVersion = nil`、`ru.platform = nil`；拿到调用栈与 `NSError` 后即可针对性补全 `extensionPointRecord` 或跳过客户端误拦。
   - **收口要求**：确认 Safari 渲染出 `https://example.com` 正文后，去掉调试日志打干净的 release APFS。

2. **P0 — `fix42.xnup` (`ipa-flush`) 蜂窝关 Wi-Fi 吞吐验收**
   - **当前状态**：`kernel-stage-cell-en3f-fix42.xnup` 已编译（22s，`15/15` 标记通过，精确 2 处 `ipa-flush` diff）并在 `fix42-30h/30i` 上启动稳定（`NR5G_SA bars=3`、`pdp_ip0` 双栈正常）。
   - **待测**：关闭 Wi-Fi 后分别用 IPv4 / IPv6 访问同一双栈 HTTPS 页面，对比 `fix41` 与 `fix42` 的 `hw.nx789j_ipa_stats`、状态码与收发字节。

3. **P1 — 相机 M2 后摄预览 / 拍照 / 手电筒实机目测**
   - **当前状态**：`fix41` 已彻底消除相机下电引发的 `DISPCC` 冻结（`mdss_diag = 0`），`OVX9100`/`OV32B40`/`CSID-lite0`/`VFE-lite0` 在线。
   - **待测**：打开相机 App 实测后摄预览 10 秒、拍照保存相册、退出重开与控制中心手电筒开关。

4. **P1 — 偶发息屏高 CPU / 无法唤醒 (`live-sleep-diag.log`) 复核**
   - **当前状态**：`fix42 + fix30i`（含临时 `dada-wk-fix` + `regAppDict`）在息屏 12 分钟后出现 `cpu 1785 MHz` / `61.7–65.6 °C` / `cl5=0` 且 `power` 与 `D123 double tap wake` 未触发 `MiniAppleARMBacklight`，同时 `StocksWidget[396]` 超时。**改回干净 `fix41 + fix30k-safari` 后已恢复 `45.9 °C` / `1–10%` / `cl5=35` 正常唤醒。**
   - **待确认**：Safari 收口后做一次 10–15 分钟长息屏唤醒回归（必要时排查 `StocksWidget` 看门狗重试与 `backboardd` 唤醒链路）。

---

## 4. 尚未修复的功能清单 (TODO)

| 优先级 | 项目 | 现状与关键线索 |
|---|---|---|
| **P0** | Safari 网页渲染 (`WebContent`/`Networking`/`GPU` spawn) | 已定位到 `FALLBACK URL OK` 之后 `MobileSafari` 进程内拦截，见 §3.1。 |
| **P1** | Goodix `gfdada` 超声波指纹 | 已完成 `dada.dtb` 引脚核验与离线 `probe.c`（12/12 mock PASS）；仍缺 `dada_qtee` 传输后端移植与 `GPIO111` 相机复用仲裁。 |
| **P1** | `xnuloader` USB 固件永久修复 | 当前仅宿主机缓解（`auto_run.py`）；永久修复需重编 `xnuloader`（补 `AbortXfer`、修 `EP 0x01` 丢事件、插 USB 时跳过 `t=24s DAIFSet #0xf`、移除 `25× wfe` 盲等、64-bit 清零）。 |
| **P2** | `timed` 开机中途 `+9..44 s` `settimeofday` 跳变 | 实测 `exec: settimeofday pid=118(timed) delta=+14s`（见 `CLOCKJUMP_ROOTCAUSE.md`），会干扰部分 Widget 看门狗计时。 |
| **P2** | `FIX3 RETURN TAIL` 越界拷贝修复 | `build_fix3_kernel.py` 在 `loader_return()` 回退时拷贝 `loader_log + orig_len - 28000` 未先线性化，需对齐 `loader_log_ring_at`。 |
| **P2** | 2D Face ID / 前摄 `OV32B40` 完整流 | 当前仅后摄 M2 接入；前摄保持关闭。 |
| **P2** | DSU `/var` 持久化 | 当前 `var_store=0`，重启不保留应用数据/CSStore。 |
| **P2** | 更高功率快充 & Apple USB DWC3 | 当前稳定 5V/1.5A；原生 XNU DWC3 尚未替代 `xnuloader` USB。 |
| **P3** | 细节 UI 打磨 | 偶发 `StocksWidget` 10s 看门狗、`analyticsd`/`powerlog` 等无害 lookup warning、`bluetoothd` 30s 节流提示。 |

---

## 5. 本压缩包目录结构与主要产物

```text
handoff-20261228/
├── HANDOFF.md                          # 本文档
├── SHA256SUMS                          # artifacts/ 与 tools/ 全部文件 SHA-256
├── artifacts/
│   ├── uefi/dada-usb-no-wdt.img        # xnuloader v3 UEFI 镜像
│   ├── kernels/
│   │   ├── kernel-stage-cell-en3f-fix33.xnup            # 旧稳态基线（无自动重启）
│   │   ├── kernel-stage-cell-en3f-fix33c-ipa-flush.xnup # 蜂窝 ipa-flush 独立对照
│   │   ├── kernel-stage-cell-en3f-fix33c-ipa-noarp.xnup # 蜂窝 ipa-noarp 独立对照
│   │   ├── kernel-stage-cell-en3f-fix38.xnup            # MDSS/DCS 诊断防护
│   │   ├── kernel-stage-cell-en3f-fix39.xnup            # 自动重启至 fastboot
│   │   ├── kernel-stage-cell-en3f-fix40.xnup            # 修复 ADSP SMMU 关机 panic
│   │   ├── kernel-stage-cell-en3f-fix41.xnup            # ★ 当前金基线（修相机下电冻结）
│   │   ├── kernel-stage-cell-en3f-fix42.xnup            # ★ fix41 + P1Cellular ipa-flush
│   │   ├── xnu-dada-v97i-cell-en3f-fix41.{macho,macho.json}
│   │   ├── xnu-dada-v97i-cell-en3f-fix42.{macho,macho.json}
│   │   └── ios26-ath12k-wifi7.o
│   └── ramdisks/
│       ├── ...audio21-fix27h.apfs       # 最稳老基线
│       ├── ...audio21-fix27p.apfs       # 27h + 旧注册器
│       ├── ...audio21-fix27aa-safari.apfs # persona 根因实锤诊断版
│       ├── ...audio21-fix30d.apfs       # ★ 无 Safari 补丁的功能金基线
│       ├── ...audio21-fix30e.apfs       # 30d + 旧注册器（抓到 0x0000490e 冻结）
│       ├── ...audio21-fix30f-gold.apfs  # 首次注入 libdada-mi-nopersona v1
│       ├── ...audio21-fix30g-webkit.apfs # v2 + 一次性 rebuild -> 5/5 ICLAppExtensionRecord
│       ├── ...audio21-fix30h-webkit.apfs # v3 + direct reg (-54) + byURL=OK
│       ├── ...audio21-fix30i-webkit.apfs # 实锤 enum total=854 wk=5 + LSPlugInKitProxy OK
│       ├── ...audio21-fix30j-gold.apfs  # 极简 v1 对照
│       ├── ...audio21-fix30k-safari.apfs # ★ libdada-wk.dylib（45.9°C / cl5=35 / FALLBACK OK）
│       └── ...audio21-fix30l-safari.apfs # ★ 当前手机运行中（带调用栈/RBS/NSError 钩子）
├── scripts/
│   ├── v97i-dsu-fixed/                 # 全部 build_fix*.py、patch_*.py、auto_run.py、wait_for_device.py、fix27y..27ah/、技术文档
│   ├── patches-waveB/                  # frame_core / gov_ease / prime_rest / layout / GPS
│   ├── patches-overnight/              # 快充 / 震动 / 相机 / GPS / 功耗温控补丁
│   ├── dada-fp-hal/                    # 指纹 HAL 相关脚本
│   └── codex-baseline/                 # Codex 非 DRM 基线脚本与文档（已排除 DRM 相关目录）
├── tools/usb_diag/                     # macOS IOKit USB 诊断 C 源码（EP0/EP0x01/EP0x81/Reconfig/Reset）
└── logs/                               # 本会话全部关键实机验证日志
```

### 关键产物速查 SHA-256

| 产物 | SHA-256 |
|---|---|
| `kernel-stage-cell-en3f-fix40.xnup` | `bc7767fab0263deaf765ecd99f631ce64e4ff21666a0c78b220d57be3fa5f099` |
| `kernel-stage-cell-en3f-fix41.xnup` | `a7dadb31c352db97958005c3435e28b51d67625996f36269e8314645ce516da5` |
| `kernel-stage-cell-en3f-fix42.xnup` | `679b303579578f839948a314d170534ab0cbdb9fdd97d223825b0918aef22fd9` |
| `audio21-fix30k-safari.apfs` | `167b0fb78cafb184da07933d8c3befdbc15925339d602a4d631d2254fee9be14` |
| `audio21-fix30l-safari.apfs` | `24689ec707379f82c69adacc1bd33cd319d38ce306726e0dc01420affd022b3f` |
