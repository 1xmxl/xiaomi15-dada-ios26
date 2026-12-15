import json,hashlib,base64,subprocess,concurrent.futures
from pathlib import Path
t=json.loads(Path('F:/dada-port81/rm-tree.json').read_bytes())
def get(i):
 path=i['path'];name=Path(path).name
 for url in ['https://api.github.com/repos/GIT-LINCC/nx789j-hakios-ios26/git/blobs/'+i['sha'],'https://raw.githubusercontent.com/GIT-LINCC/nx789j-hakios-ios26/'+t['sha']+'/'+path]:
  r=subprocess.run(['curl.exe','-fsSL','--connect-timeout','8','--max-time','40',url],stdout=subprocess.PIPE)
  if r.returncode:continue
  data=base64.b64decode(json.loads(r.stdout)['content']) if '/blobs/' in url else r.stdout
  if hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==i['sha']:
   Path(name).write_bytes(data);print('verified',name,flush=True);return
 print('FAILED',name,flush=True)
with concurrent.futures.ThreadPoolExecutor(3) as e:list(e.map(get,[i for i in t['tree'] if Path(i['path']).name in ['psci_smp.c','sched-w46-upmigrate.patch','psci-idle-cpu-sysopt.patch','test_sysopt_w46_host.py','test_sysopt_w51_host.py','test_sysopt_w50_host.py']]))

