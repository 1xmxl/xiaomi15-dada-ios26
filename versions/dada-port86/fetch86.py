import json,hashlib,concurrent.futures,subprocess
from pathlib import Path
t=json.loads(Path('F:/dada-port81/rm-tree.json').read_bytes())
names=['g1-RedwoodMetalPlugin.mm','t125-RedwoodMetalPlugin.mm','hakios_dada_gpu.c','test_sysopt_w54_gpu_host.py','test_bb_m3_host.py','g1-adrenometal-nx789j.patch','RedwoodGPU.cpp','MiniIOMobileFramebuffer.cpp','test_sysopt_w46_host.py','test_sysopt_w50_host.py','test_sysopt_w51_host.py','test_sysopt_w35_iosurf_fb_darkwd_host.py']
def fetch(i):
 f=Path(i['path']).name
 url='https://raw.githubusercontent.com/GIT-LINCC/nx789j-hakios-ios26/'+t['sha']+'/'+i['path']
 subprocess.run(['curl.exe','-fsSL','--max-time','50','--retry','2',url,'-o',f],check=True)
 data=Path(f).read_bytes()
 assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==i['sha']
 print(f,len(data))
with concurrent.futures.ThreadPoolExecutor(6) as e:list(e.map(fetch,[i for i in t['tree'] if Path(i['path']).name in names]))
