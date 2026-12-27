# 小米 15（dada）V97i 开发与真机测试

**先确认手机上的系统卷。** 电脑上可以直接改启动脚本和打包。真机需要能临时启动自定义镜像的引导环境，以及匹配的 iOS 26.6.2（23G90）系统卷。全新 Android 手机单靠这个 ZIP 进不了 iOS。本预览版尚未完成真机验收，请使用有备份、能恢复 Android 的测试机。

| 手机现状 | 选择 |
| --- | --- |
| 已装本项目 23G90 DSU 系统卷 | 用 `dsu`，由内核通过引导器读取 DSU |
| 已按 V97i 双系统布局准备独立 Darwin 分区 | 用 `daily`，会启用存储写入 |
| 只有 Android 或不确定布局 | 可以离线开发。先核实系统卷，切勿尝试轮流启动两个配置 |

## 下载与校验

在 [预发布页](https://github.com/1xmxl/xiaomi15-dada-ios26/releases/tag/v97i-dsu-preview) 下载 **V97i-devkit.zip** 和 SHA256SUMS.txt。Windows 用 `Get-FileHash .\V97i-devkit.zip -Algorithm SHA256`，Linux 用 `sha256sum V97i-devkit.zip`，与清单中的同名行核对后解压。使用 Python 3.11 或更高版本，在解压目录执行。按需将 python 换成 python3。

```sh
python tools/phone_test.py --profile dsu
```

工具检查引导器和原包的 SHA-256，从原包生成 DSU 启动参数，再检查内核头和 RAM 盘。ZIP 已含 dada92-usb.img 和 dada97i-daily.bin。单独发布的 dada97i-daily.apfs 是小型启动 RAM 盘，不能当作 system.apfs。单独的 dada97i-dsu.bin 可用来核对生成结果。

需要完整源码时，在另一个目录执行以下命令。将 ZIP 中的两个原始文件放入仓库根目录，或每次追加 `--assets 解压目录`。在仓库内用 git switch -c 建立自己的开发分支。

```sh
git clone --branch build/23g90-local --single-branch https://github.com/1xmxl/xiaomi15-dada-ios26.git
cd xiaomi15-dada-ios26
git switch -c my-v97i-test
```

## 改一行并重新打包

```sh
python tools/phone_test.py --profile dsu --edit-jobs rc.jobs
```

将 rc.jobs 中传给 hello_dyn 的 MESH_SESSION_BEGIN 改成 TEAM_TEST_01，保存为 UTF-8、LF 换行。若任务执行并收集到标准输出，可搜索新参数。保留原包以便对照。

```sh
python tools/phone_test.py --profile dsu --build my-dsu.bin --replace /etc/rc.jobs=rc.jobs
python tools/phone_test.py --profile dsu --payload my-dsu.bin
```

工具逐项回读重打包的 RAM 盘，输出文件必须用新名字。每次构建从原包开始，多项修改要在同一条命令里重复使用 `--replace`，目标必须是 RAM 盘中已有的普通文件。替换已自行构建的原始 arm64e 内核可追加 `--kernel 路径`。结构检查无法证明自定义代码能运行。

### 修改 C 程序

示例源码在 base-dada/userland/userland/src/hello_dyn.c。修改第一条 printf，在有 Xcode 和 iPhoneOS SDK 的 Mac 上可按以下方式尝试编译和替换。该交叉编译示例尚未经实机验证。

```sh
xcrun --sdk iphoneos clang -arch arm64e -O1 -o hello_dyn base-dada/userland/userland/src/hello_dyn.c
python tools/phone_test.py --profile dsu --build my-code.bin --replace /bin/hello_dyn=hello_dyn --replace /etc/rc.jobs=rc.jobs
```

## 首次准备 DSU 系统卷

已有匹配系统卷时跳过。新设备请先在完整源码中按[本地构建指南](https://github.com/1xmxl/xiaomi15-dada-ios26/blob/v97i-dsu-preview/docs/BUILD-23G90.md)准备有权使用的输入，把示例的 `--profile daily` 改成 `--profile dsu`。完成构建并验证输出后，才会有下方使用的 20 GiB 槽位压缩包。不要把密钥、固件或个人设备数据提交到 GitHub。

以下是基于仓库 base-dada/base/tools/dada-dsu.sh 的实验性安装步骤，**会占用手机存储**。仅在已备份、支持 Android DSU 且没有其他 DSU 安装的测试机上操作。电脑安装 Android Platform-Tools，手机正常进入 Android 并授权 USB 调试。运行 `adb devices` 和 `adb shell getprop ro.product.device`，确认仅连接自己的 dada。在候选镜像目录执行 `adb shell gsi_tool status`，若有旧安装、权限错误或状态不明就停止。手机需留出 20 GiB 系统空间、2 GiB 数据空间及压缩包和临时文件空间。

```sh
adb push dsu-system-23G90.gz /sdcard/Download/dsu-system-23G90.gz
adb shell am start-activity -W -n com.android.dynsystem/com.android.dynsystem.VerificationActivity -a android.os.image.action.START_INSTALL -d file:///storage/emulated/0/Download/dsu-system-23G90.gz --el KEY_SYSTEM_SIZE 21474836480 --el KEY_USERDATA_SIZE 2147483648
```

在手机上检查并确认系统安装提示。等待安装完成，再查 `adb shell gsi_tool status`。启动安装界面不代表安装成功。若系统拒绝或没有完成提示，停止测试。**不要在 Android 通知里选择启动 GSI**，本项目仅使用其存储，下一步走 USB 临时引导。要移除本次测试卷，可在 Android 的 DSU 界面选择丢弃，卷内数据会丢失。

## 临时启动

回到开发包目录。保证电量充足，手动进入 bootloader Fastboot，确认 `fastboot devices` 只有目标手机。只有显式加上 `--boot` 才会访问设备。可用 `--fastboot 路径` 指定平台工具。先测原包，记录结果并重回 bootloader Fastboot，再运行第二条测试修改版。

```sh
python tools/phone_test.py --profile dsu --boot
python tools/phone_test.py --profile dsu --payload my-dsu.bin --boot
```

仅对现有独立 Darwin 双系统布局，前面所有打包和检查步骤均改用 daily，另取文件名 my-daily.bin。确认接受写入风险后才可执行以下命令。

```sh
python tools/phone_test.py --profile daily --payload my-daily.bin --boot --allow-darwin-writes
```

脚本检查机型，临时加载引导器，等待 xnuloader，再发送启动包和运行请求。脚本不调用 flash 或 erase。临时启动的代码仍可访问存储。出现运行请求已发送仅表示 Fastboot 命令完成。请另行记录屏幕、进入系统的情况和异常，失败时停止重试，按本机已验证的恢复流程返回 Android。反馈时附上源码提交、配置、启动包 SHA-256、原包和修改版分别停在哪一步，先清除序列号、账号和隐私信息。
