from pathlib import Path as P
import json,os
a=P('audit.py');s=a.read_text().replace("shutdown=s.count('PAS_SHUTDOWN rc=0 ans=0x0')","shutdown=len(re.findall(r'mpss-l2:\\s+(?:modem|modem_dtb) \\(PAS 0x(?:4|26)\\): PAS_SHUTDOWN(?: final)? rc=0 ans=0x0\\b',s))")
s=s.replace("  status=j(path/'status.json')",'''  assert 'bounded run complete (60 s' in s and 'SSCTL graceful shutdown: ACK' in s
  assert 'modem (PAS 0x4): PAS_SHUTDOWN final rc=0 ans=0x0' in s and 'modem_dtb (PAS 0x26): PAS_SHUTDOWN rc=0 ans=0x0' in s
  out.update(ipa=False,sim_verified=False,network_verified=False,uptime_window=60)
  status=j(path/'status.json')''') if 'out.update(ipa=' not in s else s
a.write_text(s)
from audit import audit
v=audit(P.cwd(),'h')
assert v['bridge'] and v['ready_ms']==['593']
p=P('report.md')
if '## 实机结果' not in p.read_text():
 with p.open('a') as f:f.write(f"""
## 实机结果

USB 临时引导 A 槽对应镜像，[{v['logs']} 份日志校验]({v['session']}/audit.json) 通过。593 ms 收到 435，状态 0x6，目录 3 项增至 7 项，握手及交接成功。桥接报告 +1898 ms 就绪，DMS、NAS、UIM、WDS、WDA 均已发现。尚无 SIM 识别和网络注册结论。数据通道按计划关闭。

运行满 60 秒收到关停确认。基带首次关闭返回忙，9 次轮询后在 948 ms 结束，最终两项 PAS 均成功。已修正核验脚本对延迟完成日志的识别。DSM 已归还，LUN5 校准区复核差异 0 字节。启动顺序、延时和带宽请求同时调整，无法单独归因。
""")
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md');b=m.read_bytes()
line=next(z for z in b.splitlines() if z.startswith('- 2026-12-14 V96g '.encode()))
note='- 2026-12-14 V96g 未收到握手项，V96h 首次实机收到 READY 和 HANDOVER（593 ms），桥接就绪。60 秒测试关闭并复核校准区无变化。未确认 SIM 和注册，IPA 关闭。详见 F:/dada-port96h/report.md，按 restore96c、resume96f、resume96h 顺序恢复。'.encode()
tmp=m.with_suffix('.result96h.tmp');assert not tmp.exists()
P('before-result96h.md').write_bytes(b);tmp.write_bytes(b.replace(line,note,1));assert b==m.read_bytes();os.replace(tmp,m)
