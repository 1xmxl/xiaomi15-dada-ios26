from pathlib import Path
from datetime import datetime
import hashlib,json,time,subprocess,re
w=Path('F:/dada-port96')
plat=Path('G:/15系统/fastboot_build/tools/platform-tools')
fb=plat/'fastboot.exe'
adb=plat/'adb.exe'
loader=w/'internal/dada92-usb.img'
payload=w/'internal/port96-internal-unreleased.bin'
kernel=w/'perf96-kernel'
ref=json.loads((w/'verified96.json').read_text(encoding='utf-8-sig'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(loader)=='5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656'
assert sha(payload)==ref['sha256']=='031fb5710de88cb279f3fb7cf7aee2e98064ff94989ae8547dc33e5af969d5c1'
assert sha(kernel)==ref['kernel']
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
assert not call(fb,'devices')
assert call(adb,'-s',dev,'shell','getprop','ro.product.device')=='dada'
b=call(adb,'-s',dev,'shell','dumpsys','battery')
battery={k:int(v) for k,v in re.findall(r'(?m)^\s*(level|temperature): (\d+)',b)}
folder=w/datetime.now().strftime('logs-v96-usb-%Y%m%d-%H%M%S-%f')
folder.mkdir()
(w/'current-session.txt').write_text(str(folder))
(folder/'start.json').write_text(json.dumps(dict(start=datetime.now().astimezone().isoformat(),device='dada',battery=battery,image=sha(payload),kernel=sha(kernel),loader=sha(loader),payload=str(payload)),indent=2))
print(folder,battery,flush=True)
call(adb,'-s',dev,'reboot','bootloader')
wait(dev,55)
assert any(x.split()==['product:','dada'] for x in call(fb,'-s',dev,'getvar','product',name='product').splitlines())
for part in ['modemst1','modemst2','fsg','fsc']:
 try:
  call(fb,'-s',dev,'getvar','partition-size:'+part,tm=5,name=part+'-size')
 except (RuntimeError,subprocess.TimeoutExpired): pass
call(fb,'-s',dev,'boot',loader,name='loader',tm=35)
wait(xn,75)
call(fb,'-s',xn,'stage',payload,name='stage',tm=60)
call(fb,'-s',xn,'oem','run',name='run')
(folder/'started.txt').write_text(datetime.now().astimezone().isoformat())


