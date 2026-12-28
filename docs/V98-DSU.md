# 小米 15 V98 显示对照测试

本分支在 V97i 上合入部分交接代码。目标是复用 23G90 DSU 系统卷，从 USB 临时启动并比较显示路径。未完成真机验收。测试包没有开启基带，也不提供持久化 iOS /var。现有免电脑引导方案见 [AUTOBOOT](AUTOBOOT.md)，这次不写 boot_b 或 darwin。

## 改动与来源

- 组员交接包 handoff-20261228 的 v97i-dsu-fixed 系列。参考 hazuk1 / Kimi-2011 的显示改动 29–32、Wi-Fi 34b 和 IPA 42。保留 V97i 的网络接口标志、CPU 策略和 USB 引导器。未合入 en3f 用户态、键盘、相机或浏览器改动。
- 保留原有三槽显示路径。实验开关 `dadascan_dd=1` 尝试让显示硬件通过六个可重映射的 SMMU 槽位直接读取合适的 BGRA 缓冲区。增加上一帧引用保护和尺寸检查，映射失败时使缓存项失效，恢复上下文时补回 TTBR1 和 MAIR1。六槽仍依赖特定硬件布局，缓存命中只抽查部分页，可能出现黑屏或花屏。先测三槽。
- IPA 在一批上行数据处理结束时提交积压的描述符，主机模拟逻辑同步更新。Wi-Fi 空闲时降低重复日志频率，状态变化照常记录。
- 根据 LineageOS/android_frameworks_native 的 [FrameTracker.cpp](https://github.com/LineageOS/android_frameworks_native/blob/cff66a74a4940821634fa4a07b3e6da550a41076/services/surfaceflinger/FrameTracker.cpp#L182-L210) 移植周期分桶算法。见 [NOTICE](../notices/FrameTracker-NOTICE.txt) 和 [Apache 2.0](../notices/FrameTracker-Apache-2.0.txt)。这里以显示提交时间采样，无法直接推算屏幕实际呈现帧率或 GPU 占用。

## 增量构建

需要 Python 3.10+、Git、干净的 xnu-12377.121.6、V97i 可信本地构建缓存和兼容的 Clang 编译环境。缓存包含原始编译记录、生成的头文件、链接配置、静态库和历史对象文件。仓库没有附带这些大型或私有输入。此流程只重新编译四个目标文件，其他源码的修改需要另行重编。修改补丁后需同步审核并更新 `current/v98/sources.json` 的文件摘要。

在仓库根目录执行。CACHE 为包含 ios26-build/xnu-v64 和 dada-gpt-ios26-20261206 的原始缓存目录，PORTS 为各 dada-port* 目录的父目录。

```sh
python tools/prepare_v98.py ../xnu-12377.121.6 ../v98-src
python tools/build_v98_inputs.py --source ../v98-src --cache "$CACHE" --ports "$PORTS" --clang "$CLANG" --output ../inputs.tgz
```

把自己生成的 inputs.tgz 放到 Linux 构建机上，在空目录执行以下命令。需要 /usr/bin/clang-21 和支持 arm64e 的原有 ld64。工具校验 1146 个原对象，先复现 V97i 内核，再链接两次 V98 并比较 SHA-256。请勿公开此中间包。

```sh
tar xzf ../inputs.tgz
LD64=/path/to/arm64-apple-darwin20.0.0-ld python3 link.py
```

将 v98/radio98-kernel 与 V97i 开发包的 dada92-usb.img、dada97i-daily.bin、dsu.bin 放入同一个本地目录。在仓库根目录执行以下离线步骤，ASSETS 指向上述目录。输出文件必须是新文件。去掉 --build 可重新校验已有文件。

```sh
for mode in three six; do
  python tools/v98_dsu.py --assets "$ASSETS" --kernel "$ASSETS/radio98-kernel" --mode "$mode" --file "$ASSETS/v98-$mode.bin" --build
done
V98_ASSETS="$ASSETS" python -B -m unittest discover -s tools
c++ -std=c++11 tools/test_v98_intervals.cpp -o ../test-intervals && ../test-intervals
```

## 2026-12-28 离线记录

| 文件 | SHA-256 |
| --- | --- |
| radio98-kernel | `4f6c226579aa76162df51dabac80dea1d99bd92ce4b2a22693e8b81c71756342` |
| v98-three.bin | `db6cb8c5fc09eee0dab7c0b08c6fcff46cea005d8c7d72863ff78d7e62c69fc1` |
| v98-six.bin | `9c7ef2640859bcafeb802deef11c559ebd808d713ec9cbd0249838624b700a24` |
| dsu.bin（V97i 对照） | `bfeb69c8346824628bb9d5e1831dfad005f464f5eea255bb3af2765b45ab93bc` |

两份 V98 的 XNUP 各 98,987,208 字节，仅 dadascan_dd 的值相差一个字节。28 项 Python 测试与 C++ 统计边界测试通过。历史 23G90 System 的 565 个启动任务与 RAM 盘的 564 个任务不同，沿用各自版本。系统卷通过 build_system.verify 检查，包括 85 个必需的 dyld 文件。仍需验证开机、解锁和服务实际加载。

## 真机顺序

1. 在 Android 中按 [手机测试指南](PHONE-TEST.md) 核实唯一设备、机型、备份、可用空间和已有 DSU 状态。状态不明或已有其他安装时停止。20 GiB 系统卷加 2 GiB Android DSU 数据卷合计约 23.62 GB。若把本次压缩包也放到手机上，安装期间合计约 33.56 GB，另需临时空间，建议至少空出 40 GB。
2. 仅在确认已安装匹配的 23G90 DSU、设备允许临时启动且已经进入 bootloader Fastboot 后，在对应的离线校验命令末尾加 `--boot-installed-dsu`。先用 three。若旧系统卷刚重装，可先用 `python tools/phone_test.py --assets "$ASSETS" --profile dsu --payload "$ASSETS/dsu.bin" --boot` 建立 V97i 对照。不要把 daily 参考文件发到手机。
3. 确认三槽能解锁、滑动、熄屏唤醒，再返回 Fastboot 单独测试 six。在相近温度和电量下重复同一段操作。检查 `dd: READY`、`dynamic ZC frames`、`dd: DISABLED` 和 `dada: scan intervals`。六槽未成功启用时不可把结果记为六槽性能。出现异常停止测试，重启回 Android 或重新临时加载已验证的 V97i DSU 包。
4. 统计从第 601 次提交起每 600 次输出累计值。比较两次日志的差值。间隔按刷新周期四舍五入，六档分别为 0–1、2–3、4–7、8–15、16–31、32 及以上。原始间隔达到 64 个周期时只计入 gaps。同步记录可见卡顿、花屏、触控和唤醒情况。
