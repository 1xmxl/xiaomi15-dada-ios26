# Gemini / Antigravity 接手说明 · 小米 15 dada · Hakios

**收口日期 2026-12-27，Mac 本地时间。用户指定后续唯一开发基线为 fix40 内核 + 27x complete 合并版。** 项目是小米 15（dada，SM8750，Adreno 830）上的 iOS 26.6.2 / 23G90 临时启动。当前任务是交接。本文没有触发新启动、刷写、回退或镜像改动。

## 先读这四点

1. **下一版从合并版派生。** 用 `codex/ramdisks/audio21-fix27x-complete.apfs`。后续代号建议 `27y`，创建新目录和新文件。不要拿 27p、27q、旧 Safari 27x 或任一 P1 整盘当新底包。不要运行旧构建脚本覆盖现有产物。
2. **Safari 白屏未修复。** 最近一次用户目测是 Safari 分支 27r，Wi-Fi 下打开 example.com 仍白屏。其后 27s–27x 做的是启动与扩展诊断。最后一次由本会话确认的临时启动发生在 18:36:17，使用合并前的 Safari 27x。它已产生 90 秒和 115 秒日志。合并版落盘时间在其后，未见对应真机验收。不要把手机此刻的运行版本、现有文件名、历史测试用的字节内容混为一谈。
3. **第一步是得到合并版自己的对照日志。** 如果用户继续要求开发，先核对哈希和现有记录，再决定是否需要临时启动。已有 27x 助手会打印 `DADA_WK_X`。先用原样合并版复现，再只改一个变量。五个扩展都需要数据容器，尚无证据证明容器缺失。不要先改权限、重建全库或替换二进制。
4. **保持原产物。** 用户希望在 Codex 副本中继续、按真机日志做判断，避免反复向他确认同一件事。明确区分 Mac 离线、手机日志、用户目测。App Store 相关工作由用户单独处理，合并版作为现成输入保留，本文不涉及重新实现、修改或验证其账户或 DRM 逻辑。

## 1. 目录与版本身份

在 Mac 上先定位工作副本。下面所有相对路径和命令均从 D 执行，除非明确注明其他目录。

```sh
W='${HOME}/Documents/Codex/2026-12-27/antigravity-audio-file-analysis-hakios-gemini'
D="$W/outputs/dada_ios_pagefix"
cd "$D" || exit 1
PY="$HOME/.local/bin/python3.12"
FW="$D/dada-wave76-baseband/out/statusbar-firmware-wave76"
BASE="$D/codex/ramdisks/audio21-fix27x-complete.apfs"
KERNEL="$FW/kernel-stage-cell-en3f-fix40.xnup"
UEFI="$D/dada-uefi-release/dada-usb-no-wdt.img"
shasum -a 256 "$BASE" "$KERNEL" "$UEFI"
```

| 文件用途 | SHA-256 |
|---|---|
| **开发基线 27x complete**，208,801,792 字节，1,087 项 | `901efeddc9dfae75c21d45ac7bf0e260fa792611f6cfaa7e7eaca6c768b89f68` |
| **内核 fix40**，19,479,008 字节 | `bc7767fab0263deaf765ecd99f631ce64e4ff21666a0c78b220d57be3fa5f099` |
| 临时启动 UEFI | `40b2821798e8aea2ddbcd7cbe5b106e158c48de7aa970e0e5d1e17272fc65e5d` |
| 历史 Safari 27x，仅解释现有日志，208,334,848 字节，1,083 项 | `ef0cd4991bbcff1f8cfaa07bc3e454d5f6fad7377039bc856947f0a0e875c624` |
| 历史启动对照 27p，位于 FW，长文件名以 `audio21-fix27p.apfs` 结束 | `8c32293ec441b2b52ba030c4882ad59eaf7d9aa04b41c18d0f2a26d44e7b51c7` |

**硬链接风险。** 收口时以下三个名字都指向同一份合并版，Mac 本地 inode 为 15317166，链接数为 3。原地写入或截断一个路径会连带改变另外两个。移动到别的卷或解压后 inode 可能变化，以哈希为准。新工作文件用独立副本或新构建输出，不要用硬链接做可写副本。

- `codex/ramdisks/audio21-fix27x-complete.apfs` 是今后统一引用的名称。
- `codex/Safari/audio21-fix27x-complete.apfs` 与上面同内容。
- `codex/Safari/audio21-fix27x-safari.apfs` 这个旧名称现在也指向合并版。
- `codex/Safari/audio21-fix27x-safari.apfs.bak` 是独立的旧测试镜像。仅保留作证据与差异比较。

[收口校验清单](GEMINI_EVIDENCE.sha256) 包括 67 个文件，涵盖基线、原 27x、内核、UEFI、关键日志、Safari 源文件与 P1 候选。可在 D 执行 `shasum -a 256 -c GEMINI_EVIDENCE.sha256`。变更前先记录不匹配的项目，禁止用旧文件强行覆盖。清单仅证明收口时的内容身份。

### 合并前后实测差异

本次收口用项目 APFS 解析器只读遍历两份卷，卷标相同，新增 4、修改 3、删除 0。逐项确认 `/bin/dada-register-webkit`、`/etc/rc.jobs`、`com.apple.mobile.installd.plist`、V53 jetsam、`libdada-icon-flat.dylib`、`libdada-clock-still.dylib` 一致。合并版仍有 `installd RunAtLoad=true`。这些静态相同项不能证明运行结果完全相同。

合并版 `/etc/inject.conf` 含末尾换行共 **4,069 字节**，去掉末尾换行是 4,068。旧项目提示上限 4,095，按文件总长保守计算只剩 26 字节。不要再套用旧文档的剩余空间估计。旧记录给出的内核 cmdline 是 918/920 字节，修改前以实际生成值复核。

[外部镜像审计](external-import/HANDOFF.md) 在合并前完成，只读核验了外部 27r、27e 两件产物及 11 项校验值。该时点的“未合并”只描述该次审计。之后工作目录出现了[合并说明](codex/AppStore/MERGE_27X.md)及新的合并镜像。外部 27r 与 Safari 27r 同号不同源。审计曾发现外部版少一条地图 Widget 专用规则，合并版应单独回归地图组件，无目测证据说明已经坏了。收口时未运行外部脚本，也没有上机验证合并版。

### 哪些旧脚本不能直接沿用

- [build_x.py](codex/Safari/build_x.py) 写死从 **27p** 生成旧 27x，预期 1,083 项，并把产物名固定成现在的合并版别名。直接运行会因现有内容不同触发 `unexpected output`。不要删除现有文件来让它通过。
- [run_x.py](codex/Safari/run_x.py) 和 `codex/Safari/SHA256SUMS` 已指向合并版哈希，历史日志仍属于旧测试镜像。运行脚本会操作设备，不能当成离线校验。旧 `capture_x.py` 只写 27x 标签，建议新日志名包含 `complete`、哈希前八位、阶段及时间。
- [旧根交接](HANDOFF.md)、[早期 Codex 交接](codex/HANDOFF.md)、[旧未修复清单](codex/OPEN_ISSUES.md) 和 [27r 阶段表](codex/ROUND_27R.md) 可以查历史。里面的“当前设备”“下一步”“推荐底包”均早于本次收口。尤其不要把 27p、27e 或 30d 恢复为开发默认值。
- 原 Antigravity 工程在 `${DADA_WORKSPACE}`。本次以 D 内文件为准。`codex-port/` 是旧快照。`logs/` 是早先项目记录，`codex/logs/` 是本轮记录。早期对话时间线见 [HISTORY.md](codex/HISTORY.md)。需要补读时，W 下有 `work/reread-text.json`、`work/reread-events.json` 和 `work/ag-import.json`，按问题检索，避免把旧对话计划当成实测。

## 2. 本轮问题与优先级

| 项目 | 结论 | 仍需做什么 |
|---|---|---|
| 第一页与负一屏 | 用户已确认 27e 切页顺滑，后续 27h 体验正常。固定时钟的 27c 单独不足以解决 | 在合并版回归快速折返、编辑模式、锁屏唤醒、图标更新。缺少新版同手势 P95，不能声称所有长帧已消失 |
| Widget、原生时钟与日历 | 27e 时 Widget 仍坏，27f 去掉重复注册，用户随后确认 27h 系显示正常。原生时钟 v6 固定在 10:09:30 | 保留现状。检查天气、日历、股票、地图，宿主首启、锁屏和刷新。固定表盘不等于系统时间正确 |
| Apple 标志停留、显示冻结 | 上一轮 fix40 + 30e 有显示超时证据。保持 fix40 换回 27h 系的 27p 后能到桌面。后续 27x 日志有 SpringBoard | 触发因素未定位，不能归罪于某一项。合并版先确认桌面可见且可操作 |
| Safari 白屏 | **当前主线，未修复**。按 URL 可读，按 ID 找不到，扫描助手 0 条 | 先测合并版。重点区分用户上下文、容器服务、逐项记录生成、系统登记、WebKit 进程和实际渲染 |
| 键盘、相机、蜂窝、指纹 | 四个子代理各有独立成果，均为 Mac 离线验证 | 见第 5 节。不得把离线候选列为真机修复 |
| 其他 | 27p 仍有 cloudd 崩溃。启动校时、少量组件超时、前摄及其他镜头、2D 面容、DSU 持久化、快充、Apple USB 直连未完成或未验收 | 壁纸选择器、TrollStore 黑边、拨号盘与弹窗比例、振动手感先保留用户此前的低优先级 |

**保住桌面改动。** 27e 加了图标复用、第一页预热和 Today 离屏延迟回收，快速返回会取消回收。27h 继续处理 UIImage 包装不同但底图相同的情况。参考 [PageFix](codex/PageFix/home_pages.h) 和 [27h 源码](v97i-dsu-fixed/fix27h/home_pages.h)。旧 `27c` 的两个手势窗口共 620 个非暂停间隔，9 个 26–34 ms、8 个 35–89 ms、最长 84 ms，另有 7 个 ≥90 ms 暂停。它们只适合做旧对照，回归按 `gesture-active` 统计，避免把静止时的降帧当卡顿。

**Widget 和容器可能相关，但不要草率恢复整批注册。** [WidgetFix](codex/WidgetFix/port_widget_rc.py) 移除了开机重复执行的 `dada-register-apps`。旧版该程序还承担 23 个宿主的初始化。旧 [pg-warm2.log](codex/logs/pg-warm2.log) 的 3326、3489、5267 行能串起股票宿主重注册、扩展查询短暂为空、约 10.2 秒后看门狗终止。没有证据证明这 23 个宿主会包含独立的系统 WebKit 扩展。不要因看到 needs-container 就恢复整批任务。

**显示冻结排查。** [30e 90 秒日志](logs/boot-fix40-fix30e-90s.log) 3785、3789、3810 行出现约 25.1 秒只有 5 帧，scanout flip timeout，GCC 仍为 `0x88000003`，多个显示寄存器都反复读到 `0x0000490e`。后台可能仍能运行。登记为显示路径冻结，不足以证明内核完全挂死。相机 M2、键盘配置、启动任务等变量同时变化，禁止将一次换盘后恢复当成单项因果。旧 [27p 补抓日志](codex/logs/antigravity-27p-followup.log) 第 7762、9061 行仍有 cloudd signal 5。

## 3. Safari 证据链

重点看 [Safari 专项交接](codex/Safari/HANDOFF.md)、[27x 助手](codex/Safari/register_x.m) 和下面两份日志。行号用原始 LF 换行计数。日志可能含 NUL、拼接、截断，优先 `rg -a -n`。时间会因设备自动校时而跳变，优先用每次启动的主机计时和 PID 标识事件。

| 版本 | 做过的事与实测 | 结论边界 |
|---|---|---|
| 27i–27k | [27k](logs/boot-fix39-fix27k-safari.log) 路径存在，graft 查询成功，URL 能构造三个扩展记录，ID 查询报 `-10814` | 文件可访问不等于系统索引中已有记录 |
| 27l–27o | [27l](logs/boot-fix39-fix27l-safari.log) 只在 Safari 内按 URL 回退仍白屏。27m 缺旧符号，27n 试参触发 watchdog，27o 在应用内重建返回 0 | 不重复在 Safari 主线程做注册或数据库操作 |
| 27p | [启动日志](logs/boot-fix40-fix27p-90s.log) 3432 行重建请求返回 1，4201–4203 行三项仍是 `-10814` | 返回成功没有带来三项可见性 |
| Safari 27r | [打开后补抓](codex/logs/fix40-27r-retry-181608.log) 3619 行 MobileSafari PID 394，4670 行 namespace 31 / WebView initialized。用户反馈正文仍白 | 这条诊断本身不足以证明崩溃，需退出记录。日志没看到目标子进程启动 |
| 27s | [90 秒日志](codex/logs/fix40-27s-102809-90.log) 10748–10771 行，三个 ICLAppExtensionRecord 均生成，提交均返回 `-54`，11586–11591 行仍查不到 | 与服务端拒绝当前调用身份一致。旧直接注册路线已停用。replay 是同一批重放 |
| 27t | [90 秒日志](codex/logs/fix40-27t-103022-90.log) 第 2302 行确认 installd PID 16 主动启动。[110 秒日志](codex/logs/fix40-27t-103022-110.log) 三轮 9 次按 ID 失败、9 次按 URL 成功 | 提前启动服务不足以修复。RunAtLoad 仍在指定合并版内，先保持不变 |
| 27u | [90 秒日志](codex/logs/fix40-27u-103208-90.log) 9758–9767 行，ICLWorkspace 枚举返回 `ok=1 count=0` | 这是助手进程视角，不能替代 lsd 内部日志 |
| 27v | [90 秒日志](codex/logs/fix40-27v-103425-90.log) 9792–9800、9877 行，一个目录、五个 appex，列表 URL 初始化报错 11，另一条扫描路径收到 5 次回调，完整枚举 0 | 自定义观察器只计数，不承担登记工作 |
| 27w | [90 秒日志](codex/logs/fix40-27w-103640-90.log) 在 `/private/preboot` 下报 CFBundleExecutable 缺失或无效，10222–10226 行却收到五个 `/System/Cryptexes/OS` 的 MIExtensionKitBundle；10296–10317 行 gather 完成、枚举 0 | 三种手工 URL 写法实际都已解析到 preboot。还没有对同一 API 严格固定两种路径做成功率对照 |
| 原 27x | [90 秒日志](codex/logs/fix40-27x-103860-90.log) 10051–10097、10118–10120 行，5 个扩展、5 对文件一致、5 项 needs-container、5 次回调、完整枚举 0。[115 秒日志](codex/logs/fix40-27x-103860-115.log) 10753–10758 行三项仍查不到 | **合并前实测。** 两份日志有重叠，不要加总当成两次启动。没有合并版页面结论 |

### 27x 里最容易误读的三处

- 系统目录为 `/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions`。五项是 Networking、WebContent、GPU 和 WebContent 的 EnhancedSecurity、CaptivePortal 变体。**五项做文件和扫描检查，只有前三项做按 ID 的三轮查询。** 五对路径分别指向同一设备和 inode，realpath 相同，尺寸与 Mac 支持卷相符。只排除了明显缺文件或两份不同文件，未证明路径校验、容器或内容完整性全正常。
- `MIInstallerErrorDomain 11` 的文字包含 CFBundleExecutable。旧静态分析同时看到 `MIExecutableBundle` 校验真实路径与 bundle 从属关系的分支。现在不能断言 Info.plist 缺键，也不能断言路径就是唯一根因。不得用略过校验替代修复。
- `ScanObserver` 在 `if (![b needsDataContainer])` 才调用 `entryForBundle`，而五项都返回 YES。因此自定义分支实际 **0 次** 调用，不能写成五次容器创建失败。观察器最后返回 YES。独立 gatherer 和 ICLWorkspace 的结果分别记录，`complete` 只表示上层调用结束。助手没有拿到与 lsd 同一用户上下文的逐项失败原因。

