from pathlib import Path as P
import zipfile, hashlib, shutil, os
z=P('evidence92.zip')
files=[p for p in P('.').iterdir() if p.is_file() and (p.suffix in {'.py','.patch','.sh','.json','.log','.filelist'} or p.name in {'report92.md','power92.c','rows92.cpp','abi91.c','transition91.cpp','wait90.cpp'})]
with zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED) as a:
 for p in sorted(files):a.write(p)
with zipfile.ZipFile(z) as a:
 assert a.testzip() is None and all(a.read(p.name)==p.read_bytes() for p in files)
print(len(files),hashlib.sha256(z.read_bytes()).hexdigest())
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
mark='## 当前工作方式'.encode()
note='- 2026-12-14 最新断点 F:/dada-port92/report92.md。V92 已整合小米 EFI、红魔 OSI 与 Core 0 空闲协商、UFS 唤醒、显示复制与遮罩修正。两版引导均需 USB 送入同一 V92 载荷，RAM 版满足条件后关闭固件 USB 调试，USB 版保留调试且 Core 0 保持唤醒。离线重编、模拟测试和镜像回读通过。基带搁置。V86 仍是最后实测，未证实启动、休眠、流畅度、偶闪和跑分，不安排中间版本试用。'.encode()
if note not in b:
 assert b.count(mark)==1
 backup=P('memory-before92.md')
 if not backup.exists():shutil.copy2(m,backup)
 assert backup.read_bytes()==b
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 temp=m.with_suffix('.v92.tmp')
 assert not temp.exists()
 temp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(temp,m)
assert m.read_bytes().count(note)==1
print('record verified')

