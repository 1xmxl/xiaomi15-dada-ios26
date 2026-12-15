from pathlib import Path as P
import json,hashlib,base64,subprocess as sp,concurrent.futures as cf
def get(url):
 return json.loads(sp.check_output(['curl.exe','--max-time','25','-fsSL','--retry','1',url]))
def tree(pair):
 k,r=pair
 u='https://api.github.com/repos/iola1999/'+r
 root=P('tmp/'+k+'.json')
 d=json.loads(root.read_bytes()) if root.exists() else get(u+'/git/trees/HEAD?recursive=1')
 root.write_text(json.dumps(d))
 print(k,d['sha'],len(d['tree']))
 for a in d['tree']:
  path=a['path'].lower()
  if any(t in path for t in ('sahara','baseband','commcenter','bbupdater','bbfw','fdr','preboot','ticket','2026-12-01','batch3','telephony')):print(k,a['path'])
def blob(k,path):
 a,=[a for a in json.loads(P('tmp/'+k+'.json').read_bytes())['tree'] if a['path']==path]
 f=P('tmp')/(k+'-'+P(path).name)
 b=f.read_bytes() if f.exists() else base64.b64decode(get(a['url'])['content'])
 assert hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==a['sha']
 f.write_bytes(b)
 return f
if __name__=='__main__':
 with cf.ThreadPoolExecutor(3) as pool:
  list(pool.map(tree,[('redmi','hackios-redmi-k90-annibale'),('userland','hackios-xnu-userland'),('kernel','hackios-xnu-kernel')]))

