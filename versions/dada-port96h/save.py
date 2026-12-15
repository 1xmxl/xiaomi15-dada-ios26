from pathlib import Path as P
from check96h import check
import tarfile,json,hashlib,os
v=check()
h=lambda p:hashlib.sha256(P(p).read_bytes()).hexdigest()
files={}
for rev in 'fgh':
 d=P('../dada-port96'+rev)
 for part in ('build96'+rev+'.py','hakios_nx789j_modem.c','orig/hakios_nx789j_modem.c'):
  files['ios26-build/'+d.name+'/'+part]=d/part
arc=P('resume96h.tgz')
if not arc.exists():
 with tarfile.open(arc,'w:gz') as tf:
  for name,f in files.items():tf.add(f,name)
with tarfile.open(arc) as tf:
 assert set(tf.getnames())==set(files)
 for n,p in files.items():assert hashlib.sha256(tf.extractfile(n).read()).hexdigest()==h(p)
f=json.loads(P('../dada-port96f/status.json').read_bytes())
v.update(resume={'restore96c.tgz':f['base_sha256'],'resume96f.tgz':f['resume_sha256'],'resume96h.tgz':h(arc)},version='V96h',revision='V96g',tests=['test.log','guard.log','rx.log','board.log'],radio_enabled=False)
if not P('status.json').exists():P('status.json').write_text(json.dumps(v,indent=2))
r=P('report.md')
if not r.exists():r.write_text("""# 小米 15 V96h 基带启动对照

[上轮实测](../dada-port96g/report.md) 在未开启 IPA 的情况下仍找不到握手记录。保留该诊断配置，本版不测试蜂窝数据。

- 依据原机 redwood_adsp.c 的 mpss_thread_body 路径，启动等待从 8 秒恢复到 50 秒，DSM 分配提前到总线和电源请求之前。基带首次启动时 MC0、SH0 各使用原机 0x1000 请求值，交接或失败时由 MODEM 客户端释放。CPU、GPU、显示及温控保持原样。
- 主机侧握手记录发布后，分别在认证前后和退出等待时读取目录大小、条目数和空闲空间。mask 由低到高对应 428、435、421、478、479、480。记录存在不能证明消息有效。D96g 的状态 1 至 5 分别对应查找失败、长度异常、签名或版本异常、端点异常、计数异常。
- 保留 10 秒就绪等待、就绪后 60 秒上限和零重试。只通过 USB 临时引导，保留系统原有 var 写入，校准区仅在内存中处理。

## 离线验证

原始工具链复现 V96g 内核和旧基带对象。1146 个输入仅替换一个基带对象，双链接一致，两槽均已回拆。[电源请求与释放测试](board.log) 覆盖 2048 种组合。另见 [共享内存测试](rx.log)、[回归测试](test.log)、[分区保护](guard.log)。

## 恢复

依次在 /mnt 展开 restore96c.tgz、resume96f.tgz、resume96h.tgz。按 f、g、h 顺序，在各自的 /mnt/ios26-build/dada-port96* 目录运行同版本 build96*.py。最新包包含 V96f 修正后的构建脚本。产物和恢复包摘要见 [状态文件](status.json)。启动前遵循项目记忆中的 iOS 26 底层开发准则。
""")
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes();mark='## 当前工作方式'.encode();assert b.count(mark)==1
note='- 2026-12-14 V96g 已实测，关闭 IPA 后也未读到握手项 435，校准区复核通过。V96h 已按小米 15 启动顺序调整并双链接、回拆。见 F:/dada-port96h/report.md 和 status.json，按 restore96c、resume96f、resume96h 顺序恢复。'.encode()
if note not in b:
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 tmp=m.with_suffix('.check96h.tmp');assert not tmp.exists()
 P('before-check96h.md').write_bytes(b);tmp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b;os.replace(tmp,m)
print('PASS resume',len(files),h(arc))

