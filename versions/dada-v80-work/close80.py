from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v80-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'
import hashlib,zipfile,shutil
def sha(x):return hashlib.sha256(x.read_bytes()).hexdigest()
a=json.loads((w/'audit80.json').read_text())
assert a['internal_only'] and a['phone_validated']==False
assert a['image']==sha(w/'internal/v80-internal-unreleased.bin') and a['kernel']==sha(w/'dada-v80-kernel')
for n in ['audit80.json','v80-review.md']:shutil.copy2(w/n,out/n)
assert (out/'v80-review.md').stat().st_size>5000
main='''audit80.json audit80.py v80-review.md verified.json pack80.py pack80.log kernel80.py inputs80.json
MiniIOMobileFramebuffer.cpp.diff RedwoodGPU.cpp.diff hakios_cpu_idle.c.diff
build.log guard80.py guard80.log regress79.py regress79.log test80.py test80.log chain80.py chain80.log chain80-inputs.txt
asm80.py gpuemu80.py gpuemu80.log gpuemu80.json reply80.py reply80.json
dada-v79-kernel.nm dada-v80-kernel.nm dada-v79-kernel.gpu.asm dada-v80-kernel.gpu.asm
dada-v79-kernel.hint.asm dada-v80-kernel.hint.asm emu80.py emu80.log dispatch80.json
emu-recheck80.py emu-recheck80.log inherited-recheck80.py inherited-recheck80.log time-recheck80.py time-recheck80.log
mem-results.json copyio.json decode80.py decode80.log decoded80.json recovery80.sha256
logcheck79.py windows79.py windows80.py windows80.json display-windows79.json gpu-windows79.json close80.py'''.split()
exp='''wait-candidate80.diff active80.py active80.sh active80.log relink-turnip.py buildturn80.sh
turncheck80.py turncheck80.log turncheck80.json cross80.py cross80.log cross80.json turnip-wait.asm turnip-dispatch.asm
wait-actual.asm wait-before.asm wait-after.asm rejected-irq.txt'''.split()
z=out/'v80-evidence.zip'
pairs=[(w/f,f) for f in main]+[(w/f,'experiment/'+f) for f in exp]
with zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED) as t:
 for f,n in pairs:
  assert f.stat().st_size and not re.search(r'\.(bin|dylib|cpo|o)$',n)
  assert (b'PRIVATE '+b'KEY-----') not in f.read_bytes()
  t.write(f,n)
with zipfile.ZipFile(z) as t:
 assert not t.testzip() and len(t.namelist())==len(pairs)
 for f,n in pairs:assert t.read(n)==f.read_bytes()
cs=out/'SHA256SUMS.txt'
cs.write_text(''.join(sha(f)+'  '+f.name+'\n' for f in [z,out/'audit80.json',out/'v80-review.md']))
for line in cs.read_text().splitlines():
 h,n=line.split('  ');assert h==sha(out/n)
print('confirmed',len(pairs),'entries',sha(z))
mp=w.parent/'download-edge/ios-dada/PROJECT_MEMORY.md'
oldbytes=mp.read_bytes()
anchor='- 2026-12-13 v79 '.encode()
line='''- 2026-12-13 v80 已离线构建、回读和核对，未上机、未发包。见 F:/dada-v80-out/v80-review.md、audit80.json、v80-evidence.zip。工作区 F:/dada-v80-work，内部镜像只用 internal 下 08576566453dd93f，prev-80 是旧候选。内核 75cbd41c659227de，仍为 v79 Metal 和 v76 上机 Turnip，保留正常调频、核心配置和温控。调度器选择不变，默认亮屏样例指令数减少 18.61%。0x47 使用与 Turnip 一致的 uptime，可用 gpu_fence_uptime=0 恢复连续时钟。模拟有时钟偏移时能纠正误超时，旧上机记录未证实偏移。32 字节等待入口和超时计数减负，扩展长度有额外开销。v80 fence 区分短长和重试。只有下一帧已完成且标记未变才因队列替换跳过当前帧。Metal 拼接复测含模拟返回，GB6 系统编译、回闪、分数仍需实机。只做自动反汇编和重点路径分析。恢复从各版本 F 盘工作区的 recovery77/78/79/80.tar.gz。重要：ir3-v78 Mesa 快照的 tu_knl_darwin_redwood.h 不匹配上机驱动。F:/dada-v80-work/active70.h 来自与 v76 Turnip 哈希完全一致的 v70 构建目录，上机版已经有 submit_index，废弃 transport80-candidate。用户态 wait-candidate80 仅实验，完整旧 Mesa 与同步改动未全部还原，未替换镜像驱动。后续先读本文件底层开发准则。
'''
if '- 2026-12-13 v80 '.encode() not in oldbytes:
 assert oldbytes.count(anchor)==1
 before=w/'memory-before.md'
 if not before.exists():before.write_bytes(oldbytes)
 assert before.read_bytes()==oldbytes
 replacement=line.replace('\n','\r\n' if b'\r\n' in oldbytes else '\n').encode()
 new=oldbytes.replace(anchor,replacement+anchor)
 assert mp.read_bytes()==oldbytes
 tmp=w/'tmp/memory-v80.tmp';tmp.write_bytes(new)
 os.replace(tmp,mp);assert mp.read_bytes()==new
print('project notes confirmed')