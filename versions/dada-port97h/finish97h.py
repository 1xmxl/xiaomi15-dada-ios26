from pathlib import Path as P
from check97h import check,w
import json,sys,hashlib,re
sys.path.insert(0,'../dada-port97c')
from save_progress import save,sha
assert not (w/'current-session-97h.txt').exists()
v=check()
b=w.parent/'dada-port97g'
f=json.loads((b/'status.json').read_bytes())
assert f['device_tested'] and f['sessions'][0]['shutdown_verified'] and sha(b/'resume97g.tgz')==f['resume_sha256']
for k,p in v['payloads'].items():
 old=f['payloads'][k]
 assert re.sub(r'epoch=\d+','',old['cmd'])==re.sub(r'epoch=\d+','',p['cmd']) and old['ramdisk']==p['ramdisk']
for n,num in [('build',1),('check97h.py',6),('test97h',1),('test97g',2),('test97f',2),('test97e',2),('test_control',1),('test_qmux',1),('test_reopen',2),('layout',3),('review',3),('replay',3)]:
 s=(w/(n+'.log')).read_text()
 assert s.count('PASS')>=num and not 'FAIL' in s,n
save(w,'97h',[])
m=P('../download-edge/ios-dada/PROJECT_MEMORY.md')
raw=m.read_bytes()
nl=b'\r\n' if b'\r\n' in raw[:250] else b'\n'
key='## 当前工作方式'.encode()+nl
assert key in raw
note='- 2026-12-15 V97h 见 F:/dada-port97h/report.md。V97g 首次与真实基带收发后仍未入网，在线后约 1.1 秒复位。参照 K90 临时限制换卡，保留附着设置并处理共存及选网扩展，已双链接、五份回拆和双通道离线测试。尚未上机。保留 60 秒诊断，不跑峰值，不重复催测。'
if note.encode() not in raw:m.write_bytes(raw.replace(key,key+nl+note.encode()+nl,1))
print('PASS identical boot settings and ramdisks, V97g live and V97h offline progress saved')

