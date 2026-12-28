# 在本地构建小米 15 的 23G90 候选镜像

目标设备是小米 15（dada），固件为 iPhone18,1 的 26.6.2（23G90）。默认流程复用公开 V97i 日用启动包中的内核和 RAM 盘。构建结果供开发检查，完整 IPSW 到启动的流程尚未通过实机验收。所有命令仅写本机文件。

## 准备输入

从仓库根目录运行以下命令。使用 Linux、Python 3.11 以上、curl、支持硬链接的本地磁盘。输出放在源码目录外，给固件、解密后的文件、工作目录和最终镜像留足空间。只在本地保管密钥和设备材料。

```sh
python3 tools/test_v97i.py
python3 tools/test_build_23g90.py
mkdir -p ../inputs
curl -fL https://github.com/1xmxl/xiaomi15-dada-ios26/releases/download/v97i-daily/dada97i-daily.bin -o ../inputs/dada97i-daily.bin
curl -fL https://github.com/1xmxl/xiaomi15-dada-ios26/releases/download/aea-23g90-v1/AEA-23G90.zip -o ../inputs/AEA-23G90.zip
python3 early-build/download_ipsw.py
```

下载器分段拉取固定版本并核对 SHA-256。已有固件可跳过下载，直接将下文 IPSW 路径换成本地文件。工具会校验启动包和解密工具包的散列。只做启动包开发时跳到下方的 RAM 盘章节，无需下载苹果固件。

## 从 IPSW 构建

- 安装 Node.js 22 以上、[apfs-fuse](https://github.com/sgan81/apfs-fuse)、fusermount3 或 fusermount。当前用户需要能使用 /dev/fuse。
- 用 clang 和支持静态 arm64e 的 cctools ld64 编译 stage0，可通过 CLANG 和 LD64 指定可执行文件路径。已有对应的静态程序可传 `--stage0 /path/to/stage0`。工具会检查 Mach-O 架构、静态入口和目标路径。请勿用 RAM 盘的 stage0dsu 代替。
- 在仓库外的 ../keys 目录放入有权使用的三个对称密钥，分别命名为 `094-95416-090.txt`、`094-97238-092.txt` 和 `094-96450-093.txt`。每个文件只放一个 32 字节密钥的十六进制或 Base64 文本。工具不提供密钥。AppOS 本身是普通 DMG。
- 官方 `23G90` IPSW 中这三个 `.dmg.aea` 的明文文件头均自带同一个 Apple 公开 `com.apple.wkms.fcs-key-url`。协作者也可以直接用开源工具 [blacktop/ipsw](https://github.com/blacktop/ipsw)（原环境版本为 `3.1.752`）对提取出的三个 `.dmg.aea` 执行 `ipsw fw aea --key <文件名.dmg.aea>` 或 `--fcs-key` 获取对应密钥，再配合 `ipsw fw aea --key-val <base64:...> -o <输出目录> <文件名.dmg.aea>` 解出三个明文 DMG 后走下表的 `--images` 模式。原环境已用该流程验证 `ExclaveOS` 完整解密，`OS` 与 `SystemOS` 只核对了 `--key` 输出。
- 先用 `--check` 查看依赖。通过后去掉该参数再执行。预检不验证密钥内容、挂载结果和启动能力。

```sh
python3 tools/build_23g90.py \
  --daily ../inputs/dada97i-daily.bin \
  --ipsw firmware/iPhone18,1_26.6.2_23G90_Restore.ipsw \
  --aea ../inputs/AEA-23G90.zip --keys ../keys \
  --profile daily --output ../candidate --check
```

构建时核对 IPSW 散列和 v53ap 抹除安装清单，提取四个成员，在本机用提供的密钥解密三个 AEA，挂载四个卷，在内存里拼接目录树并从源卷读取文件。工具保留输入提供的权限、所有者和符号链接。生成 system.apfs 后回读检查版本、两级 launchd、85 个必需缓存文件、AppOS 与 ExclaveOS 的代表文件及两个插件链接。输入卷保持只读。输出目录须为新目录。

| 已有材料 | 可替换的参数 |
| --- | --- |
| 四个明文 DMG | 用 `--images ../images` 代替 `--ipsw`、`--aea`、`--keys`。文件名为 094-95416-090.dmg、094-97238-092.dmg、094-96441-094.dmg、094-96450-093.dmg |
| 已挂载的四个卷 | 用 `--trees ../mounts` 替代上述输入。子目录 root、os、app、exclave 分别指向四个卷的文件树根目录。保留原始 Unix 权限和链接，不要放普通 Windows 解压副本 |
| 已核对的系统启动任务 | 追加 `--jobs ../inputs/LaunchDaemons`。默认使用 V97i RAM 盘的 564 个任务，历史日用系统卷有 565 个，两份配置有差异 |

输出包含 system.apfs、对应的启动包和 SHA256SUMS.txt。选择 `--profile dsu` 还会生成回读验证过的 20 GiB 零填充 gzip，原始镜像超过容量时会停止。daily 保留独立分区写入参数。DSU 和双系统的启动包不能混用。这里没有刷机或安装步骤。

```sh
python3 tools/build_system.py verify ../candidate/system.apfs
(cd ../candidate && sha256sum -c SHA256SUMS.txt)
```

## RAM 盘和启动包

```sh
python3 tools/build_payload.py split ../inputs/dada97i-daily.bin ../parts
python3 tools/build_payload.py ram ../parts/daily.apfs ../rebuilt.apfs
python3 tools/build_payload.py pack ../inputs/dada97i-daily.bin ../test.bin --profile dsu --ram ../rebuilt.apfs
```

ram 支持重复传入 `--replace /sbin/init=../my-init` 以替换现有普通文件。重打包后核对目录、文件内容、链接、权限和 UID/GID。重打包会改变卷布局和散列，扩展属性及硬链接关系不保证恢复。pack 接受可选的 `--kernel` 和 `--ram`，省略两者时复用原始内容。只导入可信的本地输入。

## 从源码准备内核

按 [V97i 源码说明](../current/README.md) 取得干净的 xnu-12377.121.6。下面是从历史 Linux 环境整理的实验入口，独立于上面的启动包复用流程。使用路径不含空格的专用构建目录。先准备可写 SDK 副本 sdk、iPhoneOS.platform 目录 platform、支持 arm64e 的 Clang、cctools ld64、修正后的 iig、llvm-ar、libbsd 开发文件、flex、bison、m4 和 make。IIG、LD64、LIBDISPATCH、LIBPTHREAD 均用绝对路径。历史库源码版本分别为 a641558 和 a6c70ca。

```sh
repo="$PWD"
mkdir -p ../kernel-work
python3 tools/prepare_v97i.py ../xnu-clean ../kernel-work/xnu-src
cd ../kernel-work
export IIG=/path/to/iig LD64=/path/to/ld64
export LIBDISPATCH=/path/to/libdispatch LIBPTHREAD=/path/to/libpthread
bash "$repo/tools/xnu26/build.sh" exporthdrs
bash "$repo/tools/xnu26/build.sh" libraries
bash "$repo/tools/xnu26/build.sh"
```

libraries 会在工作区的 SDK 副本中更新 libfirehose_kernel.a 和 libpthread_kext.a。原始 SDK 应另行保留。可设置 DADA_XNU_CLANG、LLVM_AR、JOBS 和 XNU_PLATFORM_PATH。完整链接还依赖平台工具与设备驱动对象。Wi-Fi ath12k、图形运行库和设备固件仍依赖外部材料。启动包复用流程不会自动编译或替换它们。

## 验证范围

已核对原始 IPSW、现有日用卷和公开 V97i 参考启动包。四棵小型测试目录配合真实 stage0 和 RAM 盘跑通过候选组装。既有内核编译记录下的 113 个编译检查通过。完整固件解密、四个真实源卷自动挂载、在新 Linux 环境完成内核链接和真机启动仍待验证。不得将小样本产物用于设备。
