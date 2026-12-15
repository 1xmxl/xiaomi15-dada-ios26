from pathlib import Path as P
import json,sys
sys.path.insert(0,'../dada-port97c')
from save_progress import save,sha
from check97f import check
w=P.cwd()
v=check()
assert not P('current-session-97f.txt').exists()
assert P('changed/HakiosBaseband.cpp').read_bytes().replace(b'\r\n',b'\n')==P('HakiosBaseband.cpp').read_bytes().replace(b'\r\n',b'\n')
assert sha(P('internal/bridge.apfs'))==v['payloads']['bridge-a']['ramdisk']
for test in ['test97f','test97e','test_control','test_qmux','layout','test_reopen','review','ram']:
 assert P(test+'.log').read_text().startswith('PASS')
save(w,'97f',[])
state=json.loads(P('status.json').read_bytes())
assert state['resume_sha256']==sha(P('resume97f.tgz')) and not state['complete'] and not state['device_tested']
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
r=m.read_bytes()
nl=b'\r\n' if b'\r\n' in r[:250] else b'\n'
k='## 当前工作方式'.encode()+nl
note='- 2026-12-15 V97f 见 F:/dada-port97f/report.md。红米 K90 §9.22 的缺文件现象与 V97d 一致。已确认 V97d/e 缺 apticket.der，V97f 临时桥接盘补引导器模拟参数的未签名 IM4M，补齐 SAHARA 4096 字节分段交换。双链接、5 份回拆和 K90 逐字节协议对照通过。未上机，不能确认现场错误码、系统接受、接管或联网。下次集中验收关注早于服务就绪的 QMUX 请求，维持 60 秒限时、EFS 保护，不催促接机，不跑峰值。'.encode()
assert k in r
if note not in r:m.write_bytes(r.replace(k,k+nl+note+nl,1))
assert note in m.read_bytes()
print(state['version'],state['kernel'],state['complete'])

