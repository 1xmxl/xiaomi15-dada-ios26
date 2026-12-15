from pathlib import Path
from datetime import datetime
import hashlib,json,time,subprocess,re
w=Path('F:/dada-port96i')
plat=Path('G:/15系统/fastboot_build/tools/platform-tools')
fb=plat/'fastboot.exe'
adb=plat/'adb.exe'
loader=w/'internal/dada92-usb.img'

kernel=w/'radio96i-kernel'
ref=json.loads((w/'verified96i.json').read_text(encoding='utf-8-sig'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(loader)=='5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656'
if not __debug__:raise RuntimeError("assertions required")
from check96i import check
assert check()==ref
assert sha(kernel)==ref['kernel']=='402d1579f983cc05346f8208be51a898f37e0099b8cb4c58cd540bc9a753aac2'
expected={'a': 'b78b2a0c382ec5f801e4cfe3058c3fa099455e7080ebc0db206197a12d7318c5', 'b': 'edc79e01f1ab1ba287fd68826d4a1dcbdf8dd146515c03a5205f3890b97ddba7'}
for slot,v in ref['payloads'].items():
 assert sha(w/'internal'/v['file'])==v['sha256']==expected[slot]
 assert v['cmd'].endswith('dada_slot='+str('ab'.index(slot)+1))
 assert 'mpss_keep=0' in v['cmd'].split()
dev='DADA_DEVICE_SERIAL'
xn='xnuloader'
def call(*a,tm=12,name=None):
 r=subprocess.run(a,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=tm)
 s=r.stdout.decode('utf-8','replace').strip()
 if name:
  (folder/(name+'.txt')).write_text(s,encoding='utf-8')
  print(name,s,flush=True)
 if r.returncode:raise RuntimeError(s)
 return s
def wait(id,seconds):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  ids=[x.split()[0] for x in call(fb,'devices').splitlines() if x.split()]
  if ids==[id]:
   print('connected',id,flush=True)
   return
  time.sleep(1)
 raise TimeoutError(id)
import sys
if sys.argv[1:]!=['--temporary-usb']: raise SystemExit('offline check only')
android=sys.argv[1:]==['--temporary-usb'] and not call(fb,'devices')
battery=None
if android:
 assert call(adb,'-s',dev,'shell','getprop','ro.product.device')=='dada'
 b=call(adb,'-s',dev,'shell','dumpsys','battery')
 battery={k:int(v) for k,v in re.findall(r'(?m)^\s*(level|temperature): (\d+)',b)}
 android_slot=call(adb,'-s',dev,'shell','getprop','ro.boot.slot_suffix')
 assert android_slot in ('_a','_b')
 assert battery['level']>=30 and 50<=battery['temperature']<=400
 call(adb,'-s',dev,'reboot','bootloader')
wait(dev,60)
folder=w/datetime.now().strftime('logs-v96i-usb-%Y%m%d-%H%M%S-%f')
folder.mkdir()
(w/'current-session-i.txt').write_text(str(folder))
raw=call(fb,'-s',dev,'getvar','current-slot',name='slot')
slots=re.findall(r'(?m)^\s*(?:\(bootloader\)\s*)?current-slot:\s*_?([ab])\s*$',raw)
assert len(slots)==1 and (not android or android_slot=='_'+slots[0])
payload=w/'internal'/ref['payloads'][slots[0]]['file']
assert sha(payload)==expected[slots[0]]
(folder/'start.json').write_text(json.dumps(dict(start=datetime.now().astimezone().isoformat(),device='dada',battery=battery,image=sha(payload),kernel=sha(kernel),loader=sha(loader),payload=str(payload)),indent=2))
print(folder,battery,flush=True)


assert any(x.split()==['product:','dada'] for x in call(fb,'-s',dev,'getvar','product',name='product').splitlines())
call(fb,'-s',dev,'boot',loader,name='loader',tm=35)
wait(xn,75)
call(fb,'-s',xn,'stage',payload,name='stage',tm=60)
call(fb,'-s',xn,'oem','run',name='run')
(folder/'started.txt').write_text(datetime.now().astimezone().isoformat())



