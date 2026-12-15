from pathlib import Path as P
import hashlib,json,tarfile,subprocess as sp,os
h=lambda f:hashlib.sha256(P(f).read_bytes()).hexdigest()
e=P('../dada-port96d')
c=P('../dada-port96c')
data=json.loads((e/'radio96e.json').read_bytes())
paths=(e/'radio96e.filelist').read_text().splitlines()
win=P('base.filelist').read_text().splitlines()
assert len(paths)==len(win)==1146
assert all(h(f)==data[k] for f,k in zip(win,paths))
nm='C:/Program Files/LLVM/bin/llvm-nm.exe'
def syms(p,opt):
 return {i.split()[-1] for i in sp.check_output([nm,opt,str(p)],text=True).splitlines() if i.strip()}
new_syms=set();defs=set();pending={}
for f in ['hakios_nx789j_modem.o','HakiosBaseband.cpo','hakios_dada_wifi.o']:
 new_syms |= syms(f,'-u')-syms(P('control')/f,'-u')
 defs |= syms(f,'-g')-syms(f,'-u')
 assert not any('ufs_write' in u or 'ufs_erase' in u for u in syms(f,'-u'))
 pending[f]=h(f)
assert new_syms=={'_d96f_wifi_ceiling_mb','_d96f_wifi_waiting','_loader_log_line'}
assert new_syms <= defs | syms(e/'radio96e-kernel','-g')
assert h(e/'radio96e-kernel')=='d73aeb5fb8b985044a40e3acefed833b663e0822b24a5791bf3e7d0859f591cd'
assert P('test.log').read_text().count('PASS')==6
archive='resume96f.tgz'
root='ios26-build/dada-port96f/'
with tarfile.open(archive,'w:gz') as tar:
 for x,y in zip(win,paths):
  if any('/'+a+'/' in y for a in ['dada-port96c','dada-port96d']):tar.add(x,y.removeprefix('/mnt/'))
 for f in [*P('orig').iterdir(),*P('.').glob('*.c'),*P('.').glob('*.cpp'),P('build96f.py'),P('test.py'),P('test.log'),P('adapt.py')]:
  tar.add(f,root+f.as_posix())
 for n in ['radio96e.json','radio96e.filelist']:tar.add(e/n,root+n)
 tar.add(c/'newinc',root+'newinc')
with tarfile.open(archive) as tar:
 for f in tar:
  if f.isfile() and '/mnt/'+f.name in data:assert hashlib.sha256(tar.extractfile(f).read()).hexdigest()==data['/mnt/'+f.name]
assert not any(P('internal').iterdir())
status=dict(version='V96f',baseline='V96e',objects_verified=1146,windows_cross_compile=pending,tests='test.log',kernel_linked=False,image_ready=False,device_tested=False,radio_enabled=False,resume_sha256=h(archive),base_sha256=h(c/'restore96c.tgz'))
P('status.json').write_text(json.dumps(status,indent=2))
P('report.md').write_text('''# 小米 15 基带移植 V96f

## 实测基线

[V96e 日志核验](../dada-port96d/report.md) 确认 44 个固件段读取成功，未启动基带。非蜂窝 CommCenter 已运行，蜂窝配置被 launchd 拒绝，返回 138。四类查找错误中仍出现 carrierspace.xpc。

## 当前修改

- 实机日志显示低地址内存共 128 MiB，Wi-Fi 原本映射从 0xc8058000 开始的约 124 MiB。与基带同时启用时，这个范围覆盖基带要分配的尾部。V96f 在常驻基带模式下把 Wi-Fi 映射结束地址限制在 0xcdc54000，基带共享区从 0xcdc58000 开始。两种 Wi-Fi 分配路径共用边界。未启用基带时继续使用原大小。实际并发负载下的容量和稳定性待测。
- 基带启动过程中，Wi-Fi 等待首次硬件就绪或启动失败，最长等待 150 秒，仍未结束就跳过此次 Wi-Fi 连接。常驻模式在硬件操作前重新检查分区、固件和 EFS 内存副本。继续保留硬件签名认证、冷启动检查和校准分区写保护。
- 基带桥检查 23 项服务的创建结果和设备树节点可见性。失败时停止启动。设备树节点仅用于决定是否加载蜂窝配置，实际就绪仍需底层服务连续稳定。CPU、GPU 和显示代码未改。

## 验证范围

Windows 上核对了上一版 1146 个链接输入的散列。Clang 23 编译了三份 arm64e 目标文件，新增外部符号有对应定义。离线测试覆盖 6432 组内存划分、256 组启动组合、服务掉线、校准数据内存写入及回滚和 5000 轮消息转发。详见 [测试日志](test.log)。

本机两套 Windows 链接器均不支持 XNU 所用的 -kernel 参数。未生成或启动 V96f 镜像。Windows 目标文件仅用于交叉编译检查。

## 构建恢复

保留原版 restore96c.tgz 及本目录 resume96f.tgz，散列见 [状态文件](status.json)。恢复原构建环境后，将两份包按顺序展开到 /mnt 的对应构建目录。在 /mnt/ios26-build/dada-port96f 运行 build96f.py。脚本先复现 V96e 的内核和三个原始对象，再替换三个对象并重复链接。该脚本尚未在原工具链上执行。实机仍须验证固件认证、桥接、蜂窝服务、SIM 和网络注册。
''',encoding='utf8')
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes();mark='## 当前工作方式'.encode()
note='- 2026-12-14 V96f 在 Windows 修订基带与 Wi-Fi 低地址内存冲突、启动顺序及桥接失败处理，3 个 arm64e 单元交叉编译和离线测试通过。未链接、未打包、未上机。F:/dada-port96f/report.md 记录恢复方法。下一步按顺序使用 restore96c.tgz 和 resume96f.tgz，保留已实测的 V96e。'.encode()
if note not in b:
 assert b.count(mark)==1
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 tmp=m.with_suffix('.session96f.tmp');assert not tmp.exists()
 P('before-session96f.md').write_bytes(b)
 tmp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(tmp,m)
print('PASS',h(archive),new_syms)

