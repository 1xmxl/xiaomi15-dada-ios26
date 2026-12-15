# 小米 15 V97c · 2026-12-15

## 目的

[V97b 真机记录](../dada-port97b/report.md)分别验证了独立 5G 注册与 iOS 接管。后者没有打开控制通道。引导日志显示系统卷为根，临时盘挂在 /redwood。原布局使 /private/preboot 下的 Mav25 目录查询返回 ENOENT。这只能解释路径查找失败，不能确认 CommCenter 停止的唯一原因。

仅在桥接配置加载四项系统服务后，在只读 APFS 视图中补一条从 /private/preboot 下对应的 96 字符目录名指向 /redwood 同名目录的符号链接。保留 Cryptexes，遇到同名目录、编号冲突或读取异常则跳过。查找与列目录共用完整名称，避免结尾截断。不写系统卷或基带固件，不修改身份和认证逻辑。独立注册和日用模式不启用此链接。保留 V97b 的触控、图标版本、动态调频和温控配置。

## 离线核验

[构建记录](build.log)复现原始内核和三个对象，两次链接哈希相同，其余 1143 项未变。[五份镜像回拆](check97c.py.log)通过。[路径检查](path.log)覆盖 8192 种组合，核对原始挂载证据、系统卷目录与镜像内 27 个固件文件的权限和哈希。运行结果见下。

## 真机结果

A 槽临时启动，24 份快照，USB 错误为零。[V97b 和 V97c 对照](comparison.json)及[完整核验](bridge.log)均通过。链接已生效，源目录与链接路径的内核查找均返回 0。CommCenter 已运行，基础接口从 11 次增加到 43 次。PBL 与 SAHARA 成功创建用户客户端，掩码 0x03。第一槽 USIM 三次均就绪，主应用已分配。基带 668 ms 就绪，发现 55 项服务。三轮仍为低功耗模式 5，注册状态 2，未附着，控制客户端、QMUX 客户端及双向收发为零。60 秒结束后正常关停，EFS LUN5 复核零改写。

核对 [桥接源码](../dada-port97/HakiosBaseband.cpp) 后发现旧日志的 channels 字段仅统计打开失败掩码，0 不能用来推断所有通道都没打开。ifaces 的第 0、1 位对应 PBL 和 SAHARA，第 4、5 位对应 QMUX1、QMUX2。resets=46 是复位类方法调用计数，不能当作物理重启次数。实际基带启动前已到 SBL，在随后的 5 个快照里 SAHARA 都停留在 WAIT_HELLO_RESP，硬件 READY 后 bootstage=2 也没有改变这个阶段。仍需区分握手消息未读、未回复和重复打开后遗漏发送。不能据此判定 SIM 或射频硬件有问题。

## 验证与恢复

保留 60 秒诊断窗口。先确认 D97c source 和 via_link 均为 0，再核对控制通道打开次数、双向收发、低功耗状态、主应用和网络注册，最后检查关停和 EFS 复核。注册和用户数据会话分开验收。暂停峰值测试，日用功耗和高负载图标未完成真机对照。

按 [V97b 恢复说明](../dada-port97b/report.md) 还原，解开 resume97c.tgz 至 /mnt，在 ios26-build/dada-port97c 运行 python3 build97c.py。Windows 端保留 F:/dada-port97c 完整目录及前序项目依赖，运行 python.exe test_path.py、python.exe check97c.py、python.exe audit97c.py --replay 和无参数 python.exe boot97c.py 离线复核。恢复包不含启动镜像或原始 USB 日志。
