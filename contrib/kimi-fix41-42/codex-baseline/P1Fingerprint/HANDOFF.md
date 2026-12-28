# 小米 15 Goodix 超声波指纹专项

本轮完成板级设备树核验和传感器探测命令适配。尚未在手机执行，未实现指纹录入、比对或解锁。

## 补齐复位脚信息

[原始 DTB](../../v97i-dsu-fixed/dada-camera-stock/dada.dtb) SHA-256 为 `a010ae79ac5c47889b35a8e75c8be990463e371dd29353d30b5414618faad3d9`。从 /soc/xiaomi_fingerprint 按 pinctrl-names 逐项解析 phandle，补齐了 [旧记录](../../v97i-dsu-fixed/GFDADA_PROTOCOL_SPEC.md) 中空缺的 reset 引脚。

| 状态 | phandle | 引脚 | mux 原值 | config |
|---|---|---|---|---|
| reset_high | 0x699 | GPIO111 | gpi111 | output-high |
| reset_low | 0x69a | GPIO111 | gpio | output-low |
| irq_default | 0x69b | GPIO85 | gpio | bias-pull-down |

GPIO111 也由 xiaomi,gpio_intr2 指定。不可让两个独立输出同时驱动。DT 内还存在 cam_sensor_*_rst6 与 cci_i2c_sda3_* 复用定义，实际占用需要结合活动设备判断。高态的 gpi111 字符串与低态不同，保留原值，未推测对应硬件位。ldob9 的设定电压为 3300 mV，GPIO76 控制 1.8 V 电源。未新增直接寄存器访问或上电代码。

## 离线复测

在此目录执行 `sh verify.sh`。使用本地 iPhoneOS16.5.sdk 和 [协议头](../../v97i-dsu-fixed/hakios_dada_fp_hw.h)。验证包含原设备树、故意改错复位引脚的内存副本、12 个模拟探测场景以及 iOS arm64 目标编译，全部通过。

[probe.c](probe.c) 接收持有独占、已就绪 gfdada 会话的同步传输回调。只构造 1002 号传感器目标的 PRE_DETECT 和 DETECT_SENSOR，验证返回目标、命令、结果和 16 字节信息是否为空。未提供传输后端时返回 UNAVAILABLE。后端必须自行处理返回长度、请求序号和传输状态。INFO_RECEIVED 仅表示收到了非空信息，未验证型号或任何人的身份。

## 剩余依赖

现有 [dada_qtee.py](../../v97i-dsu-fixed/dada_qtee.py) 依赖 [K90 参考项目](https://github.com/iola1999/hackios-redmi-k90-annibale) 的 hackios-xnu-kernel/xnu/files/bsd/dev/annibale 目录，本地副本只有 hackios-xnu-userland。未移植 QFS4008 的命令。下一步需核对相机复用和 PMIC 模式，补齐 gfdada 的 QTEE 传输后端，再做真机探测并对照设备返回的型号。当前无需替换启动镜像。
