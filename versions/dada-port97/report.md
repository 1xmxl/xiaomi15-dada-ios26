# 小米 15 V97 离线验证记录

2026-12-15。V97 独立注册 A 槽已临时启动，15 份日志已核验。三项认证通过，10 秒内未收到 MPSS READY，未进入 SIM 注册，已正常关停，EFS 校验零写入。未测峰值。V96b 是有 CPU 跑分的基线，V96j 是近期有完整基带日志的基线。五份镜像均在 internal 下，日用、独立注册、iOS 桥接互相隔离。后两组均在 60 秒后关闭基带，不能作为常驻蜂窝版本。

## 性能与功耗

[最后一次 Geekbench 5 CPU 记录](../dada-port96b/logs-v96-usb-20261214-185619-457853/scores.json) 为 1837 / 6839，相对 V93 的 1816 / 6338 高 1.16% / 7.90%。V93 的 Metal 19153 属于另一轮。V96b 只有启动快照，缺少跑分过程，无法把差距归因到某个子项。V96b 的 CPU 源码与 V96j 实际编入的 V96c 源码散列一致。保留两组 CPU 的频点表、GPU 上限和温控阈值，新增重载时受热限制时长，便于区分持续温控与调度损失。计数按最忙核心占用至少 85% 且热上限低于持续档统计，不能代替物理频率。

- [触摸](hakios_dada_touch.c) 在 V96j 的约 90 秒记录里读了 39,233 次，只有 1,866 条消息。借鉴 [K90 空闲降频及卡槽处理](https://github.com/iola1999/hackios-xnu-kernel/commit/6a5f79426891e0f44112d6a77dac50db8f6f6783)，连续 80 轮无消息、无触点、无读错才把轮询间隔由 2 ms 调为亮屏 4 ms 或灭屏 8 ms。有事件即恢复，原有队列连续读取保留。小米尚未确认中断唤醒，未套用 250 ms。理论上首触最多多等一个间隔差，需检查快速连点、抬手和唤醒。
- [调频](hakios_dada_cpu.c) 对照 [红魔 SM8750](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/2399474bf91ca7bde0b535b628e609440dfd3cf6/patches/xnu-12377/added/bsd/dev/hakios_dada_cpu.c) 和 [Pixel 交互加速](https://github.com/LineageOS/android_hardware_google_pixel/blob/8bd3c71cf2be40cfbe8f5a4b9bf5574ee9fbc624/power-libperfmgr/disp-power/InteractionHandler.cpp)。原游戏配置轻触结束后仍可强制两组 CPU、GPU 和内存维持高档。增加低负载和 GPU 提交检查，满足条件后第 160 ms 转第二档，第 300 ms 解除强制下限。新手势、持续计算、相机、唤醒及新图形任务保留原策略。用单次时间戳快照消除输入时间差下溢。极轻载且亮屏 GPU 已空闲、温度正常、可触摸唤醒时合并非测温窗口。理想 10 秒模型为 500 次减到 300 次，芯片和电池检查仍为 100 和 20 次。这是策略模型，不能直接换算成续航。
- [电池温度](redwood_adsp.c) 的小米 MCA 分支以前只更新显示值。V96j 记录 40、41、41°C，调频器记录 35°C。现在独立读取温度，在同一把锁下更新原始十分之一摄氏度，其他电量读数失败时仍可更新，温度读取失败保留上次有效值。参考 [K90 的部分读数处理](https://github.com/iola1999/hackios-xnu-kernel/commit/3513ebcdb300a605e3107413055c3e05a2eabe4d)。沿用原 iOS 电量界面上报上限，内核调频使用实际温度。机身热时已有保护可能更早生效，不能保证热态峰值不降。测试覆盖 40/41°C、无效读数和 43/46°C 保护。
- K90 的 Wi-Fi 工作队列已有入队唤醒，小米当前轮询驱动缺少等价保证，因此未移入无限等待或改动存储休眠。

## 蜂窝

[上次真机记录](../dada-port96j/status.json) 中，MPSS 599 ms 就绪，55 个服务可见。三轮均为持续低功耗模式 5、首槽 USIM 仅检测到、未分配主应用、未注册网络。基础对象打开 11 次，控制端口、通道和转发都为零。预启动固件目录缺失。以上可确定故障发生在系统控制链和注册阶段，不能据此断定唯一原因。

1. bridge 使用 [V96k 临时启动盘](../dada-port96k/verified96k.json)，补全 23G90 原版 Mav25 目录。实际启动仍由小米 modemfirmware 和原认证路径完成。参考 [K90 客户端发布](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)，发布服务前设置对应的用户客户端类。在本机 V53AP 原版设备树中独立解析确认 [五个属性](v53-board.json)，将不匹配的兼容值改为 baseband,n41。保留 iOS 独占控制权。该配置不强制切换射频模式或选择 SIM。
2. registration 单独使用红魔 M2 和 K90 的单次主应用选择思路。它不启动 iOS 蜂窝桥，在经核验的校准内存副本、DPM 就绪且无硬件限制时才可请求上线，收到在线状态后才允许按第一槽卡状态选择主应用。不发送 PIN，不开数据会话，不自动重试。拒绝异常响应，丢弃失效端点及过期状态。该测试会尝试真实运营商网络注册，本轮未到达注册阶段。为满足 1024 字节参数空间，独立版用等效的 SM8750 默认 GPU 上限 1100 MHz。
3. [日志核验](audit97.py) 区分固件可见、双向通信、同一轮 SIM 就绪及注册、关停校验。未证明系统可用蜂窝数据、通话或短信。未接入 K90 设备专用许可或持久化路径，未更改信任或设备身份。普通系统启动仍有正常的用户数据卷写入。

## 复核与恢复

[内核构建](build.log) 复现 V96j 内核和 5 个原对象。1146 个链接输入中 1141 个不变，连续两次链接完全相同。[五份镜像回拆](check97.log) 已逐一核对内核、参数、启动盘、槽位及大小。[温控与交互测试](test.log) 含 Clang 和 GCC 地址与未定义行为检查、426 组温度回放、模拟基带状态转换。[通信测试](radio-test.log) 含 512 种启动组合、6432 种内存布局、5000 次 QMUX 转发。[保护测试](guard.log) 覆盖 160 条被拦截的写类请求和 32 条读取。

按 [V96j 恢复说明](../dada-port96j/report.md) 还原依赖，解开 resume97.tgz 到 /mnt，在 ios26-build/dada-port97 目录执行 build97.py、test_cpu.py、test97.py。Windows 对照 verified97.json 及 check97.py。boot97.py 无参数仅校验，本轮仅临时启动独立注册 A 槽。若以后重打包，epoch 会变化，需重新核验清单并运行 prepare97.py 锁定新散列。保存的内核和源码可独立复核，恢复包不含手机分区或原版固件。
