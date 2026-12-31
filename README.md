# 小米 15 · iOS 26 移植

**[项目总进度、已完成与未完成清单及缺项说明](docs/STATUS.md)**。默认分支 `main` 已同步全部文档、构建脚本与工具。

**[本项目支持免电脑引导启动](docs/AUTOBOOT.md) · [下载免电脑引导制作工具（dada-autoboot-tool.zip）](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/download/dada-autoboot-v1/dada-autoboot-tool.zip)**。B 槽刷入自启引导器并在 `darwin` 分区写入 `DADABOOT` 镜像后，开机拔线 3 秒即可自动拉起 iOS（2026-12-09 已用 v40 实机跑通全 8 核，V97i 尚未复测自启）。

**[下载 V97i 开发包](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/download/v97i-dsu-preview/V97i-devkit.zip) · [修改代码、重新打包和手机测试](docs/PHONE-TEST.md)**。真机需要匹配的 23G90 系统卷。预览版尚未完成真机验收。

**[本地构建 23G90 系统卷和 V97i 启动包](docs/BUILD-23G90.md)** · **[AEA 解密脚本包（aea-23g90-v1）](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/aea-23g90-v1)** · **[en3f USB 引导镜像](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/en3f-usb-no-wdt-20261225)**。系统卷由开发者在本地生成。完整固件构建和真机启动仍待验证。

**[协作看板与任务认领](https://github.com/1xmxl/xiaomi15-dada-ios26/issues/1)** · [协作指南和团队名单](CONTRIBUTING.md) · [新建任务或反馈问题](https://github.com/1xmxl/xiaomi15-dada-ios26/issues/new/choose)

小米 15（dada，SM8750），iOS 26.6.2（23G90）。当前归档已更新至 **V107 / V107-RAM-Max（实机已启 9,151 MiB）** 及 **V108 / V109 / V110（均已完成离线双链、主机回归与独立审计，待实机验证）**（截至 2026-12-31），分别位于 [versions/dada-port107](versions/dada-port107)、[versions/dada-port108](versions/dada-port108)、[versions/dada-port109](versions/dada-port109) 和 [versions/dada-port110](versions/dada-port110)。

**[V110 第一轮实机测试报告](versions/dada-port110/V110-r1-实机测试报告.md)** · **[V110 离线与审计记录](versions/dada-port110/V110-离线记录.md)** · **[V109 离线与审计记录](versions/dada-port109/V109-离线记录.md)** · **[V108 离线与审计记录](versions/dada-port108/V108-离线记录.md)** · **[V107 离线与构建记录](versions/dada-port107/V107-离线记录.md)** · **[V106c 手测审核](versions/dada-port107/V106c-手测审核.md)** · **[核对 V97i 基线源码和启动包](current/README.md)**

[en3f 内核改动、audio21 源码与 Mav25 固件处理](current/en3f-audio21/README.md) · 由 @PdyLZY（SkyLZY-233）提供。

只使用 Apple 系统镜像和基础启动脚本，触摸和 GPU 可能已工作，其他 V97i 改动不会自动合入。首版归档缺少部分内核、文件系统和用户空间源码。新版可从干净 XNU 源码合并补丁，已核对 175 个文件。完整链接、组装 RAM 盘及在新环境启动仍未验证。

[各版索引](docs/VERSIONS.md) · [当前内核来源](docs/CURRENT.md) · [V97i 修改说明](versions/dada-port97i/report.md) · [验证状态及镜像散列](versions/dada-port97i/status.json)

## 当前结果

| 项目 | 已有证据 | 尚待确认 |
|---|---|---|
| 显示 | V84 至 V86 的桌面图标和上滑闪屏有所改善。[V97a](versions/dada-port97a/report.md) 修正 IOSurface 复用时的内容版本追踪。[V107](versions/dada-port107/V107-离线记录.md) 合入红魔双队列抢占、跨队列等待与混合着色器缓存预热 | 高负载偶发长帧（frame-enc）与控制中心和子菜单掉帧仍在排查 |
| 图形内存 | [V106c 手测审核](versions/dada-port107/V106c-手测审核.md) 实机验证每进程 960 MiB 大块常驻未复现，退出相机后图形缓冲区总量由 V105m 的 3,445 MiB 降至 321 MiB | 长时间多应用切换下的峰值仍待复测 |
| 内存扩容 | [V107-RAM-Max](versions/dada-port107/ramfs.patch) 限制 `ramfs_pages_0` 单次上限为 1,984 MiB 并使用 9,152 MiB 连续窗口，实机识别 9,151 MiB（开机可用 6,607 MiB），实机固件总空闲 11,100 MB | 10 GiB 以上多段非连续物理内存方案评估中 |
| 双摄 | 后摄 OVX9100 与前摄 OV32B40 已支持预览、拍照、停流与硬件断电（[staged-camera](versions/dada-port107/staged-camera)） | 夜景画质与长时稳定性继续优化 |
| 日用功耗与 CPU | [V107](versions/dada-port107/V107-离线记录.md) 接入红魔 v78 无风扇温控与 GPU 上限联动，实机跑通 Geekbench 5/6 注册与启动 | 后台下载与温控叠加导致的降频和 CPU 性能偏低正在排查 |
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

V96b 缺少跑分过程日志。尚未测量 V97i 峰值，无法根据旧成绩判断新版性能或功耗。按实际负载、频点和热限制记录定位瓶颈，保留动态调频。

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

