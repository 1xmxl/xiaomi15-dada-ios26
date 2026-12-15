# 小米 15 V97e 离线记录 · 2026-12-15

## 上机结论与范围

[V97d 真机](../dada-port97d/report.md)已证明控制流程停在首次读取之前。首次检查时 SAHARA 通道已打开 16 次且无持有者，HELLO 累计入队 16 次，读取、出队、写入和新增重发均为 0。第一槽有卡但未分配主应用，未注册。[采样时间](timeline.log)表明，按采集时钟估计，首次服务可见前一份快照到阶段 0 后一份快照相距约 64.6 秒。16 次完全串行的 5 秒等待需 80 秒，单凭超时不能解释全部打开。部分超时、并发或用户态准备失败仍有可能。

[红魔项目对 23G90 的分析](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/2399474bf91ca7bde0b535b628e609440dfd3cf6/docs/baseband/m0_commcenter_re.md#L88-L95)指出首次读取前涉及两个方向的异步启动及用户态数据准备。V97d 现有 24 份快照没有这两者的返回值。用户态是否接受通知、是否完成准备，不能由 HELLO 入队推断。本机已有的内核参数也不能改变用户态启动决策。保留现有系统认证和原始基带固件，未启用 Fake Boot，未更改签名、票据或校准数据。

## 已完成的修改

- 对照 [K90 通道启动](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc#L332-L350) 修正 selector 7。旧版在通知发送失败时也返回成功。新版传递发送错误，成功后归还异步引用。已接受的异步读取在结束或取消时归还一次引用。错误返回路径保留系统的回收职责。
- 参考 [K90 发布阶段](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc#L823-L865) 先分配 SAHARA 服务，首次 PBL 送达镜像请求并更新阶段后才在锁外注册一次。原有 23/23 只代表服务对象准备完成，实际注册以 D97e 的 visible 字段为准。
- 在原有采样点增加两方向请求、发送结果和开关时长分组，仅记录计数。短于 4.9 秒的关闭单独统计。没有新增轮询。固件、SIM 控制、60 秒关停和温控策略均不变。见 [源代码差异](HakiosBaseband.cpp.patch)。

## 核验与限制

[抽取真实处理函数的主机测试](test.log)在模拟发送失败时复现旧版误报成功。两套编译器各测试 1728 种回调组合，16000 次并发发布请求只注册一次。模拟测试不能还原手机上的 Mach 消息接收和 iOS 用户态准备。[重开回归](regression.log)通过 20736 个组合。[回放](replay.log)验证旧快照缺字段时不会将未观测的发送当成成功。[双链接](build.log)和[五份镜像回拆](check97e.py.log)通过，1145 项输入未变。

V97e 没有上机。已经复现并修正回调错误处理问题，未证实它导致 V97d 的 16 次打开和零读取。不能把测试通过当作 iOS 已接管。现有设备日志没有用户态准备错误码。未确认 QMUX 双向交互、注册或数据业务，不要求用户为这次单项修改上机。暂停峰值测试。

## 恢复

按 [V97d 说明](../dada-port97d/report.md) 还原，解开 resume97e.tgz 至 /mnt，在 ios26-build/dada-port97e 执行 python3 build97e.py、python3 test97e.py 与 python3 test_reopen.py。保留 Windows 各版本目录，在 F:/dada-port97e 执行 python.exe check97e.py、python.exe replay.py、python.exe timeline.py 和无参数 python.exe boot97e.py。开发前先读 F:/download-edge/ios-dada/PROJECT_MEMORY.md 开头的底层开发准则。
