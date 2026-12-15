# V89 断点

2026-12-14 因电脑电量不足按用户要求暂停。最新断点 F:/dada-port89/report89.md。V89 已离线打包回读，未上机，未发布，未完成全部移植。V86 仍为最后实测版本。保持离线，不安排中间测试。

内核和镜像已保存。internal/port89-internal-unreleased.bin 的 SHA256 为 9976ec8dc8162321f9d99bd2f48603de4dd42fbe3cdb52b0fe1291be064f30bc。见 verified89.json、merged.json、results89.tgz、build89.py、fb89.py、pack89.py。虚拟机构建目录 /mnt/ios26-build/dada-port89。1146 项链接，847 节点回读。基于 V88。
已将小米 15 的 SM8750 调频策略接入红魔分支，保留真实机型、零风扇、温控和电池保护。profile 2，移除旧热阈值与 DDR 覆盖，接入 W51 部分 TLB 补丁、W29 显示日志和触摸统计。7 组主机测试通过，W29 和 W23E 静态检查适配见 *.port.patch。proof89.log 为模拟，不能推断分数。
下次先读项目记忆顶部准则。接着核对 pmap.c 范围指令回退、链接差异和启动参数，核查 OSI 与 UFS 依赖。未确认真实温度、跑分、图标、控制中心或闪屏表现。基带未启用，阻塞见 V88 记录。不要发布或要求中间版上机。
