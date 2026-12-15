import subprocess,json,concurrent.futures,sys,re,hashlib
from pathlib import Path
repos={'k90':'iola1999/hackios-redmi-k90-annibale','kk':'iola1999/hackios-xnu-kernel','ku':'iola1999/hackios-xnu-userland','rm':'GIT-LINCC/nx789j-hakios-ios26','dada':'superboyyy/hakios-arm64e-dada','adreno':'UniXNU/AdrenoMetal','metal':'UniXNU/metal2vulkan','sky':'GIT-LINCC/skyward-nx789j'}
def fetch(url,path,sha=None):
 p=Path(path);p.parent.mkdir(exist_ok=True,parents=True)
 if not p.is_file():
  subprocess.run(['curl.exe','-fsSL','--retry','1','--max-time','45',url,'-o',str(p)+'.tmp'],check=True)
  Path(str(p)+'.tmp').replace(p)
 if sha:
  b=p.read_bytes();assert hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==sha,path
 return p
def api(path,name):return json.loads(fetch('https://api.github.com/'+path,name+'.json').read_bytes())
def scan(name):
 try:
  r='repos/'+repos[name]+'/'
  l=api(r+'commits?per_page=35',name+'-list')
  print(name,l[0]['sha'][:9],l[0]['commit']['author']['date'],l[0]['commit']['message'].splitlines()[0][:85],flush=True)
  t=api(r+'git/trees/'+l[0]['sha']+'?recursive=1',name+'-tree')
  assert not t['truncated']
 except Exception as e:print(name,str(e)[:101])
def paths(k):return json.loads(Path(k+'-tree.json').read_bytes())['tree']
def get(z):
 k,t=z;sha=json.loads(Path(k+'-tree.json').read_bytes())['sha'];n=t['path']
 assert not Path(n).is_absolute() and '..' not in Path(n).parts
 try:fetch('https://raw.githubusercontent.com/'+repos[k]+'/'+sha+'/'+n,k+'/'+n,t['sha'])
 except Exception as e:print(k,n,str(e)[:64],flush=True)
def bulk(jobs):
 print('fetch',len(jobs));list(concurrent.futures.ThreadPoolExecutor(6).map(get,jobs))
if __name__=='__main__':list(concurrent.futures.ThreadPoolExecutor(5).map(scan,sys.argv[1:] or repos))
