from pathlib import Path
import hashlib,tarfile,json,zipfile,sys
w=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
r=json.loads((w/'verified.json').read_bytes())
assert r['dry_run'] and r['nodes']==844 and r['kernel']==sha(w/'dada-v75-kernel') and r['metal']==sha(w/'RedwoodMetal') and r['base']==sha(Path('F:/dada-v74-out/dada-v74-7core-usb.bin'))
assert not list(w.glob('*.bin')) and not list(Path('F:/dada-v75-out').iterdir())
with tarfile.open(w/'v75-internal.tar.gz') as t:
 for m in t.getmembers():
  assert m.isfile() and m.name==Path(m.name).name and not m.name.endswith('.metallib')
  assert t.extractfile(m).read()==(w/m.name).read_bytes(),m.name
assert 'PASS: arm64e' in (w/'link.log').read_text() and 'all constant type sizes' in (w/'dagtest.log').read_text()
assert json.loads((w/'shadereq75.json').read_bytes())['equal_after_id_compaction']==12
assert 'zero new windows' in (w/'parser75.log').read_text()
p=Path('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=p.read_bytes()
marker='## 当前工作方式'.encode()
assert b.count(marker)==1
e=b'\r\n' if b'\r\n' in b else b'\n'
entry='- 2026-12-12 v75 仅为内部离线工程，工作区 F:/dada-v75-work。先看 notes75.md、verified.json、test75.log、dagtest.log。保留 v73、v74 原版。已编译验签并试打包回读，未交付、未上机。修正合成与直显等待期间被新绘制覆盖的处理，补齐 Metal 拼接常量脚本，减少同票据重复轮询和仅计数的全局锁。250 ms 合成超时、CTL 确认后的释放时机及系统私有接口均待实机确认。CPU 保持原策略只加观测。12 组卷积清理后经统一优化结果逐字节相同，未合入。38 份旧快照回放通过。尚无整机大幅提速证据，不为小改动叫用户跑分。'.encode()
if entry not in b:
 new=b.replace(marker+e+e,marker+e+e+entry+e)
 assert len(new)==len(b)+len(entry)+len(e)
 assert p.read_bytes()==b
 p.write_bytes(new)
assert p.read_bytes().count(entry)==1
skip={'finish_kernel.py','make_parser.py','tools75.py','refine75.py','present75.py','poll75.py','finalcheck.py','SHA256SUMS','internal75.zip','RedwoodMetal.unsigned','NativeBridgeMetalFrontend.o'}
files=sorted(x for x in w.iterdir() if x.is_file() and x.name not in skip)
manifest=w/'SHA256SUMS'
manifest.write_text(''.join(sha(x)+'  '+x.name+'\n' for x in files))
with zipfile.ZipFile(w/'internal75.zip','w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
 for x in [*files,manifest]:
  if x.name not in ('dada-v75-kernel',):z.write(x,x.name)
with zipfile.ZipFile(w/'internal75.zip') as z:assert z.testzip() is None
print('OK:',len(files),'checksums, internal archive verified, kernel, plugin, base and notes verified. Out directory empty.')
