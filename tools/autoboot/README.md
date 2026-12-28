# B 槽免电脑引导器原始构建脚本

本目录保存了生成 `ios26-dada-final-boot-b-autoboot.img` 和 `ios26-dada-final-boot-b.img` 时使用的三份原始 Python 脚本，供协作者审查和修改 `xnuloader` 的补丁逻辑。

| 文件 | 用途 |
| --- | --- |
| `build-final-rom.py` | 注入 `write_dada_disk_payload()`（`oem write-rom`）、`autoboot_rom_if_unplugged()`（拔线 3 秒自动从 `darwin` 分区拉起 iOS）、`oem bootloader`、`oem dpuscreen`，并生成两份 B 槽 `boot` 镜像和 `DADABOOT` ROM |
| `build-manual-disk-candidate.py` | 基础 B 槽引导器编译与镜像组装逻辑，引用了原工作区路径 |
| `build-ios26-wifi.py` | `build-final-rom.py` 调用的引导器源码模板与配置封装逻辑 |

这些脚本保留了原开发机上的绝对路径（例如 `G:/15系统/ios26-dada`），直接运行前需改成本地目录和对应构建依赖。只需要把现有 `XNUP` `.bin` 封装成 `DADABOOT` `.img` 或检查引导镜像时，请直接使用跨平台的标准库工具 [build_autoboot_rom.py](../build_autoboot_rom.py) 和 [使用说明](../../docs/AUTOBOOT.md)。
