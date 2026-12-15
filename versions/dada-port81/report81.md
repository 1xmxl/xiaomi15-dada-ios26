# 小米 15 · iOS 26.5 移植核对

2026-12-13 | dada / SM8750 | 仅离线验证，未发布，未碰手机

## 哪些改动已经打包

- 显示对照版只替换 v80 的 RedwoodMetal。采用[红魔 t117 的 Test 6B](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/2399474bf91ca7bde0b535b628e609440dfd3cf6/docs/scanout_sync_t121.md)，桌面合成进程写显示表面时，等 GPU 完成才返回。普通应用和非显示命令保持原方式。红魔当时采用 CPU 拷贝，小米 15 使用三槽零拷贝。这可能降低旧帧回闪，也可能延长合成等待。v80 留有少量旧帧记录，无法解释用户看到的全部反复闪动。
- 组合版增加[红魔 G23、G25、G26、G27](https://github.com/GIT-LINCC/nx789j-hakios-ios26/tree/2399474bf91ca7bde0b535b628e609440dfd3cf6/patches/gpu2) 的 Turnip 补丁，涉及着色器重复计算、A830 并行执行估算、内存寻址、纹理行距、压缩、分块剔除和提交前同步。G23 有一处上下文差异，保留本机原有的 opc 初值。合并后的 21 个源文件补丁已用零模糊匹配复核。未移入 G24 的整机一致性设置。
- 组合版内核只移植[红魔 W51 缓存维护部分](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/2399474bf91ca7bde0b535b628e609440dfd3cf6/patches/xnu-12377/arm64-perf-w51.patch)。反汇编确认数据缓存清理新增 IDC 判断，只有硬件允许才跳过逐行清理。指令缓存已有按行处理，没产生第二项收益。保留原调频、温控和核心配置。没有证据表明这个局部变化能显著拉高 CPU 跑分。
- 逐一回读 v80、显示对照版、组合版，每份 844 个文件系统节点。与 v80 比较，显示版只变更 Metal，组合版变更 Metal、Turnip 和内核。启动参数仅时间不同。新旧 Turnip 的 12 个外部导出和 5840 个未定义符号分别一致。Metal 验证通过 300 个导出与 3949 个代码页。符号一致不能证明设备运行正确。构建有计时宏重复定义及链接参数弃用警告。

## 未接入镜像的部分

| 项目 | 离线证据 | 缺口 |
|---|---|---|
| 移动网络 | [K90](https://github.com/iola1999/hackios-redmi-k90-annibale/tree/e5583d305f5ac723df5d60fedc8b79508cd31ac6) 的 QMAP 主机测试通过。[红魔](https://github.com/GIT-LINCC/nx789j-hakios-ios26/tree/2399474bf91ca7bde0b535b628e609440dfd3cf6) IPA v5.5 通过静态检查和 26 组主机测试，独立试链接成功。没有运行上游整套设备验证。 | 缺少小米 15 基带启动、固件回调、SIM 注册及数据会话的整机证据。仅能链接不代表能联网。 |
| 亮度 | K90 主机夹具 60 项通过，18 个故意破坏逻辑的版本都检出了错误。K90 驱动直接编译缺辅助函数和屏幕接口。红魔驱动能生成目标文件。 | 当前内核缺读亮度、写亮度、熄屏清零、查询关屏四个接口，未确认本机面板范围与时序。没有套用其他屏幕参数。 |
| 图标 | [K90 图标偏色修复](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/e5583d305f5ac723df5d60fedc8b79508cd31ac6/docs/analysis/2026-11-17-transient-render-and-icon-fixes.md) 的零通道标志与纹理描述传递在 v80 已有等价逻辑。小米内核也已有 K90 表面使用计数归零通知。 | 现有日志没有 K90 诊断工具依赖的图标管线和导入事件。图标消失、错乱仍未定位。 |
| GB6 GPU | v80 日志有 Geekbench 6 的 Metal 函数特化回复被拒绝，随后进程异常退出。 | 现有证据不能证明因果。新 Turnip 不涉及上层特化回复处理，不能宣称已修。 |

[AdrenoMetal PR 84](https://github.com/UniXNU/AdrenoMetal/pull/84) 的调度头文件与现有版本相同，镜像已有启用标记。未重复计入改进。小米 15 公开仓库仅核对提交和目录。所有上游版本与镜像摘要见 [audit81.json](audit81.json)。源文件、补丁、离线测试日志和内部镜像保存在 F:/dada-port81，未覆盖 v80。
