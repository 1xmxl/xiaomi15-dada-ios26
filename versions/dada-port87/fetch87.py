from pathlib import Path as P
import json,hashlib,concurrent.futures,subprocess,zipfile
a=next(x for x in json.loads(P('releases.json').read_bytes())[0]['assets'] if x['name']=='v76-boot-images.zip')
n=a['size'];chunk=512*1024
def download(i):
 end=min(n,i+chunk)-1
 p=P('tmp')/str(i)
 if p.exists() and p.stat().st_size==end-i+1:return p
 for _ in range(4):
  ret=subprocess.run(['curl.exe','-fsSL','--connect-timeout','10','--max-time','65','-r',f'{i}-{end}',a['browser_download_url'],'-o',str(p)],capture_output=True)
  if not ret.returncode and p.stat().st_size==end-i+1:return p
 raise ValueError(i)
with concurrent.futures.ThreadPoolExecutor(12) as ex:parts=list(ex.map(download,range(0,n,chunk)))
data=b''.join(i.read_bytes() for i in parts)
assert 'sha256:'+hashlib.sha256(data).hexdigest()==a['digest']
P('donor.zip').write_bytes(data)
with zipfile.ZipFile('donor.zip') as f:
 print(f.namelist()[:8])
 x=f.read(next(i for i in f.namelist() if i.endswith('vendor_boot.img')))
 print(len(x),x[:40].hex(),x[4096:4128].hex())
 P('vendor.img').write_bytes(x)
