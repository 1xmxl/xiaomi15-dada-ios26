from pathlib import Path
from datetime import datetime
import hashlib,json,time,subprocess,re
w=Path('F:/dada-port97d')
plat=Path('G:/15系统/fastboot_build/tools/platform-tools')
fb=plat/'fastboot.exe'
adb=plat/'adb.exe'
loader=w/'internal/dada92-usb.img'

kernel=w/'radio97d-kernel'
ref=json.loads((w/'verified97d.json').read_text(encoding='utf-8-sig'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(loader)=='5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656'
if not __debug__:raise RuntimeError("assertions required")
from check97d import check
assert sha(w/'verified97d.json')=='03460cdad4fc1274c5caf18f4c4b9f773d5bd7a0b13be308c2950862e680a138'
assert check()==ref
import sys
if len(sys.argv)==1:
 print("V97d integrity OK, offline only")
 raise SystemExit(0)
if len(sys.argv)!=3 or sys.argv[1]!='--temporary-usb' or sys.argv[2] not in ['daily','bridge','registration']:
 raise SystemExit('expected explicit temporary boot and profile')
profile=sys.argv[2]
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
android=not call(fb,'devices')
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
folder=w/datetime.now().strftime('logs-v97d-usb-%Y%m%d-%H%M%S-%f')
folder.mkdir()
(w/'current-session-97d.txt').write_text(str(folder))
raw=call(fb,'-s',dev,'getvar','current-slot',name='slot')
slots=re.findall(r'(?m)^\s*(?:\(bootloader\)\s*)?current-slot:\s*_?([ab])\s*$',raw)
assert len(slots)==1 and (not android or android_slot=='_'+slots[0])
key='daily' if profile=='daily' else profile+'-'+slots[0]
payload=w/'internal'/ref['payloads'][key]['file']
assert sha(payload)==ref['payloads'][key]['sha256']
(folder/'start.json').write_text(json.dumps(dict(profile=profile,start=datetime.now().astimezone().isoformat(),device='dada',battery=battery,image=sha(payload),kernel=sha(kernel),loader=sha(loader),payload=str(payload)),indent=2))
print(folder,battery,flush=True)


assert any(x.split()==['product:','dada'] for x in call(fb,'-s',dev,'getvar','product',name='product').splitlines())
call(fb,'-s',dev,'boot',loader,name='loader',tm=35)
wait(xn,75)
call(fb,'-s',xn,'stage',payload,name='stage',tm=60)
call(fb,'-s',xn,'oem','run',name='run')
(folder/'started.txt').write_text(datetime.now().astimezone().isoformat())



