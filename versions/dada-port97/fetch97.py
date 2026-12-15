import json,subprocess as sp,base64,hashlib,concurrent.futures
from pathlib import Path as P
def get(a):
 name,url,sha=a
 try:
  b=sp.check_output(['curl.exe','-LsSf','--retry','2','--retry-all-errors','--max-time','15',url])
  if sha:
   b=base64.b64decode(json.loads(b)['content'])
   assert hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==sha
  P(name).write_bytes(b)
  print(name,len(b))
 except Exception as e: print(e)
jobs=[('rm-'+a['path'].split('/')[-1],a['url'],a['sha']) for a in json.load(open('GIT-LINCC-index.json'))['tree'] if a['path'].endswith(('/hakios_dada_cpu.c','/hakios_nx789j_modem.c','/HakiosBaseband.cpp'))]
jobs += [('k90-'+f.split('/')[-1],'https://raw.githubusercontent.com/iola1999/hackios-xnu-kernel/4c88b015058a9af3fa78eb7dd09e7cfde30b69fb/xnu/files/'+f,None) for f in ('iokit/Kernel/AnnibaleBaseband.cpp','bsd/dev/annibale/annibale_modem_enroll.inc','bsd/dev/annibale/annibale_modem.c','bsd/dev/annibale/annibale_modem_poll.inc')]
with concurrent.futures.ThreadPoolExecutor(4) as ex:list(ex.map(get,jobs))
