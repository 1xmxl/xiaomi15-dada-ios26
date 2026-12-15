from pathlib import Path as P
import json,os,hashlib,re,tarfile
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
v=P('../dada-port96b')
d=P((v/'current-session.txt').read_text().strip())
read=lambda p:json.loads(p.read_bytes())
live=read(d/'live96.json')
for n,value in live['log_sha256'].items():assert h(d/n)==value
log=(d/max(live['log_sha256'])).read_bytes().decode('utf8','replace')
assert 'D96 EFS metadata-only check rc=22' in log and 'D96a secondary GPT unavailable or mismatched' in log
assert 'D96 GPT modemst1' not in log
assert read(d/'scores.json')['image']==read(v/'verified96.json')['sha256']==h(v/'internal/port96-internal-unreleased.bin')
assert P('windows96c.log').read_text().count('PASS')>=5
q=dict(score=read(d/'scores.json'),benchmark_log_captured=False,boot_snapshots=len(live['log_sha256']),xpc_missing=sorted(set(re.findall(r'failed lookup: name = (com.apple.commcenter[\w.]+)',log))),gpt_rc=22,version='V96c',kernel_built=False,radio_enabled=False,device_tested=False)
P('status.json').write_text(json.dumps(q,indent=2))
with tarfile.open('input96c.tar.gz','w:gz') as tf:
 for f in sorted(P('.').iterdir()):
  if f.is_dir() and f.name in ['include','newinc','orig'] or f.suffix in ['.py','.inc','.cpp','.c','.sh'] or f.name in ['samples','sizes.json']:
   tf.add(f)
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
s=m.read_bytes()
line='## 当前工作方式'.encode()
note='- 2026-12-14 V96b 实机已临时启动。用户报 Geekbench 5 CPU 1837 / 6839，已保存到 F:/dada-port96b/logs-v96-usb-20261214-185619-457853/scores.json。用户取消采集跑分日志，仅有启动期日志。SCMI 两组 16 档映射顺序正确。Fastboot 实测 modemst1/2 和 fsg 各 8 MiB，fsc 1 MiB。主 GPT 校验通过，备份检查 rc=22，未启动基带、未刷写。F:/dada-port96c/report.md 记录修订，Windows 模拟测试通过，尚未编译 XNU 或上机。保留 V96b 性能代码。用户暂时关停虚拟机，请勿擅自启动或操作手机。'.encode()
if note not in s:
 assert s.count(line)==1
 b=P('memory-before96c.md')
 if not b.exists():b.write_bytes(s)
 assert b.read_bytes()==s
 nl=b'\r\n' if b'\r\n' in s[:256] else b'\n'
 tmp=m.with_suffix('.tmp96c')
 assert not tmp.exists()
 tmp.write_bytes(s.replace(line,line+nl+nl+note,1))
 assert m.read_bytes()==s
 os.replace(tmp,m)
print(q)

