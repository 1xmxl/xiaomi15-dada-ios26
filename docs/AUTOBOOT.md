# 小米 15（dada）免电脑引导启动制作工具

**本项目支持免电脑引导启动。** 手机在 B 槽刷入自启引导器，并把 `DADABOOT` 格式的启动镜像写入独立的 `darwin` 分区后，开机不插 USB 线等待 3 秒即可自动拉起 iOS 26.6.2（23G90），全程无需连接电脑。

## 当前验证状态

- **2026-12-09 已实机跑通。** 当时在小米 15 上用 v40 镜像将 `DADABOOT` ROM 写入 `darwin` 分区（LBA `5061120`），在 `boot_b` 刷入自启引导器并补齐 B 槽配套原厂分区后，切换 B 槽拔线重启成功自动进入全 8 核 iOS，A 槽原厂安卓保持完整。
- **V97i 尚未复测自启。** 当前 V97i 预览包只完成过插线 USB 临时调试验证，测试机已在 2026-12-22 移除 `darwin` 和 `var` 分区并恢复安卓容量。新版内核或新 ROM 写入 B 槽前请先完成备份与离线校验。

## 工具包内容

独立压缩包 `dada-autoboot-tool.zip` 可在 GitHub Release 页面下载。仅依赖 Python 3.10 或更高版本的标准库，不含苹果固件、密钥、系统卷或个人设备序列号。

| 文件 | 用途 |
| --- | --- |
| `tools/build_autoboot_rom.py` | 把 `XNUP` `.bin` 启动包封装成 4 KiB 对齐的 `DADABOOT` `.img`，并支持校验、解包和引导镜像检查 |
| `tools/test_autoboot_rom.py` | 合成数据单元测试，覆盖打包回读、8 核参数切换、CRC-32 损坏、填充异常和超限拦截 |
| `boot/ios26-dada-final-boot-b-autoboot.img` | B 槽免电脑自启引导器（2,240,512 字节）。开机先等 3 秒检测 USB 主机，不插线就自动加载 `darwin` 分区的 ROM，插线则停在 `xnuloader` 救砖和调试模式 |
| `boot/ios26-dada-final-boot-b.img` | B 槽手动 USB 引导器（2,240,512 字节）。始终停在 `xnuloader` 等待电脑发送命令，同样支持 `oem write-rom` 和 `oem run-disk` |
| `SHA256SUMS.txt` | 工具包内各文件 SHA-256 校验清单 |

## DADABOOT 封装格式

该格式与引导器 `write_dada_disk_payload()` 的检查完全一致，方便其他开发者校验或自研工具对接。

| 字段或限制 | 取值 |
| --- | --- |
| 扇区大小 | `4096` 字节 |
| 头部魔数与字段 | `0..8` 字节为 `DADABOOT`，`8..12` 为小端载荷长度，`12..16` 为载荷 CRC-32，`16..4096` 补零 |
| 载荷起点与范围 | `4096` 字节起存放 `XNUP` `.bin`，末尾补零至 4 KiB 对齐，长度须在 `4096` 至 `128 MiB` 之间 |
| `darwin` 分区写入起点 | LBA `5061120`（日志区 LBA `5060608`） |
| 分区边界校验 | 引导器校验 `block_size == 4096`、`last_block == 5242879`（20 GiB 槽位）且总偏移不越界 |

## 制作与校验命令

在解压目录执行以下命令。按需把 `python` 换成 `python3`。

```sh
python tools/test_autoboot_rom.py
python tools/build_autoboot_rom.py inspect-boot boot/ios26-dada-final-boot-b-autoboot.img --require-autoboot
python tools/build_autoboot_rom.py inspect-boot boot/ios26-dada-final-boot-b.img
```

把现有 `XNUP` 启动包（如 `dada97i-daily.bin` 或自己改过 `rc.jobs`/内核的包）封装为 8 核免电脑启动 ROM。`--standalone` 会去掉 `bootcpu=*` 并补上 `ufs_native_only=1`。

```sh
python tools/build_autoboot_rom.py pack my-daily.bin my-darwin-rom.img --standalone
python tools/build_autoboot_rom.py verify my-darwin-rom.img
```

如需替换启动参数、内核或 RAM 盘，可继续追加 `--add-arg`、`--remove-arg`、`--cmdline`、`--kernel` 或 `--ramdisk`。工具拒绝覆盖已存在的输出文件，也不会主动连接或刷写手机。

需要从 `DADABOOT` 镜像还原出 `XNUP` 启动包时执行以下命令。

```sh
python tools/build_autoboot_rom.py unpack my-darwin-rom.img extracted.bin
```

## 手机端部署要点

此工具只负责离线生成和校验。手机上启用免电脑引导需要满足以下前提，操作前请先备份重要数据。

1. 设备已完成双系统分区布局，具备独立的 `darwin` 和 `var` 分区以及匹配的 23G90 系统卷。**不要对只有 Android 的机器或 DSU 布局直接写入。**
2. B 槽底层的 `vendor_boot_b`、`init_boot_b`、`dtbo_b`、`imagefv_b` 须保持完整原厂镜像（SM8750 的 ABL 启动 v4 `boot_b` 前会读取 `vendor_boot_b`，为空会弹回 Fastboot）。保留 A 槽原厂安卓分区不动。
3. 在手机进入 bootloader Fastboot 后临时引导手动版 `boot/ios26-dada-final-boot-b.img`，等待 `xnuloader` 上线后执行 `fastboot -s xnuloader stage my-darwin-rom.img` 和 `fastboot -s xnuloader oem write-rom`。引导器会先校验魔数、大小和 CRC-32，写入 LBA `5061120` 后再读回核对。
4. 确认 `oem write-rom` 返回成功后，再在原厂 Fastboot 刷入 `boot/ios26-dada-final-boot-b-autoboot.img` 到 `boot_b`，执行 `fastboot set_active b` 后重启并立即拔掉 USB 线，等待 3 秒即可自动启动 iOS。

## 排障与日志

- 真 8 核模式下 CPU 0 已交给 iOS 内核，USB 实时 `oem log` 不可用。需要抓日志或回救时，开机插着 USB 线让 B 槽停留在 `xnuloader`，或者切回 A 槽 `boot_a` 进入原厂安卓。
- 如果开机卡在 `xnuloader` 并提示载荷校验失败，请重新核对 `my-darwin-rom.img` 的 `verify` 结果和 `darwin` 分区边界。
