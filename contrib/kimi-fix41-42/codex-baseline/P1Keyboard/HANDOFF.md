# P1 键盘独立候选

基于 27p，沿用 fix40 内核。仅修改 `/LaunchDaemons/com.apple.jetsamproperties.V53.plist`，补上 `Version4.Daemon.Override.com.apple.InputUI`。该服务的 plist 在 LaunchDaemons 下，原 Angel 配置已满足目标。前台软、硬上限分别为 220、256 MB，后台软、硬上限均为 220 MB，优先级 140，线程上限 512，关闭受压退出。较高的内存上限可能增加其他进程的内存压力。

`python3.12 -B build_keyboard.py` 验证 27p 和 27q 哈希，独立应用原工程的 InputUI 补丁，按 27q 的两个 InputUI 字典复核，检查幂等性和完整 APFS 内容。已有输出只回读。实测 1083 项通过，保留了 27p 的 WebKit 助手和 rc.jobs。原补丁自测通过。

`audio21-fix27p-keyboard.apfs` 的 SHA-256 为 `465f925203e70d3979d11058ec414af89bcd099f8d37962fad28db4b43af9388`。

## 对照与验收

在项目 logs 中按 `Successfully spawned InputUI` 和 `InputUI.*JETSAM_REASON_MEMORY_PERPROCESSLIMIT` 统计。

| 日志 | 拉起 | 超限退出 |
| --- | ---: | ---: |
| boot-fix33-fix27h-after.log | 121 | 120 |
| boot-fix36-fix27h-after.log | 61 | 60 |
| boot-fix33-fix30d-after.log | 1 | 0 |
| boot-fix40-fix27p-90s.log | 0 | 0 |
| boot-fix40-fix30e-200s.log | 0 | 0 |

以上历史记录不能代替本候选的实机验证。使用相同 fix40 分别配 27p 和本候选，进入系统稳定后在备忘录和 Safari 地址栏反复输入中英文、收起键盘并切换应用十次。记录实际输入、延迟、丢字和崩溃情况。日志需有 InputUI 拉起证据，且无反复拉起、无 0x7 超限退出，同时观察其他应用是否因内存压力退出。仅在候选出现退化时换回同内核搭配原 27p。
