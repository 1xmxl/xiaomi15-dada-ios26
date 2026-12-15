import zipfile,os,shutil
exec(open('audit91.py').read())
assert all(P(p).read_text().count('PASS')==2 for p in ['transition91.log','gov91.log'])
with zipfile.ZipFile('evidence91.zip','w',zipfile.ZIP_DEFLATED) as z:
 for p in sorted(P('.').iterdir()):
  if p.is_file() and p.suffix in ('.cpp','.c','.py','.h','.json','.patch','.log','.filelist','.inc','.md') and p.name!='identity.h' and not p.name.startswith('memory-'):
   z.write(p)
with zipfile.ZipFile('evidence91.zip') as z:
 assert z.testzip() is None and 'report91.md' in z.namelist()
print('verified archive',sha(P('evidence91.zip').read_bytes()))
p=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=p.read_bytes()
key='## 当前工作方式'.encode()
assert key in b
if b'dada-port90/report91.md' not in b:
 shutil.copy2(p,'memory-before91.md')
 text='- 2026-12-14 最新断点 F:/dada-port90/report91.md。V91 与 V90 共用 F:/dada-port90。V91 离线镜像回读、显示合成、调频模拟和共享页接口测试通过。双槽异步显示取代与面板重叠的第三槽，实机收益未知。仅独立编译参考 EFI，未更换原引导器，未确认 OSI。蜂窝布局与服务未核实，基带关闭。未上机，未发布。用户要求不安排中间版试用。'
 t=p.with_suffix('.91.tmp')
 t.write_bytes(b.replace(key,key+b'\n\n'+text.encode(),1))
 assert p.read_bytes()==b
 os.replace(t,p)
assert b'dada-port90/report91.md' in p.read_bytes()
