from pathlib import Path as P
import hashlib,json,shutil
d=P(P('current-session.txt').read_text().strip())
obs=json.loads((d/'observed86.json').read_bytes())
assert len(obs['logs'])==len(list(d.glob('*.log')))==47
for f,h in obs['logs'].items():assert hashlib.sha256((d/f).read_bytes()).hexdigest()==h
assert obs['GB5_single']==1616 and obs['GB5_multi']==5206
summary=f"""# V86 GPU 临时启动实测
2026-12-13，{d.name} 共 47 份日志已校验。采集已停止，未执行重启或刷分区。仅 gpu 版已启动，其他 V86 仍为离线产物。verified86.json 保留离线打包时的状态。实机证据见本目录 observed86.json，分数来自用户读数，采样时间为首次出现的快照，不能用于精确划分各子测试。
Geekbench 5 GPU 12980，随后 CPU 单核 1616、多核 5206。V80 记录为 11874、1888、6184，两次起始温度和负载未对齐。用户反馈控制中心仍卡、闪屏频率降低但仍有、没有基带，其他没啥问题。启动参数未开启蜂窝。遮罩日志 415,30。未检出已设定的崩溃和切帧超时事件，不能排除可见闪屏。
GPU 测试期间繁忙窗口中上限依次见 1100、607、660、443、389 MHz。CPU 测试中芯片热点达 101.1°C，2 个集群上限为 7/6 档，对应 1785.6/2438.4 MHz，符合跨域保护策略。最后一次热点为 51.3°C。红魔参考 2071/7375 使用主动风扇和 7 核，其约 19905 为项目报告最高分，RedwoodMetal_gpu53、Turnip gpu32 与独立预热没有在本次镜像中完整复现。V86 的设备识别为 dada，非红魔温控和频率恢复分支仍在工作。没有测出各项对分差的独立贡献。继续优先核对红魔图形库差异，保留小米温控保护。
"""
(d/'session-report.md').write_text(summary,encoding='utf8')
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
s=m.read_text(encoding='utf8')
key='## 当前工作方式'
assert key in s
if d.name not in s:
 shutil.copy2(m,'memory-before-live86.md')
 m.write_text(s.replace(key,key+'\n\n- 2026-12-13 实机更新见 '+d.as_posix()+'/session-report.md。V86 gpu 临时启动，GB5 GPU 12980，接着 CPU 1616/5206，芯片热点 101.1°C 触发限频。控制中心仍卡，偶闪减少，无基带。保留温控，优先核对红魔图形库实际版本。47 份快照采集结束，未重启手机。',1),encoding='utf8')
for a,b,c in [(12980,11874,19905),(1616,1888,2071),(5206,6184,7375)]:print(a,round((a/b-1)*100,1),round((a/c-1)*100,1))
