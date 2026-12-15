# 小米 15 基带移植 · 2026-12-14

## V96d 实机结果

Android OS4.0.5.0.XOCCNXM 和 Fastboot 均报告 A 槽。安卓挂载记录确认 modem_a 在 /vendor/firmware_mnt，modemfirmware_a 在 /vendor/modem_firmware。设备树目录与 MPSS、DTB、IPA 的预留区起始地址对应，安卓未允许读取 reg 长度。

USB 临时启动后进入 SpringBoard。已核验 9 份采集记录及[最后一次诊断](./logs-v96d-usb-20261214-211456-072579/211603-088288.log)，另存了一次延后日志。四个 EFS 分区的元数据通过，内存检查报告 0 处冲突。MPSS 和 DTB 读通 41 个数据段，共读取 74,423,631 字节（含 MDT）。实机 MPSS 的 ELF 头有 43 项，本地参考只有 35 项，两者不能混用。

实机 ipa_fws.mdt 打开返回 2，整个检查返回 5。旧逻辑把首次读取失败和目录中缺文件都报成 2。日志不能确定哪一种发生了。CommCenter 的配置在 /redwood/LaunchDaemons 可见，实际 launchd.ios 的启动目录列表里没有它。服务查找仍失败，详见 [status.json](status.json)。

## V96e 离线版本

保留 A/B 槽一致性检查。让 UFS 就绪前的失败可重试，分别记录普通固件分区初始化结果和两个分区里的 IPA、GSI 文件名。将 23G90 原版 4 份配置通过 APFS 现有的内存目录机制提供给 /System/Library/LaunchDaemons，仅在指定启动参数、System 卷和已有 com.redwood.demo.plist 时启用。存在重名或对象号冲突就跳过。保留原版设备树选择条件。启动盘与 V96c 逐字节一致。未刷分区，基带诊断只读，原系统的 var_store 设置保留。

两次链接散列相同，1146 个对象中 1140 个与 V96c 一致，CPU、GPU、调度和显示未改。两套镜像均已解包核验。参考固件 36 段可读，模拟首次读取失败后可以恢复，非法槽和断读测试通过。TFTP 文件读取比对 541 条路径一致。模拟验证了服务配置按偏移读取、文件结尾、已有文件保护和普通文件转发。

## V96e 实机验证

2026-12-14，A 槽 USB 临时启动。12 份日志的 SHA-256 已核对。[最后一份日志](./logs-v96e-usb-20261214-214808-593173/214935-297590.log) 和 [核验记录](./logs-v96e-usb-20261214-214808-593173/checks96e.json) 已保存。

- EFS 元数据检查返回 0，内存布局检查未发现冲突。modemfirmware_a 读通 MPSS 和设备树 41 段，modem_a 找到 ipa_fws.mdt 并读通另外 3 段。合计 74,447,419 字节，44 段成功，0 段失败。只验证读取和布局，未执行固件认证或启动。
- launchd 读取了 4 份原版配置，CommCenter 以非蜂窝模式运行，MobileHelper 已启动。V96d 的四类查找失败中，只有 carrierspace.xpc 还出现，最后一份日志中共两次。其余三项未再报查找失败，未逐个进行功能调用。
- 蜂窝版要求设备树中有 baseband 节点。此版未启用 MPSS 或基带桥，launchd 拒绝加载蜂窝配置并返回 138。下一步需验证基带硬件启动、桥接和蜂窝版服务，再检查 SIM 和网络注册。本轮未刷分区，未跑分。
