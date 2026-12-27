# en3f 内核与 audio21 固件处理

小米 15（dada / SM8750），iOS 26.6.2（23G90）。@PdyLZY（SkyLZY-233）提供 2026-12-25 的源码、构建记录和样本。本目录保留这组改动，原 [V97i](../README.md) 继续作为对照基线。

## 合并 Mav25 固件

用 Python 3.11 或更新版本在仓库根目录运行。脚本直接使用 [仓库中的 APFS 工具](../../base-dada/userland/tools/apfs)，固件由本地输入提供。

```sh
python current/en3f-audio21/v97i-dsu-fixed/build_firmware_ramdisk.py telephony.apfs package.apfs merged.apfs
```

1. `telephony.apfs` 提供更新的用户空间文件，须已去掉原固件目录。
2. `package.apfs` 提供同卷名的完整 Wave76 RAM 盘，须带有 `usr/local/standalone/firmware/Baseband/Mav25/Info.plist`。交接包中的 audio16 和 audio21 都带有固件目录，适合作为第二个输入。
3. 脚本将第一个输入的文件覆盖到第二个输入的目录树上，压缩重建并回读比对。请给出新的输出文件名。旁边的 `merged.apfs.json` 记录输入、输出散列和替换项。

离线核对时，从 audio21 临时去掉固件目录的 38 个节点，再与 audio16 合并。回读的 954 个节点与 audio21 的路径、类型、权限、属主、属组和内容一致。重新打包后的镜像 SHA-256 与原镜像不同。原样本的散列见 [audio21.json](audio21.json)。

## 继续修改音频和状态栏

[用户空间源码](userland) 包含 RedwoodAudio 插件及其头文件。[状态栏源码](v97i-dsu-fixed/dada_statusbar_clock.c) 与音频插件对应 audio16 到 audio21 之间变动的两个文件。交接时的 `audio_plugin.c` 晚于 audio21 的打包时间，继续开发时以工作副本为准。

在 Windows 上使用 WSL Ubuntu 和 clang-21。把本机的 `iPhoneOS16.5.sdk`、`theos-ios-test-210562a/`、`rcodesign-0.29.0/` 放在本目录的 `toolchain/` 下，目录结构见 [audio_tools.py](v97i-dsu-fixed/audio_tools.py)。可用 `DADA_SPEEX_ARCHIVE` 指定 WSL 中的 SpeexDSP 1.2.1 源码包。以下命令从仓库根目录运行。

```sh
python current/en3f-audio21/v97i-dsu-fixed/build_en2m_ramdisk.py --source audio16.apfs --output rebuilt.apfs --audio --status-layout
```

## 对照内核源码

按 [V97i 源码准备步骤](../README.md) 生成干净的 `xnu-dada-v97i`，再从仓库根目录应用一次差异。已有交接包中 XNU 基线的开发者可直接使用原基线。

```sh
git -c core.autocrlf=false apply --check --directory=xnu-dada-v97i current/en3f-audio21/en3f-from-v97i.patch
git -c core.autocrlf=false apply --directory=xnu-dada-v97i current/en3f-audio21/en3f-from-v97i.patch
```

对照交接包内的 6333 个 XNU 普通文件，补丁补齐了 `bsd/dev/redwood_audio.c`、`bsd/sys/redwood_audio.h` 的音频时钟修改和 `bsd/dev/hakios_dada_cpu.c` 的头文件。应用后再运行 en3f 的源码变换。修改 [构建脚本](v97i-dsu-fixed/build_radio_diag_kernel.py) 及其导入的模块可影响后续构建。[kernel](kernel) 存放这次变换后的 21 份 C/C++ 文件和 8 份头文件及包含文件，供审查和对照。

增量链接需要本地 V97i 构建缓存（含原始目标文件、编译记录、链接器及有效的路径）、`v97i-dsu-fixed/dada-camera-stock/` 下的 OVX9100 输入和输出目录内的 `ios26-ath12k-wifi7.o`。在 WSL 中将 `CACHE` 指向包含 `xnu-dada-v97i/` 和 `kernel-build/` 的缓存目录，将 `OUT` 指向已有的输出目录。

```sh
python3 current/en3f-audio21/v97i-dsu-fixed/build_radio_diag_kernel.py "$CACHE" "$OUT/en3f.macho" \
  --ssr-uim-recovery --nas-signal-diag --bsp-prov-fix --lic-service --cold-boot-retry \
  --audio-e1-ok --qmi-err-diag --surface-oom-fix --ipa-pdp-boot-init --cell-en1 \
  --hs-fix --voice-diag --qmi-trace --ap-ims --pass-ims-pref --usb-charge \
  --panel-idle --wifi7 --receiver --call-log
```

已离线复核 21 份变换结果与快照逐字节一致，原内核包含 [en3f.json](en3f.json) 中的全部 78 个标记。本次核对范围截止到源码变换和固件合并，完整链接、重新编译插件和真机启动仍待验证。

内核和原版用户空间来源见 [NOTICE](../../base-dada/NOTICE.md) 与 [许可](../../notices)。[可选 AP 媒体适配源码](annibale) 来自交接包中的 Redmi K90 Annibale 项目。
