# Xiaomi 15 (`dada`, SM8750) Goodix Ultrasonic (`goodix_us` / `gfdada`) Protocol & Hardware Spec

> **Scope & Safety Boundary**: Clean-room hardware/IPC specification derived strictly from read-only HyperOS binaries in `dada-fp-hal/` (`mi_fp.ko`, `libgf_hal.so`, `fingerprint.goodix_us.so`, `mfp-daemon`, `dt_fp_verified.txt`, `persist_listing.txt`) and `v97i-dsu-fixed/dada-fp-stock/fw/` string checks (`gfdada.b01`, `gfdada.b06`).
> - Sensor: **Goodix ultrasonic `goodix_us` / `QTech`**, TA **`gfdada` (`GFP_4.03.02.05.02`)** — **NOT** Qualcomm QFS4008.
> - No personal biometric templates (`/data/vendor_de/0/fpdata/`) were accessed or copied.
> - Companion header: [hakios_dada_fp_hw.h](file://${DADA_WORKSPACE}/v97i-dsu-fixed/hakios_dada_fp_hw.h).

---

## 1. Key Findings & Mismatches vs. [FINGERPRINT_NEXT_STEPS.md](file://${DADA_WORKSPACE}/v97i-dsu-fixed/FINGERPRINT_NEXT_STEPS.md)

| Item | `FINGERPRINT_NEXT_STEPS.md` | Verified Binary / DT Fact | Status |
| :--- | :--- | :--- | :--- |
| **`ldob9` RPMh mode** | Suggested `hakios_rpmh_regulator("ldob9", 3300, true, 7)` | DT `rpmh-regulator-ldob9` (`pm_humu_l9`, phandle `0x3f7`) has `min=max=init=3300000 uV`, `qcom,supported-modes = <2 4>`, `qcom,init-mode = <4>`, `qcom,set = <3>`. `redwood_adsp.c` writes raw VRM `+8 = mode` (`7` is used on `ldof3`/`ldof2` for HPM/NPM). | **Flag**: verify PMIC5 VRM raw mode (`7` HPM vs DT `4` AUTO/HPM) on device before bring-up. |
| **`reset` pin vs `gpio111`** | Noted `xiaomi,gpio_intr2 = gpio111`, asked to verify reset pin mapping | `mi_fp.ko` drives `intr2` (`gpio111`) strictly as a separate output GPIO (`enable_intr2_report`), and drives reset **only** via `pinctrl_select_state("reset_low" / "reset_high")`. `dt_fp_verified.txt` had an empty section for phandles `0x699` (`reset_high`) and `0x69a` (`reset_low`). | **Open**: confirm exact TLMM pin number for `0x699`/`0x69a` before toggling reset in XNU. Do **not** assume `reset == gpio111`. |
| **`fp_1v8_vreg` (`gpio76`)** | Assumed driver enables `gpio76` directly | `mi_fp.ko` calls `regulator_get(dev, "fp_1v8_vreg")` (DT fixed-regulator `fingerprint_1v8_vdd` on `gpio76`). However, **`libgf_hal.so` and `mfp-daemon`'s `CheckSensorID_GOODIX` only issue `GF_IOC_ENABLE_POWER("vreg3v3")`** (not `"vreg1v8"`). | **Verified**: `vreg3v3` (`ldob9`) is the actively switched rail for `goodix_us`; ensure `gpio76` (1.8 V) is asserted only once DT/regulator state requires it. |
| **`sensor-loc` box** | Listed `(509, 1936, 690, 2135)` (`fod.us.target`) | DT `sensor-loc` is `<0x01e0 0x0772 0x02cf 0x0875>` = `(480, 1906, 719, 2165)`. | **Info**: `sensor-loc` is the outer DT region; `fod.us.target` is the tighter UI hit-box around `(518, 1954)`. |
| **`dada_qtee` status** | Listed `ShmBridge / SMCInvoke / QSEEComCompat` as missing | [dada_qtee.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/dada_qtee.py) already implements K90 SM8750 QTEE plumbing (`dada_qtee.h/.c`, `dada_qtee_fs.inc`, `dada_ufshc_rpmb.inc`, W-LUN `0xc4` gated on `ufs_native=2`). However, its source path `hackios-redmi-k90-annibale/hackios-xnu-kernel/...` is **not** present in this workspace checkout (only `hackios-xnu-userland` is present). | **Flag**: reuse `dada_qtee.py` / locate kernel source checkout rather than rewriting from scratch. |
| **`sendHmacKey` during TA start** | Not specified | `goodix::initCustomizedParams()` sets `params+0x30c = 1`, which causes `CaEntry::startTap()` to **skip** `fetchHmacKeyFromKeyMaster` / `sendHmacKey` for `gfdada`! | **Verified** (simplifies initial bring-up). |
| **QSEECom transport** | Proposed SMCInvoke UID 122 loader | `libgf_hal.so` talks to `gfdada` via `libQSEEComAPI.so` (`QSEECom_start_app` with `sb_size = 0x1000` + `QSEECom_send_modified_cmd` with **64 B** header & **4 MiB** carveout DMA-BUF). On XNU SM8750, `dada_qtee` adapts this via `CQSEEComCompatAppLoader` (UID 122). | **Verified**. |

---

## 2. Device Tree & Hardware Mapping (`dt_fp_verified.txt` + `probe-phandles.txt`)

- **Compatible**: `xiaomi,xiaomi-fp` (`status = "ok"`), char devs `/dev/xiaomi-fp` (`480:0`) and `/dev/mifp_id` (`480:1`).
- **Vendor string**: `xiaomi,vendor_names = "O3_n2_431_131"` (returned by `GF_IOC_DEV_INFO`, max 30 B).
- **Netlink protocol**: `netlink-event = 25` (`0x19`).
- **Sensor location**: `sensor-loc = { 480, 1906, 719, 2165 }` (`0x01e0, 0x0772, 0x02cf, 0x0875`).
- **FOD properties** (`probe-basic.txt`): `goodix_us` / `QTech`, center `(518, 1954)`, size `164×164`, target `(509, 1936, 690, 2135)`, `calistate = 1`.
- **Regulators**:
  - `fp_3v3_vreg-supply`: phandle `0x3f7` → `/soc/rsc@16500000/drv@2/rpmh-regulator-ldob9/regulator-pm-humu-l9`
    - `qcom,resource-name = "ldob9"`, `regulator-name = "pm_humu_l9"`, type `pmic5-ldo`
    - `min = max = init-voltage = 3,300,000 uV` (`0x00325aa0`, **3300 mV**)
    - `qcom,supported-modes = { 2, 4 }`, `qcom,init-mode = 4`, `qcom,set = 3`, `qcom,mode-threshold-currents = { 0, 10000 }`
    - Note: `mi_fp.ko` selects `fp_3v1_vreg` only on `get_hw_version_platform() == 11` and board level `1` (`P01 L9B`).
  - `fp_1v8_vreg-supply`: phandle `0x698` → `fingerprint_1v8_vdd` (fixed regulator, active-high **`gpio76`**).
- **GPIOs & Pinctrl** (`TLMM_PHYS = 0x0f100000`, `CFG = +0x1000*n`, `IO = +0x1000*n + 4`):
  - `xiaomi,gpio_irq` / `xiaomi,gpio_ipc`: **`gpio85`** (`0x55`, pinctrl-2 = `irq_default`, phandle `0x69b` → `fingerprint_irq_default`).
  - `xiaomi,gpio_intr2`: **`gpio111`** (`0x6f`, output controlled via `enable_intr2_report` and `/sys/class/xiaomi_fp/xiaomi-fp/device/intr2`).
  - `pinctrl-0 = "reset_high"` (`0x699`), `pinctrl-1 = "reset_low"` (`0x69a`): **exact TLMM pin number pending on-device verification**.

---

## 3. `mi_fp.ko` Behavior, Power/Reset Timing, IRQ & Netlink

`mi_fp.ko` (`119,864 B`, unstripped, vermagic `6.6.57-android15-8-g90d4b37952dd-4k SMP preempt mod_unload modversions aarch64`, depends on `panel_event_notifier,hwid`) is Xiaomi's unified platform driver supporting both Goodix (`xiaomi_fp_irq` → netlink `25`) and QBT (`qbt_ipc` / `qbt_fd`).

### 3.1 Exact Delays (all via `__const_udelay(0x418958)` = `4,295,000` = **1 ms**)
| Operation | Function | Exact Sequence & Timing |
| :--- | :--- | :--- |
| **Power On (regulator)** | `fp_power_on` (`0x3dcc`) | `regulator_enable(vreg)` → **`mdelay(1)` (1 ms)** → `regulator_get_voltage(vreg)` |
| **Power On (GPIO fallback)** | `fp_power_on` (`0x3dcc`) | `gpiod_direction_output_raw(gpio, 0)` → **`mdelay(1)` (1 ms)** → `gpiod_direction_output_raw(gpio, 1)` → **`mdelay(1)` (1 ms)** |
| **Power Off (regulator)** | `fp_power_off` (`0x3f5c`) | `regulator_disable(vreg)` → **`mdelay(1)` (1 ms)** → `regulator_get_voltage(vreg)` |
| **Power Off (GPIO fallback)** | `fp_power_off` (`0x3f5c`) | `gpiod_direction_output_raw(gpio, 0)` → **`mdelay(1)` (1 ms)** |
| **HW Reset (default)** | `fp_hw_reset` (`0x4090`) | `pinctrl_select_state(reset_low)` → `rst_low_time` × `1 ms` → `pinctrl_select_state(reset_high)` → `rst_high_time` × `1 ms`. DT omits `xiaomi,rst_low_time` / `xiaomi,rst_high_time`, so **both default to `10 ms`** (`fp_parse_dts` at `0x3a60`, `0x3a94`). |
| **HW Reset (explicit)** | `fp_hw_reset_delay` (`0x4108`) | Same as above using caller-supplied `(low_ms, high_ms)`; rejects `0`. |
| **Probe default** | `fp_parse_dts` (`0x3d58`) | Selects `reset_low` on probe. |
| **Sensor ID probe (`mfp-daemon`)** | `CheckSensorID_GOODIX` (`0x24e3c`) | On `dada` (non-`P11`): `GF_IOC_DISABLE_POWER("vreg3v3")` → `GF_IOC_ENABLE_POWER("vreg3v3")` → `GF_IOC_RESET` (`10 ms` low, `10 ms` high) → `fpapp` QSEECom probe → `GF_IOC_RESET_OUT_LOW` → `GF_IOC_DISABLE_POWER("vreg3v3")`. (On `P11` only: sleeps `200 ms` instead of reset.) |
| **IRQ wakelock** | `fp_irq` (`0x1d78`) | `fp_acquire_stay_wake_time_ms(fp, 2000)` (**2000 ms**) → `fp_netlink_send(fp, 1)`. |

### 3.2 IRQ & Netlink Event Protocol
- **Goodix IRQ (`FP_IOC_REQUEST_RESOURCE`)**: `gpiod_direction_input(gpio85)` → `request_threaded_irq(irq, NULL, fp_irq, IRQF_TRIGGER_RISING | IRQF_ONESHOT /* 0x2001 */, "xiaomi_fp_irq", fp_dev)`.
- **Netlink socket**: protocol **`25`** (`netlink-event`), created during `GF_IOC_INIT` if not already initialized.
  - Userspace registers its PID by sending a netlink message (min 16 B skb; `pid = nlmsghdr.nlmsg_pid` at `+0x0c`).
  - Kernel sends a **1-byte payload** (`nlmsg_put(skb, 0, 0, 0, 16, 0)`, byte `+0x10 = event_code`) via `netlink_unicast`.
  - On Goodix IRQ (`fp_irq`), `event_code = 1`.
- **Suspend / Resume**: calls `irq_set_irq_wake(irq_num, 1/0)` (and `ipc_irq_num` if requested).
- **QBT paths (unused by `goodix_us`)**: `setup_ipc_irq` uses `IRQF_TRIGGER_FALLING | IRQF_ONESHOT (0x2002)` (`"qbt_ipc"`, event `3`); `setup_fd_gpio_irq` uses `IRQF_TRIGGER_RISING | IRQF_TRIGGER_FALLING (0x3)` (`"qbt_finger_detect"`).

### 3.3 Complete `mi_fp.ko` IOCTL Table (magic `'g' = 0x67`)

| Name | Hex | Macro / Arg | Used by `libgf_hal.so` / `mfp-daemon` |
| :--- | :--- | :--- | :--- |
| `GF_IOC_INIT` | `0x80016700` | `_IOR('g', 0, uint8_t)` → returns `netlink_num` (`25`) | `Device::enable()` |
| `GF_IOC_EXIT` | `0x00006701` | `_IO('g', 1)` → disable IRQ, destroy netlink | `Device::disable()` |
| `GF_IOC_RESET` | `0x00006702` | `_IO('g', 2)` → `fp_hw_reset()` (10 ms low, 10 ms high) | `Device::resetOne()`, `mfp-daemon` |
| `GF_IOC_ENABLE_IRQ` | `0x00006703` | `_IO('g', 3)` | `Device::enableIrqOne()` |
| `GF_IOC_DISABLE_IRQ` | `0x00006704` | `_IO('g', 4)` | `Device::disableIrqOne()` |
| `GF_IOC_ENABLE_SPI_CLK` | `0x40046705` | `_IOW('g', 5, uint32_t)` (no-op in `mi_fp.ko`) | `Device::controlSpiClock(1)` |
| `GF_IOC_DISABLE_SPI_CLK` | `0x00006706` | `_IO('g', 6)` (no-op in `mi_fp.ko`) | `Device::controlSpiClock(0)` |
| `GF_IOC_ENABLE_POWER` | `0x40016707` | `_IOW('g', 7, char)` (copies **10 B** name: `"vreg3v3"`, `"vreg1v8"`, `"pwr_gpio"`) | `CustomizedDevice::enablePowerOne("vreg3v3")`, `mfp-daemon` |
| `GF_IOC_DISABLE_POWER` | `0x40016708` | `_IOW('g', 8, char)` (copies **10 B** name) | `CustomizedDevice::disablePowerOne("vreg3v3")`, `mfp-daemon` |
| `GF_IOC_INPUT_KEY_EVENT` | `0x40086709` | `_IOW('g', 9, struct fp_key[8 B])` | Not observed in core path |
| `GF_IOC_ENTER_SLEEP_MODE` | `0x0000670a` | `_IO('g', 10)` (no-op in `mi_fp.ko`) | Unused |
| `GF_IOC_GET_FW_INFO` | `0x8001670b` | `_IOR('g', 11, uint8_t)` (returns `0`) | `Device::getFirmwareInfo()` |
| `GF_IOC_REMOVE` | `0x0000670c` | `_IO('g', 12)` (no-op in `mi_fp.ko`) | `Device::removeOne()` |
| `GF_IOC_CHIP_INFO` | `0x4008670d` | `_IOW('g', 13, struct fp_chip_info[8 B])` (`vendor_id, mode, op`) | Info/logging only |
| `GF_IOC_REQUEST_RESOURCE` | `0x00006725` | `_IO('g', 37)` → request `xiaomi_fp_irq` on `gpio85` | `CustomizedDevice::requestResource()` |
| `GF_IOC_RELEASE_RESOURCE` | `0x00006726` | `_IO('g', 38)` → free `xiaomi_fp_irq` | `CustomizedDevice::releaseResource()` |
| `GF_IOC_REQUEST_INTR2` | `0x00006727` | `_IO('g', 39)` → claim `gpio111` output low | Optional |
| `GF_IOC_DEV_INFO` | `0x80016728` | `_IOR('g', 40, uint8_t)` (copies **30 B** `vendor_names`) | Info |
| `GF_IOC_RESET_OUT_LOW` | `0x00006729` | `_IO('g', 41)` → `pinctrl_select_state(reset_low)` | `mfp-daemon` cleanup |
| `GF_IOC_RESET_TIME_MS` | `0x4004672c` | `_IOW('g', 44, uint32_t)` (copies **8 B**: `{low_ms, high_ms}`) | Dynamic reset timing |

*(Legacy QBT ioctls also present in `mi_fp.ko` jump table but unused by `goodix_us`: `0x6714`, `0x6716`–`0x6719`, `0x671b`–`0x671c`, `0x6720`–`0x6724`.)*

---

## 4. `libgf_hal.so` ↔ `gfdada` TA Protocol

### 4.1 TA Loading & Memory Buffers (`CaEntry::startTap` @ `0x2c9d0`, `initCustomizedParams` @ `0x32cc8`)
- **TA name**: `"gfdada"` (ELF64 split-MBN: `gfdada.mdt` + `gfdada.b00..b08`, total span `13,418,584 B` ≈ `12.8 MiB`).
- **Firmware dir**: `"/vendor/firmware_mnt/image"`.
- **QSEECom start**: `QSEECom_start_app(&handle, "/vendor/firmware_mnt/image", "gfdada", 0x1000)` (`sb_size = 4096 B`).
- **Carveout DMA-BUF**: `IonMemory::carveoutIonMemalloc(0x400000)` (**4 MiB** persistent buffer).
- **Keymaster HMAC exchange**: `params->km_name = "keymaster64"`, **skipped** because `params+0x30c = 1`.
- **Separately in `mfp-daemon`**: `CheckSensorID_GOODIX` briefly starts `"fpapp"` via `QSEECom_start_app` / `QSEECom_send_cmd` to read the chip ID before `libgf_hal.so` starts `gfdada`.

### 4.2 QSEECom Modified Command Wrapper (`CaEntry::doSendCommand` @ `0x2d128`)
Uses `QSEECom_send_modified_cmd(handle, req, 0x40, rsp, 0x40, &ion_fd_info)`.

**64-byte (`0x40`) QSEECom request/response buffer**:
| Offset | Type | Field | Notes |
| :--- | :--- | :--- | :--- |
| `+0x00` | `uint32_t` | `cmd_buf_phys` | Patched by `ion_fd_info.data[0] = { cmd_ion_fd, 0x00 }` |
| `+0x04` | `uint32_t` | `reserved0` | `0` |
| `+0x08` | `uint32_t` | `data_len` | Size of `gf_cmd_*` buffer copied into ION buffer |
| `+0x0c` | `uint32_t` | `seq_id` | Monotonic counter incremented per call |
| `+0x10` | `uint64_t` | `timestamp_ms` | `getLocaltimeInSeconds() * 1000` |
| `+0x18` | `uint32_t` | `reserved1` | `0` |
| `+0x1c` | `int32_t` | `rsp_status` | Checked on return (`0` = transport OK) |
| `+0x20` | `uint32_t` | `carveout_phys` | Patched by `ion_fd_info.data[1] = { carveout_fd, 0x20 }` |
| `+0x24` | `uint32_t` | `reserved2` | `0` |
| `+0x28` | `uint32_t` | `carveout_size` | `0x400000` (4 MiB) |
| `+0x2c..0x3f` | `uint8_t[20]` | `reserved3` | `0` |

After `QSEECom_send_modified_cmd` returns `0`, `data_len` bytes are copied back from the command ION buffer into the caller's `gf_cmd_*` struct, and the TA-level status is at `gf_cmd_header.result` (`+0x0c`).

### 4.3 Goodix Command Buffer Header (`0x20` = 32 bytes)
| Offset | Type | Field | Notes |
| :--- | :--- | :--- | :--- |
| `+0x00` | `uint8_t` | `flag` | Cleared to `0` by `HalContext::invokeCommand` (`0x2df1c`) |
| `+0x01..0x03` | `uint8_t[3]` | `reserved0` | `0` |
| `+0x04` | `uint32_t` | `target_id` | `1000` (`BIO`), `1001` (`ALGO`), `1002` (`SENSOR`), `1003` (`PRODUCT_TEST`) |
| `+0x08` | `uint32_t` | `cmd_id` | Per-target enum (below) |
| `+0x0c` | `int32_t` | `result` | `gf_error` returned by TA (`0` = success) |
| `+0x10` | `uint32_t` | `ta_cost_ms` | Execution time reported by TA |
| `+0x14..0x1f` | `uint8_t[12]` | `reserved1` | `0` |

### 4.4 Verified Target IDs & Command IDs (from `.data.rel.ro` @ `0x65900..0x65c98` & `.rodata` @ `0x1f5e8..0x1f720`)

**Targets (`target_id`)**: `1000` = `GF_TARGET_BIO` (`0x3e8`), `1001` = `GF_TARGET_ALGO` (`0x3e9`), `1002` = `GF_TARGET_SENSOR` (`0x3ea`), `1003` = `GF_TARGET_PRODUCT_TEST` (`0x3eb`).

| Target | `cmd_id` | Name | Total Buf Size | Payload Notes |
| :--- | :---: | :--- | :---: | :--- |
| `1000` (`BIO`) | `0` | `GF_CMD_AUTH_SETACTIVITY_GROUP` | `0x124` (292 B) | `+0x20`: `u32 user_id`, `+0x24`: `char path[256]` |
| `1000` (`BIO`) | `1` | `GF_CMD_AUTH_AUTHENTICATE` | `0x38` (56 B) | op_id / user_id |
| `1000` (`BIO`) | `2` | `GF_CMD_AUTH_PRE_ENROLL` | `0x28` (40 B) | `+0x20`: `u64 challenge` (out) |
| `1000` (`BIO`) | `3` | `GF_CMD_AUTH_ENROLL` | `0x70` (112 B) | `+0x20`: `u32 user_id`, `+0x25`: `u8 hw_auth_token[69]` |
| `1000` (`BIO`) | `4` | `GF_CMD_AUTH_POST_ENROLL` | `0x20` (32 B) | header only |
| `1000` (`BIO`) | `5` | `GF_CMD_AUTH_GET_ID` | `0x28` (40 B) | `+0x20`: `u64 authenticator_id` (out) |
| `1000` (`BIO`) | `6` | `GF_CMD_AUTH_REMOVE` | `0x7c` (124 B) | `+0x38 = 3`, user/finger IDs |
| `1000` (`BIO`) | `7` | `GF_CMD_AUTH_ENUMERATE` | `0x74` (116 B) | `+0x70` out count |
| `1000` (`BIO`) | `8` | `GF_CMD_AUTH_CANCEL` | `0x20` (32 B) | header only |
| `1000` (`BIO`) | `9` | `GF_CMD_AUTH_SAVE_TEMPLATES` | `0x28` (40 B) | user_id / flags |
| `1000` (`BIO`) | `10` | `GF_CMD_AUTH_SET_HMAC_KEY` | `0x120` (288 B) | `+0x20`: `u8 key[256]` *(skipped for `gfdada`)* |
| `1000` (`BIO`) | `11` | *(screenState)* | `0x2c` (44 B) | `+0x28`: `u32 state` (seen in `FingerprintCore::screenState`) |
| `1000` (`BIO`) | `12` | `GF_CMD_AUTH_POST_AUTHENTICATE` | `0x34` (52 B) | auth post/HAT |
| `1000` (`BIO`) | `13` | `GF_CMD_AUTH_INIT_FINISHED` | `0x20` (32 B) | header only |
| `1000` (`BIO`) | `14` | *(generateChallenge / revokeChallenge)* | `0x28` (40 B) | `+0x20`: `u64 challenge` |
| `1000` (`BIO`) | `18` | *(resetLockout)* | `0x68` (104 B) | lockout reset HAT |
| `1000` (`BIO`) | `19` | *(sendSpuState)* | `0x24` (36 B) | `+0x20`: `i32 spu_state` |
| `1001` (`ALGO`) | `0` | `GF_CMD_ALGO_INIT` | `0x138` (312 B) | `UsAlgo::init` (`0x28` in base `Algo::init`) |
| `1001` (`ALGO`) | `1` | `GF_CMD_ALGO_ENROLL` | `0x1c0` (448 B) | `UsAlgo::enrollImage` |
| `1001` (`ALGO`) | `2` | `GF_CMD_ALGO_AUTHENTICATE` | `0x214` (532 B) | `UsAlgo::authImage` |
| `1001` (`ALGO`) | `3` | `GF_CMD_ALGO_POST_AUTHENTICATE` | — | post-auth algo update |
| `1001` (`ALGO`) | `4` | `GF_CMD_ALGO_KPI` | `0xc4` (196 B) | KPI telemetry |
| `1001` (`ALGO`) | `22` | `GF_US_CMD_ALGO_UPDATE_BASE` | `0xa8` (168 B) | `+0x20`: `u32`, `+0x24`: `u32`, `+0x28`: `char ts[128]` |
| `1002` (`SENSOR`) | `0` | `GF_CMD_SENSOR_PRE_DETECT` | `0x28` (40 B) | `+0x20`: `u64 localtime_sec` |
| `1002` (`SENSOR`) | `1` | `GF_CMD_SENSOR_DETECT_SENSOR` | `0x30` (48 B) | `+0x20`: `u8 gf_sensor_info[16]` (out: chip/vendor info) |
| `1002` (`SENSOR`) | `2` | `GF_CMD_SENSOR_INIT` | `0x130` (304 B) | `UsSensor::init` (`0x78` in base `Sensor::init`) |
| `1002` (`SENSOR`) | `3` | `GF_CMD_SENSOR_CAPTURE_IMG` | `0x30` (48 B) | `UsSensor::captureImage` |
| `1002` (`SENSOR`) | `4` | `GF_CMD_SENSOR_DATA` | — | sensor data |
| `1002` (`SENSOR`) | `5` | `GF_CMD_SENSOR_GET_IRQ_TYPE` | `0x24` (36 B) | `+0x20`: `u32 irq_type` (out) |
| `1002` (`SENSOR`) | `6` | `GF_CMD_SENSOR_SET_CONFIG` | — | config |
| `1002` (`SENSOR`) | `7` | `GF_CMD_SENSOR_GET_LOGO_TIMES` | — | logo count |
| `1002` (`SENSOR`) | `8` | `GF_CMD_SNESOR_SLEEP` | `0x20` (32 B) | *(vendor spelling `SNESOR`)* |
| `1002` (`SENSOR`) | `9` | `GF_CMD_SNESOR_WAKEUP` | `0x24` (36 B) | *(vendor spelling `SNESOR`)* |
| `1002` (`SENSOR`) | `11` | `GF_US_CMD_STOP_CAPTURE_IMAGE` | — | stop ultrasonic capture |
| `1002` (`SENSOR`) | `12` | `GF_US_CMD_RESET` | — | ultrasonic soft reset |

---

## 5. Calibration Path & Minimal QTEE Listener Checklist

Verified directly inside `gfdada.b01`:
- **TA version string**: `GFP_4.03.02.05.02`
- **Calibration directory**: `/mnt/vendor/persist/fingerprint/`
  - Primary file: `/mnt/vendor/persist/fingerprint/cali_data_0.so` (`197,166 B`, non-personal factory calibration)
  - Backup file: `/mnt/vendor/persist/fingerprint/cali_data_0.so.bak` (`197,166 B`)
  - Optional extra format string: `cali_data_extra_%d.so.bak`
- **Personal templates directory** (referenced inside `gfdada.b01`, **strictly DO NOT read/pull from HyperOS**): `/data/vendor_de/0/fpdata/`

### Minimal `dada_qtee` Integration Checklist (reusing [dada_qtee.py](file://${DADA_WORKSPACE}/v97i-dsu-fixed/dada_qtee.py) + [hakios_soc.h](file://${DADA_WORKSPACE}/cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/hakios_soc.h))
1. **SCM / ShmBridge / SMCInvoke**: Already wrapped by `hakios_scm_call_ex()` in `hakios_soc.c` and K90-derived `dada_qtee.c` (`dada_qtee.py`). Locate the K90 kernel source checkout (`annibale_qtee.{h,c}`, `annibale_qtee_fs.inc`, `annibale_ufshc_rpmb.inc`) or factor it out cleanly.
2. **Listener `0x0a` (GP/QSEE FS)**:
   - Seed read-only VFS with `/mnt/vendor/persist/fingerprint/cali_data_0.so` (and `.bak` if requested).
   - Provide an empty/device-local writable backing slot under XNU control if `gfdada` later stores XNU-enrolled templates under `/data/vendor_de/0/fpdata/` (never import HyperOS templates).
3. **Listener `0x0b` (TIME)**: Required (`QSEECom_send_modified_cmd` passes `timestamp_ms` as well).
4. **Listener `0x2000` (RPMB W-LUN `0xc4`)**: Already wired in `dada_qtee.py` under `ufs_native=2` (`redwood_ufs_rpmb_begin/end`). Keep disabled unless `gfdada` probe explicitly requests `lid=0x2000`.
5. **UID `122` (`CQSEEComCompatAppLoader`)**:
   - Load `gfdada.mdt` + `.b00..b08` (ELF64, total `13,418,584 B`).
   - Allocate 4 KiB QSEECom `sb` + 4 MiB carveout DMA-BUF + per-call command buffer.
   - Start with read-only probe sequence: `ldob9` (`3300 mV`) on → `1 ms` settle → reset pulse (`10 ms` low / `10 ms` high, **after** confirming `0x699`/`0x69a` TLMM pin!) → `GF_CMD_SENSOR_PRE_DETECT (1002, 0)` → `GF_CMD_SENSOR_DETECT_SENSOR (1002, 1)` → verify `gf_sensor_info[16]` and `result == 0`.
