from pathlib import Path as P
import json,hashlib,struct,re,shutil
exec(P('../dada-port92/images92.py').read_text().split('fw,dt,rest=split(orig)')[0])
j=lambda f:json.loads(P(f).read_bytes())
base=P('../dada-port92')
a=j('verified93.json');b=j(base/'verified92.json')
q=P('internal/port93-internal-unreleased.bin').read_bytes()
assert h(q)==a['sha256'] and b['sha256']==a['parent'] and a['nodes']==847
assert not any(a[k] for k in ('device_tested','release_ready','radio_enabled','complete'))
parts=unpack(q)
assert xnup(parts)==q and set(parts)=={'kernel','ramdisk','cmdline'}
assert h(parts['ramdisk'])==a['ramdisk']==b['ramdisk'] and a['components']==b['components']
assert parts['kernel']==P('joined93-kernel').read_bytes() and h(parts['kernel'])==a['kernel']==P('first93.sha').read_text().split()[0]
args=lambda s:[t for t in s.split() if not t.startswith('epoch=')]
assert parts['cmdline']==a['cmd'].encode()+b'\0' and args(b['cmd'].replace('dadascan_zc_slots=2','dadascan_zc_slots=3'))==args(a['cmd'])
def objlist(file):
 d=j(file)
 r={P(k).name.removeprefix('port85-'):v for k,v in d.items() if not k.endswith('-kernel')}
 assert len(r)==1146 and len(d)==1147
 return r
new=objlist('joined.json');old=objlist(base/'joined.json')
delta=sorted(k for k in new if new[k]!=old[k])
assert delta==['MiniIOMobileFramebuffer.cpo','RedwoodGPU.cpo','hakios_dada_cpu.o','hakios_dada_dpu.o']
for path,v in j('joined.json').items():
 if '/dada-port93/' in path:assert h(P(P(path).name).read_bytes())==v
fw,dt,rest=split(orig);pair=j(base/'pair92.json')
assert h(dt)==pair['dtb']
for mode,meta in pair['images'].items():
 src=base/meta['img'];data=src.read_bytes()
 assert h(data)==meta['sha256']
 body,d,r=split(data)
 assert d==dt and rest==r and h(unpack(body[fw.index(b'XNUP'):])['loader.efi'])==meta['efi']
 dst=P(meta['img'])
 if not dst.exists():shutil.copy2(src,dst)
 assert h(dst.read_bytes())==meta['sha256']
logs={}
for name,tok in [('verify','PASS 4194302'),('verify','PASS 122412'),('slots','PASS 32 slot'),('slots','PASS actual fallback'),('tests','Display gates PASS'),('gov','PASS 673596'),('rows','PASS ordinary'),('wait','PASS actual'),('gpu','W54_GPU_IOCOHER_DVFS_ALL_OK')]:
 f=P(name+'93.log')
 t=f.read_text()
 assert t.count(tok)==(1 if name=='tests' else 2) and not any(x in t for x in ['runtime error:','Sanitizer:', 'FAIL','Traceback']),name
 logs[name]=h(f.read_bytes())
p=P('MiniIOMobileFramebuffer.cpp').read_text();p=p[p.index('if (scanned) {',p.index('IOMobileFramebuffer::show(')):]
i=[p.index(x) for x in ('!drainScanRetire()', '!hakios_dada_scanout_wait_latch(', '!hakios_dada_scanout_hold_panel()', '!showLayers(', 'dsb sy','!hakios_dada_scanout_panel()', 'MiniIOSurfaceDrop(fScanLiveSurface)')]
assert i==sorted(i)
s=P('hakios_dada_dpu.c').read_text()
assert 'sc.buffer_pa[sc.shown] == sc.boot_fb_pa' in s and 'sc.after_latch = 0' in s
v86=set()
for f in P('../dada-port86').glob('logs-v86*/*.log'):
 for line in f.read_bytes().splitlines():
  g=re.search(rb'zero-copy splash slot (\d+) at (0x[0-9a-f]+) \((\d+) bytes\)',line)
  if g:v86.add(tuple(int(x,0) for x in g.groups()))
assert sorted(v86)==[(0,0xfd500000,12992512),(1,0xfe200000,12992512),(2,0xfc800000,12992512)]
assert all(p+size<=0xff300000 and size<13*1024**2 for n,p,size in v86)
assert len(j('flags93.json'))==1100
P('audit93.json').write_text(json.dumps(dict(payload=a['sha256'],images=pair['images'],kernel=a['kernel'],delta=delta,base_recipes=1100,inputs=1146,logs=logs,apfs_nodes=847,booted=False,reference_slots_v86=sorted(v86)),indent=2))
print('PASS',a['sha256'],delta)

