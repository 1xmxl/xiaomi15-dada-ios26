# 小米 15 dada · V116 离线候选版

仅针对本项目已有的 23G90 环境。尚未进行 V116 实机启动、温度、流畅度、相机或稳定性验证。V115 目录留作回退。V116 仅供离线审核，启动文件沿用原有文件名。

| USB 入口 | 请求的内存 | 启动器选项 |
|---|---|---|
| Start-USB.cmd | 原 7.75 GiB 窗口 | 默认 |
| Start-Extra.cmd | 最多 10,119 MiB | --extra-ram |
| Start-10G.cmd | 最多 10,519 MiB，含 400 MiB 低地址段 | --extra-ram-10g |

两个扩展档互斥，按 UEFI 申请成功的段生效，失败可降档。数字已扣除 1 MiB panic 保留区，实际应用可用量还受内核分配影响。独立启动镜像不使用扩展 USB loader。

只做离线校验时使用 `python -B launch_v103_7core.py --check`，可附加上表选项、`--diag`（cputop=15）及 `--single-ring`。省略 --check 会进入设备操作路径。双队列默认开启。

同一次启动按采集顺序合并日志可用 `python -B desktop_frames.py --merge boot.log late.log`。flow_report.py 支持相同合并参数及 --rings、--memory、--growth、--mono。--mono 分开列出 uptime 与流程内相对时钟，不推算墙钟时间。
CPU 默认使用有界 USB 补偿和 3000 ms 的 F21 预算。可离线核查单变量对照参数 `--dadabatt-src 0`（原 MCA）、`--dadabatt-src 2`（受控 BQ 对照）或 `--dadagov-sustain-ms 0`（关闭 F21）。后两者只供受控对照。超出 920 字节或 loader 缓冲区预算时，启动器会在访问设备前报错。

V109 更新了触摸时序、PosterBoard 图库过滤、键盘与通话记录预算、Image4 设备树兼容和运动传感器 V2 读取。保留 Turnip、CA 选项与 V108 温控。诊断档增加 D109 ADSP 统计。亮屏时陀螺仪和磁力计的实际采样率及功耗需实测。

## 来源与本地修改

触摸配置参考 GIT-LINCC/nx789j-hakios-ios26 的 7bd278c。PosterBoard 模块由 GIT-LINCC 与贡献者提供，源自同仓库 5c477a2 的 userland/inject_poster26.c，按 GPL-3.0-or-later 提供。本地修改包括优先检查白名单、仅在内容改变时重设描述符、逐方法检查 ABI 和记录安装状态。对应源码与编译脚本保存在 F 盘项目 work/v115 中。设备树补充参考 iola1999 的 K90 GenericARMPE.cpp。

V110 保留 V109 触摸与传感器配置，调整 IOSurface 附件、Spotlight 图标、GPU 低频保底和暗屏 Wi-Fi 空闲退避。诊断档增加 D110 统计。可用 dadagpu_w58=0 和 wifi_dark_unjoined_ms=0 分别回退后两项。Spotlight 可用环境变量 RW_SPOTLIGHT_ICON_FIX=0 关闭。

GPU LLCC 默认关闭。--gpu-llcc 仅请求 SCID 9，实验性广播寄存器访问未经本机验证，可能触发无法由软件回滚的外部异常。请保留默认关闭。离线核对使用 --check。

## V116 离线诊断说明

传感器默认使用模式 1。亮屏静止满 2 秒后，以真实样本到达为准，运动通知保活目标约 180–200 ms。明显运动恢复原频率。--sensors-v2 0 回到旧诊断权限及订阅规则，--sensors-v2 2 使用全速 V2。环境和计步事件仍可提前唤醒服务。

--diag 开启诊断。--sample 另行开启原采样器，暂停采样可能扰动界面与跑分。仅在定位时组合使用 --sample --diag，启用 V116 按进程限量采样及 SpringBoard 动画统计，并加载壁纸诊断配置。默认保留 sample=0。USB 温度影子计算不参与控制。

## V116 离线候选版

普通和诊断配置均为 15 个进程名称指定 PNG 工厂。仅组合使用 --sample --diag 才启用快照统计。--diag 额外记录静止、校准、GLINK 和 Wi-Fi 峰值。磁力计低精度阈值为 12000，高精度和影子对照保持 7500。--adsp-ssc-2ms 可单独允许受控 2 ms 轮询，默认关闭。此档尚未实测相机、通话、音频及充电时序。

--sample --diag 在原采样目标内最多启动两次短时采样。采样会短暂停线程，日志受限，可能漏掉短任务。查看同一次开机的记录可用 python flow_report.py --samples --merge boot-90s.log manual.log。D112 S 行中的 p、t、r、n、h 分别表示进程、线程、轮次、序号与哈希。SpringBoard 的 still=1 表示从触发到采样结束各检查点均为无触控，不能证明全程无输入。D113 P 是快照阶段日志，future 仅表示返回了异步任务。所有诊断参数须通过 920 字节与加载器前缀检查。

## V116 场景重激活保护

本版沿用 V114 场景保护。在 SpringBoard 内仅对已登记、前台保活的同一场景尝试限流。两秒内前两次直接重试，第三次起按 250、500、1000、2000、5000 毫秒退避。场景稳定激活满两秒后重置。实际效果、输入法恢复和相机转场均待实机复核。

使用 --scene-backoff-off 可以关闭场景钩子。这个选项与相机、桌面流程和旧显示或调度测试互斥。离线对照命令为 python -B launch_v103_7core.py --check --sample --diag --scene-backoff-off。

普通模式仅在首次退避和稳定恢复时记录 D114 B、R。--sample --diag 增加每五秒的进程 CPU、无触控状态、注册和退避统计，包含没有触发高负载采样的窗口。D114 S 中 on=1 表示六个钩子已安装。off=1 表示手动关闭。两者均为 0 时需检查镜像或 ABI。日志有上限。整机表现和跑分应另用无采样模式验收。

## 双档独立启动候选

本包仅经过离线验证，本次没有重新读取手机 GPT。禁止直接将候选镜像用于固化。请保留 A 槽、原始 B 槽启动链和现有磁盘载荷备份。

| 文件 | 用途 |
|---|---|
| dada115-autoboot.img | Android boot v4 引导器。USB 初始化成功后保留约三秒救援窗口，无主机或初始化失败时尝试只读加载磁盘载荷 |
| v116-standalone-8core-safe.img | 7,935 MiB 安全档 DADABOOT，与旧命名 v103-dual32-standalone-cell.img 相同 |
| v116-standalone-8core-10g.img | xram=2 档 DADABOOT，主窗口及全部扩展分配成功时为 10,519 MiB |
| v116-standalone-8core-10g.bin | 上一项去除 DADABOOT 外层后的原始 XNUP，供离线审核 |

两档 ROM 共用同一位置。引导器只接受本地 Dual32 候选表中的 darwin、var 身份，身份不符拒绝磁盘路径。旧写入白名单没有放宽。固化前须独立核对主备 GPT、APFS 容器边界、备份回读与救援，并先完成临时八核启动、UFS、看门狗和冷启动实测。

扩展页归还后同步扣减两个 wired 计数。D115 RAM 输出本次页数。仅 --sample --diag 会额外为 Preferences 加载采样器，D112 S 中 phase=1/2/3 依次记录失去活动、转入后台、终止通知。每进程最多四个窗口、十二次抓取和 12 KiB 输出。进程提前挂起、通知未到或已耗尽预算可能漏采。采样结果不能替代正常退出验证。

## V116 设置退出保护

仅 Preferences 进程在启动参数明确禁用 bluetoothd 且 23G90 CoreBluetooth 映像和方法完全匹配时，跳过 _sendBarrier。原有界面测试通知和双开关退出采样保持不变。进程环境 RW_CB_BARRIER_FIX=0 或启动参数 cb_barrier_fix=0 可关闭保护。两个参数均不写入默认命令行。

每个进程预期最多看到一条 D116 CB installed 与一条 skip，日志包含 PID。实机应核对多次进入设置、切后台与退出是否正常，确认不再因同一等待栈触发 0x8badf00d。固化前需重新核对最终 ROM 块数与已备份的覆盖范围。
