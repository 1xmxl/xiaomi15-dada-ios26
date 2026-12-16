# 从源码核对 V97i

适用于小米 15（dada，SM8750），目标系统是 iOS 26.6.2（23G90）。下载 Apple 系统镜像后，还需要对应的内核、引导器、RAM 盘、设备固件及用户空间组件。这里提供源码合并和离线核对工具，尚未验证在全新机器上从零链接、打包并启动。

## 先检查已经启动的版本

基础版 [dada-ios.sh](../base-dada/base/tools/dada-ios.sh) 已打开触摸和 GPU。只运行该脚本不会自动应用本目录补丁。以下差异可以帮助判断当前使用了哪套配置。

| 项目 | 基础脚本 | V97i 日用配置 |
|---|---|---|
| Wi-Fi | `dadawifi=1` | `dadawifi=4`，另有开关、天线共享、发送额度参数 |
| CPU | `dadacpu=3` | 另有 `dadacpu_profile=2`、`psci_idle=2`、`core0_idle=2` |
| 显示 | `dadascan=1` | 另有 `fb_hz=120`、`fb_dcs=4`、`dadascan_zc_slots=3` |
| 触感 | 未指定 | `dadahaptic=1` |
| 蜂窝 | 未指定 | 日用版不开启蜂窝诊断，桥接版只运行约 60 秒 |

在仓库根目录用 Python 3.10 或更高版本执行。把路径换成本机的 XNUP 文件或已解开的日用 RAM 盘目录。三条命令可独立使用。

```sh
python3 tools/check_v97i.py /path/to/daily.bin
python3 tools/check_v97i.py --profile bridge-a /path/to/bridge-a.bin
python3 tools/check_v97i.py --daily-root /path/to/unpacked-ramdisk
```

工具在本机读取文件，分别比较内核、RAM 盘和整个启动包的 SHA-256，列出缺失、变动和重复的启动参数。不会发送文件或访问手机。返回 0 表示所选检查全部匹配。重编译、重新打包或时间戳改变都可能产生不同散列。仅凭散列差异无法认定某个功能失效。检查基准见[原始构建清单](../versions/dada-port97i/verified97i.json)和[148 个日用文件的散列](daily-files.json)。后者只覆盖选定文件。

## 准备内核源码

需要 Git 和 Python。请使用干净的 [Apple XNU 12377.121.6](https://github.com/apple-oss-distributions/xnu/tree/xnu-12377.121.6) 源码，保留 LF 换行。输出目录必须是尚不存在的同级目录。下面的第一条命令只需在没有源码时执行。

```sh
git -c core.autocrlf=false clone --depth 1 --branch xnu-12377.121.6 https://github.com/apple-oss-distributions/xnu.git xnu-clean
python3 tools/prepare_v97i.py xnu-clean xnu-dada-v97i
python3 tools/prepare_v97i.py xnu-dada-v97i
python3 tools/test_v97i.py
```

准备工具复制输入源码，依次应用[基础补丁](../base-dada/kernel/xnu-12377.121.6-dada.patch)和[增量补丁](v97i-from-base.patch)，安装 [HFS](hfs) 与 [V64 兼容代码](v64_dev_stubs.c)，最后校验 [175 个文件](sources.json)。其中 110 个来自增量补丁，64 个来自 HFS，还有 1 个兼容文件。重复检查只需传入输出目录。请勿在已应用基础补丁的树上重复应用。

## 构建范围

- 内核配置使用 ARM64、BCM2837、DEVELOPMENT 和 arm64e。补丁把原先单独编译的驱动列入构建清单，给 HFS 和 pmap 加入编译参数，并通过 genassym 从当前 cpu_data_t 计算时间基准偏移。在历史配置中得到 88。使用原环境的 SDK、编译记录和生成头文件，113 项编译检查通过。尚未验证全量 make、最终链接或与原内核逐字节一致。
- [Wi-Fi](wifi) 保存 V31 的四个修改文件和恢复脚本。脚本依赖原构建目录中的 ath12k 源码、生成头文件、其他目标文件和导出列表。未从零复现该外部对象。启动参数本身无法替代驱动或固件。
- [用户空间](userland) 保存 V43 音频插件、V46 persona、V48 var_store、V49 init 和 libmini。对应四份历史二进制与原日用 RAM 盘的文件散列一致。本次编译了六个源文件，未验证重新链接后的产物。音频和 persona 需要 iOS SDK。编译时将 current/userland 加入头文件搜索路径。
- 完整构建还需要对应的 SDK、arm64e 工具链、[IIG 修正](../early-build/iig-arm64e-rpc-thunks.patch)、firehose 和 pthread 静态库、图形运行库、引导器、设备固件与本地系统素材。历史版本目录里的构建脚本使用原环境路径。当前工具不会刷机，也不会生成可直接启动的镜像。

许可和来源见 [NOTICE](../base-dada/NOTICE.md)、[APSL 2.0](../base-dada/LICENSES/APSL-2.0.txt)、[上游许可](../notices)及各文件头。HFS 基于 Apple hfs-715.120.4，Wi-Fi 文件保留原有许可说明。
