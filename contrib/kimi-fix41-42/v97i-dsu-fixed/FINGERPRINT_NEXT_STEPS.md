# Xiaomi 15 (`dada`, SM8750) 指纹 Bring-up 下一步清单

> **核心硬件边界**：`dada` 使用 **Goodix 超声波指纹 `goodix_us`（`gfdada` TA，`GFP_4.03.02.05.02`）**，**不是** K90 的 Qualcomm `QFS4008`。严禁复制 QFS4008 命令集、SPI 协议或校准矩阵；严禁读取或拷贝个人指纹模板（`/data/vendor_de/0/fpdata/`）及 FairPlay/NAC/Apple ID 认证数据。

---

## 1. 当前基础已完成项

- **`patch_fix35_keystore_s33.py`（纯内存锚点补丁，未修改内核源码）**：
  - 将 `MiniAppleKeyStore.cpp` 从固定无密码 stub 升级为 K90 同源的纯软件 **S33 passcode + `sls=7` bio-unlock** 状态机（`SHA-256 / HMAC-SHA256 / PBKDF2-HMAC-SHA256`、`HKSB v1` 序列化、`keybagd --init` 握手、宽限期、退避计数）。
  - 无密码时保持 `ss=0x6`、`sls=3`、`redwood\0keybag\0\x01` 默认 UUID 以及原有 `HKwr` wrap/unwrap 行为不变。
  - 缺少的 `MiniAppleCredentialManager` 已用局部静态 fail-closed stub 占位；`kAKSRefKey (0x2b)` 显式返回 `kIOReturnUnsupported`。
  - 导出 C 接口供后续 `gfdada` 驱动/桥接调用：`MiniAppleKeyStoreHasPasscode`、`MiniAppleKeyStoreVerifyPasscode`、`MiniAppleKeyStoreCanUseBiometry`、`MiniAppleKeyStoreArmBioUnlock`、`MiniAppleKeyStoreDropBioUnlock`。

---

## 2. `xnu-dada-v97i` 现有 QTEE / SCM / RPMh / TLMM 能力盘点

| 子系统 | 现有状态 | 位置 | 缺口 |
| :--- | :--- | :--- | :--- |
| **Qualcomm SCM SMC** | **已就绪**（全局互斥、`INTERRUPTED` 续跑、`WAITQ_SLEEP`、`V2_EBUSY` 重试、atomic 路径） | [hakios_soc.h](file://${DADA_WORKSPACE}/cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/hakios_soc.h) / [hakios_soc.c](file://${DADA_WORKSPACE}/cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/hakios_soc.c) | 无（可直接承载 `0x42000c1c`/`0x42000c1e`/`0x72000602`） |
| **RPMh 稳压器** | **已就绪**（`hakios_rpmh_regulator(name, mv, enable, mode)`） | [hakios_rpmh.h](file://${DADA_WORKSPACE}/cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/sys/hakios_rpmh.h) / [redwood_adsp.c](file://${DADA_WORKSPACE}/cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/redwood_adsp.c) | 需确认 `cmd_db` 中 `ldob9` 名称并在实机验证 `3300 mV` 投票 |
| **TLMM GPIO** | **驱动内直接 MMIO**（`TLMM_PHYS = 0x0f100000`，`CFG = +0x1000*n`，`IO = +0x1000*n+4`） | `hakios_dada_wifi.c` / `redwood_speaker.c` | 新增独立指纹模块直接映射 `gpio76` / `gpio85` / `gpio111` |
| **UFS / RPMB** | 仅普通 LUN 读写；**显式禁用 RPMB W-LUN (`0xc4`)** | [redwood_ufshc.c](file://${DADA_WORKSPACE}/cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/redwood_ufshc.c) | 若 `gfdada` 需要 RPMB listener (`0x2000`)，需新增受控 `0xc4` 通道（参考 K90 `annibale_ufshc_rpmb.inc`） |
| **ShmBridge / SMCInvoke / QSEEComCompat** | **缺失** | 无 | 需最小化新增 `dada_qtee` 传输层 + listeners (`0x0a` FS / `0x0b` TIME / 按需 `0x2000` RPMB) + UID `122` TA 加载器 |

---

## 3. 上电、GPIO 与 `gfdada` TA 加载的最小后续步骤

来自 `dada-fp-stock/` 的实机事实（[probe-basic.txt](file://${DADA_WORKSPACE}/v97i-dsu-fixed/dada-fp-stock/probe-basic.txt)、[probe-root.txt](file://${DADA_WORKSPACE}/v97i-dsu-fixed/dada-fp-stock/probe-root.txt)）：
- 模组：`goodix_us` / `QTech`，FOD 坐标 `(518,1954)`，尺寸 `164x164`，目标框 `(509,1936,690,2135)`，`calistate=1`。
- `fp_3v3_vreg-supply`：`phandle 0x3f7`（目标 `ldob9` = `3.3 V`，上电前在 HyperOS 复核 phandle）。
- `fp_1v8_vreg-supply`：`phandle 0x698` -> `fingerprint_1v8_vdd`（`regulator-fixed`，`enable-active-high`，**`gpio76`**，1.8 V）。
- `xiaomi,gpio_irq` / `xiaomi,gpio_ipc`：**`gpio85`**（`pinctrl-2 = irq_default`, `phandle 0x69b`）。
- `xiaomi,gpio_intr2`：**`gpio111`**；`pinctrl-0 = reset_high (0x699)`、`pinctrl-1 = reset_low (0x69a)`（上电前复核 reset 具体 pin 号与 `gpio111` 映射）。
- `gfdada.mdt` + `gfdada.b00..b08`：标准 **ELF64** split-MBN，`phnum=9`，连续装配总跨度 `0xccb000 + 4184 = 13,418,584 B`（≈ 12.8 MiB，小于 24 MiB 上限）。
- 校准文件：`/mnt/vendor/persist/fingerprint/cali_data_0.so`（197,166 B，非个人模板）。

**最小新增文件/改动建议**：
1. `bsd/dev/hakios_dada_qtee.c` / `.h`：复用 `hakios_scm_call_ex()` 实现 SM8750 ShmBridge (`0x42000c1c`/`0x42000c1e`) 与 SMCInvoke (`0x72000602`/`0x72000601`)。
2. `bsd/dev/hakios_dada_qtee_fs.inc`：注册 QSEE listener **`0x0a`**（FS）与 **`0x0b`**（TIME），仅将 `/mnt/vendor/persist/fingerprint/cali_data_0.so`（及 `meta/` 非个人校准文件）只读映射进 VFS；若 `gfdada` 触发 `0x2000` RPMB 再补齐受控 `0xc4` 通道。
3. `bsd/dev/hakios_dada_qtee_compat.inc`：通过 `CQSEEComCompatAppLoader` (**UID 122**) 的 `op=0 (loadFromRegion)` 装配并加载 `gfdada.mdt` + `.b00..b08`（ELF64），并通过 `ICompatApp` (`op=0`, `counts=0x0424`) 发送命令。
4. `bsd/dev/hakios_dada_fp.c` / `bsd/sys/hakios_dada_fp.h`：
   - 电源时序：`hakios_rpmh_regulator("ldob9", 3300, true, 7)`（3.3 V） -> `gpio76` 高（1.8 V） -> 配置 `gpio85` 输入/IRQ -> 按 `mi_fp.ko` 确认的 reset 时序拉动 `gpio111`/reset pin。
   - **只暴露** `goodix_us` / `gfdada` 协议对应的最小 `ioctl` / sysctl（先做只读 ping/chip-id/version 探针）。
5. 注册到 `bsd/conf/files.arm64`（或对应 build script）并在后续 `build_fix35_kernel.py` 中接入 `patch_fix35_keystore_s33.patch_mini_aks_s33`。

---

## 4. HyperOS 只读拉取命令（禁止拉取个人模板）

在 HyperOS `adb shell` 中只读定位并导出 `mfp-daemon`、Goodix HAL 二进制与尚未解析的 DT phandle（**严格排除 `/data/vendor_de/0/fpdata/` 等个人模板目录**）：

```sh
# 1. 在 PC 端创建本地只读分析目录（不进 git，不包含个人模板）
mkdir -p dada-fp-hal

# 2. 复核 phandle 0x3f7 (ldob9 3.3V) 与 0x699/0x69a (reset_high/reset_low)
adb shell 'for p in 000003f7 00000699 0000069a 0000069b; do
  echo "=== $p ==="
  grep -rl "$(printf "\\x${p:0:2}\\x${p:2:2}\\x${p:4:2}\\x${p:6:2}")" /proc/device-tree/soc 2>/dev/null | head -n 5
done'

# 3. 定位 mfp-daemon 与 Goodix HAL / vendor 共享库（仅 binary/so/rc，不触碰 /data）
adb shell 'ls -la /vendor/bin/hw/*fp* /odm/bin/hw/*fp* /vendor/bin/mfp-daemon /odm/bin/mfp-daemon 2>/dev/null
ls -la /vendor/lib64/hw/*fingerprint* /odm/lib64/hw/*fingerprint* /vendor/lib64/*goodix* /odm/lib64/*goodix* /vendor/lib64/*gf* /odm/lib64/*gf* 2>/dev/null
cat /vendor/etc/init/*fp*.rc /odm/etc/init/*fp*.rc 2>/dev/null | head -n 120'

# 4. 只读拉取二进制与初始化脚本（按步骤 3 实际输出路径执行）
adb pull /vendor/bin/hw/mfp-daemon dada-fp-hal/ 2>/dev/null || adb pull /odm/bin/mfp-daemon dada-fp-hal/
adb pull /odm/lib64/hw/fingerprint.goodix_us.default.so dada-fp-hal/ 2>/dev/null || true
# 若步骤 3 出现 libgf*.so / libgoodix*.so，按精确路径只读 pull 至 dada-fp-hal/

# 5. 校准文件存在性确认（只读 stat，禁止触碰 /data/vendor_de/0/fpdata/）
adb shell 'ls -la /mnt/vendor/persist/fingerprint/ /mnt/vendor/persist/fingerprint/meta/'
```

> 说明：`dada-fp-stock/fw/` 中现有 `libmmfp.so` 是相机 MMFP10 库，`libqc_hal.so` 是通用高通超声 HAL；真正用于 `dada` 的 Goodix 协议必须从 `mfp-daemon` 及步骤 3 发现的 Goodix HAL 库中提取。

---

## 5. `gfdada` → `libBKDM1.dylib` 集成检查清单

- [ ] **阶段 A（只读探针）**：完成 `ldob9` + `gpio76` + `gpio85` + `gpio111` 上电、`gfdada` UID 122 加载与 listener `0x0a`（仅加载 `cali_data_0.so`）后，验证 `gfdada` 初始化并返回 `GFP_4.03.02.05.02` 与芯片 ID。
- [ ] **阶段 B（KeyStore / ACM 衔接）**：在 `build_fix35` 中合入 `patch_fix35_keystore_s33`，确认无密码启动/解锁零回归；随后按需移植 `MiniAppleCredentialManager`（为 `bkdm1_policy.h` / `kAKSVerifyPasswordOpts` 提供真实 ACM handle 绑定）。
- [ ] **阶段 C（`libBKDM1.dylib` 策略对齐）**：参考 K90 的 `bkdm1_policy.h`（仅借鉴 Apple BiometricKit 接口与状态机，**不拷贝任何 QFS4008 逻辑**）：
  - [ ] 实现 `performGetSKSLockStateCommand:outState:` 位掩码（`0x002` passcode lockout、`0x004` bio lockout、`0x008` unlock available、`0x010` BFU、`0x200` Apple Pay；默认健康值按能力上报）。
  - [ ] 保持 `kAKSGetLockState`（selector `0x07`）与 `kBKSKSState*` 严格一致：未设密码 (`NoPin`) 上报 Unavailable；BFU 上报 `0x010`；退避/超限上报 `0x002`。
  - [ ] 仅在 `gfdada` 硬件校验匹配成功且 `MiniAppleKeyStoreCanUseBiometry() == true` 时调用 `MiniAppleKeyStoreArmBioUnlock(ttl)`（产生 `sls=7` / `MesaToken`），解锁消费或锁屏/改密时立即 `DropBioUnlock`。
  - [ ] 确认 `BiometricKitXPCServer` `clearTemplateList` / `loadCatacombForUser:` 的 `CatalogPresent`/`CatalogLoaded`/`CatalogDirty` 状态流转，以及录入回滚严格校验 UID 与 UUID 1:1 匹配。
- [ ] **阶段 D（安全红线核验）**：模板与校准数据仅存于设备本地受控区，日志禁止打印原始密钥/密码/生物特征数据；不触碰 FairPlay / NAC / Apple ID 认证链路。
