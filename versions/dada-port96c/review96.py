"""Offline only. Summarize a single known V96 USB boot from overlapping snapshots."""
from pathlib import Path as P
import re,json,sys
ref=json.loads(P(__file__).with_name('verified96.json').read_bytes())
def review(txt):
 maps={int(d):[int(a),int(b)] for d,a,b in re.findall(r'D96 SCMI d=(\d+) indexed=(\d+) remapped=(\d+)',txt)}
 layout={n:[int(a),int(b)] for n,a,b in re.findall(r'D96 GPT (\w+) first=(\d+) blocks=(\d+)',txt)}
 ok=re.findall('D96 EFS metadata-only check rc=(-?[0-9]+)',txt)
 count={0:[],1:[]}
 for v in re.findall(r'D96 d=(\d+) sel=(\d+) fw=(-?\d+) cap=(\d+) base=(\d+) hold=(\d+) rise=(\d+) miss=(\d+) reuse=(\d+) exp=(\d+)',txt):
  d,*fields=map(int,v)
  if d in count:count[d].append(fields)
 checks={}
 for d,rr in count.items():
  valid=[(s,f) for s,f,*_ in rr if 0<=f<=15]
  checks[d]=dict(valid=len(valid),selected_differs=sum(s!=f for s,f in valid),error=sum(row[1]==-1 for row in rr),skipped=sum(row[1]==-2 for row in rr),last=rr[-1] if rr else None)
 return dict(reasons=re.findall(r'D96c GPT fail=([^\r\n]+)',txt),map=maps,firmware=checks,gpt_rc=ok[-1] if ok else None,layout=layout,
   complete_gpt_record=ok==['0'] and {n:v[1] for n,v in layout.items()}==dict(modemst1=2048,modemst2=2048,fsg=2048,fsc=256),
   radio_confirmed=False)
if __name__=='__main__':
 folder=P(sys.argv[1])
 assert json.loads((folder/'start.json').read_bytes())['image']==ref['sha256']
 logs=sorted(folder.glob('*.log'))
 assert logs
 # Cumulative kernel log may wrap. Do not sum overlapping windows.
 out={f.name:review(f.read_bytes().decode('utf-8','replace')) for f in logs}
 (folder/'checks96.json').write_text(json.dumps(out,indent=2))
 print('complete GPT snapshots',sum(a['complete_gpt_record'] for a in out.values()))
 print('last snapshot',out[logs[-1].name])
