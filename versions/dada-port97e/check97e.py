from pathlib import Path as P
import hashlib,json,re,sys
w=P(__file__).resolve().parent
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def check():
 if not __debug__:raise RuntimeError('assertions required')
 v=read(w/'verified97e.json')
 assert h(w/'radio97e-kernel')==v['kernel']=='6a4e0316fe8e915c8ddb34ab851bd576ecfb45656401398000562090cf46c075'
 assert h(w/'internal/dada92-usb.img')=='5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656'
 old=w.parent/'dada-port97d'
 inputs=(w/'radio97e.filelist').read_text().splitlines()
 orig=(old/'radio97d.filelist').read_text().splitlines()
 changed=[x for x,y in zip(inputs,orig) if x!=y]
 assert len(orig)==len(inputs)==1146 and len(changed)==1
 o=read(old/'radio97d.json');n=read(w/'radio97e.json')
 assert all(n[x]==o[x] for x in inputs if x not in changed)
 assert {P(x).name for x in changed}=={'HakiosBaseband.cpo'}
 assert all(P(x).name==P(y).name for x,y in zip(inputs,orig))
 for x in changed:assert h(w/'changed'/P(x).name)==n[x]
 base=read(w.parent/'dada-port96c/verified96.json')
 args=lambda cmd:re.sub('epoch=[0-9]+','epoch=0',cmd).split()
 common=args(base['cmd'])[:-1]
 expected={'daily','bridge-a','bridge-b','registration-a','registration-b'}
 assert set(v['payloads'])==expected
 for key,p in v['payloads'].items():
  path=w/'internal'/('dada97e-'+key+'.bin')
  assert path.name==p['file'] and h(path)==p['sha256'] and path.stat().st_size==p['size']<=0xff00000
  a=args(p['cmd'])
  assert len(p['cmd'])+91<1024 and len(a)==len(set(x.split('=')[0] for x in a))
  if key=='daily':assert a==common
  else:
   slot='dada_slot='+str('ab'.index(key[-1])+1)
   tail=['bb_efs=1','bb_ipa=1','mpss_ssr_max=0','mpss_keep=0']
   if key.startswith('bridge'):
    assert a==common+['mpss_probe=5','bb=1']+tail+['dada_cc=1',slot]
   else:
    assert a==[x for x in common if x!='dadagpu_mhz=1100']+['mpss_probe=6','bb_dms_online=1','bb_uim_prov=1']+tail+[slot]
  assert p['ramdisk']==(read(w.parent/'dada-port96k/verified96k.json')['ramdisk'] if key.startswith('bridge') else base['ramdisk'])
 return v
if __name__=='__main__':
 v=check()
 sys.path.insert(0,'F:/dada-port96d')
 from inspect_cc import ctx
 for key,p in v['payloads'].items():
  u=ctx['unpack'](w/'internal'/p['file'])
  assert u['cmdline']==p['cmd'].encode()+b'\0' and u['kernel']==(w/'radio97e-kernel').read_bytes() and hashlib.sha256(u['ramdisk']).hexdigest()==p['ramdisk']
  del u
  print('PASS unpack',key)
 print('PASS 1145 inputs identical, 1 changed object, 5 payloads, loader, args, slot and RAM disk')


