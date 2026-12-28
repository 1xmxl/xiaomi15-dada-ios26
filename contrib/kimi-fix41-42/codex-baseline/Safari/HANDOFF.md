# Safari 白屏 · 27r

原版 fix40 配 27p 的 90 秒日志第 3432、4201–4203 行显示，数据库重建返回成功，三个 WebKit 扩展仍返回 -10814。27k 通过 URL 能找到相同 ID。27p 后续日志第 6249 行可见 Safari 启动，未确认 WebKit 子进程启动。现有证据还不能确定白屏的唯一原因。

27r 从 27p 生成，1083 项完整回读，仅 /bin/dada-register-webkit 变化。保留原版 rc.jobs、键盘、相机及桌面配置。运行 python3.12 -B build.py 可复核。镜像 SHA256 为 7580916b71de1c9aef4a7b00acb0be059bce1bc1c496033e2642e558fc4321e2。

23G90 CoreServices 的 registerBuiltinStandaloneExtension 在 0x181730258 读取 bundleURL，0x1817302b0 校验 isSecuredSystemContent，0x18173037c 读取 legacyRecordDictionary。助手延迟 15 秒，只在按 ID 查询返回 -10814 且按 URL 匹配后，用 InstalledContentLibrary 生成 ICLAppExtensionRecord。保留系统校验，不重建全库。注册记录可能持久化，换回 27p 只能恢复原助手。

检查 DADA_WK_R 的 bundle-failed、record-failed、rejected、accepted 和 5 秒后的 found 或 missing。即使三项 found 也须用 Wi-Fi 打开 https://example.com 并重载，核对正文、WebContent、Networking、GPU 启动及退出情况。

## 27r 真机结果及 27s

用户确认白屏。fix40-27r-start.log 第 4315–4317 行仅保留复查时的三个 -10814。首次尝试可能已滚出缓冲区，不能判定已提交注册。fix40-27r-retry-181608.log 第 3619、4670 行分别为主进程启动和 WebView initialized，未见 WebKit 子进程成功启动。namespace 31 单独不足以证明应用崩溃。

27s 延迟到助手启动 51 秒后查询，记录具体阶段和类名，对通用工厂未能识别的扩展用 MIExtensionKitBundle 重新读取，继续核对记录 ID、路径和系统校验。9 秒后重放诊断，replay 不代表重复注册。build_s.py 生成的镜像经 1083 项回读，SHA256 为 8f53b54138024f760a1654492eb126dcb951374ceabf96c814637cc6f40047b9。

## 27s 真机结果

fix40-27s-102809-90.log 第 10748–10771 行覆盖首次注册。通用 MIBundle 工厂返回 MIBundle，显式使用 MIExtensionKitBundle 后三项都能生成 ICLAppExtensionRecord。所有提交返回 NSOSStatusErrorDomain -54，第 11586–11591 行复查三项仍 -10814。105 秒、130 秒日志重放验证了同一轮结果。不要把 replay 当作再次提交。

23G90 的 LSApplicationWorkspace 本地路径校验失败会在 0x18173044c 设置 -50。LSDModifyService 的 registerBuiltinAppex:operationUUID:reply: 在 0x18179c754 检查调用方注册权限，失败分支在 0x18179c7fc 设置 -54。现场符合服务端权限拒绝，未采集到错误源文件字段，不能单凭数字证明唯一来源。已停用直接注册实验。没有更改服务端检查。

## 27t 对照设计

以 27p 为底，改用不含特殊权限的只读助手，定时核对 3 个标识和对应 URL。另将系统 com.apple.mobile.installd 的 RunAtLoad 设为 true，保持 _installd 用户和原有服务配置。两项变化经完整回读。早期日志已出现 installd 因 IPC 拉起，未能证明它在 27s 整轮缺席。本轮只验证开机主动启动是否足以恢复注册。

27t 实测见 fix40-27t-103022-90.log 第 2302 行，installd[16] 因 speculative 启动。110 秒日志第 8617–8622、10386–10391、10968–10973 行显示三轮查询 9 次按 ID 全部 -10814，9 次按路径全部成功。开机提前启动 installd 并不足以恢复注册。不要单独将此项合入稳定版。

## 27u 扫描验证

保留 27t 的系统服务配置，助手在首次查询后通过 ICLWorkspace 的 enumerateCryptexContentWithBlock:error: 读取当前进程能枚举的记录，最多记录前四个样本和扩展。框架使用 MILaunchServicesDatabaseGatherer option 8。MIGlobalConfiguration 的目标路径由 rootPath、System/Cryptexes/OS、System/Library/ExtensionKit/Extensions 拼接。此助手与 lsd 是不同进程，扫描结果不能替代 lsd 自身日志。镜像回读 SHA256 为 91329020d9af1e308beeea4d1d12fd5db5b9023dbd6dc5c7fd1a747aad3b82c6。

27u 实测 fix40-27u-103208-90.log 第 9758–9767 行返回 ok=1 count=0，115 秒日志仍没有任何按 ID 查询成功的证据。

## 27v 扫描分段

fix40-27v-103425-90.log 第 9792–9800、9877 行显示，MIDaemonConfiguration 返回一个目录，NSFileManager 列出 5 个 appex。直接使用列表中的 URL 调 MIExtensionKitBundle 的 bundleForURL:error: 五次都返回 MIInstallerErrorDomain 11。另一个独立的 MIFilesystemScanner 经 _scanExtensionKitLocations:withError: 观察到 5 次回调，完整 ICLWorkspace 接口却返回零条。观察器只计数，不代表系统已登记扩展。所有操作限定在临时助手内，未修改 lsd。

## 27w

分别对比列表 URL、由 path 构造的绝对 URL、解析符号链接后的 URL。另取 MILaunchServicesDatabaseGatherer 直接回调。ICLWorkspace 的封装层在收到 NSError 时只记录内部日志，不会转交给调用者，故 27u/v 的零条结果可能掩盖了底层的逐项错误。27w 记录具体错误并保留 27v 的对照。

27w 第 90 秒日志表明，URL 列表及后续两次构造使用的实际路径都已是 /private/preboot/Cryptexes/OS，均报 MIInstallerErrorDomain 11，错误说明为 CFBundleExecutable 缺失或无效。第 10222–10226 行文件扫描器却回调了五个 MIExtensionKitBundle，bundleURL 全部是 /System/Cryptexes/OS。第 10296–10317 行直接 gather 完成，没收到逐项记录，ICLWorkspace 仍为零。不能将 11 直接认定为 plist 缺失。本机副本 5 个 plist 都有相应键且对应可执行文件存在。

## 27x

在路径回调内记录 stat、realpath、needsDataContainer，并仅对无需数据容器的项测试记录生成。使用 compare_paths.py 对照同一次启动内两个路径的设备、inode、尺寸及规范路径，尺寸相同不代表二进制相同。

27x 已在小米 15 临时启动，90 秒与 115 秒日志均已取回。fix40-27x-103860-90.log 中 5 项在 /System/Cryptexes/OS 与 /private/preboot/Cryptexes/OS 下的 stat 均成功。每对路径 dev、ino 及 realpath 相同，尺寸也和本地副本一致。五项都返回 needs-container，因此助手跳过直接构造安装记录。完整扫描仍是 0，115 秒日志第 10753–10758 行三项 URL 成功、标识查询 -10814。

目前不能断言数据容器缺失。下一步要在相同用户上下文中只读核对容器是否存在、容器服务是否正常响应、系统扫描时是否收到逐项错误。27x 未改 lsd 或容器权限，不属于修复完成版。不要把 27t 引入的 RunAtLoad 当作有效修复。27s–27x 仅测试开机及记录查询，未做网页正文目测。回退基线为 fix40 和 27p。
