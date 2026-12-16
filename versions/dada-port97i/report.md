# 小米 15 V97i 主卡会话处理

2026-12-15。原构建环境的 V97i 桥接 A 版已临时启动。主卡会话成功，三次采样均未注册。

## 实机结果

本次采集 24 份快照，USB 错误为 0。基带在 661 毫秒就绪，主应用请求发出一次并返回成功。第 5、20、50 秒主应用都为 READY，前两次未注册，最后一次正在搜网。约第 53.87 秒记录到复位。诊断窗口结束后关停通过，EFS LUN5 校验无改写。尚未证实无法入网的原因。

该结果来自原先构建的镜像。新合并的源码尚未完成全量链接和实机复测。

## 实机与源码核对

[V97h 记录](../dada-port97h/result97h.json)显示 iOS 请求卡槽映射 10 次，直接配置会话 0 次。三轮均已在线，但第一槽仅检测到 USIM，主应用不可见。第 5 和 20 秒已经存在问题，第 28.8 秒才复位。原桥接参数未开启主应用处理，且被动观察会清空应用标识，不能用来组装请求。

对照[红魔 Q7](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/2399474bf91ca7bde0b535b628e609440dfd3cf6/docs/baseband/m0_commcenter_re.md#L357-L377)和 [K90 的独立实现](https://github.com/iola1999/hackios-xnu-kernel/blob/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/bsd/dev/annibale/annibale_modem_enroll.inc)，再读取本地 23G90 系统卷核对字段。[核验脚本](verify23g90.py)确认 0x006e 使用独立的主槽 0x10 和副槽 0x11，各一个字节。原代码可能把缺失的主槽当成第一槽。数据订阅切换是另一类消息。

## 修改与限制

- [映射解析](hakios_bb_qmux.c.patch)按 23G90 区分主副槽，不接受缺失、冲突或模糊的主卡目标。仅显式指定第一槽为主卡时可以请求处理。双卡切换仍受限制。
- [基带处理](hakios_nx789j_modem.c.patch)在限时桥接配置下开启原有主应用路径，保留 iOS 控制射频。重新读取卡状态，校验端点、事务、时效、在线状态、校准保护和 PIN 状态。第一槽限单应用，未分配时最多尝试一次主会话请求。拒绝、超时或发送失败不重发。没有提交 PIN。复位、服务失效和关停时取消未完成的准备工作。成功应答后重新读取状态。应用响应、卡就绪、注册、数据须分开验证。
- 为满足引导命令长度，桥接版移除显式 1100 MHz 参数。当前小米 15 SM8750 已走红魔默认 1100 MHz 路径，未改调频和温控源码。日用版和独立注册参数不变。
- [双链接](build.log)、[五份回拆](check97i.py.log)、[布局](layout.log)、[字段验证](abi.log)、[协议测试](test_map.log)、[会话测试](test97i.log)和[历史回放](review.log)通过。桥接诊断 60 秒后仍会关停。未验证移动数据、短信、电话、长期稳定性、功耗及图标。
- 恢复前阅读 PROJECT_MEMORY.md 顶部开发准则。先恢复 V97h 构建依赖，在 /mnt 解开 resume97i.tgz 后使用 build97i.py。Windows 端按 make_scripts.py、pack97i.py、check97i.py、prepare97i.py、verify_layout.py 核验。无参数 boot97i.py 只做离线检查。
