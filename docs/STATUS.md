# 小米 15 · iOS 26 移植总进度与协作者拉取清单

本文基于本地历史会话日志、版本报告和当前仓库内容整理，截至 **2026-12-31（V107 / V107-RAM-Max）**。目标是让协作者拉取仓库后能看清哪些功能已完成、哪些仍待解决，以及还缺哪些需要本地准备的外部材料。

## 一、功能完成状态

### 已完成并有实机证据

| 模块 | 状态与证据 | 相关位置 |
| --- | --- | --- |
| 基础启动与全 8 核 | 已在小米 15（dada）上启动原生 iOS 26.6.2（23G90），2026-12-06 和 2026-12-09 日志确认 `8 of 8 processors are running` 及全 8 核进入桌面 | `base-dada/`、`current/` |
| 免电脑 B 槽引导启动 | **2026-12-09 已实机跑通。** `boot_b` 刷入自启引导器、`darwin` 分区写入 `DADABOOT` 镜像并补齐 `vendor_boot_b`、`init_boot_b`、`dtbo_b`、`imagefv_b` 后，拔线等待 3 秒即可自动拉起全 8 核 iOS，A 槽原厂安卓保持完整 | [docs/AUTOBOOT.md](AUTOBOOT.md)、[Release dada-autoboot-v1](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/dada-autoboot-v1) |
| 全屏显示与 120 Hz | 已从 2622 修正到面板全高 `1206 x 2670`，`dadascan=1`、`fb_hz=120` 和零拷贝扫屏均在实机运行。V107 合入双队列抢占、跨队列等待修正和混合着色器缓存预热 | `current/v97i-from-base.patch`、`versions/dada-port107/` |
| 图形内存治理（V106c / V107） | **2026-12-31 实机复核通过。** 退出相机后图形缓冲区总量从 V105m 的 3,445 MiB 降至 321 MiB，每进程 960 MiB 大块常驻未再复现 | `versions/dada-port107/V106c-手测审核.md` |
| 内存扩容至 9,151 MiB（V107-RAM-Max） | **2026-12-31 实机跑通。** 修复 `ramfs_pages_0` 申请超过 ARM64 单次 2 GiB KVA 限制导致的启动崩溃，单连续窗口扩至 `0x23c000000`（9,151 MiB 可用，开机空闲加文件缓存可用 6,607 MiB），实机 UEFI 报告总 type 7 空闲 11,100 MB | `versions/dada-port107/ramfs.patch`、`versions/dada-port107/work/dada_window.h` |
| 双摄预览与拍照（OVX9100 / OV32B40） | 后摄与前摄在 V104d 至 V107 完成方向、Bayer 顺序与停流断电闭环，退出相机后硬件断电并停止出帧 | `versions/dada-port107/staged-camera/` |
| 触控、按键、音频、触感、电池 | 已在日用配置中启用并运行。CS40L26A 触感、`dadagauge`、`dadaamp`、`dadaaudio=2`、`dadamic=3` 和电池温度与充电保护已接入 | `current/v97i-from-base.patch`、`versions/dada-port107/` |
| GPU / Metal / Turnip | 已接通 Adreno 830 硬件完成中断、GMEM 分块渲染、Turnip 同步与 `RedwoodMetal` 桥接。历史实测 Geekbench 5 最高记录见 [README.md](../README.md)（V93 为 `1816 / 6338 / 19153`，V96b CPU 为 `1837 / 6839`） | `versions/dada-port83/`、`versions/dada-port86/`、`versions/dada-port93/`、`versions/dada-port107/` |
| 系统应用与 Geekbench 注册 | 原生 `arm64e` 工具已实机注册 53 个缺失系统应用。V107 实机完成 Geekbench 5.4.4 与 6.1.0 安装、重启持久化注册与运行 | `current/userland/extras/dada_register_apps.m`、`versions/dada-port107/work/install_gb107.c` |
| 独立基带注册 | V97b 独立注册模式在 A 槽临时启动中于第 5、20、50 秒三次均注册到 `NR5G-SA` 且分组域附着，关停后 EFS LUN5 零改写 | `versions/dada-port97b/report.md` |
| 恢复原厂安卓容量 | 2026-12-22 已在测试机上移除 `darwin` 与 `var` 分区，恢复安装前主备 GPT 并扩容 `userdata` 收回约 64 GB 空间，用户已核对安卓正常 | 本机备份记录 |

### 仅离线完成或待实机复测

| 项目 | 当前情况 |
| --- | --- |
| V110 第一轮实机测试与问题定位（默认 7.75 GiB + `--diag`） | **2026-12-31 已完成第一轮实机开机与手测加 Geekbench 6 跑分（单核 1873 / 多核 4633）。** 实机验证通过 `touch_v53_bind=1`、`cmcapture_v53_bind=1`、`PosterBoard` 7/7 挂钩零崩溃、`mobileassetd` 零 `SIGTRAP`、`Preferences` 零超时、`F21=0`、DPU 零拷贝 4,606/4,609 命中与 `D108`/`D110` 诊断完整输出。同时定位出四个待修问题（见 `versions/dada-port110/V110-r1-实机测试报告.md`），包括 `SpringBoard[9]` 持续 176% CPU 满载与 `wifid` 587 次应用状态变更、USB 充电下 `mca - bq` 温差 6.0 至 7.3°C 撞破 5°C 上限退回 `mca=42°C` 触发 T2/T3 降频、`d96_covered[1]` 在 413/414 次有效复用下拒频 1,948 次加 `Prime ramp` 阻尼 7,788 次，以及亮屏三路传感器持续 50 至 60 Hz 泵送与 `nw_wifi_step()` 263 ms 单步阻塞 |
| V110 IOSurface 12B ABI、Spotlight、GPU W58/LLCC、Wi-Fi 与诊断补全 | **2026-12-31 已完成离线构建、双链一致性、GCC/Clang 全套主机回归与独立审计（大内存扩展档与 `--gpu-llcc` 仍待实机验证）。** 在保留 V108/V109 全部改动基础上，修复 `MiniIOSurface.cpp` selector 9/10/11 的 23G90 12 字节头 ABI 与 bulk 附件全路径 `valuesSize` 同步、为 `Spotlight` 增加独立 4 方法 `SBIconImageView` 平面位图修复（`RW_SPOTLIGHT_ICON_FIX=0` 可关）、合入按双环提交起始时间判定的加固版 GPU W58 低帧率过滤（默认开启，`dadagpu_w58=0` 可关）、加入默认关闭且省略单 bank 读的加固版 GPU LLCC v6（`--gpu-llcc` 仅激活 SCID 9，具备四态所有权与 GBIF 回读回滚）、加入保守 8 ms Wi-Fi 暗屏未关联退避（`wifi_dark_unjoined_ms=0` 可关）、扩展 `--diag`（CPU D96/W52/Prime 阻尼、IMU/WAIT/GLINK、Wi-Fi 耗时细分与四条驱动物理地址路径统计），并新增基于真实充电源码抽取的 MCA ACK 故障注入回归套件（`versions/dada-port110/`） |
| V109 触摸时序、Image4、PosterBoard、传感器 V2 与 Jetsam | **2026-12-31 已完成离线构建、双链一致性和全套主机回归（待实机验证）。** 在保留 V108 全部改动的基础上，新增 19.2 MHz `V53.Touch.plist` 只读 `bindfs` 挂载、移植并增强 `PosterBoard` 空 URL 防护（`po.dylib` / `libredwood26_poster.dylib`）、在 `GenericARMPE::start` 缺失时补齐四项 Image4 属性与 `/chosen/manifest-properties`、按 `dada_imu_orient=1` 放开正式 V2 运动快照并增加 `--diag` ADSP 空轮询计数，以及同步更新内核双份与内存盘 `com.apple.jetsamproperties.V53.plist` 中键盘与通话记录限额（`versions/dada-port109/`） |
| V108 多段扩容、CPU 与 Wi-Fi 优化 | **2026-12-31 已完成离线构建、双链一致性和全套主机回归（待实机验证）。** 同一套内核支持默认 7.75 GiB、高地址多段约 9.88 GiB（10,119 MiB）及含低地址约 10.27 GiB（10,519 MiB），采用 32 页启动页表、2 MiB L2 块映射、紧凑页索引与精确物理内存分类。同步修复 F21 短采样重复记账、新增双传感器有界补偿与 12 秒轮末原子快照、加入 Wi-Fi 32 轮或 1.5 毫秒让出预算与长帧分段定位（`versions/dada-port108/`） |
| V97i B 槽免电脑自启 | V97i 目前只做过插线 USB 临时启动。测试机 2026-12-22 已删除双系统分区，新 ROM 写入 B 槽自启仍待复测 |
| en3f 内核改动与 audio21 | @PdyLZY 提供的源码、补丁和 Mav25 固件合并脚本已合入 `current/en3f-audio21/`，完成 21 份源码变换和离线合并核对。全量链接、插件重编和真机启动仍待验证 |
| 全新环境从 IPSW 到启动 | [docs/BUILD-23G90.md](BUILD-23G90.md) 和 `tools/build_23g90.py` 已上传，并已在本地通过合成样本测试和 `ipsw.exe` 核对 ExclaveOS 解密。尚未在全新 Linux 环境完成四卷挂载、`system.apfs` 全量构建、内核全量链接和真机启动 |
| V97a 图标复用修复 | 提前初始化 IOSurface 版本号，主机模拟 16384 例通过，高负载图标消失与偶发闪屏仍待真机验收 |
| V97 日用功耗与触控轮询退避 | 已完成模拟测试和离线核对，缺少同负载功耗对照和峰值测试 |
| V97i 峰值跑分 | 尚未测量 V97i 的 Geekbench 5/6 成绩 |

### 尚未完成与已知问题

| 项目 | 情况说明 |
| --- | --- |
| iOS 接管蜂窝网络（桥接） | V97i 桥接 A 槽已实现三次采样主卡就绪、第 50 秒搜网，但约第 53.87 秒出现基带复位，三次均未注册。移动数据、VoLTE/VoNR、短信和电话均未验证 |
| 图标消失、偶发闪屏、控制中心卡顿 | V84 至 V86 有所改善，高负载下图标偶发消失、闪屏以及控制中心和子菜单掉帧仍未彻底闭环 |
| A18 同口径性能与长期稳定性 | 尚未完成 V97i 长期日用稳定性、温升和发热降频的全面验收 |
| USB 调试日志与真 8 核并存 | 真 8 核模式下 CPU 0 已交给 iOS 内核，USB 实时 `oem log` 不可用。排障须插线停留在 `xnuloader` 改推 7 核调试包（带 `bootcpu=2`），或切回 A 槽安卓 |
| 独立于原构建缓存的完整链接 | 历史上部分对象沿用了原 Linux 构建机的目标文件、外部 ath12k 对象与私有路径。全新机器从零复现完整链接仍缺统一自动化流程 |

## 二、GitHub 已有内容与四组 Release

| 入口 | 包含内容 |
| --- | --- |
| 源码仓库（`main` 与 `build/23g90-local`） | 完整补丁与源码快照、`current/`、`versions/`、`tools/`、`docs/`、`base-dada/`、`early-build/` |
| [dada-autoboot-v1](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/dada-autoboot-v1) | 独立 `DADABOOT` 制作工具 `dada-autoboot-tool.zip`、免电脑 B 槽自启引导器 `ios26-dada-final-boot-b-autoboot.img`、手动 USB 引导器 `ios26-dada-final-boot-b.img` |
| [v97i-dsu-preview](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/v97i-dsu-preview) | V97i 开发包 `V97i-devkit.zip`（`dada92-usb.img`、`dada97i-daily.bin`、改包脚本和校验工具） |
| [aea-23g90-v1](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/aea-23g90-v1) | Node.js 版 AEA 解密脚本包 `AEA-23G90.zip`（须使用者本地提供密钥） |
| [en3f-usb-no-wdt-20261225](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/en3f-usb-no-wdt-20261225) | @PdyLZY 提供的 en3f USB 临时引导镜像 |

## 三、本次补上传的源码与仍欠缺的外部材料

### 本次已补上传

- 将 `build/23g90-local` 相对 `main` 多出的 21 个文件同步到 `main`，确保默认 `git clone` 即可获得全部文档、构建脚本和开发工具。
- 新增 `tools/autoboot/`（`build-final-rom.py`、`build-manual-disk-candidate.py`、`build-ios26-wifi.py`），补齐 B 槽免电脑自启和 `oem write-rom` 的引导器补丁源码。
- 新增 `current/userland/extras/`（`dada_register_apps.m`、`dada_settings_fix.m`、`dada_swift_clock.c`、`dada_import_photo.m`、`dada_install_geekbench.m` 及配套权限 plist）。
- 在 [docs/BUILD-23G90.md](BUILD-23G90.md) 补充使用开源工具 `blacktop/ipsw` 处理官方 23G90 `.dmg.aea` 的说明。

### 无法上传到 GitHub、须协作者本地准备的材料

| 材料 | 不能上传的原因 | 协作者获取方式 |
| --- | --- | --- |
| Apple `iPhone18,1` 26.6.2（23G90）IPSW | 苹果版权固件，体积约 10.7 GiB | 运行 `python3 early-build/download_ipsw.py` 从苹果官方直链拉取 |
| 三个 `.dmg.aea` 对称密钥 | 不公开分发受保护固件密钥 | 安装开源工具 `blacktop/ipsw`（原环境使用 `3.1.752`），从官方 IPSW 提取三个 `.dmg.aea` 后执行 `ipsw fw aea --key <文件名>` 或 `--fcs-key`。三份文件头均指向同一个 Apple 公开 `com.apple.wkms.fcs-key-url` |
| 解密后的四个 DMG / 完整的 `system.apfs` | 体积约 9–19 GiB 且包含苹果系统文件 | 在本地按 [docs/BUILD-23G90.md](BUILD-23G90.md) 生成，或参考 `dsu` 槽位方案 |
| 小米设备专用固件（Wi-Fi、ADSP 音频、蓝牙、GPU、基带 `modemfirmware`、B 槽原厂 `vendor_boot_b`/`init_boot_b`/`dtbo_b`/`imagefv_b`） | 厂商专有固件 | 从自己小米 15（dada）的官方刷机包或已解锁设备中提取 |
| iOS SDK、arm64e 工具链（Clang 21、`cctools ld64`、修正后的 `iig`、`rcodesign`、`apfs-fuse`） | 外部大体积工具链或专有 SDK | 自行安装，构建入口和版本要求见 [docs/BUILD-23G90.md](BUILD-23G90.md) |
| 原构建环境的 `.o` 目标文件与增量链接缓存（如 `ios26-ath12k-wifi7.o`、`dada-camera-stock/`） | 仅保存在原 Linux 工作盘中，未全量从零复现 | 可配合 `current/README.md` 与 `current/en3f-audio21/README.md` 对照源码，或自行搭建完整交叉编译链重编 |
| 个人设备数据、序列号、原始手机日志 | 隐私保护 | 不应提交到仓库 |

## 四、协作者从拉取到运行的最短路径

1. **只改启动脚本、RAM 盘或已有内核并在手机上测试**。拉取默认分支，下载 [v97i-dsu-preview](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/v97i-dsu-preview) 的 `V97i-devkit.zip`，按 [docs/PHONE-TEST.md](PHONE-TEST.md) 操作。
2. **启用免电脑 B 槽引导启动**。下载 [dada-autoboot-v1](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/dada-autoboot-v1) 的 `dada-autoboot-tool.zip`，在已有双系统 `darwin` 和 `var` 分区及完整 B 槽原厂分区的设备上，按 [docs/AUTOBOOT.md](AUTOBOOT.md) 封装并写入 `DADABOOT` 镜像。
3. **从官方 23G90 IPSW 重建系统卷**。按 [docs/BUILD-23G90.md](BUILD-23G90.md) 拉取 IPSW，准备明文 DMG 和依赖后执行 `tools/build_23g90.py`。
4. **修改内核或用户空间源码**。参照 [current/README.md](../current/README.md) 合并干净的 `xnu-12377.121.6`，用户空间补丁与辅助源码位于 `current/userland/`、`current/userland/extras/`、`current/en3f-audio21/`。
