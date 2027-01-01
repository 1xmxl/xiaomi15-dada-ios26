# 小米 15 · iOS 26 移植总进度与协作者拉取清单

本文基于本地历史会话日志、版本报告和当前仓库内容整理，截至 **2027-01-01（V116 实机验收与 B 槽 8 核 10.27 GiB 固化）**。目标是让协作者拉取仓库后能看清哪些功能已完成、哪些仍待解决，以及还缺哪些需要本地准备的外部材料。

## 一、功能完成状态

### 已完成并有实机证据

| 模块 | 状态与证据 | 相关位置 |
| --- | --- | --- |
| 基础启动与全 8 核 | 已在小米 15（dada）上启动原生 iOS 26.6.2（23G90），2026-12-06、2026-12-09 及 2027-01-01 V116 实机确认全 8 核进入桌面 | `base-dada/`、`current/`、`versions/dada-port116/` |
| 免电脑 B 槽 8 核 10.27 GiB 固化启动（V115 / V116） | **2027-01-01 已实机完成 V116 固化验收。** `boot_b` 刷入 `dada115-autoboot.img`、`darwin` 分区 LBA `5,061,120` 写入 27,444 块 `v116-standalone-8core-10g.img` 并通过双端 SHA-256 回读，实机通过拔线冷启、息屏静置 1 分钟喂狗正常唤醒、墙插充电器脱机开机与 3 秒 USB 救援窗口，A 槽原厂安卓保持完整 | [V116 固化报告](../versions/dada-port116/V116-实机验收与8核固化报告.md)、[docs/AUTOBOOT.md](AUTOBOOT.md) |
| 多段扩容 10.27 GiB 与精确内存口径（V108 / V114 / V115 / V116） | **2027-01-01 实机跑通。** 同一内核支持 7.75 / 9.88 / 10.27 GiB，实机识别 `10,519 MB`（`page size 16384`），V115 修复扩展段释放后 `vm_page_wire_count` 虚高 1,304 MiB 及 Jetsam 阈值日志，V116 实机开机 `wired 1,121 MB`、可用 `7,905 MB`，真实杀后台线 `824 / 412 MB` | `versions/dada-port115/work/dada_vm.inc`、`versions/dada-port116/` |
| 桌面、壁纸扩展、传感器与 ADSP 流畅度治理（V112–V114） | **2027-01-01 实机验收通过。** `po.dylib` 补齐 15 项壁纸扩展并修正 23G90 PNG 工厂 ABI、`scene114` 对 `SpringBoard` 零延迟前景重激活环路实施有界指数退避、磁力计低精度调至 12,000、ADSP 补齐 QMI 校验。V116 实机静置 `SpringBoard` 降至 `24.8 ms / 5.1 s`，整机静置 `7,491 ms / 15 s`，温度 `30–33°C` 全程 `tier=0` | `versions/dada-port113/`、`versions/dada-port114/`、`versions/dada-port116/` |
| “设置”退出看门狗 `0x8badf00d` 治本修复（V115 / V116） | **2027-01-01 实机验收通过。** V115 抓栈锁定 `Preferences` 退后台死卡在 23G90 `-[CBXpcConnection _sendBarrier]`（`CoreBluetooth+0x770e8`），V116 在 `libdada-icon-flat.dylib` 加入五重守卫精准跳过阻塞，实机三次启动全部命中 `D116 CB` 并正常 `exit(0)`，零 `0x8badf00d` | `versions/dada-port116/work/cb_barrier116.h`、`versions/dada-port116/work/cb_barrier116.inc` |
| 全屏显示、120 Hz 与图形显存回收（V106c–V116） | 面板全高 `1206 x 2670`、`dadascan=1`、`fb_hz=120`、6 槽动态零拷贝、`MiniIOSurface` 12 字节头 ABI、双队列抢占与混合着色器缓存预热均稳定运行。V116 实机操作后 `backboardd` 本地显存从峰值 `841 MB` 自行回落至 `676 MB`（`bo=894 MB`） | `versions/dada-port110/`、`versions/dada-port116/` |
| 双摄预览与拍照（OVX9100 / OV32B40） | 后摄与前摄在 V104d 至 V116 完成方向、Bayer 顺序与停流断电闭环，V116 实机两次开关相机后均正常硬件下电 | `versions/dada-port107/staged-camera/`、`versions/dada-port116/` |
| CPU 性能与 Geekbench 6（V114） | V114 加散热风扇在 7.75 GiB 档跑出 Geekbench 6 单核 `2,115` / 多核 `7,081`（较 V110 的 `1,873 / 4,633` 显著跃升），10.27 GiB 档成绩持平且零崩溃 | `versions/dada-port114/`、`versions/dada-port116/V116-实机验收与8核固化报告.md` |
| 触控、按键、音频、触感、电池与系统应用注册 | 已在日用配置中启用并运行。19.2 MHz 触控配置、`dadagauge`、`dadaamp`、`dadaaudio=2`、`dadamic=3`、电池温控与 53 个系统应用及 Geekbench 5/6 持久化注册均已跑通 | `current/v97i-from-base.patch`、`versions/dada-port109/` |
| 独立基带注册 | V97b 独立注册模式在 A 槽临时启动中于第 5、20、50 秒三次均注册到 `NR5G-SA` 且分组域附着，关停后 EFS LUN5 零改写 | `versions/dada-port97b/report.md` |
| 恢复原厂安卓容量 | 2026-12-22 已在测试机上验证可移除 `darwin` 与 `var` 分区、恢复原主备 GPT 并扩容 `userdata` 收回空间 | 本机备份记录 |

### 仅离线完成或待后续补充

| 项目 | 当前情况 |
| --- | --- |
| B 槽永久 `slot-successful:b` 标记 | V116 已在 B 槽完成脱机冷启、息屏 1 分钟与墙插开机实测，但当前 `slot-successful:b` 仍为 `no`（重启计数由 7 次递减），后续需按需写入成功标志避免重启耗尽后自动回切 A 槽 |
| GPU LLCC 广播实验开关（`--gpu-llcc`） | V110 起默认关闭，保留 SCID 9 受控入口，未在实机启用广播 MMIO |
| 8 核同主核主动 CL5 深睡 | 为规避 `psci_smp.c` 记录的副核启动竞争，8 核同主核模式保持 PC 模式（保留 C4、禁用主动 CL5），优先保证稳定唤醒与待机 |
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
