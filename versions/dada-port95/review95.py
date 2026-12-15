from pathlib import Path as P
import re,hashlib,json
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
j=lambda p:json.loads(p.read_bytes())
d=P(P('../dada-port94/current-session.txt').read_text().strip())
a=j(d/'analysis94.json')
assert len(a['log_sha256'])==36 and all(h(d/k)==v for k,v in a['log_sha256'].items())
assert j(d/'scores94.json')['multi']==6154
data={}
for v in [93,94]:
 p=P(P('../dada-port%d/current-session.txt'%v).read_text().strip())
 lines=set()
 for f in p.glob('*.log'):
  lines.update(re.findall(r'dcpu: domain [01] asked for level [^\r\n]{1,93}',f.read_text(encoding='utf8',errors='replace')))
 data[str(v)]=sorted(lines)
def lower(lo,hi,level):
 total=0;bound=0;counts=[0]*4
 for w in a['decoded']['windows'][lo-1:hi]:
  b=w['prime'];hist=b['level_ms'];n=b['busy_ms'];p=b['thermal_pin_ms'];highest=w['prime_high_ms']['selected_L15']
  assert b['top']==13 and hist[16]==0 and sum(hist)==w['span_ms']
  bound+=max(0,n-highest-sum(hist[level+1:15]),p-sum(hist[level+1:13]))
  total+=n
  counts=[x+y for x,y in zip(counts,w['decisions_delta'])]
 return dict(bound_ms=bound,busy_ms=total,lower_pct=round(100*bound/total,2),decisions=counts)
for x in [(7,11,12),(7,11,11),(12,17,8),(12,17,5),(13,16,8),(16,16,4)]:data[str(x)]=lower(*x)
def funcs(p):
 return {m[1]:m[0] for m in re.finditer(r'^(\w+)\([^{;]+\n\{.*?^\}',P(p).read_text(encoding='utf8'),re.S|re.M)}
old=funcs('wave53cpu.c');new=funcs('../dada-port85/donor.c')
data['donor']=dict(match=sum(new.get(k)==v for k,v in old.items()),different=sorted(k for k,v in old.items() if new.get(k)!=v),additions=sorted(new.keys()-old.keys()))
assert data['donor']['match']==135
for f in ['emu95.log','nonempty95.log']:
 s=P(f).read_text().splitlines()
 assert len(s)==22 and all(int(line.split()[8])>int(line.split()[9]) for line in s[:-1])
assert h(P('internal/port95-internal-unreleased.bin'))==j(P('verified95.json'))['sha256']
P('review95.json').write_text(json.dumps(data,indent=2))
print(data['(12, 17, 8)'],data['(7, 11, 12)'],data['donor'])

