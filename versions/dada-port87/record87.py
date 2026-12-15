from pathlib import Path as P
import json,zipfile,hashlib,shutil
v=json.loads(P('verified87.json').read_bytes())
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert not any(v[k] for k in ['device_tested','complete','release_ready'])
assert v['sha256']==h(P('internal/port87-internal-unreleased.bin'))
assert v['kernel']==h(P('gpu87-kernel'))
assert v['changes']['/lib/RedwoodMetal.bundle/RedwoodMetal']==h(P('RedwoodMetal.dada'))
assert v['changes']['/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib']==h(P('libvulkan_freedreno.dylib'))
assert v['changes']['/bin/redwood-metal-primer']==h(P('redwood-metal-primer'))
assert '47/47' in P('bb-offline87.log').read_text() and P('w46.log').read_text().count('ALL PASSED')==2
assert not json.loads(P('abi87.json').read_bytes())['missing']
assert 'sha256:'+h(P('donor.zip'))==next(x for x in json.loads(P('releases.json').read_bytes())[0]['assets'] if x['name']=='v76-boot-images.zip')['digest']
md=f'''# V87 离线移植记录

**未完成，未上机，不安排测试。** 用户要求全部约定项目完成移植、同一镜像核验后再集中验收。V86 的 47 份实机快照仅作为旧基线。V87 只有内部产物，SHA-256 为 {v['sha256']}。

## 本轮已核对

- [红魔 v76 发布包](https://github.com/GIT-LINCC/nx789j-hakios-ios26/releases/tag/v76) 的 v76-boot-images.zip 与发布清单 SHA-256 一致，归档为 donor.zip。仅取图形组件。发布记录标示 RedwoodMetal_gpu53 和 Turnip gpu32。GPU32 的内部库名也匹配。原包未写入设备。保留原小米图形进程清单并添加预热进程，使用同包提供的预热程序，配置 272 条本机库路径。采用红魔动态帧缓冲与自动调优参数，去掉四个当前内核不读取的旧参数。
- 红魔插件的 IOKit 依赖含 Versions/A，本地系统卷枚举到平级 IOKit 路径。调整依赖后重新签名，核验 4174 页和 __text 相同。驱动 4227 页，预热程序 14 页。插件保留设备类、元类和预热入口三个导出。对其余 62 个单架构 Mach-O 核对符号表及常量字符串，无对已缺失导出的直接引用。系统动态加载、运行时查找、预热执行及图标回归尚不能从离线检查确认。
- 复用小米 15 的显示、亮度、遮罩和传感器路径。红魔调度器的 W46 迁移逻辑接入本地调度点，PSCI 电源状态接口接回 9 项，保留小米 psci_idle=1 和温控。W46 上游主机测试经 Clang、GCC 两套检查通过，未覆盖设备实际调度。没有移植红魔实体风扇。UFS 专用空闲、相机状态和动态刷新唤醒等可选接口仍有差异。新内核链接 1146 项，整包回读 847 节点。
- 红魔和 V86 对未更新图层的等待预算一致。V86 有提交序号不变的帧，也可能是重复显示静态图层，缺少与偶闪时刻相对应的证据。红魔图形栈替换后的控制中心和闪屏表现未知，不宣称修复。
- 基带驱动及入口有链接引用。红魔蜂窝日志验证器的 47 组离线样例符合预期，不能证明蜂窝功能。本地 23G90 有 CommCenter 可执行文件，未枚举到单独的同名 LaunchDaemon，单凭这一点不能判断系统是否另有服务配置。V86 实机有 XPC 查找失败。缺少保持系统正常激活流程的可用服务接入和本机基带运行证据，未启用常驻基带、数据会话或基带存储写入。没有开启仅属于红魔设备的模拟启动参数。
- 未接触手机。仍需解决蜂窝服务、查清显示回退与调度差异，保留动态频率和温控，不承诺复现红魔分数。不要把此包发给用户试用。
'''
P('report87.md').write_text(md,encoding='utf8')
with zipfile.ZipFile('evidence87.zip','w',zipfile.ZIP_DEFLATED) as z:
 for mask in ['*.py','*.patch','*.log','*.json','report87.md','psci_smp.c','psci_smp.h','gpu.filelist']:
  for p in P('.').glob(mask):z.write(p)
with zipfile.ZipFile('evidence87.zip') as z:assert z.testzip() is None
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
s=m.read_text(encoding='utf8');header='## 当前工作方式'
assert header in s
if 'dada-port87/report87.md' not in s:
 shutil.copy2(m,'memory-before87.md')
 note='- F:/dada-port87/report87.md 为最新离线进度。V87 未完成，不安排测试。红魔 v76 发布包的 Metal、GPU32、预热和 9 项 PSCI 接口已整合，调度和硬件仍有差异，蜂窝服务未接通，显示和控制中心改善尚无证据。用户要求全部移植完成再联系集中验收。'
 m.write_text(s.replace(header,header+'\n\n'+note,1),encoding='utf8')
print('verified',v['sha256'],h(P('evidence87.zip')))
