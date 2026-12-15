from pathlib import Path as P
import json,hashlib,os
d=P(P('current-session.txt').read_text().strip())
a=json.loads((d/'analysis94.json').read_bytes())
w=a['decoded']['windows']
assert len(a['log_sha256'])==36 and all(hashlib.sha256((d/k).read_bytes()).hexdigest()==v for k,v in a['log_sha256'].items())
assert [i['seq'] for i in w]==list(range(1,21)) and w==json.loads((d/'cpu94.json').read_bytes())['windows']
assert all(i['prime_bias']==1 and i['profile']==2 and i['online']=='0x7f' for i in w[5:17])
assert (d/'stop').exists() and json.loads((d/'start.json').read_bytes())['image']==json.loads(P('verified94-sched.json').read_bytes())['sha256']
scores=dict(source='user',single=1737,multi=6154,single_items=[2852,1581,1657,1515,1421,1149,1427,1557,1741,1588,1796,2227,1454,2409,2056,2979,2983,2871,1387,1795,1495])
assert len(scores['single_items'])==21
(d/'scores94.json').write_text(json.dumps(scores,indent=2))
r="""# 小米 15 V94 调度诊断版实测

2026-12-14，V92 USB 引导器临时启动 V94 sched，未刷分区。36 份快照通过 SHA-256 复核，20 个连续窗口均有两个核心组的调度记录。已停止采集，最后一条常规热点记录为 47.8°C。未发送关机或重启指令结束测试。Geekbench 5 进程号 306。未测 GPU。

| 用户确认的成绩 | V93 | V94 调度诊断版 | 相对变化 |
|---|---:|---:|---:|
| 单核 | 1816 | 1737 | −4.35% |
| 多核 | 6338 | 6154 | −2.90% |

每版仅有一次成绩，初始温度、测试间歇、环境和任务切换统计开销没有单独控制。保留 V93 为基线。21 个单核子分按原顺序存入 scores94.json。缺少相同版本的逐项对照和子测试起止时间，不能按分数高低推断特定子项目的损失。

## 数据与判断

窗口 1–5 为启动和等待。Geekbench 5 在第 6 窗口开启，排除启动应用的混合窗口，7–11 代表低并发负载，12–17 代表高并发负载，18–20 回落。按负载推定阶段，未取得应用内计时。繁忙指组内至少一个核在采样期间忙度达到 75%。受温控约束的比例按该组繁忙毫秒加权，要求热上限低于持续档、有效上限等于热上限且所选档位等于热上限。各类条件可重叠，比例不能直接等同于分数损失。

| 观察量 | 低并发 7–11 | 高并发 12–17 |
|---|---:|---:|
| 超大核组繁忙 | 24.243 秒 | 37.124 秒 |
| 超大核组繁忙且达到降低后的温控上限 | 12.388 秒（51.10%） | 32.238 秒（86.84%） |
| 性能核组繁忙且达到降低后的温控上限 | 0 / 0.395 秒 | 27.340 / 32.400 秒（84.38%） |
| 超大核组温度峰值 | 104.2°C | 105.8°C |
| 超大核组繁忙时选中 4.32 GHz 的比例 | 12.54% | 0.56% |
| 超大核组平均就绪等待 | 18.38 微秒 | 362.96 微秒 |
| 两组后台调度桶用量合计，按一个核折算 | 0.74% | 0.52% |
| 任一组繁忙期间 DDR 请求处于最高档的比例 | 92.22% | 38.05% |

单核阶段超大核繁忙时，87.08% 的时间已达到或超过无风扇分支的 82°C 最高档温度界限。窗口 7–8 的最高档选中率为 24.94%，9–11 降至 3.15%。单核窗口合计允许最高档 2.986 秒，所选最高档估计 3.041 秒。两者分别使用本次决策和进入决策前的档位，有采样边界误差。包含第 6 窗口后超大核温控命中比例仍有 44.91%。仅取高并发中间四窗 13–16，超大核和性能核比例仍为 84.95% 和 83.91%。高并发阶段有一次末端采样显示性能核组 2.2272 GHz，超大核组 1.9584 GHz，均处在热上限。这些频率为软件档位，未直接读出硬件时钟。

调频档 2、调度偏好 1 已实测。F:/dada-port85/idle85.c 中 hakios_pick_idle_cpu_w46 在计算突发期间，偏好 1 也能优先分配空闲超大核。低并发阶段计算突发占窗口总时长 96.5%。高并发时等待上升可能同时受到核心饱和和降频影响。计数覆盖全系统，无法把某次迁移、等待或后台开销归给特定进程。无证据表明强制改为偏好 2 就能恢复分数。

两阶段未观察到电池额外压低上限、调频请求未达或 DDR 写入失败。电池读数始终 35.0°C，无法验证传感器更新情况。DDR 请求随 CPU 档位变化，缺少物理带宽与缓存未命中数据。最值得先验证的是改善散热后能维持多久的高频。建议以同一版本、相近起始温度与相同设置作对照，保留真实风扇状态、热保护与动态调频。此次没有更改策略，也没有进行第二次跑分。

## 复核

原始数据和解析输出均在本目录。windows94.csv 按窗口排列，analysis94.json 包含快照哈希、去重记录及按组统计。F:/dada-port94/measure94.py 的分组参数为 6-11 7-11 7-8 9-11 12-17 13-16 12-16。原报告 report94.md 记录离线构建状态，本次仅验证调度诊断版 USB 路径。
"""
(d/'session-report.md').write_text(r,encoding='utf8')
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
mark='## 当前工作方式'.encode()
note=('- 2026-12-14 V94 调度诊断版 USB 临时启动实测见 '+(d/'session-report.md').as_posix()+'。Geekbench 5 单核 1737、多核 6154，21 个单核子分已存。36 份快照、20 个完整窗口，采集已停止。推定多核繁忙时超大核组 86.84%、性能核组 84.38% 位于降低后的温控上限，低并发超大核为 51.10%。调频档 2、调度偏好 1。分数下降原因未隔离，保留 V93 基线。未刷分区。').encode()
if note not in b:
 assert b.count(mark)==1
 backup=d/'memory-before-live94.md'
 if not backup.exists():backup.write_bytes(b)
 assert backup.read_bytes()==b
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 tmp=m.with_suffix('.live94.tmp')
 assert not tmp.exists()
 tmp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(tmp,m)
assert m.read_bytes().count(note)==1
print(d, 'verified',len(w),len(scores['single_items']), (d/'session-report.md').stat().st_size)
