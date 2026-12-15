# 小米 15 V97d · 2026-12-15

## 范围与证据

[V97c 真机](../dada-port97c/report.md)已确认目录路径、两项初始接口和第一槽 USIM。SAHARA 连续五个快照处在等待 HELLO_RESP，控制与 QMUX 客户端计数为零。现有快照缺少读写、出队和重新打开计数，无法断定现场丢失消息的具体位置。

对照 [K90 重新打开时清空旧帧并准备 Hello](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp#L567-L586) 和 [客户端首次打开的处理](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc#L285)。已在本地旧实现复现一种失效情形。原客户端取走 HELLO 后退出，驱动保留等待回复的状态。下一个客户端打开时可能拿不到 HELLO。

[改动](HakiosBaseband.cpp.patch)仅涉及桥接对象。在本机基带尚未就绪、处于 SBL、旧客户端已释放 SAHARA 且仍等首个回复时，新客户端打开会清除残留帧并重新排入 HELLO。重复打开、抢占失败、传输进行中及硬件就绪后均不追加此重试。加入成功打开掩码、读写、出队、重新握手与丢弃计数。出队本身不能证明应用收到消息。未更改射频策略、校准区保护、基带认证、CPU、GPU、温控或 60 秒关停机制。

## 离线验证与恢复

[测试](test.log)抽取改动前后实际打开逻辑，配合原始协议实现和模拟队列，Clang 与 GCC 各跑 20736 个组合，GCC 使用 ASan 和 UBSan。触发重试的两种情况分别为队列有旧帧和无旧帧，均只保留一条新消息。未覆盖真实 IOKit 异步调度与硬件并发。现场结果见下。

[构建](build.log)复现 V97c 内核和原桥接对象，双链接一致，1145 项输入未变。[回拆核验](check97d.py.log)覆盖五份镜像，未改启动配置。按 [V97c 恢复说明](../dada-port97c/report.md) 还原后，解开 resume97d.tgz 至 /mnt，进入 ios26-build/dada-port97d 执行 python3 build97d.py 和 python3 test_reopen.py。Windows 保留各版本目录及依赖，运行 python.exe check97d.py、python.exe audit97d.py --replay 和无参数 python.exe boot97d.py 离线核对。

## 真机结果

2026-12-15，已获准临时启动桥接 A 槽，24 份日志已逐份校验，USB 错误为零。MPSS 600 ms 就绪，目录可见，CommCenter 已启动。SAHARA 已打开 16 次，发起 16 次 HELLO 排队，重发分支触发 0 次、读取 0 次、出队 0 次、写入 0 次。5 次快照均相同，第一次取样早于硬件启动。排除了本次握手因重新打开时未准备 HELLO 而失败的猜测。当前日志未记录异步启动完成情况和用户态准备阶段返回值，不能断定两者中的哪一项失败。

三次观察均为低功耗模式 5，检测到第一槽有卡，主应用未分配，与 V97c 的主应用就绪情况不同。55 个服务，控制请求、QMUX 客户端和收发均为零。未注册。诊断到时正常关停，EFS LUN5 复核零字节改写。未刷机、未跑分。见 [核验](bridge.log)、[三版对照](comparison.json)。
