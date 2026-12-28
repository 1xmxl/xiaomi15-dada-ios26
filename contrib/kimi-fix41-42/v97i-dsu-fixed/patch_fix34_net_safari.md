# Item #8 深度审计：Wi-Fi Safari 网页加载失败 & 蜂窝 `pdp_ip0` 数据通路（`fix33` + `audio21-fix26`）

> **基于真机实测纠正后的前提**
> 1. `en0` Wi-Fi **能够正常连接**（`dwifi: ath12k: stage 6` 为正常稳态；`en1` 是蜂窝 IPA mux 4 虚拟网卡 `cell: en1 attached for IPA mux 4`，不是 Wi-Fi）。
> 2. 蜂窝**有信号格**，日志确认 `pdp_ip0` 已拿到 IPv4 (`172.27.71.182`)、IPv6 (`240e:...`)、DNS (`222.66.251.8`, `116.236.159.8`)；但 Safari 搜索建议**仅在 Wi-Fi 可用，蜂窝不可用**。
> 3. Wi-Fi 下 Safari 搜索建议（`com.apple.parsecd` HTTPS）正常，但**点开网页无法加载**。

---

## 一、已核实的二进制与日志基线事实

- `xnu-dada-v97i-cell-en3f-fix33.macho` 标记检查：
  - `b'necp_signid=1'` = **True**（来自 `build_fix21_kernel.py` → `build_fix33_kernel.py:144,172-185`）
  - `b'necp_signid: retrying'` = **True**
  - `b'ipa-v55: boot_init'` = **True**
  - `b'pdp_ip0 multi-TRE'` = **True**（`hakios_ipa_v55.c` Wave 8 `pdp_ip0` UL CH_DOORBELL coalescing）
  - `b'D109 RA mux='` = **True**（`dada_ap_ims.py`）
  - `b'Match PKR110'` = **False**、`b'dadawifi_txpace'` = **False** → **`v97i-dsu-fixed/dada_wifi7.patch` 并未合入当前 `fix33` 内核的 `ath12k` 对象**（`wifi-build.1FKSNvMh`）
- `logs/boot-fix33-fix26-after.log` 的时间窗口说明：
  - 该份日志采集时 **Wi-Fi 尚未关联**（line 5376/10631 `en0/Link = { Active = 0; }`，line 9662/10862 `dwlan: frames: 0 sent, 0 dropped, 0 received`）。
  - 历史上真正跑过 Wi-Fi 流量的日志是 `logs/boot-fix4b-sbloop.log`（`en0` 拿到 `192.168.50.132`，收发 **268k+ 帧**）。
  - 历史上启动过 `MobileSafari` 的日志是 `logs/boot-fix9-fix9-after.log` 与 `logs/boot-fix4e-apps.log`；**所有历史日志中 `com.apple.WebKit.*` 的运行时日志均为 0 行**（说明从未抓到打开网页时的串口现场）。
- `/etc/inject.conf` 注入核实（`logs/boot-fix33-fix26-after.log:1660`）：
  - `/redwood/n`（→ `/redwood/lib/libredwood26_persona.dylib`）已注入 `MobileSafari`、`com.apple.WebKit.WebContent`、`com.apple.WebKit.GPU`、`com.apple.WebKit.Networking`。
  - `/redwood/lib/libhakios-nofp.dylib`（`out/waveC/hakios_nofp.c:16-55`）仅注入 `MobileSafari`，**未注入** `com.apple.WebKit.*`，且仅拦截 `com.apple.fairplayd*` 返回 `1102`。
  - `/redwood/lib/libdada-mg-layout.dylib`（`out/waveC/dada_mg_layout.m:23-50`）仅注入 `MobileSafari`，仅在 `ArtworkDeviceSubType` 为 `nil` 时填 `2622`（无副作用）。
  - `/redwood/lib/libhakios-p3.dylib` 仅注入 `iconservicesagent SpringBoard`，**未注入** Safari/WebKit。

---

## 二、Part A 根因排序：Wi-Fi 下 `parsecd` 正常，但 Safari 网页打不开

### A1.【最高嫌疑 / 需真机现场证实】`com.apple.WebKit.*` XPC 子进程启动/沙盒/通信或渲染失败（尚无日志捕获）
- **证据缺口**：`logs/boot-fix9-fix9-after.log:11108-11243` 与 `logs/boot-fix4e-apps.log:11188-11824` 显示 `MobileSafari`、`webprivacyd`、`com.apple.Safari.History`、`SafariBookmarksSyncAgent` 均正常 spawn，但 **没有任何 `com.apple.WebKit.Networking` / `WebContent` / `GPU` spawn 记录**（此前测试可能仅停在启动页，未点进网页）。
- **关键风险点**：
  1. `kpersona_find_by_type() failed with ret -1 errno 3`（type 6）在几乎所有 XPC extension/service 启动时刷屏（`boot-fix9-fix9-after.log:11102` 等）。
  2. `redwood_net.c`（line 408）使用 `.flags = IFNET_INIT_LEGACY | IFNET_INIT_NX_NOAUTO`（无 Skywalk nexus）；`com.apple.WebKit.Networking` 走 `Network.framework` / HTTP/3 QUIC / `nw_connection` 时是否因缺少 Skywalk 或 XPC 权限/Mach lookup 失败而卡死，需要真机抓现场日志确认。
  3. 历史参考 `xiaomi15-dada-ios26/base-dada/userland/userland/rc.jobs.safari:2-3` 提示若 `HasExtendedColorDisplay` 返回 true，WebKit 会渲染到 10-bit surface 导致黑屏（现象会像“网页加载不出”），需用 `mg_test HasExtendedColorDisplay` 实测确认。
  4. `com.apple.Safari.History` / `BookmarksSyncAgent` 在 launchd 有重复 bootstrap 报错（`error = 17: File exists`，`boot-fix33-fix26-after.log:1947-1958`），但不会阻止网页网络请求；`com.apple.parsecd` 只有 2 条 plist importer 忽略键告警，不影响运行。

### A2.【已证实代码缺陷】`ath12k` Wi-Fi TX 队列上限仅 128 且无背压，突发流量静默丢包 2.4%–3.3%
- **源码证据**：
  - `cache/dada-v97i-1ec670d8.PYZjtkI1/deps/ath12kwifi/src/nw_sta.c:574-577`：
    `if (g_txq_n >= 128) return -2;`（队列仅 128 帧）
  - `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/hakios_dada_wlan.c:205-208`：返回非 0 时仅 `tx_dropped++` 并返回 `false`
  - `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/redwood_net.c:125-141`：`mbuf_freem(packet); return 0;`（**对 TCP/QUIC 协议栈完全静默丢包，无 ENOBUFS/流控背压**）
  - **真机实测丢包证据**（`logs/boot-fix4b-sbloop.log`）：
    - line 7692：`dwlan: frames: 175780 sent, 5890 dropped, 188127 received`（**3.35% TX 丢包**）
    - line 8570：`dwlan: frames: 267787 sent, 6332 dropped, 288712 received`（**2.36% TX 丢包**）
- **为什么 `parsecd` 能过而网页易卡**：`parsecd` 仅单个小 JSON HTTPS 请求；网页加载会并发建立数十个 TLS/HTTP2/HTTP3(QUIC) 连接与大帧突发，2.4%–3.3% 的无背压 TX 丢包（叠加 `dada_wifi7.patch` 未合入、`tx_eth()` 固定走 `IEEE80211_TX_CTL_HW_80211_ENCAP`）会触发严重重传/QUIC 退避。
- **注意**：`redwood_net.c:161` 还会静默丢弃 `> REDWOOD_NET_FRAME_MAX` (1514 B) 的 RX 帧；`ifnet_set_offload(ifp, 0)`（line 467）使用软件校验和，不存在错误硬件 offload 问题。
- **已排除**：`nw_sta.c:347` `to_eth()` 的 `static u8 eth[14 + 2000]` 和 `hakios_dada_wlan.c:134` `tx_frame` 均在各自单线程/互斥锁下访问（`net_tx_lock` 保护 `link_transmit`，`driver()` 单线程驱动 `nw_wifi_step()`）。

### A3.【已排除回归】`necp_signid=1`（`build_fix21_kernel.py`）对 iOS 26.6.2 (`23G90`) 为无害空操作
- `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/net/necp.h:271-272` 仅定义 `0x01`（`LOCAL_NETWORK`）和 `0x02`（`SUPPRESS_ALERTS`）；**`0x08`（`CHECK_SIGNING_IDENTIFIER`）是 Darwin 27 专属标志**，iOS 26.6.2 不会触发该 retry 分支。
- 逐行比对 `build_fix21_kernel.py:143-355` 与 `bsd/net/necp.c:9170-9234`：`has_app_id == true` 时逻辑一致，`has_app_id == false` 时仅置 `skipped_signing_id_only_policy = true` 并返回 `FALSE`（与原版一致），未引入回归。

### A4.【次要嫌疑】`CaptiveNetwork` 停留在 `Evaluate` + `en0` 无 Skywalk + `epoch`/DNS/QUIC
- `logs/boot-fix4b-sbloop.log:6321`：`State:/Network/Interface/en0/CaptiveNetwork = { Stage = Evaluate; WaitingOnUI = 0; }`（`captiveagent` 若未完成探测，部分 App/系统策略可能降级网络）。
- `epoch=1798285568`（2026-12-26）正常，且 `parsecd` HTTPS 已成功，**排除证书时间问题**。

---

## 三、Part B 根因排序：蜂窝有信号格 + IP/DNS，但 `pdp_ip0` 不通

### 关键事实先澄清（避免误诊！）
1. **IPA v5.5 / GSI / QMAPv5 / SMMU 数据平面是通的！**
   `logs/boot-fix33-fix26-after.log:3491-3698` 直接证明 `pdp_ip1` (`mux=2`, IMS) 完成了 **双向 TCP 5060 通信**（含 1360 B 上行、912 B 下行）：
   - `mpss-ipa: pdp_ip1 (mux=2) IPv6 -> UP (mtu=1500 blk=0)`
   - `mpss-ipa: pdp1 TX #1..3`（84 B / 60 B / **1360 B**）
   - `mpss-ipa: pdp1 RX #1..3`（72 B / 60 B / **912 B**）
   - `mpss-ipa: pdp_ip0 (mux=1) IPv4 -> UP (mtu=1500 blk=0)`、`IPv6 -> UP (mtu=1500 blk=0)`、`D109 RA mux=1 n=1 batch=1 ifnet_err=0`、`D108 DAD post-tx mux=1 ind5561=2`
2. **`State:/Network/Service/<uuid>/com.apple.CommCenter = { Available = 0; AvailableProtocols = 3; }` 不能单独认定为根因！**
   - 同一份日志里，**成功双向收发 SIP TCP 的 `pdp_ip1`（IMS）也同样是 `Available = 0; AvailableProtocols = 3;`**（line 5416 vs line 5422），同时 `PrimaryInterface = "pdp_ip0"`（line 5370-5371）与 `State:/Network/Global/DNS`（`__IF_INDEX__ = 4`）已正确写入。
3. **`en1` 保持 `Active = 0` 是预期设计！**
   - `v97i-dsu-fixed/dada_ap_ims.py:148-155` 在 `pdp_ip0`（`active & 1U`）被 CommCenter 占用时故意压住备用 `en1`（`mux=4`），避免双默认 PDN 冲突。它不会导致 `pdp_ip0` 不通。

### B1.【已证实代码缺陷 — 已给出最小修复】`pdp_ip0` (`mux=1`) 专属的 UL doorbell batch 尾部漏 flush
- **精确位置**：
  - `cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/hakios_ipa_v55.c:1953-1974`：`ipa_tx_should_defer_db_locked()` **仅对 `mux_id == 1` (`pdp_ip0`)** 且 `pkt_len >= 128` 推迟 `gsi_ring_ch_db(tx)`；`pdp_ip1` (`mux_id == 2`, VoLTE) 始终立即敲门铃！
  - `hakios_ipa_v55.c:4211-4213`（`ipa_pdp_output()`）与 `5798-5800`（`ipa_data_send_batch_host()`）：
    ```c
    if (batch_err && g_ipa.tx_ul_pending_tres > 0u) {
        (void)ipa_tx_flush_ul_batch_locked();
    }
    ```
    **仅在 `batch_err` 时才 flush！** 若 `batch` 最后一包无错误、长度 `>= 128 B` 且当时 `in_flight_hw >= 2`，`tx_ul_pending_tres` 会被留在未敲门铃状态，依赖前序 TRE 的 IEOB IRQ 补 flush（一旦 IRQ 提前消费完或被聚合，尾包就悬停卡死）。
- **已准备安全最小补丁**：`v97i-dsu-fixed/patch_fix34_net_safari.py`（已用 Python 3.12 通过语法与双态锚点校验：原始树 & `dada_ap_ims` 变换后）。
- **可立即真机 A/B 验证（无需重编内核）**：`sysctl -w hw.nx789j_ipa_ul_batch=0`（立即关闭 `pdp_ip0` UL 批处理并 flush 挂起 TRE）。

### B2.【高嫌疑 / 需真机对比】`pdp_ip0` 的 IPv4/IPv6 上行过滤规则、路由 (`Router = self/32`) 或 `IFF_NOARP` 被移除
- `pdp_ip1` 是 **IPv6-only**，而 `pdp_ip0` 是 **IPv4+IPv6 双栈**：
  - `State:/Network/Service/B2A18B2A-.../IPv4` 显示 `Addresses = ( "172.27.71.182" ); Router = "172.27.71.182"; SubnetMasks = ( "255.255.255.255" )`（点对点 `/32` 自指网关）。
  - `dada_ap_ims.py:398-399` 将 `pdp_ip0..3` 的 `IFF_NOARP` 替换成了 `IFF_SIMPLEX`（虽正常 P2P 输出不走 `in_arp.c`，但在 `dlil.c:4096` / `in_arp.c:938,2282` 中移除 `IFF_NOARP` 允许意外触发 ARP）。`patch_fix34_net_safari.py` 一并恢复 `IFF_NOARP`。
  - 需通过 `hw.nx789j_ipa_stats` 与 `netstat -rn` 检查：是 **Q6 UL filter/mux=1** 丢包、**`pdp_ip0` IPv4 路由** 异常、还是 **`CommCenter`/NECP** 将 `pdp_ip0` 判为不可用（例如 `scutil --nwi` 不包含 `pdp_ip0` 或 `Available = 0` 被 `networkd`/Safari 读取）。
- 已知次要异常：`State:/Network/Interface/pdp_ip0/IPv6` 的 `DestAddresses` 出现 `::ffff:ffff:ffff:ffff:0:0` / `ff07:0:7064:705f:6970:3100::`（XNU `in6_ifaddr` 未清零 P2P dst 字段），同样也出现在正常工作的 `pdp_ip1` 上，因此不是主因。

### B3.【需排除】`mpss-ipa` 上行 `tx_drops` / `drp_pdp` / `drp_qmap` / `pdp_v4_mask`
- 当前日志未打印 `sysctl hw.nx789j_ipa_stats`，无法直接看到 `pdp_ip0` 的 `tx_pkts`、`rx_pkts`、`drp_pdp`、`drp_qmap`、`ul_flt_v4_cnt`、`ul_flt_v6_cnt`、`ub_cnt`。开机抓一次即可一锤定音。

---

## 四、已产出的安全最小补丁

- 文件：[`v97i-dsu-fixed/patch_fix34_net_safari.py`](file://${DADA_WORKSPACE}/v97i-dsu-fixed/patch_fix34_net_safari.py)
- 作用（仅针对 `bsd/dev/hakios_ipa_v55.c`，未修改任何现有构建脚本/镜像/缓存）：
  1. `ipa_pdp_output()` 与 `ipa_data_send_batch_host()` 批尾无条件 `ipa_tx_flush_ul_batch_locked()`（消除 `pdp_ip0` UL 尾包挂起风险）。
  2. 恢复 `pdp_ip0..3` 的 `IFF_NOARP`（保留 `IFF_POINTOPOINT | IFF_MULTICAST | IFF_SIMPLEX | IFF_NOARP`）。
- 验证：`python3 v97i-dsu-fixed/patch_fix34_net_safari.py`（检查 base 与 post-`dada_ap_ims` 双态锚点唯一匹配）。

---

## 五、真机开机后必抓的最小诊断清单（一轮定位根因）

> 建议测试时在 cmdline 临时加上 `net_trace=100 net_names=1`（如空间不足可先用下面用户态命令）。

### 1. Part A — Wi-Fi 下 Safari 网页打不开
1. 连上 Wi-Fi，先确认底层连通性与 Extended Color：
   ```sh
   ifconfig en0
   scutil --nwi
   /redwood/bin/mg_test HasExtendedColorDisplay
   curl -v --max-time 8 https://example.com -o /dev/null
   ```
   - 若 `curl` **成功**：排除网络驱动/TLS/DNS，问题 100% 在 **Safari/`com.apple.WebKit.*`/渲染层**。
   - 若 `curl` **失败** 或超慢：重点看 `dwlan: frames: ... dropped` 与 `net_trace=100`（DNS/TCP/TLS/QUIC 哪个包卡住）。
2. 在 Safari 里点开 `https://example.com` 后立即抓：
   - 串口搜索：`MobileSafari`、`com.apple.WebKit.Networking`、`com.apple.WebKit.WebContent`、`com.apple.WebKit.GPU`、`SIGKILL`、`userabort`、`usertrap`、`failed lookup`、`kpersona`、`dwlan: frames:`、`RedwoodMetal`、`MiniIOSurface`
   - 若进程在跑：`ps -A | grep -E "Safari|WebKit"`
3. 如 `curl` 慢/丢包，同步验证 `ath12k` 的 `g_txq_n >= 128` 队列上限与 `dada_wifi7.patch`（后续需重编 `ath12k` 对象才能合入）。

### 2. Part B — 蜂窝 `pdp_ip0` 数据通路
1. 关掉 Wi-Fi，仅留蜂窝，依次执行：
   ```sh
   ifconfig pdp_ip0
   netstat -rn
   scutil --nwi
   sysctl hw.nx789j_ipa_stats
   curl -4 -v --interface pdp_ip0 --max-time 8 https://223.5.5.5 -o /dev/null
   curl -6 -v --interface pdp_ip0 --max-time 8 https://[2400:3200::1] -o /dev/null
   curl -v --max-time 8 https://example.com -o /dev/null
   ```
2. **立即做零重编 A/B 测试**（直接验证 B1 `pdp_ip0` UL batch 尾包挂起缺陷）：
   ```sh
   sysctl -w hw.nx789j_ipa_ul_batch=0
   curl -v --max-time 8 https://example.com -o /dev/null
   sysctl hw.nx789j_ipa_stats
   ```
3. 判读矩阵：
   - `hw.nx789j_ipa_ul_batch=0` 后立刻通 → **B1 实锤**，直接将 `patch_fix34_net_safari.py` 接入 `build_fix34_kernel.py`。
   - `curl -6` 通、`curl -4` 不通 → **IPv4 专属问题**（`IFF_NOARP`/自指 `/32` 路由/Q6 UL v4 filter）。
   - `curl -4` / `-6` 都通，但 Safari 搜索建议不通 → **`CommCenter` `Available = 0` 或 `scutil --nwi` / `NECP` 策略拦截**，而非 IPA 内核通路问题。
   - `curl -4` / `-6` 都不通 → 看 `hw.nx789j_ipa_stats` 的 `tx_pkts/rx_pkts/tx_drops/rx_drops/drp_pdp/drp_qmap/ul_flt_v4/v6` 定界到 TX/RX/Q6 过滤规则。
