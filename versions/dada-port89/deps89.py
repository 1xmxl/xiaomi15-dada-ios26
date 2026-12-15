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
with concurrent.futures.ThreadPoolExecutor(3) as e:list(e.map(get,[i for i in t['tree'] if i['path'].startswith('scripts/kernel/') and not Path(i['path']).name.startswith('test_sysopt') and Path(i['path']).name in ['test_gpu_cpu_w23e_host.py','run_all_host_tests.py','verify_sysopt_live.py','arm64-perf-w51.patch','bcopy-phys-copyin-preempt-t124.patch','sysopt-wave3-sched-vm.patch','sched-jetsam-t106.patch','test_sysopt_w52_host.py','test_sysopt_w47_host.py','test_sysopt_w30_host.py','test_sysopt_w29_host.py','test_sysopt_w68_host.py']]))



