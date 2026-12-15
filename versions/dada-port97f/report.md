# 小米 15 V97f 基带修复与实机记录

2026-12-15。已在 A 槽临时引导一次，未刷分区。已保留 V97e 的回调与发布顺序修复，未修改 CommCenter、实体基带固件、校准区、CPU、GPU 或温控策略。

## 证据

[V97d 实机日志](../dada-port97d/bridge.log)显示 SAHARA 打开 16 次，HELLO 入队 16 次，无读取、无发送。小米的日志没有 BBUpdater 返回码。[K90 在相同系统版本的实机记录 §9.22](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/247d6a56d21e06104414dee6e62d18b23a9e4d58/docs/analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#L1045-L1080)记录同样现象，首读前缺少 apticket.der，补齐后才进入第二阶段握手。小米的 V97d 与 V97e 桥接启动盘均为 881 个节点，27 个 Mav25 文件齐全，均未包含该文件。缺失已确认，尚不能确认小米也曾报错 110。

## 进入成品的改动

1. 对照 [K90 的启动盘布局](https://github.com/iola1999/hackios-xnu-userland/blob/324c6859409a4719b1ea8fccbaeb1d33a7e8b205/userland/mkbbfw.py#L47-L52)，在临时桥接盘的清单目录下补全 System/Library/Caches/apticket.der。沿用 [V92 引导器](../dada-port92/dada92.c)已有的模拟参数，只生成供移植环境读取的未签名 IM4M，不含 Apple 签名、证书、真实硬件标识或激活凭据。未改变系统信任、固件认证或激活判断。临时盘通过 V97c 的只读目录链接供系统访问。
2. 旧版收到图像传输模式的 HELLO_RESP 后直接结束。[桥接改动](HakiosBaseband.cpp.patch)按 [K90 设备端实现](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/bsd/dev/annibale/annibale_bb_sahara.h#L191-L250)请求 4096 字节，支持分段，收齐再结束，丢弃数据，不写物理基带。越界或缺失片段不能触发成功，中途关闭会清除未完成状态。新增每阶段的请求、剩余字节、接收完成、结束与错误计数。
3. [结果核验](review97f.py)按阶段分别判定握手、QMUX 客户端、基带就绪前的控制请求、转发与注册。系统标记阶段 2 不能独立证明握手。注册不能证明用户数据连接。

## 验证

- [构建](build.log)完整复现 V97e 及原对象，只变更一个链接对象，其余 1145 个输入不变，双链接一致。[回拆](check97f.py.log)五份通过。[布局](layout.log)逐项核对 A/B 桥接盘全部 881 个原始节点、三个新增目录、只读未签名清单及 27 个固件散列，日用和独立注册启动盘不变。
- [协议对照](test97f.log)使用实际处理函数配合模拟主机，与固定版本 K90 参考实现逐字节比较。两种编译器各覆盖 4096 种分段、4096 个中止重开位置和 10 组错误输入。未模拟真实 iOS 用户态。另有[异步回调](test97e.log)、[重开](test_reopen.log)、[控制服务](test_control.log)、[转发](test_qmux.log)及[回放](review.log)测试。测试用 K90 头文件仅参与主机对照，未链接入手机内核。
- 启动顺序存在实机风险。保留 V97b 已成功的 50 秒基带启动等待和 60 秒诊断窗口。模拟两路 QMUX 时，五项服务在发布前拒绝客户端申请，发布后可以分配。构建时尚未确认早期请求。未缩短等待或伪造就绪状态。未测试峰值及日用功耗。

## 恢复与后续

先读 F:/download-edge/ios-dada/PROJECT_MEMORY.md 顶部开发准则，按 [V97e](../dada-port97e/report.md) 还原依赖。在 /mnt 解开 resume97f.tgz，在 ios26-build/dada-port97f 运行 python3 build97f.py，再运行 test97f.py、test97e.py、test_reopen.py。保留 Windows 版本目录。check97f.py、verify_layout.py、review97f.py 和无参数 boot97f.py 均为离线验证。重建启动盘使用 ram97f.py，随后按 setup.py、pack97f.py、check97f.py、prepare97f.py 顺序生成并核对新散列。恢复包不含手机镜像或原始日志。

## 实机结果

[24 份日志核验](bridge.log)及[时间顺序](result97f.json)均已保存。USB 无错误，基带在 656 毫秒内就绪，60 秒窗口结束后关停，EFS LUN5 复核改写 0 字节。SAHARA 完成两次传输，读取 8 次、写入 6 次，异步回调 4 次成功。未单独验证清单读取或每项改动的贡献。

首次采样时物理服务数为 0，两个 QMUX 通道已有活动，累计 635 次控制请求。发现 55 个服务后累计 653 次，后续没有增长。计数包括本地处理，无法反推每个请求的结果。三个采样点均为主卡应用就绪、工作模式 5、注册状态 2、无线制式 0，物理桥接收发均为 0。此轮未注册，未验证数据、通话或短信。先检查服务发布顺序，不重复同一版本实测。
