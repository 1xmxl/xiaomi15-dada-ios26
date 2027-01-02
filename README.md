# 小米 15 · iOS 26 移植

**[V98 三槽与六槽显示对照测试](docs/V98-DSU.md)**。实验分支使用 USB 临时引导和 23G90 DSU，尚未通过真机验收。

**[项目总进度、已完成与未完成清单及缺项说明](docs/STATUS.md)**。默认分支 `main` 已同步全部文档、构建脚本与工具。

**[本项目支持免电脑引导启动](docs/AUTOBOOT.md) · [下载免电脑引导制作工具（dada-autoboot-tool.zip）](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/download/dada-autoboot-v1/dada-autoboot-tool.zip)**。B 槽刷入自启引导器并在 `darwin` 分区写入 `DADABOOT` 镜像后，开机拔线 3 秒即可自动拉起 iOS（2027-01-01 已用 V116 在 B 槽完成 8 核 10.27 GiB 脱机固化实机验收，A 槽原厂安卓完整保留）。

**[下载 V97i 开发包](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/download/v97i-dsu-preview/V97i-devkit.zip) · [修改代码、重新打包和手机测试](docs/PHONE-TEST.md)**。真机需要匹配的 23G90 系统卷。预览版尚未完成真机验收。

**[本地构建 23G90 系统卷和 V97i 启动包](docs/BUILD-23G90.md)** · **[AEA 解密脚本包（aea-23g90-v1）](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/aea-23g90-v1)** · **[en3f USB 引导镜像](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/en3f-usb-no-wdt-20261225)**。系统卷由开发者在本地生成。完整固件构建和真机启动仍待验证。

**[协作看板与任务认领](https://github.com/1xmxl/xiaomi15-dada-ios26/issues/1)** · [协作指南和团队名单](CONTRIBUTING.md) · [新建任务或反馈问题](https://github.com/1xmxl/xiaomi15-dada-ios26/issues/new/choose)

小米 15（dada，SM8750），iOS 26.6.2（23G90）。当前归档已更新至 **V116（实机已通过 7 核诊断验收与 B 槽免电脑 8 核 10.27 GiB 脱机固化）**（截至 2027-01-01），V107 至 V116 完整脱敏源码与审计记录分别位于 [versions/dada-port107](versions/dada-port107) 至 [versions/dada-port116](versions/dada-port116)。

**[V116 实机验收与 8 核固化报告](versions/dada-port116/V116-实机验收与8核固化报告.md)** · **[V116 离线与审计记录](versions/dada-port116/V116-离线记录.md)** · **[V115 离线记录](versions/dada-port115/V115-离线记录.md)** · **[V114 离线记录](versions/dada-port114/V114-离线记录.md)** · **[V112 诊断与 V113 方案](versions/dada-port112/V112-实机诊断与V113方案.md)** · **[V110 第一轮实机测试报告](versions/dada-port110/V110-r1-实机测试报告.md)** · **[核对 V97i 基线源码和启动包](current/README.md)**

[en3f 内核改动、audio21 源码与 Mav25 固件处理](current/en3f-audio21/README.md) · 由 @PdyLZY（SkyLZY-233）提供。

只使用 Apple 系统镜像和基础启动脚本，触摸和 GPU 可能已工作，其他 V97i 改动不会自动合入。首版归档缺少部分内核、文件系统和用户空间源码。新版可从干净 XNU 源码合并补丁，已核对 175 个文件。完整链接、组装 RAM 盘及在新环境启动仍未验证。

[各版索引](docs/VERSIONS.md) · [当前内核来源](docs/CURRENT.md) · [V97i 修改说明](versions/dada-port97i/report.md) · [验证状态及镜像散列](versions/dada-port97i/status.json)

## 当前结果

| 项目 | 已有证据 | 尚待确认 |
|---|---|---|
| 显示与桌面流畅度 | V110 修正 `MiniIOSurface` 12 字节头 ABI 与 Spotlight 图标，V113 补全 15 个壁纸扩展 PNG 工厂，V114 加入 `scene114` 场景重激活退避，V116 静置 `SpringBoard` CPU 降至 `24.8 ms / 5.1 s`、整机 `7,491 ms / 15 s` | 极端高负载长帧与暗屏功耗长测 |
| 图形内存 | V116 实机多应用与相机切换后 `backboardd` 本地显存从峰值 `841 MB` 自行回落至 `676 MB`（`bo=894 MB`），每进程 960 MiB 异常常驻未复现 | 多小时重负载长测 |
| 内存扩容与口径 | V108–V115 落地多段物理内存并修复 `wired` 虚高 1,304 MiB 及 Jetsam 阈值日志，V116 实机识别 `10,519 MB`（`10.27 GiB`），开机 `wired 1,121 MB`、可用 `7,905 MB`，真实杀后台线 `824 / 412 MB` | 长期重负载下内存压缩行为 |
| 双摄 | 后摄 OVX9100 与前摄 OV32B40 实机支持预览、拍照、方向校正、停流与硬件断电（[V116 报告](versions/dada-port116/V116-实机验收与8核固化报告.md)） | 夜景画质与长时录像 |
| CPU 性能、温控与设置稳定性 | V114 加散热风扇 Geekbench 6 实测单核 `2,115` / 多核 `7,081`（10.27 GiB 持平），V116 精准修复 `Preferences` 退后台 `CoreBluetooth _sendBarrier` 死等，三次退出零 `0x8badf00d` | 无散热长时间高负载温控表现 |
| B 槽 8 核脱机固化 | V116 在 B 槽刷入 `dada115-autoboot.img`、`darwin` 写入 10.27 GiB 8 核 `DADABOOT`，实机通过拔线冷启、息屏 1 分钟喂狗唤醒、墙插充电器开机与 USB 救援，A 槽原厂安卓完整保留 | 按需为 B 槽写入永久 `successful` 标志 |
| 独立注册 | [V97b](versions/dada-port97b/result97b.json) 在第 5、20、50 秒均注册 NR5G-SA，分组域已附着 | 用户数据会话、短信和语音 |
| iOS 接管 | [V97i](versions/dada-port97i/report.md) 三次主卡就绪，第 50 秒搜网，约第 54 秒复位 | 注册、移动数据、短信和语音 |

V97i 依据 23G90 的主副槽字段分别解析请求。只在明确选择第一槽、卡状态及其他检查均通过时，允许一次主应用会话请求。不会提交 PIN。独立注册和 iOS 桥接各自使用独立配置，诊断窗口结束后均关闭基带。桥接配置为节省参数长度，使用现有的 1100 MHz GPU 默认值。CPU、GPU 调频逻辑和温控未在本轮修改。

## 性能记录

Geekbench 5 实机读数。空白项未记分。不同版本和不同轮次的成绩不可合并为同一轮结果。

| 版本 | CPU 单核 | CPU 多核 | Metal |
|---|---:|---:|---:|
| V86 | 1616 | 5206 | 12980 |
| V93 | 1816 | 6338 | 19153 |
| V94 调度诊断 | 1737 | 6154 | |
| V95 | 1780 | 6224 | |
| V96b | 1837 | 6839 | |

Geekbench 6 实机读数（7 核 USB 模式对照，不同散热与诊断配置单列）。

| 版本与条件 | CPU 单核 | CPU 多核 | 说明 |
|---|---:|---:|---|
| V110（7.75 GiB、`--diag`、无外部散热） | 1873 | 4633 | 修复 `SpringBoard` 空转与壁纸风暴前基线 |
| V114（7.75 GiB、无采样、加风扇散热） | 2115 | 7081 | 同期 10.27 GiB 档跑分持平，高峰仍余 5,523 MB 可用 |

## 本地编译最新版说明

`versions/dada-port116/work/` 保存了完整脱敏补丁、用户态 dylib 源码、引导器生成脚本与主机回归测试。若要在本地从源码编译最新版内核和组件，需要在 Linux 环境（物理机、虚拟机或 WSL2）备齐以下条件后，按脚本中的占位符（`LOCAL_USER`、`BUILD_USER`、`BUILD_HOST`、`LOCAL_BUILD_KEY`）替换为你本机路径再运行。

- Clang 21、LLD 21、支持 `arm64e` 的 Darwin `ld64` 链接器、iOS SDK、Python 3 及 GCC/Clang ASan/UBSan/TSan 运行库。
- 自行准备干净 XNU 源码与本地 23G90 系统卷构建素材（仓库不含 Apple 受版权保护二进制、IPSW 或厂商固件）。
- 历史上增量链接脚本部分沿用了原 Linux 构建缓存中的基线对象文件，全新环境从零全量编译需先配合 [docs/BUILD-23G90.md](docs/BUILD-23G90.md) 与 [tools/prepare_v97i.py](tools/prepare_v97i.py) 准备好干净 XNU 基线对象。

## 离线验证

在有 Python 3、GCC、G++、Clang 21、Clang++ 21 及 GCC 地址和未定义行为检查运行库的 Linux 环境中执行以下命令。

```sh
python3 tools/offline_check.py
```

该命令把测试输入复制到临时目录，运行 9 组主机回归，无需手机、固件或网络。覆盖通道重开、Sahara 传输、QMUX、双槽映射、会话状态与异常输入。通过仅证明这些代码路径符合测试预期。原构建环境另有[双链接](versions/dada-port97i/build.log)、[五份镜像回拆](versions/dada-port97i/check97i.py.log)及[布局检查](versions/dada-port97i/layout.log)记录。

## 归档范围与依赖

- [base-dada](base-dada) 保存基于 [小米 15 上游 f1ae906](https://github.com/superboyyy/hakios-arm64e-dada/tree/f1ae906fcc43ba8f763663257724ba938fb820ab) 的本地源码快照。许可见 [NOTICE](base-dada/NOTICE.md) 和 [notices](notices)。
- [early-build](early-build) 保存早期构建、显示、性能分析及图形实验工具。早期仅保留镜像的版本无法从镜像推回完整源码。
- [versions](versions) 保存 V64 至 V97i 各阶段留存的源码、补丁、构建和核验脚本、选取的编译清单、实测摘要及离线结果。实验分支并非全部生效，实际输入以 [V97i 链接清单](versions/dada-port97i/radio97i.filelist) 为准。另见 [V92 引导器](versions/dada-port92/dada92.c)、[Metal 插件](versions/dada-port86/RedwoodMetalPlugin.mm) 和 [V93 编译参数调查](versions/dada-port93/recovered93.json)。
- 参考 [红魔 NX789J](https://github.com/GIT-LINCC/nx789j-hakios-ios26) 和 [K90](https://github.com/iola1999/hackios-xnu-kernel) 的实现，具体变更见版本报告。各上游保留原许可。
- 仓库不含 IPSW、系统卷、厂商固件、签名材料、设备标识、原始手机日志、编译产物或第三方图形验证样例全集。历史文档中的部分链接只在原工作区有效。脚本中的 DADA_DEVICE_SERIAL、LOCAL_USER、BUILD_HOST、BUILD_USER 和 LOCAL_BUILD_KEY 是占位符。
- [源码准备工具](tools/prepare_v97i.py) 无需旧版目标文件。原环境的增量链接和打包脚本仍需旧版目标文件、工具链、SDK 和本地系统素材。复查历史流程时先核对 [V97h](versions/dada-port97h/report.md) 依赖，再查阅 [V97i 构建脚本](versions/dada-port97i/build97i.py) 和 [打包脚本](versions/dada-port97i/pack97i.py)。历史设备脚本可能触发重启或写入，离线回归不调用它们。

