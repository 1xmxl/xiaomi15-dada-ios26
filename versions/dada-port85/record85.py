from pathlib import Path as P
import json,zipfile,hashlib,difflib,shutil
z=P.cwd()
w=z.parent/'dada-port84'
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
shutil.copy2(m,z/'memory-before85.md')
a=json.loads((z/'audit85.json').read_bytes())
a['images'].update(json.loads((z/'auditperf85.json').read_bytes())['images'])
a['device_tested']=False
a['V84_device_record']='F:/dada-port84/device84.json'
a['translation_tests']={'passed':2741,'failed':4,'ignored':18}
a['upstream']='2399474bf91ca7bde0b535b628e609440dfd3cf6'
a['cutout']='4a5f424a4d3edb10c6353fea6fae5c4ff6ba6769'
for name,v in a['images'].items():
 assert hashlib.sha256((z/'internal'/name).read_bytes()).hexdigest()==v['sha256']
(z/'verified85.json').write_text(json.dumps(a,indent=2))
with (z/'g39-dada.diff').open('w',encoding='utf8') as d:
 for root in ['gpu-bridge/frontend','gpu-rt/crates']:
  for p in (z/root).rglob('*'):
   if p.suffix not in ('.rs','.tsv'):continue
   rel=p.relative_to(z);old=P('F:/dada-v76-work')/rel
   if old.is_file() and old.read_bytes()!=p.read_bytes():
    d.writelines(difflib.unified_diff(old.read_text().splitlines(True),p.read_text().splitlines(True),'a/'+rel.as_posix(),'b/'+rel.as_posix()))
report="""# 小米 15 V84 实机与 V85 离线移植

V84 显示版临时启动，未刷分区。用户确认图标完整、闪屏大幅改善但偶发、下拉控制中心及子菜单仍卡、静态黑色胶囊偏下。29 份日志在 F:/dada-port84/logs-v84-20261213-213359-502343。到第 2401 帧的送屏代码累计均值 V76 / V80 / V83 / V84 分别为 147 / 127 / 14360 / 158 微秒。V84 到 8401 帧为 143 微秒，另有面板等待 5630 微秒和流水线等待 692 微秒。不同启动的负载与代码均有差异。屏幕亮度 6 次回读与写入一致。旧帧标记可能也包含静态重显，不能按次数推算可见闪屏。内核停止并收到启动器重启确认，之后用户选择关机离线。

## V85 内部构建

四份镜像均已回读 844 个节点，见 verified85.json。没有上机、跑分或发布。V84 保持原样。

- display 继承 V84 显示和图标路径。沿用红魔 t117、W51、G23/25/26/27。移植 W50 的 CCIDX 缓存几何读取部分，以及 G39 的计算统一性、缓冲地址处理及有条件的 64 线程宽度。没有合入红魔进程外缓存预热，现有插件缺少对应 worker 导出。
- control 使用 V76 的 Turnip，便于区分驱动与上层变化。运行库同 V85，不能用作原版 V76。
- perf 在蜂窝依赖内核上接入红魔 CPU 调度、动态调频和计算突发策略，选择 profile 2。保留小米设备识别，手机无红魔风扇。缺失的 18 个可选接口走上游的空指针分支，涉及风扇、GPU 休眠、PSCI 统计等。与显示版还有 ADSP、输入和存储依赖差异。上机前需核对电池遥测及温控。没有打开基带。不能认定能达到红魔分数。
- cell 只配置 mpss_probe=1 只读检查。未启动驻留基带、注册 SIM 或接通数据会话。红魔现成通信服务修改针对 23G90，本机不能直接使用。未操作手机基带存储。
- V84 实测一次切帧等待超时，旧路径无条件释放旧表面。移回本项目 V74 已有延迟释放逻辑，保留旧帧直至确认切换。控制中心的帧间隔还需实测。静态胶囊依据小米 15 公开设备配置把下沿对齐到 140 像素，376×110 从 (415,42) 移至 (415,30)。这是预留区域推算，尚未确认物理孔中心或展开效果。

## 离线证据

运行库签名及 300 个导出检查通过。转译器 2741 通过、4 失败、18 忽略。4 个失败名在旧版测试中也存在，含链接、光追及黄金哈希，未排除新输出差异。Windows 不支持完整 Unix 桥接测试，独立线程宽度策略通过。W52 主机测试、10 万次随机检查、基带 M1/M2 主机测试及边界检查通过。无法替代实机。原始 G39 适配差异见 g39-dada.diff，性能版构建保留 donor.c、idle85.c、perf85.py 和 weak.log。编译工作区依赖 F:/dada-v77-work/recovery77.tar.gz 与 F:/dada-port84，构建前需读项目记忆开头的底层开发准则。
"""
(z/'report85.md').write_text(report,encoding='utf8')
with zipfile.ZipFile(z/'evidence85.zip','w',zipfile.ZIP_DEFLATED) as f:
 for g in ['*.patch','*.diff','*85.py','*85.ps1','*85.log','*.tgz','*85.json','w52.log','m1.log','m2.log','config.xml','dimens.xml','report85.md','runtime-id.txt','mask85.c','g39_test.*','idle85.c']:
  for p in z.glob(g):
   if p.suffix!='.exe' and p.name not in f.namelist():f.write(p,p.name)
 for name in ['device84.json','code84.log','mask84.log','build84.py','v76-to-v84.diff']:f.write(w/name,'v84/'+name)
with zipfile.ZipFile(z/'evidence85.zip') as f:assert f.testzip() is None
s=m.read_text(encoding='utf8')
k='## 当前工作方式'
assert k in s
note='- 2026-12-13 最新状态见 F:/dada-port85/report85.md、verified85.json、evidence85.zip。V84 显示版已临时启动，图标完整、闪屏明显改善仍偶发、控制中心卡顿、黑胶囊偏下，日志在 F:/dada-port84，保留回退。V85 仅离线，4 版均未上机。红魔 G39 和 W50 缓存部分、性能版 profile 2、V74 延迟释放、胶囊上移 12 像素。蜂窝版只配置只读探测，不能联网。只做已有方案移植，不自行开新优化方向。用户决定关机离线，无新授权不要重新启动手机。'
m.write_text(s.replace(k,k+'\n\n'+note,1),encoding='utf8')
print((z/'evidence85.zip').stat().st_size,(z/'g39-dada.diff').stat().st_size)
