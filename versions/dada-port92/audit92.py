from pathlib import Path as P
exec(P('images92.py').read_text().split('fw,dt,rest=split(orig)')[0])
j=lambda f:json.loads(P(f).read_bytes())
def inputs(f):
 m=j(f)
 a={P(k).name.removeprefix('port85-'):v for k,v in m.items() if not k.endswith('-kernel')}
 assert len(m)==1147 and len(a)==1146
 return a
a,b=inputs('../dada-port90/joined.json'),inputs('joined.json')
assert a.keys()==b.keys()
delta=sorted(k for k in b if a[k]!=b[k])
assert delta==['MiniIOMobileFramebuffer.cpo','redwood_ufs.o']
for k,v in j('joined.json').items():
 if '/dada-port92/' in k:assert h(P(P(k).name).read_bytes())==v
meta=j('verified92.json')
old=j('../dada-port90/verified91.json')
pair=j('pair92.json')
payload=P('internal/port92-internal-unreleased.bin').read_bytes()
parts=unpack(payload)
assert h(payload)==pair['payload']==meta['sha256'] and old['sha256']==meta['parent']
assert set(parts)=={'cmdline','ramdisk','kernel'} and xnup(parts)==payload
assert parts['kernel']==P('joined92-kernel').read_bytes() and h(parts['kernel'])==meta['kernel']
assert h(parts['ramdisk'])==meta['ramdisk']==old['ramdisk'] and old['components']==meta['components']
assert meta['nodes']==old['nodes']==847 and parts['cmdline']==meta['cmd'].encode()+b'\0'
clean=lambda s:[x for x in s.split() if not x.startswith('epoch=')]
assert clean(meta['cmd'])==clean(old['cmd'])+['core0_idle=2'] and len(parts['cmdline'])+91<1024
assert not any(meta[k] for k in ('complete','device_tested','release_ready','radio_enabled'))
fw,dt,rest=split(orig)
assert h(dt)==pair['dtb'] and h(orig)==pair['source']
at=fw.index(b'XNUP')
o=unpack(fw[at:])
assert o['loader.efi']==P('orig.efi').read_bytes()
for mode,f in [('ram','ram92.efi'),('usb','dada92.efi')]:
 m=pair['images'][mode]
 img=P(m['img']).read_bytes()
 assert len(img)==m['size'] and h(img)==m['sha256']
 assert img[:8]+img[12:4096]==orig[:8]+orig[12:4096]
 body,d,r=split(img)
 assert d==dt and r==rest and body[:16]+body[24:at]==fw[:16]+fw[24:at]
 e=P(f).read_bytes()
 assert h(e)==m['efi'] and body[at:]==xnup({**o,'loader.efi':e})
 assert (b'dada92: RAM handoff' in e)==(mode=='ram')
 for k in [b'hakios,core0-idle',b'hakios,psci-osi',b'oem run']:
  assert k in e
logs={}
for f in ['tests','power','abi','transition','wait','rows']:
 p=P(f+'92.log')
 t=p.read_text()
 assert ('Display gates PASS' in t if f=='tests' else t.count('PASS')==2) and not any(w in t for w in ('Sanitizer:', 'runtime error:', 'FAIL'))
 logs[f]=h(p.read_bytes())
s=P('MiniIOMobileFramebuffer.cpp').read_text()
s=s[s.index('if (scanned) {',s.index('IOMobileFramebuffer::show(')):]
idx=[s.index(k) for k in ('!drainScanRetire()', '!showLayers(', 'dsb sy','!hakios_dada_scanout_panel()', 'MiniIOSurfaceDrop(fScanLiveSurface)')]
assert idx==sorted(idx)
P('audit92.json').write_text(json.dumps(dict(inputs=len(a),delta=delta,logs=logs,cmd_added='core0_idle=2',nodes=847,**pair),indent=2))
print('PASS V91 -> V92',len(a),delta,h(payload))

