from pathlib import Path as P
import os,hashlib,tarfile,json
from check96i import check
v=check()
base=json.loads(P('../dada-port96h/status.json').read_bytes())
assert base['clean'] and base['ready_ms']==['593'] and base['shutdown']==2
arc=P('resume96i.tgz')
items=['build96i.py','orig/hakios_nx789j_modem.c','hakios_nx789j_modem.c','probe.inc','poll.inc','probe_test.py','adapt96i.py']
if not arc.exists():
 with tarfile.open(arc,'w:gz') as f:
  for i in items:f.add(i,'ios26-build/dada-port96i/'+i)
with tarfile.open(arc) as f:
 for i in items:assert f.extractfile('ios26-build/dada-port96i/'+i).read()==P(i).read_bytes()
v.update(version="V96i",revision='V96h',resume={**base['resume'],arc.name:hashlib.sha256(arc.read_bytes()).hexdigest()},tests=['board.log','probe.log','guard.log','test.log','rx.log'],radio_enabled=False)
if not P('status.json').exists():P('status.json').write_text(json.dumps(v,indent=2))
if not P('report.md').exists():P('report.md').write_text("""# 小米 15 V96i 蜂窝检查

[上轮实测](../dada-port96h/report.md) 确认了基带启动和核心服务发现。V96h 关闭了 IPA，且蜂窝桥接启用后，原来的后台查询会让出控制权给 CommCenter。服务出现不等于 SIM 已识别。

本版保留 V96h 的启动顺序、50 秒延时和冷启动带宽请求，重新启用 IPA。系统桥接仍要求核心服务、EFS、IPA 和 DPM 全部就绪。测试在服务循环运行 60 秒后关闭，不自动重启基带。仅临时引导，不刷分区，保留系统日常 var 写入。

在服务循环第 5、20、50 秒用独立端口查询工作模式、SIM 和注册状态。每轮只发三种查询，按来源和事务号匹配应答，单独统计系统桥接收发量。不主动切换在线模式、不输入 PIN、不更改 SIM 配置、不发起测试流量。主卡应用和卡槽 0 单独记录。

[模拟查询测试](probe.log) 的卡和网络状态均为构造数据。另见 [电源请求测试](board.log)、[共享内存测试](rx.log)、[回归测试](test.log) 和 [写保护测试](guard.log)。原工具链复现 V96h，再替换一个基带对象，1145 个输入保持不变，两次链接一致，A/B 均通过回拆。

恢复顺序为 restore96c、resume96f、resume96h、resume96i，在 /mnt 依次展开，再依次执行 f、g、h、i 各自目录下的构建脚本。摘要及实测标志见 [状态文件](status.json)。
""")
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
note='- 2026-12-14 V96i 在 V96h 基础上恢复 IPA，加入工作模式、SIM 与网络注册只读诊断及桥接计数。已双链接并回拆，实测状态见 F:/dada-port96i/status.json，构建恢复方法见 report.md。'.encode()
b=m.read_bytes();mark='## 当前工作方式'.encode()
if note not in b:
 assert b.count(mark)==1
 tmp=m.with_suffix('.save96i.tmp');assert not tmp.exists()
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 P('before-save96i.md').write_bytes(b)
 tmp.write_bytes(b.replace(mark,mark+nl+nl+note,1));assert b==m.read_bytes();os.replace(tmp,m)
print('PASS archive and state')
