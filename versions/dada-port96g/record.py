from pathlib import Path as P
import json,hashlib,re
from check96g import check
v=check()
d=P(P('current-session-g.txt').read_text().strip())
l=json.loads((d/'live96.json').read_bytes()); start=json.loads((d/'start.json').read_bytes())
assert len(l['log_sha256'])==9 and not l['errors'] and all(hashlib.sha256((d/k).read_bytes()).hexdigest()==h for k,h in l['log_sha256'].items())
assert start['kernel']==v['kernel'] and start['image']==v['payloads']['a']['sha256']
s=(d/max(l['log_sha256'])).read_bytes()
assert s.count(b'PAS_AUTH_AND_RESET rc=0 ans=0x0')==s.count(b'PAS_SHUTDOWN rc=0 ans=0x0')==2
assert s.count(b'D96g rx ms=')==s.count(b'status=1 bytes=0 version=0')==5
for k in [b'D96g handshake ipa=0 wait=10000 aop=1 out=1',b'shared RF/clock rails voted: 8/8',b'MPSS READY timeout',b'EFS LUN5 verify (shutdown): CLEAN (0 disk bytes modified) (rc=0)',b'state=m1_stopped']:assert k in s
v.update(device_tested=True,radio_enabled=False,mpss='SMP2P 435 not found, READY timeout, stopped',efs_verify_rc=0,session=d.name,slot='a')
P('status.json').write_text(json.dumps(v,indent=2))
P('report.md').write_text(f"""# 小米 15 V96g 基带实测

[前版](../dada-port96f/report.md) 在 IPA 已启动时等不到 READY。本版保持 8 秒启动延时和 10 秒握手窗口，关闭 IPA，改为按 ID 扫描整个共享内存分区，校验收发记录的长度、版本和端点。1146 个链接输入仅替换基带对象，两次链接一致。两槽镜像均已回拆。USB 临时启动 A 槽版本，未刷分区。

[9 份日志散列]({d.name}/live96.json) 已核验。供电和时钟请求 8/8，AOP 请求成功，主机端 428 已建立。两项固件认证成功。5 次采样均未找到 435，等待超时。两项 PAS 关闭成功，校准分区复核差异 0 字节。未验证 SIM、注册、通话或数据。

关闭 IPA 仍可复现问题。日志无法区分基带没有发布记录和共享内存目录不可读。下轮检查目录变化，并对照原机开发记录中的启动顺序及 MC0、SH0 请求。

[内存测试](rx.log) · [回归测试](test.log) · [写保护](guard.log) · [实测状态](status.json)
""")
print('PASS logs and shutdown')
