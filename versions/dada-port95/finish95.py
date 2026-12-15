from pathlib import Path as P
import csv,os,json,hashlib
d=P(P('current-session.txt').read_text().strip())
assert d.name=='logs-v95-usb-20261214-160329-866774'
def read(f):return json.loads((d/f).read_bytes())
def sha(f):return hashlib.sha256(P(f).read_bytes()).hexdigest()
l=read('live95.json')
a=read('start.json')
signals=read('signals95.json')
assert (d/'stop').exists() and not l['errors'] and len(l['log_sha256'])==34 and all(sha(d/k)==v for k,v in l['log_sha256'].items())
assert a['image']==sha(a['payload'])==json.loads(P('verified95.json').read_bytes())['sha256']
assert a['kernel']==sha('perf95-kernel') and a['loader']==sha('internal/dada92-usb.img')
assert 'Successfully spawned Geekbench 5' in signals and 'profile 2, therm' in signals
rows=list(csv.DictReader((d/'cpu-windows95.csv').open()))
assert len(rows)==18 and all(x['seconds']=='10' for x in rows)
assert all(int(x['c4_count'])<int(y['c4_count']) for x,y in zip(rows,rows[1:]))
parallel=rows[10:16]
assert all(min(int(x['c'+str(i)]) for i in range(7))>=35 for x in parallel)
pins=[i for i,x in enumerate(parallel,11) if int(x['perf_thermal_cap'])<15 and int(x['prime_thermal_cap'])<13 and all(x[k+'_level']==x[k+'_thermal_cap'] for k in ('prime','perf'))]
assert pins==[11,12,14,15]
assert max(float(x['hottest_c']) for x in parallel)==105.4
scores=dict(source='user-confirmed',benchmark='Geekbench 5 CPU',single=1780,multi=6224,device_tested=True,baseline='V93',parallel_endpoints_at_both_reduced_caps=pins,session_image=a['image'])
tab=[]
for name,s,m in [('V93',1816,6338),('V94 调度诊断版',1737,6154),('红魔 Wave 53',2071,7375)]:
 tab.append(f'| {name} | {s} | {m} | {1780/s-1:+.2%} | {6224/m-1:+.2%} |')
(d/'scores95.json').write_text(json.dumps(scores,indent=2),encoding='utf8')
r=f"""# 小米 15 V95 CPU 实测

2026-12-14，Geekbench 5 单核 **1780**，多核 **6224**，分数由用户核对。V95 本次两项均低于 V93，保留 V93 作为性能基线。没有更换默认版本。未测 GPU。

| 对照 | 单核 | 多核 | V95 单核变化 | V95 多核变化 |
|---|---:|---:|---:|---:|
{chr(10).join(tab)}

红魔参考使用主动风扇。V94 包含调度诊断。各版本只有一次结果，起始温度和散热条件未完全对齐，不能将分差归因于单一改动。V95 的局部指令减少尚未体现为超过 V93 的跑分收益。

## 运行证据

- USB 临时启动，未刷分区。Android 重启前电池温度为 34.9°C。启动记录显示 7 核在线，掩码 0x7f，调频配置 2。桌面与 Geekbench 5 进程启动均有记录。应用启动前最后一次芯片热点为 45.9°C，结束后降至 48.6°C。
- 第 5 至 10 个窗口包括应用启动及低并发阶段。第 7 个窗口末超大核组软件选档为 15 档，对应 4.32 GHz。源码 hakios_dada_cpu.c 第 5209 行附近有短时加速逻辑，第 5624 行附近打印普通上限和当前选档，日志里的 15/13 可以由此解释。实际时钟及驻留时长未知。
- 第 11 至 16 个窗口内每个核心平均忙碌度均超过 35%，据此推定为多核阶段。6 个窗口末有 4 次两组都达到已降低的温控上限。第 15 个窗口 7 核平均忙碌度分别为 74%、74%、74%、73%、72%、78%、77%，两组选档仅 2.400 和 1.9584 GHz。最高采样热点为 105.4°C。V93 多核阶段也曾出现相同的两组低档位。热限制值得关注，无法用 4 次采样推算受限时间或损失分数。
- 启动时性能核组请求 11 档，回读 8 档。超大核组请求 8 档，回读无效标为 −1。两次都是启动时读数，无法证明跑分期间固件持续拒绝升频。要区分实际时钟与同频执行效率，需要把运行时有效周期和完成的工作量对应起来。
- 34 份滚动快照按 SHA-256 复核，按 PSCI c4 计数去重得到 18 个 10 秒窗口。时间列为主机首次看到该记录的快照。阶段边界按负载估计，窗口内忙碌度为均值，档位和温度为窗口末读数。日志采集已停止，未在测试后重启。

## 文件

载荷 SHA-256 为 {a['image']}。离线构建状态见上级目录 report95.md。实测记录见本目录 start.json、live95.json、signals95.json、cpu-windows95.csv、scores95.json。可在上级目录运行 measure95.py 和 finish95.py 复核本次记录。
"""
(d/'session-report.md').write_text(r,encoding='utf8')
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
mark='## 当前工作方式'.encode()
note=('- 2026-12-14 V95 USB 临时启动实测见 '+(d/'session-report.md').as_posix()+'。Geekbench 5 单核 1780、多核 6224，均高于 V94，均低于 V93 的 1816 / 6338，保留 V93 基线。7 核在线，配置 2。34 份快照、18 个窗口。推定多核阶段 6 个窗口末有 4 次两组达到降低后的热上限，采样热点最高 105.4°C。未独立测量物理时钟，不能据此分摊丢分。未测 GPU，未刷分区，已停止采集。').encode()
if note not in b:
 assert b.count(mark)==1
 backup=d/'memory-before-live95.md'
 if not backup.exists():backup.write_bytes(b)
 assert backup.read_bytes()==b
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 tmp=m.with_suffix('.live95.tmp')
 assert not tmp.exists()
 tmp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(tmp,m)
assert m.read_bytes().count(note)==1 and read('scores95.json')==scores and (d/'session-report.md').read_text(encoding='utf8')==r
print(d,'verified',len(rows),pins,*tab,sep='\n')
