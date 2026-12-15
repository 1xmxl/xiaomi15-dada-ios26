from pathlib import Path
import os,json,shlex,subprocess,difflib
w=Path(__file__).resolve().parent
d=w.parent/'ir3-v78';lab=w.parent/'ir79-check'
os.chdir(lab)
env=dict(os.environ,MESA_SHADER_CACHE_DISABLE='true',XDG_CACHE_HOME=os.environ['TMPDIR'],PYTHONDONTWRITEBYTECODE='1')
env['PATH']=str(Path.home()/'.local/bin')+':'+env['PATH']
def run(cmd,cwd=lab):return subprocess.check_output(cmd,env=env,cwd=cwd,text=True)
commands=run(['ninja','-t','commands','src/freedreno/vulkan/libvulkan_freedreno.so'],d/'build').splitlines()
def compile(c,name,s):
 cc=shlex.split(next(x for x in commands if x.endswith(' -c ../mesa/src/freedreno/ir3/'+c+'.c')))
 for i,x in enumerate(cc):
  if x.endswith('/'+c+'.c.o'):cc[i]=str(lab/(name+'.o'))
  if x.endswith('/'+c+'.c.o.d'):cc[i]=str(lab/(name+'.o.d'))
 cc[-1]=str(lab/(name+'.c'));Path(cc[-1]).write_text(s)
 run(cc,d/'build')
def link(label,names):
 ld=shlex.split(commands[-1]);ld[ld.index('-o')+1]=str(lab/(label+'.so'))
 a=ld.index('src/freedreno/ir3/libfreedreno_ir3.a')
 ld[a:a]=[str(lab/(name+'.o')) for name in names]
 run(ld,d/'build')
def parse(r):
 return {l[0]:{k:int(v) for k,v in (a.split('=') for a in l[1:])} for l in [x.split('\t') for x in r.splitlines()]}
def stats(label,files):
 env['IR79_LIB']=str(lab/(label+'.so'))
 raw=run(['./verify',*files]);Path(label+'.tsv').write_text(raw)
 return parse(raw.replace(str(d)+'/', ''))
base=parse(Path('baseline.tsv').read_text())
baseline=(w.parent/'dada-v78'/'cmp-base-8x8.tsv').read_text()
base.update(parse(baseline))
files=[str(d/f) if f.startswith('samples/') else f for f in base]
assert len(files)==78
src=d/'mesa/src/freedreno/ir3'
s=(src/'ir3_shader.c').read_text()
a=s.index('if (!q->loops && !q->stp_count')
b=s.index('if (v->disasm_info.nir)',a)
# Force alternate only for inspection in the isolated host compiler, never submit to a GPU.
forced=s[:a]+'''if (q && !q->loops) {
               '''+s[b:]
compile('ir3_shader','see',forced)
raw=(src/'ir3_sched.c').read_text()
results={}
for mode in ('orig','free8','free1','early4','early6','early12'):
 ss=raw
 if mode.startswith('free'):ss=raw.replace('ctx->remaining_tex >= 32','ctx->remaining_tex >= '+mode[4:])
 if mode.startswith('early'):
  ss=raw.replace('ctx->first_outstanding_sy_index >= 8 &&','ctx->first_outstanding_sy_index >= (ctx->prefer_freeing ? '+mode[5:]+' : 8) &&')
  assert ss!=raw
 compile('ir3_sched','tune',ss)
 link(mode,['see','tune'])
 st=stats(mode,files);assert base.keys()==st.keys()
 result={}
 for group in ['tex','samples']:
  subset=[x for x in base if x.startswith(group)]
  delta=[x for x in subset if base[x]!=st[x]]
  fields=['Instruction Count','Code size','Estimated cycles stalled on SY','Estimated cycles stalled on SS','LDP Count','STP Count']
  win=[x for x in delta if all(base[x][f]>=st[x][f] for f in fields) and base[x]['Max Waves Per Core']<=st[x]['Max Waves Per Core'] and st[x]['Instruction Count']*100<=base[x]['Instruction Count']*95]
  result[group]=dict(changed=len(delta),within=win,regressed=sum(st[x]['Instruction Count']>base[x]['Instruction Count'] for x in delta),delta={f:sum(st[x][f]-base[x][f] for x in delta) for f in fields})
 results[mode]=result
 print(mode,[(g,r['changed'],len(r['within']),r['regressed'],r['delta']['Instruction Count']) for g,r in result.items()],flush=True)
Path('probes.json').write_text(json.dumps(results,indent=2))


