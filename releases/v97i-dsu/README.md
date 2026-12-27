# V97i DSU 启动包

适用于小米 15 `dada / SM8750` 和 iOS 26.6.2 `23G90`。

源码仓库包含内核补丁、用户空间源码、Cryptex 处理脚本与校验工具。此目录保存历史 DSU 归档格式。当前公开的 V97i 日用版附件没有完整系统卷。请先看[本地构建说明](../../docs/BUILD-23G90.md)。

## 下载与合并

仅在已有同一批全部 `dsu-system-template-23G90.gz.partNN` 时，将它们放在同一目录执行

`python3 tools/assemble_v97i_dsu.py dsu-system-template-23G90.gz.part01`

合并后用 `SHA256SUMS-v97i-dsu.txt` 校验完整 gzip，再由 Android DSU 安装器导入。

`dada97i-dsu.bin` 是为 DSU 准备的 V97i 启动包，已移除独立 Darwin 分区写入参数，系统卷从 DSU 读取。`dada92-usb.img` 是支持 `oem dsu` 的临时引导器。

这是开发预览包，尚未在另一台电脑完成全流程编译，也没有用这份新 DSU 启动包进行新一轮真机验收。启动前应备份 Android 数据并确认设备能回到原厂 Fastboot。不要把 gzip 文件直接刷入 UFS 分区。

`tools/check_v97i.py` 可以核对日用版，`tools/build_v97i_dsu.py` 可以从原始日用包重建 DSU 启动参数。
