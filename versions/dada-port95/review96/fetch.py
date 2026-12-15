import json,glob,re,urllib.request as u,hashlib,concurrent.futures as c
from pathlib import Path as P
jobs=[]
for f in glob.glob('*.json'):
 if not f.startswith(('hackios','nx789j')):continue
 j=json.load(open(f))
 for x in j['tree']:
  if re.search(r'(?:annibale_cpufreq.c|test-annibale-cpufreq.py|annibale_modem_(?:rmtfs|discovery|boot).inc|annibale_mpss_discovery.h|.*p12-thermal-protection.md|.*p22-interactive-thermal.md|.*p10-thermal-input-chain.md|.*release-v0.3.2.md|.*cellular-weather-followup.md|.*eng16-cpus-ab.md|.*perf-capture-feasibility.md|^README.md|hakios_dada_cpu.c|hakios_nx789j_modem.c)$',x['path']):
   name=f[:-5]
   file=P(name+'_'+x['path'].split('/')[-1])
   url='https://raw.githubusercontent.com/'+('iola1999/' if f.startswith('hackios') else 'GIT-LINCC/')+name+'/'+j['sha']+'/'+x['path']
   jobs.append((file,url,x['sha']))
def download(job):
 file,url,sha=job
 try:
  b=file.read_bytes() if file.exists() else u.urlopen(url,timeout=20).read()
  assert hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==sha
  file.write_bytes(b)
  print(file,len(b))
 except Exception as e:print(file,e)
with c.ThreadPoolExecutor(7) as pool:list(pool.map(download,jobs))
