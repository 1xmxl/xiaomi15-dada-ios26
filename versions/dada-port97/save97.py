from pathlib import Path as P
import hashlib,json,tarfile,difflib
from check97 import check
v=check()
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert 'PASS 1141' in P('check97.log').read_text() and P('test.log').read_text().count('PASS Xiaomi MCA')==2
files=['build97.py','test97.py','test_cpu.py','samples','policy96.inc','daily97.inc','verified97.json','report.md','build.log','test.log','radio-test.log','guard.log','check97.log','radio97.filelist','radio97.json','v53-board.json']
for f in P('orig').iterdir():
 new=P(f.name)
 assert new.read_text()==(P('changed')/f.name).read_text()
 patch=P(f.name+'.patch')
 patch.write_text(''.join(difflib.unified_diff(f.read_text().splitlines(True),new.read_text().splitlines(True),'a/'+f.name,'b/'+f.name)))
 files.extend([str(new),str(f),str(patch)])
out=P('resume97.tgz')
with tarfile.open(out,'w:gz') as t:
 for n in files:t.add(n,arcname='ios26-build/dada-port97/'+P(n).as_posix())
with tarfile.open(out) as t:
 for n in files:assert t.extractfile('ios26-build/dada-port97/'+P(n).as_posix()).read()==P(n).read_bytes()
v.update(complete=False,offline_checks_passed=True,radio_running=False,registration_verified=False,peak_verified=False,power_verified=False,resume_sha256=h(out))
P('status.json').write_text(json.dumps(v,indent=2))
j=P('../dada-port96j/report.md')
if '599 ms' not in j.read_text():
 with j.open('a') as f:f.write('''
## 2026-12-15 临时启动结果

共 24 份日志，无 USB 错误。MPSS 在 599 ms 就绪，发现 55 个服务，IPA 与 DPM 可用。三轮模式 5，卡槽 1 检测到 USIM，主应用未分配，网络注册为 0，收发均为 0。基础服务 11 次打开，控制、通道均为 0。预启动根目录存在，固件目录返回 2。60 秒窗口结束，三项认证对应三项正常关闭，DSM 归还，EFS LUN5 复核修改 0 字节。后续见 [V97](../dada-port97/report.md)。
''')
k=P('../dada-port96k/report.md')
if not k.exists():k.write_text('''# V96k 离线对照

保留 V96j 内核与参数。在临时预启动卷补入该机 23G90 恢复包中的 27 个原版 Mav25 文件，保留 847 个原节点，新增 7 个目录，合计 881 个节点。核对 A/B 解包内容，未上机。实际基带仍使用本机小米固件。后续 [V97](../dada-port97/report.md) 的 bridge 配置复用此启动盘。
''')
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
if b'F:/dada-port97/report.md' not in b:
 key='## 当前工作方式'.encode()
 assert b.count(key)==1
 line='\n\n- 2026-12-15 V96j 真机 MPSS 599 ms，持续低功耗、主应用未分配，未注册，控制与转发均为 0，EFS 复核正常。V96k 补临时预启动目录。V97 离线双链接和五份回拆通过，见 F:/dada-port97/report.md、status.json。已对照 GitHub 红魔、K90 和 Pixel，缩短轻载加速、降低空闲轮询、修正 MCA 原温度、对齐 V53AP 设备树和客户端类，分开独立注册与桥接。仅离线，均未确认功耗、峰值、注册或数据。两组基带仍限时 60 秒。用户要求先完成离线迭代，不催促接机。上轮 CPU 1837/6839，未采到跑分过程。'
 if b'\r\n' in b:line=line.replace('\n','\r\n')
 m.write_bytes(b.replace(key,key+line.encode(),1))
print('PASS archive round-trip, input sources, status, memory',len(files),h(out))
