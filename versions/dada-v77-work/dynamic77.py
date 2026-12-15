from pathlib import Path
import re,json
w=Path(__file__).resolve().parent
def ninst(s):
 return sum(1+sum(map(int,re.findall(r'\((?:rpt|nop)(\d+)\)',l))) for l in s.splitlines() if l.strip() and not l.startswith((';','Native','@','l0:')) and not l.endswith(':'))
def report(f):
 s=f.read_text()
 t=(w/'real77'/f.name).read_text()
 if ' 1 loops' not in s or ' 0 loops' not in t:return None
 n=f.with_suffix('.nir').read_text()
 starts=re.findall(r' = phi b\d+: %\d+ \(0x([0-9a-f]+)\), b\d+: %(\d+)',n)
 count=[]
 for a,var in starts:
  m=re.search(r'= ieq %'+var+r', %\d+ \(0x([0-9a-f]+)\)',n)
  if m:count.append(int(m[1],16)-int(a,16))
 assert len(count)==1 and 1<count[0]<100,(f,starts)
 jump=re.findall(r'jump #(l\d+)',s)
 assert len(jump)==1,(f,jump)
 repeat=s.split('\n'+jump[0]+':\n')[1].split('jump #'+jump[0])[0]+'jump'
 back=ninst(repeat)
 def total(src):return int(re.search(r': (\d+) instr,',src)[1])
 return [f.stem,total(t),total(s),count[0],back,total(s)+(count[0]-1)*back-1,ninst(t),ninst(s)]
res=[z for f in sorted((w/'auto77').glob('*.spv.asm')) if (z:=report(f))]
print(len(res),res[:4]);print('totals',list(map(sum,zip(*[r[1:] for r in res]))))
(w/'dynamic77.json').write_text(json.dumps(res))
