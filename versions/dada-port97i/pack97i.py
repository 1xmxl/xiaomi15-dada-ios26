from pathlib import Path as P
import json,hashlib,sys,runpy,tempfile,re,time,shutil
w=P(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
j=lambda f:json.loads(f.read_bytes())
c=w.parent/'dada-port96c';k=w.parent/'dada-port96k'
sys.path.insert(0,'F:/dada-port96d')
from inspect_cc import ctx
unpack=ctx['unpack'];ref=runpy.run_path('F:/dada-v64-work/pack-v64.py')
kf=w/'radio97i-kernel';ker=kf.read_bytes()
assert sha(ker)==j(w/'radio97i.json')['/mnt/ios26-build/dada-port97i/radio97i-kernel']=='192787a7a194cedb260460b6f531c817f2c9fb503b5dbe0a194a91d08f9038d4'
for t in ['D97i status phase=', 'D97i fresh read=', 'D97h policy phase=', 'D97g qmux phase=', 'D97f exchange phase=', 'D97e transport phase=', 'D97d sahara phase=', 'D97c preboot link installed','D97c source=', 'D97b handshake','D97b DPM matched','D97b ACV','D97 trim_ms','D97 session lost','D96j paths','D96f live preflight','D96i sim','AppleBasebandPCIUserClient','bb_dms_online','bb_uim_prov']:assert t.encode() in ker,t
loader='dada92-usb.img'
assert sha((k/'internal'/loader).read_bytes())=='5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656'
shutil.copyfile(k/'internal'/loader,w/'internal'/loader)
meta=j(k/'verified96k.json')
src=c/'internal/port96-internal-unreleased.bin'
assert sha(src.read_bytes())=='92818812dcc87a83e32040700b7494e12b9061855b13cf2d50fa08934d0d6409'
base=unpack(src)
assert sha(base['ramdisk'])=='6a7bcea1309762b03722382dd6d251235c4c17044d2f3b0f55cabb930d56febe'
assert meta['ramdisk']=='1fa48ebb81df3856ce4d6d2e7b74d4f571bd09675e4db11cc99b570c313d9644'
args=base['cmdline'].rstrip(b'\0').decode().split();args.remove('dada_gpt_check=1')
epoch='epoch='+str(int(time.time()))
def current(cmd):return re.sub('epoch=[0-9]+',epoch,cmd)
common=current(' '.join(args))
report=dict(version='V97i',kernel=sha(ker),device_tested=False,release_ready=False,payloads={})
with tempfile.TemporaryDirectory(dir=w/'tmp') as tmp:
 d=P(tmp)
 def pack(key,cmd,data):
  assert len(cmd)+91<1024 and len(cmd.split())==len(set(a.split('=')[0] for a in cmd.split()))
  ram=d/'ram.img';ram.write_bytes(data)
  stage=d/key;stage.mkdir();dest=d/('dada97i-'+key+'.bin')
  ref['pack_payload'](ref['PACKER'],unpack,kf,ker,ram,data,cmd,dest,stage)
  out=unpack(dest)
  assert out['cmdline']==cmd.encode()+b'\0' and out['ramdisk']==data and out['kernel']==ker
  assert dest.stat().st_size<=0xff00000
  dst=dest.replace(w/'internal'/dest.name)
  report['payloads'][key]=dict(file=dst.name,cmd=cmd,ramdisk=sha(data),sha256=sha(dst.read_bytes()),size=dst.stat().st_size)
  print(key,len(cmd),dst.stat().st_size,flush=True)
 pack('daily',common,base['ramdisk'])
 for idx,slot in enumerate('ab',1):
  tail=' dada_slot='+str(idx)
  cmd=common.replace(' dadagpu_mhz=1100','')+' mpss_probe=6 bb_dms_online=1 bb_uim_prov=1 bb_efs=1 bb_ipa=1 mpss_ssr_max=0 mpss_keep=0'+tail
  pack('registration-'+slot,cmd,base['ramdisk'])
  old=meta['payloads'][slot]
  path=k/'internal'/old['file']
  assert sha(path.read_bytes())==old['sha256']
  q=unpack(path)
  assert sha(q['ramdisk'])==meta['ramdisk'] and q['cmdline']==old['cmd'].encode()+b'\0'
  assert current(old['cmd'])==common+' mpss_probe=5 bb=1 bb_efs=1 bb_ipa=1 mpss_ssr_max=0 mpss_keep=0 dada_cc=1'+tail
  del q
  image=(w/'internal/bridge.apfs').read_bytes()
  assert sha(image)=='a416f0290a7c41f5edc111ae2613a405a235a5187efae94e079a12fbb2a3a762'
  pack('bridge-'+slot,current(old['cmd']).replace(' dadagpu_mhz=1100','').replace(' bb=1 ', ' bb=1 bb_uim_prov=1 '),image)
  del image
(w/'verified97i.json').write_text(json.dumps(report,indent=2))




