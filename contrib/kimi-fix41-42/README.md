# Kimi-2011 (`fix4` → `fix42`) 源码交接包

基于 `@PdyLZY`（SkyLZY-233）的 `en3f` + `audio21` 源码基线与 `@1xmxl` 的 `V97i` 仓库规范整理，仅包含**脱敏后的纯文本源码、补丁脚本、文档与产物 SHA-256 清单**，不包含任何二进制镜像、厂商固件、签名密钥、原始日志或个人设备标识（占位符 `DADA_DEVICE_SERIAL` / `${DADA_WORKSPACE}`）。

未改动 `current/en3f-audio21/kernel/` 对照快照，也未覆盖 `tools/phone_test.py`。

## 与仓库协作看板 (#1) 的对应关系

| 目录 / 模块 | 对应 Issue | 主要内容 |
| --- | --- | --- |
| `v97i-dsu-fixed/build_fix{16,19,21,22,24,33}_kernel.py`、`patches-waveB/sensors-power/` | Refs #7 | SM8750 异构调度（`fast_pri=37`、`Preempt-Low-on-Prime`）、`dadacpu_profile=1` 冷启爆发、`82/76/92°C` + `govern_held_f21(3000ms, ≥78°C)`、GPU `900 MHz / 16ms`、`gov_ease`、`prime_rest` |
| `v97i-dsu-fixed/build_fix{29,32,34b,38,41}_kernel.py`、`patch_mdss_dcs_guard.py` | Refs #6 | 6 槽动态 Stage-1 SMMU 零拷贝（`dadascan_dd`）、`fScanHold2` 三阶段退役、MDSS/DCS 防护、`sub-1-nit` 背光保护 |
| `v97i-dsu-fixed/build_fix41_kernel.py`、`codex-baseline/P1Camera/` | Refs #8 #6 | Camera M2（`OVX9100`/`OV32B40`）与 `annibale_rpmh.h` 共享电源域冻结根治（禁止对 `mmcx.lvl`/`mxc.lvl`/`mx.lvl`/`MM0`/`MM1` 投 0，`mdss_diag=0`） |
| `v97i-dsu-fixed/build_fix{33c_ipa_flush,42}_kernel.py`、`codex-baseline/P1Cellular/` | Refs #3 | `NR5G_SA` / `pdp_ip0` 双栈 / `pdp_ip1` IMS 验证与两处无条件 `ipa_tx_flush_ul_batch_locked()`（关 Wi-Fi HTTPS 吞吐待测） |
| `v97i-dsu-fixed/build_fix{39,40}_kernel.py`、`patch_reboot_fastboot.py`、`auto_run.py`、`wait_for_device.py`、`tools/usb_diag/`、`USB_TIMEOUT_ROOTCAUSE.md` | Refs #5 | `oem stop` → `SDAM 0x71:0x48` 自动回 `fastboot`、ADSP SMMU 关机 panic 修复、IOKit USB 超时硬件级实锤与无抖动测试工具 |
| `v97i-dsu-fixed/fix27{y..ah}/`、`codex-baseline/Safari/`、`codex-baseline/P1Keyboard/` | Refs #1 | `InputUI` 零 Jetsam、`cloudd` 双 false、时钟 v6 `10:09:30`、`page27h`、小组件修复、Safari/WebKit `deviceHasPersonas -> NO` 与 `libdada-wk.dylib`（网页渲染最后一跳定位中） |
| `codex-baseline/P1Fingerprint/`、`GFDADA_PROTOCOL_SPEC.md` | Refs #1 | `dada.dtb` Goodix 引脚核验（`GPIO111`/`GPIO85`/`ldob9`）与离线 `probe.c` |

## 详细交接文档与校验

- 完整修复清单、正在修复项与未修复清单：[HANDOFF.md](HANDOFF.md)
- 本地已验证二进制产物的 SHA-256 清单：[SHA256SUMS.artifacts.txt](SHA256SUMS.artifacts.txt)

## 致谢与来源

基于 `@1xmxl`、`@PdyLZY`（SkyLZY-233）、`nx789j`、`K90` 与 `pandora-ios` 的工作继续演进，保留原许可与出处。
