from pathlib import Path as P
from check97g import check,w
import json,sys,hashlib,re
sys.path.insert(0,'../dada-port97c')
from save_progress import save,sha
assert not (w/'current-session-97g.txt').exists()
v=check()
b=w.parent/'dada-port97f'
f=json.loads((b/'status.json').read_bytes())
assert f['device_tested'] and f['sessions'][0]['shutdown_verified'] and sha(b/'resume97f.tgz')==f['resume_sha256']
for k,p in v['payloads'].items():
 old=f['payloads'][k]
 assert re.sub(r'epoch=\d+','',old['cmd'])==re.sub(r'epoch=\d+','',p['cmd']) and old['ramdisk']==p['ramdisk']
for n,num in [('build',1),('check97g.py',6),('test97g',2),('test97f',2),('test97e',2),('test_control',1),('test_qmux',1),('test_reopen',2),('layout',3),('review',2),('replay',3)]:
 s=(w/(n+'.log')).read_text()
 assert s.count('PASS')>=num and not 'FAIL' in s,n
save(w,'97g',[])
m=P('../download-edge/ios-dada/PROJECT_MEMORY.md')
raw=m.read_bytes()
nl=b'\r\n' if b'\r\n' in raw[:250] else b'\n'
key='## 当前工作方式'.encode()+nl
assert key in raw
note='- 2026-12-15 V97g 见 F:/dada-port97g/report.md。只延后桥接 QMUX 两通道匹配到物理服务稳定，保留 V97f 握手。双链接、五份回拆、模拟时序和协议测试通过。尚未上机。等待真实 CommCenter 的匹配与收发证据，未确认蜂窝可用。按用户要求暂不跑峰值，不重复催测，未获新许可不重启手机。'
if note.encode() not in raw:m.write_bytes(raw.replace(key,key+nl+note.encode()+nl,1))
print('PASS identical boot settings and ramdisks, V97f live and V97g offline progress saved')
