# 小米 15 离线移植 V91

2026-12-14。最新内部镜像保存在 F:/dada-port90/internal/port91-internal-unreleased.bin，SHA-256 为 3e67cdfa2341b10a3770a887259221fadc8ae6f9c51319268c097d531b71ab11。未启动手机、未刷分区、未发布。V86 仍为最后实测版本。按用户要求不安排中间版测试。后续先读 F:/download-edge/ios-dada/PROJECT_MEMORY.md 开头的 iOS 26 底层开发准则。

## 版本与证据

- 固定参考为 GIT-LINCC/nx789j-hakios-ios26 的 2399474bf91ca7bde0b535b628e609440dfd3cf6。V89 的 1146 个链接输入已和 V88 比较，改动限于显示、调频、pmap 和 arm_init。检查实际预处理输出，当前未编入混合页大小专用的 commpage 范围刷新，保留基于 CPU 能力的范围操作回退。混合页配置今后须重新审查。
- V90 改动 MiniIOMobileFramebuffer 和 MiniIOSurface。红魔 W33/W34 合成支持保留图层、双平面 YUV 和多线程分行，复用 GPU 已完成的围栏信息。大块缓存清理从显示线程移至原有后台回调，按 1 MiB 分段。保留小米屏幕几何，给合成路径增加相同逻辑位置的灵动岛遮罩。切回面板前先完成合成，写入屏障后再请求切换，确认完成后才释放旧引用。挂起超时与格式不支持分开处理，等待超时不直接切回旧面板。
- 小米 DPU 在三槽模式下把第三个零拷贝槽映射到 boot_fb。本版预留这一块给合成，设置 dadascan_zc_slots=2 和 dadascan_zc_pipe=1，并令双槽启用异步回收时使用 SwapWait。同步回退仍可用。此处与红魔默认三槽不同。双槽可能增加回退复制和排队，不能由主机测试断言帧率上升。V86 快照显示零拷贝占主导，旧日志无法精确对应偶闪时刻。
- V91 在 V90 上仅改动 CPU、PSCI、UFS 三个对象，接回 Core 0 挂起状态、集群空闲通知及统计。先验证原有共享页，再检查引导器在设备树提供的能力；旧引导器不写新增字段。未更改存储分区或写入规则。保留 V89 红魔 profile 2、无风扇温控、电池保护、动态调频，未接入专用风扇、相机和 UFS 控制器深度休眠回调。

## 验证和限制

- audit91.py 独立读回 V90/V91 的 XNUP 头、长度、结束符、内核、命令行、内存盘和链接差异。pack90.py、pack91.py 另行解析 APFS，847 个节点与此前一致，保留 Metal GPU53、Turnip GPU32 和预热组件。参考 verified91.json、audit91.json 及 evidence91.zip。
- tests90.log 仅运行红魔 W33 的图层及并发测试、W34 的 YUV 部分。两套编译器通过 5 万次图层随机输入、6 线程压力测试和 2000 帧 YUV 测试。wait90.log 覆盖模拟等待，transition91.log 覆盖合成回退 16 种组合，abi91.log 对照 11008 字节共享页与旧版、参考实现的偏移，gov91.log 为无风扇调频模拟。
- 当前用过的 V86 USB 引导器解压后缺少 hakios,core0-idle 与 hakios,psci-osi 标记。单独编译的 internal/loader-compat-only.efi 仅作离线兼容性检查，未装入 V91。没有引导器确认时内核保持 CL5 关闭，不能凭 psci_idle=2 声称生效。原引导器未改动。
- 蜂窝仍关闭。V88 的审计记录了校准分区布局未核实及四个通信服务查找失败。本机离线固件目录没有对应的分区表，不能借用红魔分区数据。完整移植未验收，未证实实机控制中心、闪屏、温度、CPU 或 GPU 分数。
- 构建虚拟机在 /mnt/ios26-build/dada-port90。V90 使用 build90.py、more90.py、pipeline90.py，V91 使用 core90.py。保留 V89，V90、V91 共用目录。不要发布内部镜像。
