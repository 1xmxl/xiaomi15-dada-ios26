"""Collect XNULoader logs for one boot. No image staging, partition writes or reboot commands."""
from pathlib import Path
from datetime import datetime
import os,sys
import subprocess,time,argparse,runpy,json

def capture(folder,fb,run=subprocess.run):
    if not fb.is_file():raise FileNotFoundError(fb)
    def call(*args):
        return run([str(fb),*args],capture_output=True,timeout=15,check=True)
    devices=call("devices").stdout.splitlines()
    if sum(bool(x.split()) and x.split()[0]==b"xnuloader" for x in devices)!=1:
        raise RuntimeError("Expected one xnuloader USB connection.")
    path=folder/(datetime.now().strftime("%H%M%S-%f")+".log")
    call("-s","xnuloader","oem","log")
    part=path.with_suffix(".partial")
    call("-s","xnuloader","get_staged",str(part))
    if not part.is_file() or not part.stat().st_size:raise RuntimeError("Empty log.")
    part.replace(path)
    return path

w=Path('F:/dada-port97h')
plat=Path('G:/15系统/fastboot_build/tools/platform-tools')
fb=plat/'fastboot.exe'

import hashlib
if sys.argv[1:]!=['--collect']: raise SystemExit('offline only')
folder=Path((w/'current-session-97h.txt').read_text().strip())
assert folder.parent==w and folder.name.startswith('logs-v97h-usb-') and (folder/'started.txt').exists()
fails=0
end=time.monotonic()+225
errors=[]
try:
    while time.monotonic()<end and not (folder/'stop').exists():
        try:
            file=capture(folder,fb)
            print(file.name,file.stat().st_size,flush=True)
            fails=0
            data=file.read_bytes()
            if b'panic(cpu' in data:break
            if any(m in data for m in [b'D96f stopped',b'D96f rejected',b'D96f bridge incomplete',b'mpss-m1: ABORT:',b'mpss-m1: === END']):break
        except Exception as e:
            errors.append(str(e))
            print(str(e),flush=True)
            fails+=1
            if fails>=4:break
        for _ in range(12):
            if (folder/'stop').exists():break
            time.sleep(.5)
finally:
    data=dict(end=datetime.now().astimezone().isoformat(),errors=errors,log_sha256={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(folder.glob('*.log'))})
    (folder/'live96.json').write_text(json.dumps(data,indent=2))
    print('saved',len(data['log_sha256']))
