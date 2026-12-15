from pathlib import Path
exec((Path(__file__).resolve().parent/'irprobe79.py').read_text().split('# Force alternate')[0])
import time,statistics
raw=(src/'ir3_sched.c').read_text()
ss=raw.replace('ctx->remaining_tex >= 32','ctx->remaining_tex > 0')
src2=s.replace('!q->stp_count && !q->ldp_count &&','''q->stp_count <= old->stp_count && q->ldp_count <= old->ldp_count &&
                (q->stp_count + q->ldp_count) * 100u <= (old->stp_count + old->ldp_count) * 90u &&''')
assert ss!=raw and src2!=s
compile('ir3_shader','choose',src2)
compile('ir3_sched','release',ss)
link('chosen',['choose','release'])
patch=''
for path in sorted(d.glob('gated-original-*')):
 fn=path.name.removeprefix('gated-original-')
 text={'ir3_shader.c':src2,'ir3_sched.c':ss}.get(fn,(src/fn).read_text())
 patch+=''.join(difflib.unified_diff(path.read_text().splitlines(True),text.splitlines(True),'a/src/freedreno/ir3/'+fn,'b/src/freedreno/ir3/'+fn))
(w/'candidate-ir3-79.diff').write_text(patch)
def compare(before,after):
 assert before.keys()==after.keys()
 diff=[x for x in before if before[x]!=after[x]]
 fields=['Instruction Count','Code size','STP Count','LDP Count','Estimated cycles stalled on SY','Estimated cycles stalled on SS']
 for k in diff:
  assert all(before[k][f]>=after[k][f] for f in fields) and before[k]['Max Waves Per Core']<=after[k]['Max Waves Per Core'],k
  assert after[k]['Instruction Count']*100<=before[k]['Instruction Count']*95
 return dict(n=len(before),changed=diff,delta={key:sum(after[x][key]-before[x][key] for x in diff) for key in fields})
res={}
def run_set(tag,inputs):
 a=stats('base',inputs);b=stats('chosen',inputs)
 for what in ['base','chosen']:Path(what+'.tsv').rename(tag+'-'+what+'.tsv')
 res[tag]=compare(a,b)
 print(tag,len(a),len(res[tag]['changed']),res[tag]['delta'],flush=True)
for x,y in [(8,4),(8,8),(16,8),(4,4),(16,16)]:
 env.update(TGX=str(x),TGY=str(y))
 run_set(f'matrix-{x}x{y}',files)
env.update(TGX='8',TGY='8')
run_set('full',sorted(str(x) for x in (d/'all').glob('*.spv')))
env['TIMING']='1'
cost={'base':[],'chosen':[]}
for i in range(5):
 for t in (['base','chosen'] if i%2==0 else ['chosen','base']):
  env['IR79_LIB']=str(lab/(t+'.so'))
  totals=run(['./verify',*files])
  rows=totals.splitlines()
  assert len(rows)==78
  cost[t].append(sum(int(x.split('\t')[1]) for x in rows))
res['compile_ns']=cost
print({k:statistics.median(v) for k,v in cost.items()},flush=True)
(w/'selection79.json').write_text(json.dumps(res,indent=2))
