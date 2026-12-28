# 蜂窝 pdp_ip0 对照实验

以现有 fix40 为基线，保留关机和 oem stop 路径。仅完成 Mac 上的离线构建和回读，没有在手机上启动。

* control 是独立重编对照。Mach-O 与原 fix40 的差异仅为 LC_UUID 的 16 个字节，实测可直接用原 fix40 作对照。
* flush 是首选候选。复用 fix33c 的补丁，批尾仍有待提交描述符时立即通知硬件，保留批内合并。第二处改动在 HAKIOS_IPA_HOST_TEST 条件内。原版会等待后续完成中断，尚无证据证明真机会无限等待。
* noarp 是独立候选。仅对 pdp_ip0 到 pdp_ip3 恢复 IFF_NOARP，保留 SIMPLEX 和原批处理。需检查 IMS 是否回归。勿与 flush 混用。

boot-fix40-fix27o-safari.log 第 4899、4922、7126–7127 行可确认双栈启用和默认接口，5019–5097 行的 5060 双向流量属于 pdp_ip1。驱动中的三包日志只跟踪 mux 2，不能据此判断 pdp_ip0 没有流量。27p 的 90 秒日志第 6740 行有 NR5G_SA 注册，但该日志没有保留 pdp_ip0 的双栈启用记录。

固定原 27p RAM 盘、同一 SIM 和位置，关闭 Wi-Fi，先原 fix40，再 flush，最后按需独立测试 noarp。每次记录网络注册、pdp_ip0 双栈地址与默认接口。网络工具可用时采集请求前后 hw.nx789j_ipa_stats，用绑定 pdp_ip0 的客户端分别测试 IPv4 和 IPv6 的同一已知双栈 HTTPS 页面，比较状态码、收发字节、超时和休眠恢复。若请求成功而 Safari 白屏，转 WebKit 排查。回退使用原 fix40 与原 27p。

## 复核

在此目录用 Python 3.12 执行以下命令。test_tail.py 从实际驱动提取延迟判断和批尾逻辑，用模拟门铃测试成功尾包、错误、空队列、短包和 IMS。它不模拟硬件中断。verify.py 核对原内核摘要、载荷、非内核条目、对照内核、重启标记和补丁范围。

```sh
~/.local/bin/python3.12 test_tail.py
~/.local/bin/python3.12 verify.py
shasum -a 256 -c SHA256SUMS
```

重编可用 build.py control、build.py flush、build.py noarp，各在独立 Python 进程执行。脚本将原 XNU 链接清单的绝对路径在内存中指向副本，仅覆盖本目录相应候选。重编会产生新 UUID，需要重新核对摘要。
