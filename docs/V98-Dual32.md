# 小米 15 V98 双系统构建记录

适用范围为本次 4 KiB 逻辑块、20 GiB darwin 和 12 GiB var 的专用布局。分区边界固定，不能在其他容量、DSU 或旧版 64 GB 布局上套用。工具只做离线构建，不包含 GPT 和设备写入脚本。

| LUN 0 分区 | 首块 | 末块（含） | 内容 |
| --- | ---: | ---: | --- |
| darwin | 55652864 | 60895743 | 23G90 APFS，分区内日志和 DADABOOT |
| var | 60895744 | 64041471 | 12 GiB HFSX |

在 [V98 构建步骤](V98-DSU.md) 的 build_v98_inputs.py 命令中增加 --dual32，指定新的输出文件。该选项在临时目录打补丁并编译另外两个 UFS 驱动。链接控制组仍为 V97i。链接成功后将新版 radio98-kernel 另存为 radio98-dual32-kernel，保留原 DSU 文件。下面的 ASSETS 指向已准备好的开发素材目录。

```sh
python tools/v98_dual32.py --daily "$ASSETS/dada97i-daily.bin" --kernel "$ASSETS/radio98-dual32-kernel" --mode three --output v98-dual32-three.img
```

显示模式还可指定 six。输出是放在 darwin 相对块 5061120 的 DADABOOT 载荷，不能作为 Android boot 镜像或整个系统卷使用。两种模式均保留 var_fs=hfs、ufs_write=1 和 ufs_native_only=1。内核只在分区名、起点、长度、块大小及逻辑单元匹配时开放 HFSX 设备。控制器另行限制写入边界。禁用旧的裸 var_store 访问，禁止迁入旧布局的数据。

用户态仍用原始 daily RAM 盘。启动时 init 会尝试从旧 var_store 读取，驱动将拒绝该访问，旧初始化程序仍有可能写入迁移标记。旧日志里的 21.6 GiB 没有更新。首次使用只允许全新空白的专用 var，因为 init 在识别不到 HFSX 时会尝试格式化。挂载失败会退回临时存储，需确认实际挂载点和跨重启持久化才能验收。

2026-12-28 离线构建核验结果如下。

| 文件 | SHA-256 |
| --- | --- |
| radio98-dual32-kernel | f3c0e10827ef2abbaed818a818c107bf300d9f338a1984134f6835c7efd9d8af |
| v98-dual32-three.img | c59f77d7a9a88eaba77f3c52d20a6c409c70a88526efc9593c035c1d493f73fa |
| v98-dual32-six.img | 6b7e50a4792da6777ee5d1e27c65212ede5517ad4b3e46c5844a3c4d6b47ca2a |

## V98a 初始化清单修正

原版七核实机启动时，HFSX 已挂载，旧 init 的 16 KiB 缓冲区只读取了 20,175 字节清单的前 16,383 字节。日志显示只处理了两条文件记录，第二条的源路径已经截断。后续日志反复报告 usermanagerd 无法加载 persona 清单。

给上面的 three 构建命令加上 `--repair-manifest`，并将输出改为一个新文件。此选项只适配已核验的 daily 清单，将父目录排在子目录前，略去 38 条空的音效本地化目录创建记录，保留全部 20 条文件和两个链接。不会清理已有目录。修正后清单 12,851 字节，三槽 DADABOOT 的 SHA-256 为 `704b14971b4f5cfe472c8cfed272fb7f84eebf5a796a717be7857dab6f51c415`。

七核临时启动时记录了 162 个目录和 20 条文件记录，已有持久卷上的同名文件可能被跳过。旧 init 打印的 21.6 GiB 是固定字符串。重复使用同一个引导器可能导致 DPU 仍读取上一次的显示缓冲区，普通截图和实机不同步。实机验收需从原厂 Fastboot 重新加载引导器。

## 2026-12-28 七核启动观察

临时调试包使用专用的 12 GiB HFSX 数据卷。日志确认已挂载到 `/private/var`，清单截断和 usermanagerd 反复退出的问题在本轮采样中未再出现。引导器显示的 `persistent volume already migrated` 仅指旧 var_store 的处理状态，不能证明 iOS 的 DataMigration 已完成。

旧 V97i 已有数据的启动记录里，datamigrator 启动约 3 秒后 PosterBoard 启动，datamigrator 运行约 72 秒后正常退出。此次 V98a 还启动了 migrationpluginwrapper，backboardd 的一次线程采样显示 `_DMPerformMigration` 正在等待同步 XPC 回复。超过 20 分钟仍可见苹果标志。显示帧计数持续增加，白条的位置只反映界面进度。不能据此认定迁移完成、已进入锁屏或八核自启可用。尚未确定具体等待的插件。

## V98b 双系统 USB 候选包

2026 年 12 月 29 日完成离线核验，尚未上机。适用于这台小米 15 现有的 20 GiB darwin 和 12 GiB HFSX 数据卷。七核调试，三槽显示，保留 V98a 的内核和系统卷。手机 B 槽和盘上的自启载荷仍是旧版本。请勿把 USB XNUP 直接刷进任何分区。

### 问题范围

- 第一轮七核日志中，20,175 字节的清单读到第 16,383 字节，第二份文件的源路径只剩 `/var/mo`。旧程序先打开源文件，在这里失败，无法由这一条错误推出手机上一定有半份文件。其后出现 persona 清单加载失败。
- V98a 已读到 20 条文件记录，persona 报错消失，但无法分辨已复制还是沿用旧文件。早期 backboardd 在 `_DMPerformMigration` 等同步回复，SpringBoard 在等待 BackBoardServices。约 32 分钟后还有新的迁移活动。PosterBoard 完成的是它自己的数据迁移。
- 约 55 分钟后显示计数停在 392401，随后 GPU 空闲。到 23:43 仍有新日志，且用户确认未进入锁屏。滚动日志存在缺口，没有采集到停帧时的调用栈。此前正常进入锁屏的日志也出现过壁纸报错。仍需区分迁移未返回、桌面启动等待以及显示停止提交三种情况。

### 此包的改动

- 初始清单保留原始 200 个目录、20 条文件记录和 2 个链接，先建父目录。init 允许读取 32 KiB 以内的完整清单，拒绝截断，记录复制、修复、保留与失败的数量，并比对 7 份迁移文件。不会输出配置正文。
- 仅在已有的 7 个指定迁移文件为空，或内容逐字节等于版本模板的严格前缀时，保留原件为同目录的 `.v98b-original` 并原子替换。跳过有其他内容的配置。缺失文件沿用模板补齐。没有强制跳过系统迁移，也没有清除已有用户偏好。
- 此构建要求存在有效的 12 GiB HFSX 卷和旧初始化标记。取消自动格式化、自动运行 fsck、从旧裸卷导入和 /private/var 的内存盘回退。挂载失败或初始化检查失败会停在 launchd 之前，日志含 `Dual32 stopped`。启动仍按原程序清理 tmp、run、vm 临时目录，iOS 运行时会正常写入持久卷。
- 挂载数据卷前应用主机时间。每次准备临时启动时用 timed() 更新新副本中的 epoch。候选包固定写入打包时间，直接复用旧文件会导致时间回退。
- `bootdiag=1` 在第 90、150 秒和之后每 180 秒采集 SpringBoard、backboardd 线程状态，截止 75 分钟。只保留本次诊断所需改动，恢复构建中关闭了交接源码额外加入的双击唤醒及 exit 记录。

### 离线核验与下一次验收

最终包回读核对 848 个节点，路径、权限、属主、属组保持不变。仅 /etc/var.skel、/sbin/init、/lib/libredwood26.dylib 的内容变动。两个二进制文件均为 arm64e，库依赖与原版一致。Linux 临时目录运行了实际修复函数，覆盖空文件在内的 578 种模板前缀、正常文件、用户修改、缺失文件、链接和替换失败。没有验证真机 HFSX、运行时库加载或进锁屏。

只在一次约定好的七核临时启动中检验。先看 `200 directories, 20 files`、`bootdiag: seeds`、7 条迁移文件结果以及挂载状态。若未进入锁屏，比较 90、150、180、360 秒的等待栈和迁移进程日志。出现明确失败立即定位，约 6 分钟仍无新进展时结束本轮观察，不凭进度条继续等，不自动重启或写入自启槽。只有实机锁屏可见、可解锁进入桌面并能响应触摸才算通过。

原始 v98b-usb.bin 的 SHA-256 为 `05943304892bf6cba785138bda412551574a04128199a288bb7d01c0a5b6b390`。

编译 init.c 和 inject26.c 时均定义 `DADA_DUAL32_RECOVERY`，使用 arm64e-apple-ios16.5。init 静态链接 mini.c 和 start.S，入口 _start。开发用动态库以原路径 /redwood/lib/libredwood26.dylib 链接。生成两个本地签名产物后执行下列离线命令。原始 USB 调试包散列已锁定，构建工具会校验安全选项、库依赖、模板、内核和参数。

```sh
python tools/v98b_recovery.py --source v98-dual32-three-usb-debug.bin --init init --library libredwood26.dylib --output v98b-usb.bin
```

### V98c1 迁移进程诊断

在 V98b 诊断库的编译参数上追加 `-DDADA_MIGRATION_ACTIVITY -gdwarf-4 -fno-omit-frame-pointer -fno-optimize-sibling-calls`，链接后通过 dsymutil 保留符号。构建时向 v98b_recovery.py 追加 `--migration-activity`，使用相应库和新的输出路径。首版配置 540 字节被内核拒绝。修正版使用两个短路径库副本并检查配置长度。实机已加载 501 字节配置。

2026-12-29 在 23G90 七核临时启动中，datamigrator 和 migrationpluginwrapper 均可采样。连续七次观察到 SystemAppMigrator 的 performMigration 在 +0x7760 调用 waitForSystemAppInstallDispatchGroup，在 +0x2400 等待安装组。该组等待上限为进入等待时待安装数量乘以 40 秒。现有记录无法确定具体任务或死锁，尚未通过锁屏验收。

## V98d 试修版（2026-12-29）

仅适用于本机已有 20 GiB darwin 和 12 GiB HFSX 数据分区的七核 USB 临时启动。2026-12-29 实机复现迁移等待，未通过锁屏验收。目录预检跳过了修改，尚无安装服务权限错误的直接证据。后续源码增加了具体拒绝原因与目录属性日志，尚未上机。

### 修改依据及边界

旧版 current/userland/v48/var_store_dada.c 的 repair_installcoordination_dirs 在恢复数据时处理安装协调服务目录。Dual32 使用持久挂载，跳过旧恢复流程。V98d 在启动 launchd 前单独检查命名容器 systemgroup.com.apple.installcoordinationd、Library、Library/InstallCoordination 和 Library/Caches。已有模板处理另外两处普通目录。

仅在命名容器已存在时处理，要求与数据卷设备号一致、无符号链接，目录归 root 或 mobile 且无特殊权限位。对符合条件的 root 目录改为 501:501，补齐属主 rwx，保留其他访问位，缺少的子目录按 0700 创建。不会清空缓存、重置队列、覆盖用户偏好或写入虚假的迁移完成状态。目录变化会持久保存在数据卷上，操作失败时报告已变更数，不自动回滚。若使用 UUID 容器或命名容器未创建，本次不改该容器。

### 诊断和验收

- 查找 `bootdiag: IX`。verified=4 且 changed=0 表示这四处已满足权限检查。若报告 skipped、unavailable 或 incomplete，保留错误码。未命中目录或权限本就正确时，不能据此宣称解决了等待。
- `redwood26: IX` 从插件进程只读观察候选路径。root 0 为系统组下的 Library/InstallCoordination，1 为 /private/var/InstallCoordination，2 为移动用户 Library/InstallCoordination。jobs、promises 为对应目录非隐藏条目数，上限 512。pending 为 PendingWork.plist 解析状态，1 表示解析成功，0 为无法解析或超出 64 KiB 限制，负值为打开失败的 errno 取负。目录不可见或无权读取时无法判断队列。
- reference 仅列出与本版 50 个系统应用标识精确匹配的引用，可能来自目录项或待办文件，并不表示该应用出错。引用和条目数都不等于插件等待组的实时任务数。
- 需在一次启动内核对安装服务结果、SystemAppMigrator 等待是否解除、锁屏能否显示及解锁后能否操作。即使计数变化也不能单独判定成功。

### 构建

在 V98c1 基础上对 init.c 和 inject26.c 同时追加 `-DDADA_INSTALL_REPAIR`，保留原有 `-DDADA_DUAL32_RECOVERY` 和诊断库专用的 `-DDADA_MIGRATION_ACTIVITY -gdwarf-4 -fno-omit-frame-pointer -fno-optimize-sibling-calls`。打包示例见下方。

```sh
python tools/v98b_recovery.py --source v98-dual32-three-usb-debug.bin --init init-d --library activity-d.dylib --migration-activity --install-repair --output v98d-usb.bin
```

本地 Linux 临时目录测试使用模拟属主，验证正常处理、再次执行、缺失容器、跨卷、其他属主、属主变更失败及符号链接。可在仓库根目录用 `clang -Icurrent/userland/v49 tools/test_dual32_install.c -o /tmp/ix-test` 编译后在临时目录运行。实机未定位具体拒绝条件或缺失的服务回调。

## V98e 根因修复与实机锁屏通过（2026-12-29）

从手机 `var` 分区（12 GiB HFSX）只读拉取目录树与日志后，确认了此前 V98a–V98d 反复卡进度条的全部根因：

1. 首轮 V98 的 16 KiB `var.skel` 截断遗留了两份缺少关键键值的偏好文件：`/private/var/mobile/Library/Preferences/com.apple.migration.plist` 仅含 156 字节的 `DMUserDataDisposition`（缺少 `LastSystemVersion` 与 `DMLastMigrationResults`），导致每次启动都重跑全量迁移；`com.apple.springboard.plist` 缺少 `BKNoWatchdogs`、`FBLaunchWatchdogScale` 与 `SBAutoLockTime`。
2. `mobile_installation_helper.log.0` 记录到每次启动连续 48 次报错 `Expected install path file:///private/var/ to be located on an APFS formatted volume; got hfs`。结合 `SystemAppMigrator` 与 `MobileInstallationHelperService` 反汇编，48 个系统应用在 `installDemotedPlaceholderWithBundleID:` 先进入 `dispatch_group`，因 `MIStagingManager` 拒绝 `hfs` 而立即取消并释放协调器，导致 48 次 `dispatch_group_enter` 泄漏并在 `+0x7760 -> +0x2400` 死等 `48 x 40 = 1920` 秒（32 分钟）。
3. `containermanagerd` 创建的 `SystemGroup/*/Library` 与 `Caches` 目录属主为 `uid=4294967294 (-2/nobody)`、`mode=0000`，V98d 的 `ix_directory` 拒绝了该属主；同时 Dual32 跳过 `var_store load` 导致旧版 `var_store_dada.c::post_load_setup()` 里的 `IconServices`、共享着色器缓存 `com.redwood.m2v-shared`、`PaperBoardUI/SpringBoard` 容器权限和 9 个 `/redwood/ExtraLaunchDaemons` 均未运行。

### 改动与验收

- `current/userland/v49/init.c`：保留 `.v98b-original` 备份，自动修复缺失关键键值的 `com.apple.migration.plist` 与 `com.apple.springboard.plist`；在挂载持久 HFSX 后调用 `ix_restore_directories()` 与 `dual32_post_load_setup()`。
- `current/userland/v49/dual32_install.h` 与 `dual32_postload.h`：接受 `uid=4294967294` 并修复 `InstallCoordination` 四处目录至 `501:501 0755`，完整补齐 `IconServices`、`com.redwood.m2v-shared`、`SpringBoard`/`PaperBoardUI` 目录修复与 `/AppleInternal/Library/LaunchDaemons` 挂载。
- `current/userland/v46/libredwood26_persona.c`：在 `com.apple.MobileInstallationHelperService` 与 `installd` 中 hook `-[MIFileManager copyVolumeInfo:forURL:error:]`，将 `/private/var` 的 `"hfs"` 改报为 `"apfs"`。
- `tools/v98b_recovery.py` 增加 `--persona` 选项并校验 Mach-O 依赖与回读；`tools/test_dual32_install.c` 补充 `nobody(-2)` `0000` 回归用例并在 Linux 主机通过。
- 2026-12-29 实机七核 USB 临时启动验收通过：`seeds copied=2 kept=18 errors=0`、`IX verified=4 changed=4`、`postload iconservices=1 extra_daemons=9`、`MIFileManager HFSX->APFS hook=1`；`datamigrator` 于 34.7 秒内 `exit(0)`，`migrationpluginwrapper` 未再阻塞，`SpringBoard`（26 线程）进入 `GSEventRunModal -> UIApplicationMain -> SBSystemAppMain`，实机截屏确认显示 23G90 锁屏时钟且实时走动，120 Hz 零拷贝扫屏、音频与 Wi-Fi 均稳定运行超过 4 分钟（温度约 35.1 C）。待人工划屏确认解锁进入桌面及触控响应，以及后续是否更新 8 核自启槽。
