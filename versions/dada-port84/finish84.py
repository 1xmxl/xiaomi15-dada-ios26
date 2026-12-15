from pathlib import Path
import runpy,subprocess,time
d=Path(Path('current-session.txt').read_text().strip())
fb=Path('G:/15系统/fastboot_build/tools/platform-tools/fastboot.exe')
def do(*a):
 s=subprocess.run([str(fb),*a],stderr=subprocess.STDOUT,stdout=subprocess.PIPE,timeout=9,check=True).stdout.decode(errors='replace').strip()
 with (d/'end.txt').open('a') as f:print(a,s,file=f)
 print(s,flush=True)
 return s
def state():
 if do('devices').split()!=['xnuloader','fastboot']:return 'gone'
 return do('-s','xnuloader','getvar','result').split()[1]
s=state()
if s=='running':
 print(runpy.run_path('capture-v84.py')['capture'](d,fb))
 do('-s','xnuloader','oem','stop')
 for i in range(8):
  time.sleep(1.4)
  s=state()
  if s!='running':break
if s in ('idle','returned','staged'):do('-s','xnuloader','oem','reboot')
