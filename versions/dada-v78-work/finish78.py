from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

import hashlib,zipfile,shutil
dest=w.parent/'dada-v78-out';dest.mkdir(exist_ok=True)
a=json.loads((w/'audit78.json').read_text())
assert a['verified_in_archive']==1140 and not a['phone_validated'] and not a['experimental_ir3_in_image']
files='''v78-review.md audit78.json audit78.py audit.log recovery78.sha256 link.filelist inputs78.json decoded78.json decode78.py decode.log
kernel78.py memory78.py emu78.py time78.py cache78.py run78.py test78.py bufferTests78.py buffer78.cpp present78.cpp interrupt78.cpp
time.log build.log cache.log inherited.log extra.log buffer.log mem.log mem-results.json windows78.py gpu-windows.json
LibraryIndex78.hpp Specialize77.hpp DAG75.hpp emuReply78.py checkReply78.cpp lookup78.cpp testSpec77.cpp spec78.log lookup78.log replies.log checkReply78.log
gated78.py trial78.py trialLive78.py probes78.py analyzeIR78.py narrow78.py matrix78.py checkIR78.py results.log gated-results.json ir-results.json
trial.log gated.log live.log full.log narrow-matrix.log matrix.log'''.split()
files+=sorted(p.name for p in w.glob('*.diff'))+sorted(p.name for p in w.glob('*.tsv'))
manifest={}
h=lambda data:hashlib.sha256(data).hexdigest()
with zipfile.ZipFile(dest/'v78-offline.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=8) as z:
 for n in files:
  data=(w/n).read_bytes()
  assert not any(x in data.lower() for x in [b'private key',b'password=',b'known_hosts',b'sshopts',b'192.168.',b'c:\\users\\']),n
  prefix='ir3-experiments-only/' if n.startswith(('candidate-','ir-','cmp-','timing-')) else ''
  z.writestr(prefix+n,data);manifest[prefix+n]=h(data)
 z.writestr('SHA256SUMS.txt',''.join(f'{k}  {f}\n' for f,k in sorted(manifest.items())))
with zipfile.ZipFile(dest/'v78-offline.zip') as z:
 assert z.testzip() is None and len(z.namelist())==len(manifest)+1
 for n,d in manifest.items():assert h(z.read(n))==d
for n in ['audit78.json','v78-review.md']:shutil.copy2(w/n,dest/n)
dfile=dest/'SHA256SUMS.txt'
dfile.write_text(''.join(f'{h(p.read_bytes())}  {p.name}\n' for p in sorted(dest.iterdir()) if p!=dfile))
print(len(manifest),'items verified', (dest/'v78-offline.zip').stat().st_size)
mem=w.parent/'download-edge/ios-dada/PROJECT_MEMORY.md'
old_bytes=mem.read_bytes()
bak=w/'memory-before.md'
if not bak.exists():bak.write_bytes(old_bytes)
s=old_bytes.decode('utf8')
item='- 2026-12-13 v78 内部离线迭代'
if item not in s:
 marker='- 2026-12-13 断电恢复完成。'
 assert s.count(marker)==1
 note=item+'''完成一轮，未交付、未上机。F:/dada-v78-out/v78-review.md 与 audit78.json 为结果，工作区 F:/dada-v78-work，当前镜像仅存 internal，勿当发布包。沿用 v76 上机对照、v77b 的 Metal Rust 和原 Turnip。v78 在 v77b 上改 bcopy、bzero、hakios_dada_gpu、RedwoodGPU、MiniIOMobileFramebuffer 及 Metal 前端。已核对 1140 项归档哈希、844 项解包目录、34559 组内存对比、150000 次缓冲池操作、504 个 ARM64 打包回包。GPU 队列满且持续超时仍会保留资源，显示提交后改变仅计数。GB6 Metal 与闪屏未获实机确认。恢复先用 v77-work 的 recovery77.tar.gz，再用 v78-work 的 recovery78.tar.gz，ir3-recovery78.tar.gz 仅实验编译器。v76 中含 GB5 的 11 个窗口，进程 348 GPU 跨度 37.162 秒，所有进程提交缓冲遍历和刷缓存仅 2.491 毫秒。IR3 对照 1967 个 MPS 函数，收窄后只有 3 个卷积函数改善，30 个重负载样本编译中位时间 3.356→3.839 秒，实验补丁未入镜像。后续关注实际运行的计算内核、CPU 有效周期和内存停顿、显示槽释放及完整特化返回。禁止以局部模型数字预判跑分。'''
 nl='\r\n' if '\r\n' in s else '\n'
 data=s.replace(marker,note+nl+marker,1).encode('utf8')
 tmp=mem.with_name('PROJECT_MEMORY.v78.tmp')
 with tmp.open('xb') as f:
  f.write(data);f.flush();os.fsync(f.fileno())
 assert mem.read_bytes()==old_bytes
 os.replace(tmp,mem)
 assert mem.read_bytes()==data
print('notes',mem.stat().st_size)
