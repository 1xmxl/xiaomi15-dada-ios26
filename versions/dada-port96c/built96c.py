from pathlib import Path as P
import json,os,hashlib
j=lambda p:json.loads(P(p).read_bytes())
h=lambda p:hashlib.sha256(P(p).read_bytes()).hexdigest()
v=j('verified96.json')
assert v['sha256']==h('internal/port96-internal-unreleased.bin') and v['kernel']==h('perf96-kernel')
assert (P('relink.log').read_text().strip().split()[-1]==j('../dada-port93/verified93.json')['kernel'])
def entries(f):
 m=j(f+'perf96.json')
 return [(P(n).name,m[n]) for n in P(f+'perf96.filelist').read_text().splitlines()]
old,new=entries('../dada-port96b/'),entries('')
assert len(new)==len(old)==1146
delta=[]
for (a,x),(b,y) in zip(old,new):
 assert a==b
 if x!=y:delta.append(a)
assert sorted(delta)==['port85-hakios_bb_efs.o','redwood_ufs.o']
assert v['ramdisk']==j('../dada-port96b/verified96.json')['ramdisk']
assert 'PASS source digests' in P('audit96.log').read_text()
assert P('integration.log').read_text().count('PASS')==3
p=P('status.json')
if not P('offline-status.json').exists():P('offline-status.json').write_bytes(p.read_bytes())
status=dict(version='V96c',kernel_built=True,radio_enabled=False,device_tested=False,payload=v['sha256'],kernel=v['kernel'],changed_vs_96b=delta,prior_v96b=j('offline-status.json'))
for key in ['version','kernel_built','device_tested']:status['prior_v96b'].pop(key,None)
p.write_text(json.dumps(status,indent=2))
r=P('report.md')
if not P('offline-report.md').exists():P('offline-report.md').write_bytes(r.read_bytes())
s=P('offline-report.md').read_text()
s=s[:s.index('可临时启动')]+'''V96c 已完成 XNU 编译、两次链接、USB 镜像打包和回拆核验，尚未上机。启动时仅做基带分区表只读检查。保留 V96b 已测版本。

## 构建核验

恢复构建环境后，V93 原内核重新链接的散列与存档吻合。对照 V96b，1146 个链接输入中仅基带分区表解析和 UFS 设备信息两个对象变化，CPU、GPU、显示和启动盘保持原样。[镜像审计](audit96.log) 和 [Linux 模拟测试](integration.log) 均已通过。载荷 SHA-256 为 '''+v['sha256']+'''。

'''+s[s.index('## 真机记录'):]
s=s[:s.index('原有 Linux XNU 环境可用后')] + s[s.index('临时启动验证仍只检查元数据'):]
r.write_text(s)
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
mark='## 当前工作方式'.encode()
note=('- 2026-12-14 V96c 已完成 Linux 内核构建、模拟测试和镜像回拆。见 F:/dada-port96c/report.md。相对 V96b 的 1146 个对象仅基带存储和 UFS 变化，CPU 保持不变。启动参数仅检查分区表，未开启 MPSS。实机状态见 F:/dada-port96c/status.json。重启构建环境后可用本轮恢复的依赖包 deps96c.tar.gz 和 recover.tar。').encode()
if note not in b:
 assert b.count(mark)==1
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 tmp=m.with_suffix('.build96c.tmp')
 assert not tmp.exists()
 P('before-build96c.md').write_bytes(b)
 tmp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(tmp,m)
print('PASS',delta,v['sha256'])
