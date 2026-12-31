# 小米 15 dada · V108 离线候选版

仅针对本项目已有的 23G90 环境。尚未进行 V108 实机启动、温度、流畅度、相机或稳定性验证。原 V107 系列保留在相邻目录。

| USB 入口 | 请求的内存 | 启动器选项 |
|---|---|---|
| Start-USB.cmd | 原 7.75 GiB 窗口 | 默认 |
| Start-Extra.cmd | 最多 10,119 MiB | --extra-ram |
| Start-10G.cmd | 最多 10,519 MiB，含 400 MiB 低地址段 | --extra-ram-10g |

两个扩展档互斥，按 UEFI 申请成功的段生效，失败可降档。数字已扣除 1 MiB panic 保留区，实际应用可用量还受内核分配影响。独立启动镜像不使用扩展 USB loader。

只做离线校验时使用 `python -B launch_v103_7core.py --check`，可附加上表选项、`--diag`（cputop=15）及 `--single-ring`。省略 --check 会进入设备操作路径。双队列默认开启。

同一次启动按采集顺序合并日志可用 `python -B desktop_frames.py --merge boot.log late.log`。flow_report.py 支持相同合并参数及 --rings、--memory、--growth、--mono。--mono 分开列出 uptime 与流程内相对时钟，不推算墙钟时间。
CPU 默认使用有界 USB 补偿和 3000 ms 的 F21 预算。可离线核查单变量对照参数 `--dadabatt-src 0`（原 MCA）、`--dadabatt-src 2`（受控 BQ 对照）或 `--dadagov-sustain-ms 0`（关闭 F21）。后两者只供受控对照。超出 920 字节或 loader 缓冲区预算时，启动器会在访问设备前报错。
