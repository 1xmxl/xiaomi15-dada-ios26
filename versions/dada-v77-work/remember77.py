from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

mem=w.parent/'download-edge/ios-dada/PROJECT_MEMORY.md'
src=mem.read_bytes()
bak=w/'memory-before77.md'
if not bak.exists():bak.write_bytes(src)
content=src.decode('utf-8')
nl='\r\n' if '\r\n' in content else '\n'
key='## 当前工作方式'+nl+nl
assert content.count(key)==1
note='''- 2026-12-13 用户再次明确要求，尽量在本地彻底排查所有可用源码和机器码，按证据充分迭代后再联系他集中上机。无充分整机收益依据不发测试包，不要求用户为局部改动反复跑分。继续沿用正常调频和温控。项目文件、日志、缓存、临时文件和归档不写 C 盘。区分自动扫描、逐项审阅、模型验证、实机证据，不能把扫描文件数量说成人工读完或已无优化空间。
- 2026-12-13 v77b 仅供内部离线研究，未交付、未上机。F:/dada-v77-work/verified.json 对应 internal/v77b-internal-unreleased.bin，SHA256 e9e05ccf21a9852184eee13d75d7223868ce21a7fa1880861a04e449be068f5d。内核 6f5639df2f7c90f50246b9597c930558b3a96cc80bd5c5435fd06dc1b31e9424，Metal 8fba008b298c38dce84fcc9846d14f25e6e323688c763f547826c7aa12bbbaeb，运行库 49ce52ac896a7a20322a5366d6616978，缓存版本 2305。已核对断电后文件哈希。使用 link77.ps1，旧 link.ps1 仍链接 v76 运行库。禁止把早期内部样品或 loop-experiment 的循环策略当成最终版本。CPU 选核与计时、跨队列缓冲复用和显示提交、DAG 常量特化、链接名和光线查询校验有改动。GB6 Metal、上滑闪回、同条件性能均待确认。
- v76 已测。GB5 单核 1854、多核 6015、Metal 12314，GB6 单核 2488、多核 7132、Metal 在 28 个函数与 14 个脚本后 SIGSEGV。用户反馈应用内上滑仍闪回桌面。旧日志 34 份在 F:/dada-v76-work/logs-v76-20261212-235815-103843，汇总 F:/dada-v76-out/v76-on-device.json。v76 和 v75 内核文件字节相同，v76 的转译器改动不改变 CPU 调度策略。不要声称已测出频率、硬件限速原因或达到原生百分比。
'''
if '2026-12-13 用户再次明确要求' not in content:
 oldtext='- 2026-12-12 v76 七核 USB 仅离线验证，尚未上机。'
 assert content.count(oldtext)==1
 content=content.replace(key,key+note.replace('\n',nl)+nl,1).replace(oldtext,'- 2026-12-12 v76 七核 USB 交付记录（已上机，结果见上）。',1)
 data=content.encode('utf-8')
 temp=mem.with_name('PROJECT_MEMORY.v77b.tmp')
 assert not temp.exists()
 with temp.open('xb') as t:
  t.write(data);t.flush();os.fsync(t.fileno())
 assert mem.read_bytes()==src
 os.replace(temp,mem)
 assert mem.read_bytes()==data
print('recorded',mem,mem.stat().st_size)
