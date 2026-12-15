# 小米 15 离线移植核对 · 2026-12-13

这轮生成了显示版和蜂窝依赖验证版。两份均为内部产物，没有上机、刷写或测分。构建用的 Ubuntu 虚拟机只用了临时内存盘，项目文件和结果保存在 F 盘。

## 灵动岛

v80 日志显示实际画布为 1206×2670，面板为 1200×2670，旧遮罩左上角为 (432, 51)，大小 336×92。旧算法用物理宽度定位逻辑画布，中心落在 x=600，画布中心是 603。改用 [K90 根据 SpringBoard 布局得到的几何数据](https://github.com/iola1999/hackios-xnu-kernel/blob/f29b768341a4a2c121ba28f07b81d075ef720b8f/xnu/files/iokit/Kernel/MiniFramebufferIsland.h)，适配小米实际画布高度。静态遮罩改为 (415, 42)，376×110，圆角半径 55。沿用 K90 保留透明度的逐行混合，增加表面尺寸检查。与旧版相比，实心区域需要读回像素，性能影响未知。去掉旧版三个自定义尺寸参数，保留总开关。

上游 2622 高度和本机 2670 高度的主机测试均通过。后者含本机尺寸的参考采样和镜像对称检查，最大覆盖率误差为 4/255。小米零拷贝路径仍在送显表面叠加遮罩。没有验证实际挖孔、通知展开、播放动画、触控和截图。

## 手动亮度

采用[小米官方 O3 面板配置](https://github.com/MiCode/vendor_qcom_opensource_display-devicetree/blob/024e600389c28f2190f2e0e05cd353a9e8ed8ccb/display/dsi-panel-o3-42-0d-0a-dsc-cmd.dtsi)，配合[红魔亮度服务](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/2399474bf91ca7bde0b535b628e609440dfd3cf6/patches/xnu-12377/added/iokit/Kernel/MiniAppleARMBacklight.cpp)和 [K90 DSI 传输](https://github.com/iola1999/hackios-xnu-kernel/blob/f29b768341a4a2c121ba28f07b81d075ef720b8f/xnu/files/iokit/Kernel/MiniFramebufferDCS.inc)。两份镜像均配置手动亮度。使用 25 至 2731 的常规亮度区间，保留启动亮度，读不到有效初值时服务用 307 作初值。只在扫描控制器、物理尺寸、DSI 模式、帧计数及初始化检查通过后注册。实际设备面板型号尚未读取，尺寸不能唯一识别型号。

提取移植后的换算和命令组包代码，8192 个输入与额外边界值通过。没有验证真实寄存器响应。零亮度请求沿用 K90 取消待写亮度的行为，未接管整屏休眠、唤醒或自动亮度。

## 移动网络

[红魔蜂窝驱动来源](https://github.com/GIT-LINCC/nx789j-hakios-ios26/tree/2399474bf91ca7bde0b535b628e609440dfd3cf6/patches/xnu-12377/added/bsd/dev)。蜂窝依赖验证版包含 15 个重新编译的目标文件，其中 3 个属于显示部分。移入基带、QMI 消息、IPA 数据通道、IOKit 桥、固件只读访问及相关依赖。保留小米存储驱动，只增加两个只读入口。适配时移除红魔特有的电池扩展字段和传感器回调，仍有共享 ADSP、音频、Wi-Fi 及供电回归风险，单独保留显示版。对照本地小米 sun.dtsi，六个预留内存区地址与大小均相符。红魔基带桥主机测试通过，包括 5 万步模拟事件。未运行完整硬件测试。

两份镜像均未启动基带或打开移动数据。蜂窝依赖验证版仅用于核对链接和构建。红魔的用户态接入还涉及特定系统版本的 CommCenter 修改和设备激活判断，未照搬。当前没有适合本机、可直接复用且保留正常激活流程的完整接入方案。无法确认 SIM 注册、数据会话、运营商配置或实际上网。

## 继承内容与未解决问题

两份镜像和上轮组合版的 844 个文件系统节点逐一比较一致。启动参数除时间外只增加亮度选项。CPU、Turnip 及桌面合成同步改动沿用上轮。没有新的上机性能和闪屏结论。

[K90 图标修复](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/e5583d305f5ac723df5d60fedc8b79508cd31ac6/docs/analysis/2026-11-17-transient-render-and-icon-fixes.md) 的通道映射在当前驱动已有对应处理，另一部分依赖其专用渲染管线缓存。K90 的函数特化代理和 AIR 拼接后端与本机 Metal 编译请求的返回接口不同。v80 的 GB6 GPU 记录显示 28 个输入中第一个就被拒绝。没有找到可直接复用的完整修复。未改图标缓存、未伪造编译结果，未宣称图标和 GB6 GPU 问题已解决。
