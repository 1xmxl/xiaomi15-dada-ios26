from pathlib import Path
from datetime import datetime
import hashlib,json,time,subprocess,re
w=Path('F:/dada-port83')
plat=Path('G:/15系统/fastboot_build/tools/platform-tools')
fb=plat/'fastboot.exe'
adb=plat/'adb.exe'
loader=Path('F:/dada-v74-work/xnuloader-dada-usb.img')
payload=w/'internal/port83-display-internal-unreleased.bin'
kernel=Path('F:/dada-port81/p82/display82-kernel')
ref=json.loads((w.parent/'dada-port83-out/audit83.json').read_text(encoding='utf-8-sig'))['images'][payload.name]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(loader)=='3c76283852887f3728ed9e16de0cc9f9682392feb227fe9e3054b00c186503fc'
assert sha(payload)==ref['sha256']=='568538b6628356c2d1b7e7c628ccd117ad8e6add62e3356f5a8fa0355dc4a1e4'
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
assert not call(fb,'devices')
assert call(adb,'-s',dev,'shell','getprop','ro.product.device')=='dada'
b=call(adb,'-s',dev,'shell','dumpsys','battery')
battery={k:int(v) for k,v in re.findall(r'(?m)^\s*(level|temperature): (\d+)',b)}
folder=w/datetime.now().strftime('logs-v83-%Y%m%d-%H%M%S-%f')
folder.mkdir()
(w/'current-session.txt').write_text(str(folder))
(folder/'start.json').write_text(json.dumps(dict(start=datetime.now().astimezone().isoformat(),device='dada',battery=battery,image=sha(payload),kernel=sha(kernel),loader=sha(loader),payload=str(payload)),indent=2))
print(folder,battery,flush=True)
call(adb,'-s',dev,'reboot','bootloader')
wait(dev,55)
assert any(x.split()==['product:','dada'] for x in call(fb,'-s',dev,'getvar','product',name='product').splitlines())
call(fb,'-s',dev,'boot',loader,name='loader',tm=35)
wait(xn,75)
call(fb,'-s',xn,'stage',payload,name='stage',tm=60)
call(fb,'-s',xn,'oem','run',name='run')
(folder/'started.txt').write_text(datetime.now().astimezone().isoformat())
