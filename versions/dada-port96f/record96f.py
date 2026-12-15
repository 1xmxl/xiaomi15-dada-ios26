from pathlib import Path as P
import os,json,hashlib
h=lambda f:hashlib.sha256(P(f).read_bytes()).hexdigest()
load=lambda f:json.loads(P(f).read_bytes())
d=P(P('current-session-f.txt').read_text().strip())
a=load(d/'start.json');v=load('verified96f.json');l=load(d/'live96.json')
assert 'current-slot: a' in (d/'slot.txt').read_text() and v['kernel']==a['kernel']==h('radio96f-kernel')
p=v['payloads']['a'];assert a['image']==p['sha256']==h(P('internal')/p['file'])
assert len(l['log_sha256'])==12 and all(h(d/k)==b for k,b in l['log_sha256'].items())
s=(d/max(l['log_sha256'])).read_bytes()
assert s.count(b'PAS_AUTH_AND_RESET rc=0 ans=0x0')==3 and s.count(b'PAS_SHUTDOWN rc=0 ans=0x0')==3
for key in [b'D96f bridge services=23/23 published=1',b'MPSS READY timeout',b'EFS LUN5 verify (shutdown): CLEAN (0 disk bytes modified) (rc=0)',b'state=m1_stopped',b'halt=0/9']:assert key in s,key
st=load('status.json')
st.update(kernel_linked=True,image_ready=True,device_tested=True,radio_enabled=False,slot='a',kernel=a['kernel'],image=a['image'],session=d.name,usb_errors=len(l['errors']),mpss='READY timeout / stopped',efs_verify_rc=0,sim_tested=False)
P('status.json').write_text(json.dumps(st,indent=2)+'\n')
r=P('report.md')
r.write_text(r.read_text().split('本机两套')[0]+f"""原工具链复现 V96e 后重编三个目标，其余 1143 个保持一致。两次链接结果相同，A/B 镜像均通过回拆。另见 [构建日志](build.log) 和 [分区保护测试](guard.log)。

## 小米 15 实测

2026-12-14 由 USB 临时启动 A 槽对应镜像，未刷分区。系统仍有正常的 var 写入。已核对 [12 份日志散列]({d.name}/live96.json) 和启动镜像，另有 {len(l['errors'])} 次 USB 读取失败。最后一份日志含关闭结果。

- 23 项桥接服务已发布，蜂窝 CommCenter 进程运行。44 段固件可读，IPA、modem_dtb、modem 三项 PAS 认证成功。
- 等待 MPSS READY 10 秒超时，未进入 60 秒运行窗口，未自动重试。未验证 SIM、注册、通话或数据。没有给出崩溃原因。IPA 现场有 SMMU FSR 0x400，关停前通道 halt 0/9，因果尚未证实。
- 三项 PAS 关闭成功，DSM1/2 均已归还，关停后 LUN5 校准区复核差异为 0 字节。

## 构建恢复

按顺序恢复 restore96c.tgz 和 resume96f.tgz，再覆盖本目录修正过的 build96f.py。运行脚本复现内核。散列见 [状态文件](status.json)。
""")
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
line=next(z for z in b.splitlines() if z.startswith('- 2026-12-14 V96f '.encode()))
note='- 2026-12-14 V96f 已双链接、回拆及 USB 临时启动。蜂窝 CommCenter 已运行，三项认证通过，MPSS READY 超时，已关闭，校准区复核通过，SIM 和入网未验证。详见 F:/dada-port96f/report.md。'.encode()
if line!=note:
 tmp=m.with_suffix('.check96f.tmp');assert not tmp.exists()
 P('before-check96f.md').write_bytes(b)
 tmp.write_bytes(b.replace(line,note,1));assert m.read_bytes()==b;os.replace(tmp,m)
print('PASS')
