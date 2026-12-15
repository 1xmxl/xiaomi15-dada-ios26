from pathlib import Path as P
import hashlib,json,struct,zlib
def sha(b):return hashlib.sha256(b).hexdigest()
def j(p):return json.loads(P(p).read_bytes())
def inputs(n):
 m=j(n)
 a={P(k).name.removeprefix('port85-'):v for k,v in m.items() if not k.endswith('-kernel')}
 assert len(m)==1147 and len(a)==1146
 return a
def compare(a,b):
 assert set(a)==set(b)
 return sorted(k for k in a if a[k]!=b[k])
files=['../dada-port88/merged.json','../dada-port89/merged.json','merged.json','joined.json']
m=list(map(inputs,files))
delta=[compare(a,b) for a,b in zip(m,m[1:])]
print(delta)
assert delta==[['MiniIOMobileFramebuffer.cpo','arm_init.o','hakios_dada_cpu.o','pmap.o'],['MiniIOMobileFramebuffer.cpo','MiniIOSurface.cpo'],['hakios_dada_cpu.o','psci_smp.o','redwood_ufs.o']]
for path,h in j('joined.json').items():
 f=P(path).name
 if P(f).exists():assert sha(P(f).read_bytes())==h,f
base=j('../dada-port89/verified89.json')
for ver in (90,91):
 a=j('verified%d.json'%ver)
 f=P('internal/port%d-internal-unreleased.bin'%ver).read_bytes()
 assert sha(f)==a['sha256'] and a['parent']==base['sha256']
 assert f[:4]==b'XNUP' and struct.unpack_from('<I',f,4)[0]==len(f)-8
 at=8;chunks={}
 while at<len(f):
  name,size,pad=struct.unpack_from('<16sII',f,at)
  assert pad==0
  if name==bytes(16):
   assert size==0 and at+24==len(f)
   at+=24
   break
  name=name.rstrip(b'\0').decode()
  assert name not in chunks and at+24+size<=len(f)
  chunks[name]=f[at+24:at+24+size]
  at+=24+((size+15)&~15)
 assert at==len(f) and set(chunks)=={'kernel','ramdisk','cmdline'},(at,len(f),chunks.keys())
 assert sha(chunks['kernel'])==a['kernel'] and sha(chunks['ramdisk'])==a['ramdisk']==base['ramdisk']
 assert chunks['cmdline']==a['cmd'].encode()+b'\0' and len(a['cmd'])+91<1024
 assert a['components']==base['components'] and a['nodes']==847
 assert not any(a[x] for x in ('complete','release_ready','device_tested','radio_enabled'))
 base=a
toks=lambda s:set(i for i in s.split() if not i.startswith('epoch='))
assert toks(a['cmd'])==toks(j('../dada-port89/verified89.json')['cmd'])|{'dadascan_zc_slots=2','dadascan_zc_pipe=1'}
assert sha(P('internal/loader-compat-only.efi').read_bytes())=='375d90d1d8127decefcb7f880753f1c70b4bebb8bf62a4889d546fd9dfc45d94'
start=P('F:/dada-v74-work/xnuloader-dada-usb.img').read_bytes()
assert sha(start)=='3c76283852887f3728ed9e16de0cc9f9682392feb227fe9e3054b00c186503fc'
v86=zlib.decompress(start[4096:],31)
for x in (b'hakios,psci-osi',b'hakios,core0-idle'):
 assert x not in v86 and x in P('internal/loader-compat-only.efi').read_bytes()
assert 'Display gates PASS' in P('tests90.log').read_text()
for p in ('abi91.log','wait90.log'):assert P(p).read_text().count('PASS')==2
s=P('MiniIOMobileFramebuffer.cpp').read_text()
s=s[s.index('if (scanned) {',s.index('IOMobileFramebuffer::show(')):]
keys=['!drainScanRetire()', '!showLayers(', 'dsb sy','!hakios_dada_scanout_panel()', 'MiniIOSurfaceDrop(fScanLiveSurface)']
seq=[s.index(k) for k in keys]
assert seq==sorted(seq)
assert 'sc.buffer_pa[2] = (uint32_t)fb;' in P('dpu-base.c').read_text()
assert 'dada_uses_rm_governor' in P('hakios_dada_cpu.c').read_text()
print(len(f),list(chunks),sha(f))
P('audit91.json').write_text(json.dumps(dict(delta_89_90_91=delta,kernel=a['kernel'],sha256=a['sha256'],nodes=a['nodes'],links=1146,host_tests_only=True,osi_verified=False,loader_replaced=False,radio_enabled=False,release=False),indent=2))


