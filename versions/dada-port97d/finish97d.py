from pathlib import Path as P
import sys,json,re
from audit97d import verify,w
sys.path.insert(0,'../dada-port97c')
from compare_bridge import compare
from save_progress import save
f=P((w/'current-session-97d.txt').read_text().strip())
a=verify(w,'97d',f)
n=compare(w,'97d',f,verify)
assert a['logs']==24 and not a['usb_errors'] and a['shutdown_verified'] and not n['two_way'] and not n['qmux_client']
assert n['link_ok'] and n['process_running'] and a['ready_ms']==[600] and n['phases']==list(range(5))
assert len(a['sahara'])==5
for i,line in enumerate(a['sahara']):
 assert line==f'D97d sahara phase={i} opened=3 opens=16 owner=0 hello=16 retries=0 reads=0 pops=0 writes=0 in=0 out=16 queued=1 dropped=0 last=0'
assert all(x['mode']['op']==5 and x['net']['reg']==0 and x['sim']['primary']==-1 for x in a['rounds'].values())
assert not n['registered']
n.update(folder=f.name,**{k:a[k] for k in 'logs usb_errors shutdown_verified ready_ms registered_rounds sahara'.split()})
compare_all=json.loads(P('../dada-port97c/comparison.json').read_bytes())
compare_all['V97d']=n
P('comparison.json').write_text(json.dumps(compare_all,indent=2))
p=P('report.md')
s=p.read_text(encoding='utf-8').replace('V97d 尚未上机。是否发生重开及能否接管仍需现场证据。','现场结果见下。')
if '## 真机结果' not in s:
 p.write_text(s+'''
## 真机结果

2026-12-15，已获准临时启动桥接 A 槽，24 份日志已逐份校验，USB 错误为零。MPSS 600 ms 就绪，目录可见，CommCenter 已启动。SAHARA 已打开 16 次，发起 16 次 HELLO 排队，重发分支触发 0 次、读取 0 次、出队 0 次、写入 0 次。5 次快照均相同，第一次取样早于硬件启动。排除了本次握手因重新打开时未准备 HELLO 而失败的猜测。当前日志未记录异步启动完成情况和用户态准备阶段返回值，不能断定两者中的哪一项失败。

三次观察均为低功耗模式 5，检测到第一槽有卡，主应用未分配，与 V97c 的主应用就绪情况不同。55 个服务，控制请求、QMUX 客户端和收发均为零。未注册。诊断到时正常关停，EFS LUN5 复核零字节改写。未刷机、未跑分。见 [核验](bridge.log)、[三版对照](comparison.json)。
''',encoding='utf-8')
save(w,'97d',[n])
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
raw=m.read_bytes()
nl=b'\r\n' if b'\r\n' in raw[:250] else b'\n'
key='## 当前工作方式'.encode()+nl
assert key in raw
note='- 2026-12-15 V97d 临时桥接已上机，见 F:/dada-port97d/report.md。24 份快照，SAHARA 打开 16 次，入队 16 次，读取、重发、QMUX 全为零。三轮低功耗，主应用未分配，未注册。基带已关停，EFS 复核零改写。用户要求先修复，不因单项诊断再要求接机，暂不跑峰值。'.encode()
if note not in raw:m.write_bytes(raw.replace(key,key+nl+note+nl,1))

