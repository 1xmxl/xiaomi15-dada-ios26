from pathlib import Path as P
from check97i import check,w
import json,sys,hashlib,re
sys.path.insert(0,'../dada-port97c')
from save_progress import save,sha
assert not (w/'current-session-97i.txt').exists()
v=check()
b=w.parent/'dada-port97h'
f=json.loads((b/'status.json').read_bytes())
assert f['device_tested'] and f['sessions'][0]['shutdown_verified'] and sha(b/'resume97h.tgz')==f['resume_sha256']
for k,p in v['payloads'].items():
 old=f['payloads'][k]
 if k.startswith('bridge-'):old=dict(old,cmd=old['cmd'].replace(' dadagpu_mhz=1100','').replace(' bb=1 ',' bb=1 bb_uim_prov=1 '))
 assert re.sub(r'epoch=\d+','',old['cmd'])==re.sub(r'epoch=\d+','',p['cmd']) and old['ramdisk']==p['ramdisk']
for n,num in [('build',1),('check97i.py',6),('abi',3),('test_map',1),('test97i',2),('test97h',1),('test97g',2),('test97f',2),('test97e',2),('test_control',1),('test_qmux',1),('test_reopen',2),('layout',3),('review',4),('replay',3)]:
 s=(w/(n+'.log')).read_text()
 assert s.count('PASS')>=num and not 'FAIL' in s,n
save(w,'97i',[])
m=P('../download-edge/ios-dada/PROJECT_MEMORY.md')
raw=m.read_bytes()
nl=b'\r\n' if b'\r\n' in raw[:250] else b'\n'
key='## 当前工作方式'.encode()+nl
assert key in raw
note='- 2026-12-15 V97i 见 F:/dada-port97i/report.md。已按 23G90 主副卡字段修复，显式第一槽主卡请求触发有条件单次预配。双链接、5 份回拆与异常路径测试通过，未上机。V97h 未入网，V97i 仍待确认，不重复催测。'
if note.encode() not in raw:m.write_bytes(raw.replace(key,key+nl+note.encode()+nl,1))
print('PASS verified boot settings and ramdisks, V97h live and V97i offline progress saved')


