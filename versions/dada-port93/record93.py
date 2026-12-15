from pathlib import Path as P
import zipfile, hashlib, shutil, os
z=P('evidence93.zip')
files=[p for p in P('.').iterdir() if p.is_file() and (p.suffix in {'.py','.patch','.sh','.json','.log','.filelist'} or p.name in {'report93.md','tlb93.c','rows92.cpp','slots93.cpp','bridge93.c','transition91.cpp','wait90.cpp'})]
with zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED) as a:
 for p in sorted(files):a.write(p)
with zipfile.ZipFile(z) as a:
 assert a.testzip() is None and all(a.read(p.name)==p.read_bytes() for p in files)
print(len(files),hashlib.sha256(z.read_bytes()).hexdigest())
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
mark='## 当前工作方式'.encode()
note='- 2026-12-14 最新断点 F:/dada-port93/report93.md。V93 高优先级离线核查与重编回读通过。沿用 V92 两套引导器，启用有占用保护的三槽，增加桌面和预热进程首次 GPU 提交、CPU/GPU/DDR 联动及写入失败日志。保留原动态调频、温控和基带关闭。V86 是最后实测，V93 未启动，未证明分数和显示效果，不安排中间测试。'.encode()
if note not in b:
 assert b.count(mark)==1
 backup=P('memory-before93.md')
 if not backup.exists():shutil.copy2(m,backup)
 assert backup.read_bytes()==b
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 temp=m.with_suffix('.v93.tmp')
 assert not temp.exists()
 temp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(temp,m)
assert m.read_bytes().count(note)==1
print('record verified')

