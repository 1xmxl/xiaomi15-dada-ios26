from pathlib import Path as P
import os,hashlib,tarfile,json
from check96j import check
v=check()
i=P('../dada-port96i')
prev=json.loads((i/'status.json').read_bytes())
assert prev['clean'] and prev['completed_window'] and prev['logs']==24
assert all(sum(w in line for line in prev['observations'])==3 for w in ['op=5','reg=0 cs=2 ps=2 rat=0','slots=2 card0=1 usim0=1 primary=-1','hw=1 ipa=1 dpm=1 bridge=1 tx=0 rx=0'])
r=i/'report.md'
if '## 实机结果' not in r.read_text():
 with r.open('a') as f:f.write(f"""
## 实机结果

安卓报告两个 SIM 均已加载，飞行模式关闭。电池读数从 40.9°C 降到 39.9°C 后，通过 USB 临时启动 A 槽对应镜像。[24 份日志核验]({prev['session']}/audit_i.json) 通过。三项固件认证成功，590 ms 收到 READY，数据硬件和 DPM 就绪，系统桥接在 +2010 ms 报告就绪。

5、20、50 秒三轮查询的 9 个请求均有回复。均报告两个卡槽，卡槽 0 有卡，USIM 应用处于检测到的阶段，未读出主应用。没有单独采集卡槽 1 的有卡状态。工作模式为 5，未在线，网络未注册，分组域未附着。桥接转发计数为 0，不能据此推断本地控制接口完全没有访问。未测试语音、短信或数据流量。

60 秒后结束。基带关闭轮询 8 次，854 ms 后成功。三项固件均已关闭，DSM 归还，校准分区复核差异 0 字节，未刷分区。
""")
arc=P('resume96j.tgz')
items=['build96j.py','orig/hakios_nx789j_modem.c','orig/HakiosBaseband.cpp','hakios_nx789j_modem.c','HakiosBaseband.cpp','adapt96j.py']
if not arc.exists():
 with tarfile.open(arc,'w:gz') as f:
  for item in items:f.add(item,'ios26-build/dada-port96j/'+item)
with tarfile.open(arc) as f:
 for item in items:assert f.extractfile('ios26-build/dada-port96j/'+item).read()==P(item).read_bytes()
v.update(version="V96j",revision='V96i',resume={**prev['resume'],arc.name:hashlib.sha256(arc.read_bytes()).hexdigest()},tests=prev['tests'],radio_enabled=False)
if not P('status.json').exists():P('status.json').write_text(json.dumps(v,indent=2))
if not P('report.md').exists():P('report.md').write_text("""# 小米 15 V96j 蜂窝桥接诊断

[上一版实测](../dada-port96i/report.md) 已确认数据硬件就绪、第一槽有卡，三轮均未注册，系统蜂窝服务到基带的转发计数为零。

红米项目本地批次记录中出现过类似问题。已在 23G90 原版恢复包中找到 Mav25 固件包，本机系统卷和启动盘离线清单没有相应目录。运行时目录和系统服务是否要求该目录仍待实测。未安装苹果固件，保留小米原生基带。未修改系统信任、SIM 配置或蜂窝注册策略。

V96j 沿用 V96i 运行参数。只读检查当前引导器所对应的预启动目录，返回 0 表示目录存在，2 表示找不到路径，-1 表示父目录检查失败而跳过。新增 5 个阶段的本地控制接口、通道、复位和 QMUX 计数，区分没有客户端、仅本地处理和转发失败。保留 60 秒测试和校准数据内存副本，零自动重启。

原始工具链复现 V96i 内核及两个原始对象。替换基带和桥接对象，另 1144 个输入一致，双链接和 A/B 镜像回拆通过。恢复时在 /mnt 按顺序解开 restore96c、resume96f、resume96h、resume96i、resume96j，然后依次执行 f、g、h、i、j 的构建脚本。[状态和散列](status.json)。
""")
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md');b=m.read_bytes()
old=next(k for k in b.splitlines() if k.startswith('- 2026-12-14 V96i '.encode()))
note='- 2026-12-14 V96i 实测 590 ms 握手，IPA/DPM 就绪，第一槽有卡。三轮工作模式 5、网络未注册、系统桥接转发 0。已关停，校准区无变化。V96j 增加预启动固件目录和本地接口检查，双链接与回拆通过。见 F:/dada-port96j/report.md 和 status.json。'.encode()
if old!=note:
 tmp=m.with_suffix('.save96j.tmp');assert not tmp.exists()
 P('before-save96j.md').write_bytes(b);tmp.write_bytes(b.replace(old,note,1));assert m.read_bytes()==b;os.replace(tmp,m)
print('PASS reports, resume and project memory')
