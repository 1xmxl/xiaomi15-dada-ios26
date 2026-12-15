# 小米 15 V97h 蜂窝桥接诊断

2026-12-15。V97g 已完成一次临时启动，V97h 已在 A 槽临时启动并完成诊断，未注册。

## V97g 的实机证据

[24 份日志的核验摘要](../dada-port97g/bridge.log)和[时序](../dada-port97g/result97g.json)表明，两个 QMUX 通道在服务就绪前的控制请求从 635 次降至 0 次。五类服务均有双向桥接中的出站记录，合计发送 584 条、接收 704 条。实体基带首次上线后约 1.1 秒进入复位，约 12 秒后恢复在线。三次采样的第一槽 USIM 均仅检测到，主应用不可见，未注册。60 秒后正常关停，校准区复核零改写。没有刷分区。

V97b 独立注册时卡初始已有主应用。V97g 缺少逐条指令记录，尚无法判定是初始未绑定，还是上线后切换、复位等操作导致。继续保留 iOS 作为控制方，不开启独立注册流程，也不强制绑定或提交 PIN。

## 本轮调整

参考 [K90 同系统实机记录 §9.22.5](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/247d6a56d21e06104414dee6e62d18b23a9e4d58/docs/analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#L1133-L1172)、[桥接消息处理](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/bsd/dev/annibale/annibale_bb_qmux.h#L588-L606)及[选网兼容逻辑](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/iokit/Kernel/AnnibaleBasebandPolicy.inc#L55-L205)，将其中与当前问题有关的限制用于小米 15 的临时诊断版。具体见[协议补丁](hakios_bb_qmux.c.patch)。

- UIM 更改预配会话、换槽及 DSD 切换数据卡返回不支持，优先保留基带已有选择。这会限制双卡切换。若开机时主应用已缺失，仅保留选择无法修复。
- 对 WDS 附着 APN 配置和五条 Apple 共存扩展由桥本地回复成功。附着配置不传给实体基带，沿用其现有设置。系统看到的成功回复不能证明运营商配置或数据业务可用。
- 对 NAS 选网请求只包含 Apple 扩展时本地回复，混合请求保留标准字段并去除扩展。保留原有两条 NAS 订阅端口和 DMS 工作模式转发。
- [分类计数](HakiosBaseband.cpp.patch)记录上述调用及复位请求数量，不记录号码、卡标识、APN 或消息内容。没有修改 CPU、GPU、显示、温控和 60 秒关停逻辑。

## 验证与恢复

[两次链接](build.log)一致，复现 V97g 及两个原始对象，1144 项输入不变。[五份回拆](check97h.py.log)、[启动盘核对](layout.log)、[双通道协议测试](test97h.log)、[时序测试](test97g.log)、[历史回放](review.log)通过。主机模拟无法替代实际卡和网络。下一次经允许的临时启动应核对复位次数、主应用、注册、附着及关停。数据连接、通话、短信、长时间稳定性和图标、功耗均未验收。

恢复前阅读 F:/download-edge/ios-dada/PROJECT_MEMORY.md 的开发准则。按 V97g 记录还原依赖，在 /mnt 解开 resume97h.tgz，在 ios26-build/dada-port97h 运行 build97h.py。使用相同 newinc 头文件编译 test97h.c。Windows 目录保留原始镜像，工具依次为 make_scripts.py、pack97h.py、check97h.py、prepare97h.py、verify_layout.py 和 review97h.py。无参数 boot97h.py 仅核验。恢复包不含镜像或原始日志。

## 实机结果

[24 份快照](bridge.log)和[时序](result97h.json)核验通过，无 USB 错误。实体桥接收发 555 和 672 条。三轮在线，第一卡槽均有卡，应用为 DETECTED，主应用不可见。5 秒与 20 秒采样时复位请求为 0，约 28.8 秒后第一次复位，约 40.8 秒恢复在线。复位前已经无法看到主应用。窗口内映射请求 10 次、切换数据订阅 10 次，直接会话配置、换槽和附着 APN 配置均为 0。桥接参数 bb_uim_prov=0，原有主应用处理分支未执行。不能仅凭计数推断每次映射的目标卡槽。60 秒窗口结束，正常关停，EFS LUN5 复核零改写，未刷分区。
