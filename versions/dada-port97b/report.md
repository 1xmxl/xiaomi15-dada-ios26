# 小米 15 V97b · 2026-12-15

## 独立注册真机结果

小米 15 的 A 槽经 USB 临时启动，未刷写。握手条目在 591 ms 出现，602 ms 收到 READY。基带在校准数据内存副本上接受一次由低功耗转在线的请求。第一槽 USIM 已分配主应用并进入 READY。第 5、20、50 秒三轮均已注册，分组域附着，网络为 NR5G-SA。未建立用户数据会话，未验证 VoLTE、短信、第二槽或双卡并发。诊断窗口从进入服务循环起算，60 秒后转低功耗，12 ms 收到确认，最终三项固件均成功关停，DSM 归还并清零，EFS LUN5 复核零改写。24 份快照，无 USB 采集错误。见 [核验结果](result97b.json) 和 [日志索引](registration-session-97b.txt)。普通 iOS 数据卷仍有正常写入。

## iOS 接管真机结果

同一 V97b 内核，A 槽临时桥接启动。收齐 24 份快照，USB 错误为零，671 ms 收到 READY，发布 23/23 项服务。CommCenter 已运行，基础接口打开 11 次，控制接口和通道打开均为零。5、20、50 秒三次观察均为低功耗模式 5，主应用未分配，收发和网络注册均为零。基带正常关停，EFS 复核零改写。见 [桥接核验](bridge.log) 和 [日志索引](bridge-session-97b.txt)。诊断流程完整，iOS 接管失败。

内核查询 /private/preboot 成功，固件目录返回 ENOENT。实际临时盘在 /redwood。后续见 [V97c 路径修正](../dada-port97c/report.md)。本次未验证蜂窝上网、电话或短信。

## 改动与证据

- 保留 V97a 的 50 秒启动等待、图标创建时的版本修正。ACV 原先通过共享的 LEGACY 槽申请，熄屏时该槽可被覆盖。改为基带独立持有，从启动到交接或失败清理，按位合并开关请求。参考 [Linux SM8750](https://github.com/torvalds/linux/blob/v6.17/drivers/interconnect/qcom/sm8750.c#L1195-L1196)、[开关语义](https://github.com/torvalds/linux/blob/v6.17/drivers/interconnect/qcom/bcm-voter.c#L61-L88) 和 [红米 K90 的请求生命周期](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/bsd/dev/annibale/annibale_modem_proxy.inc)。本轮六项申请均成功、交接后剩余为零。与 V97 同时存在多个变化，不能单独归因。
- 对照 [K90 的响应匹配](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc#L298)，DPM 打开端口仅接受当前事务、当前服务地址、正确长度和唯一结果，保留无变化的合法应答。
- 实机触控控制器使用 GPIO 模拟 SPI。读头原先写同一个输出电平 32 次，现为 1 次，保留每次时钟边沿、排序读取和等待。模拟验证采样值与等待次数，未实测电气时序。日用样本约 90 秒有 19530 次轮询，调频合并 82 对窗口，未触发轻载提前释放。未做同负载功耗对照或峰值测试。CPU、GPU、温控策略不变。高负载图标及闪屏待用户观察。
- [构建](build.log) 复现 V97a 内核和三个原始对象，1143 个链接输入不变，双链接一致。[五份回拆](check97b.py.log)、[模拟测试](test.log)、[分区及总线回归](host.log) 均通过。注册和桥接版均有时间限制。日用版不启用基带。

## 恢复

按 V97a 说明还原到 V97a 内核，解开 resume97b.tgz 至 /mnt，进入 ios26-build/dada-port97b 运行 python3 build97b.py 和 bash tests.sh。在 Windows 保留 F:/dada-port97b 完整目录，使用 python.exe check97b.py 及 python.exe review.py 复核。原始日志、启动镜像仅保存在本地目录，未收入源码恢复包。后续分析前先读 F:/download-edge/ios-dada/PROJECT_MEMORY.md 开头底层开发准则。
