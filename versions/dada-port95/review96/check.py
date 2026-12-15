from analysis import *
import subprocess,ctypes
code=P('../hakios_dada_cpu.c').read_text(encoding='utf8')
def func(c,f):
 i=c.index('\n'+f+'(')
 return c[i:c.index('\n}',i)+2]
name='dada_cpu_thermal_step_cap_w52'
for path in ['../wave53cpu.c','../../dada-port93/hakios_dada_cpu.c','nx789j-hakios-ios26_hakios_dada_cpu.c']:
 for f in [name,'dada_any_too_hot_dc_w52','dada_cpu_prime_sc_turbo_cap_w52']:
  assert func(P(path).read_text(encoding='utf8'),f)==func(code,f)
source='''typedef unsigned int uint32_t;
typedef int int32_t;
typedef _Bool bool;
#define MAX(x,y) ((x)>(y)?(x):(y))
'''+re.search(r'^#define DADA_THERM_CRIT_HALVE_DC_W52.*',code,re.M)[0]+'\nstatic inline int32_t '+func(code,'dada_any_too_hot_dc_w52')+'\nstatic inline uint32_t '+func(code,name)+'''
__declspec(dllexport) int run(int d,int t,int soc,int cur) {
 return dada_cpu_thermal_step_cap_w52(1,1,2,0,d,t,soc,950,870,1020,dada_any_too_hot_dc_w52(1,0,950,2,0),cur,d==0?15:13);
}
'''
P('replay.c').write_text(source,encoding='utf8')
bin=P('C:/Program Files/LLVM/bin')
subprocess.run([bin/'clang.exe','-O2','-Wall','-Werror','-c','replay.c','-o','replay.obj'],check=True)
subprocess.run([bin/'lld-link.exe','/dll','/noentry','/nodefaultlib','/out:replay.dll','replay.obj'],check=True)
run=ctypes.CDLL(str(P('replay.dll').resolve())).run
run.argtypes=[ctypes.c_int]*4
assert [run(0,t,t,15) for t in [990,991,1070,1071,1150]]==[15,14,14,13,7]
assert [run(0,t,t,10) for t in [900,899,820,821]]==[10,11,12,11]
assert run(0,910,1050,15)==15
cap=15;test=[]
for t in [1030]*5+[950]*3+[890]*5:
 cap=run(0,t,t,cap);test.append(cap)
print('Synthetic',test)
assert test==[14,13,12,11,10,10,10,10,11,12,13,14,15]
D=P(P('../../dada-port94/current-session.txt').read_text().strip())
r=json.loads((D/'analysis94.json').read_bytes())
assert all(hashlib.sha256((D/k).read_bytes()).hexdigest()==v for k,v in r['log_sha256'].items())
W=r['decoded']['windows']
out=[]
for a,b,start,end in [(7,11,245,287),(12,17,288,346),(12,17,290,344),(13,16,292,342)]:
 for i,k in enumerate(['perf','prime']):
  selected=[w[k] for w in W[a-1:b]]
  hist=tis(start,end,i)
  hist94=[sum(w['level_ms'][j] for w in selected) for j in range(17)]
  assert hist94[-1]==0
  cap=hist[-1][0]; s=[x for x in S if start<=x['t']<end]
  z=[x for x in Z if start<=x['t']<end and x['px'[i]]>99]
  key='px'[i]+'_cap'
  row=dict(start=start,end=end,domain=k,android_n=len(s),full_cap=sum(x[key]==cap for x in s),min_cap=min(x[key] for x in s),hot_n=len(z),hot_full=sum(x[key]==cap for x in z),android_top_pct=round(100*hist[-1][1]/sum(v for f,v in hist),2),v94_first=a,v94_last=b,v94_top_pct=round(100*hist94[15]/sum(hist94),2),v94_pin_pct=round(100*sum(w['thermal_pin_ms'] for w in selected)/sum(w['busy_ms'] for w in selected),2),v94_battery_ms=sum(w['battery_cap_ms'] for w in selected))
  out.append(row)
  if end in [287,346]:print(row)
save('comparison',out)
assert len(S)==525 and len(H)==132 and len(Z)==426
assert all(a['t']<b['t'] for l in (S,H,Z) for a,b in zip(l,l[1:]))
assert [max(i[k] for i in H) for k in ['skin','battery','cd0','cd6','status']]==[42.167,36.8,0,11,0]
assert len([x for x in H if x['cd6']])==25
print('Cooling',sum(x['cd6']>0 for x in H))
print('seen at 337', [a for a in S if 337<=a['t']<=337.7])
P('hashes.json').write_text(json.dumps({f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(P('.').glob('*.txt'))},indent=2))

