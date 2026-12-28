# 一起开发小米 15 iOS 移植

[协作看板](https://github.com/1xmxl/xiaomi15-dada-ios26/issues/1) · [待认领](https://github.com/1xmxl/xiaomi15-dada-ios26/issues?q=is%3Aissue%20label%3A%E5%8D%8F%E4%BD%9C%E4%BB%BB%E5%8A%A1%20is%3Aopen%20no%3Aassignee) · [需要协助](https://github.com/1xmxl/xiaomi15-dada-ios26/issues?q=is%3Aissue%20label%3A%E5%8D%8F%E4%BD%9C%E4%BB%BB%E5%8A%A1%20is%3Aopen%20label%3A%E9%9C%80%E8%A6%81%E5%8D%8F%E5%8A%A9) · [新建任务](https://github.com/1xmxl/xiaomi15-dada-ios26/issues/new?template=01-task.yml) · [反馈问题](https://github.com/1xmxl/xiaomi15-dada-ios26/issues/new?template=02-bug.yml)

## 认领一件能独立完成的事

1. 搜模块名、文件名或现象。已有任务就到原帖约分工。想做新方向时，用「协作任务」模板开 Issue，在侧栏把 #1 设为父任务。
2. 在 Assignees 加上自己，保留其他参与者。没有权限时留言即可。有现成分支或实验结果也可以直接贴上来。
3. 回复一句就能开工。例如「我负责复现上滑闪屏，基于 en3f，先看 MiniIOSurface。谁能用相同版本做对照？」

技术讨论可以在群里进行。确定分工、换基线或交接时，把决定写回 Issue。复现、代码审查和真机验证都可以单独认领。

## 让别人看得出进度

| 情况 | 在同一个 Issue 上操作 |
| --- | --- |
| 可以认领 | 保持开放，留空 Assignees |
| 正在做 | 加入 Assignees，贴分支或草稿 PR |
| 需要联测 | 加 `待验证`，写明测试版本、步骤和预期 |
| 有阻塞 | 加 `需要协助`，说明需要谁提供什么，解决后移除标签 |
| 暂停或交接 | 留下已完成内容、分支和下一步，移除自己的指派 |
| 达到完成条件 | 贴结果或合并记录，关闭任务 |

## 减少代码冲突

- 从最新 `main` 为每项工作开分支，例如 `audio/4-route`。同一任务多人参与时，可以按复现、实现、复测拆分，各自关联原 Issue。
- 改动同一个文件、启动参数或打包脚本前，在关联任务里约好接口和合并顺序。先提交共享改动，再让依赖它的分支同步。
- 一个 PR 聚焦一件事。向 `main` 提交 PR 后，请另一位有写入权限的成员审阅。合并前需要至少一人批准，并解决所有审阅讨论。批准后如果又改了代码，请重新请求审阅。
- 仍需真机验证时用 `Refs #编号`，完成全部条件才用 `Closes #编号`。看板 #1 长期开放。
- 保留原作者和上游出处。联合开发时在 PR 写明贡献者和各自的工作，合并时保留作者信息。

## 选对基线和验证方式

- [V97i 基线](current/README.md) 与 [en3f / audio21](current/en3f-audio21/README.md) 分开记录。en3f 的 `kernel/` 是对照快照，后续构建请修改实际生成源码的脚本或输入。
- 记录提交号、内核和 RAM 盘版本，注明独立分区双系统、DSU 或仅离线。报告里区分源码核对、编译、镜像回读和真机结果。性能对比保留正常调频和温控，写清场景与次数。
- 只提交相关源码、补丁和脱敏记录。完整系统、厂商固件、个人标识、签名材料和原始设备日志留在本机。公开附件由维护者统一发布。

## 团队与署名

| 账号 | 参与记录 |
| --- | --- |
| [1xmxl](https://github.com/1xmxl) | 仓库维护、V97i 基线与版本整合 |
| [PdyLZY / SkyLZY-233](https://github.com/PdyLZY) | en3f 内核、audio21 源码和固件处理交接 |
| [@hazuk1 / Kimi-2011](https://github.com/Kimi-2011) | `fix4`→`fix42` 源码交接：CPU/GPU 异构调度与温控、`dadascan_dd` 动态零拷贝与 `fix41` 相机电源域修复、自动 `oem stop` 回 `fastboot`、USB 超时 `IOKit` 诊断、蜂窝 `ipa-flush`、用户态稳定性与 Safari/WebKit 定位（见 [contrib/kimi-fix41-42](contrib/kimi-fix41-42/README.md)） |
| [7Night-kqx](https://github.com/7Night-kqx)、[TUSB-5834](https://github.com/TUSB-5834) | 协作成员，具体分工见各自认领的任务 |

欢迎在 PR 中补充署名、测试记录和上游链接。项目来源见 [NOTICE](base-dada/NOTICE.md) 和[上游许可](notices)。
