from pathlib import Path
import sys
v85=Path.cwd().parent/'dada-port85'
s=(v85/'build85.py').read_text()
exec(s[:s.index('hdr=')])
exec(s[s.index('def link('):s.index("link('display'")].replace("target=='cell'","target in ('perf','gpu','cell')").replace("+'85-kernel'","+'86-kernel'").replace("if f.name not in names","if f.name.removeprefix('port85-') not in names"))
target=sys.argv[1]
base=list(map(Path,(v85/('perf.filelist' if target!='cell' else 'cell.filelist')).read_text().splitlines()))
def compile86(unit,source,txt):
 path=Path(cc((unit,source,txt,['-I',str(rm/'added/bsd'),'-I',str(rm/'added/bsd/dev')]))[1])
 return path
if target=='cell':
 added=[unit(name,(v85/'p82'/name).read_text()) for name in ('hakios_bb_qmux.c','HakiosBaseband.cpp','hakios_ipa_v55.c')]
 link(target,added)
 sys.exit()
g='hakios_dada_gpu.c'
donor=(w/'donor'/g).read_text()
cpu=(v85/'hakios_dada_cpu.c').read_text()
extra=[]
if target=='perf':
 orig=(root/'dada-v66/gpu-submit.c').read_text()
 code=orig
 def rep(a,b):
  global code
  assert code.count(a)==1,a
  code=code.replace(a,b)
 helper=donor[donor.index('static inline bool\ngpu_panel_is_dark'):].split('\n}')[0]+'\n}\n'
 getter=donor[donor.index('uint64_t hakios_dada_gpu_total_submits(void);'):].split('\n}')[0]+'\n}\n'
 rep('#define RINGS                   2','#define RINGS                   2\nstatic uint64_t gpu_total_submits[RINGS];\n'+helper+getter)
 rep('preempt_stat.submitted[r]++;','preempt_stat.submitted[r]++;\n\t__atomic_add_fetch(&gpu_total_submits[r], 1ull, __ATOMIC_RELAXED);')
 rep('if (++fence == 0) {\n\t\tfence = 1;\n\t}','if (++fence == 0) {\n\t\tfence = 1;\n\t}\n\t__atomic_add_fetch(&gpu_total_submits[0], 1ull, __ATOMIC_RELAXED);')
 hint=donor[donor.index('if (!panel_dark && (burst_hit || r1_launch_now'):].split('\n\treturn ticket;')[0]
 hint=hint.replace('!panel_dark && (burst_hit || r1_launch_now || (r == 1u && count >= 4u))','r == 1u && count >= 4u && !gpu_panel_is_dark()')
 rep('\treturn ticket;\n}\n\n/* Linux\'s a7xx_submit','\t'+hint+'\n\treturn ticket;\n}\n\n/* Linux\'s a7xx_submit')
 diff('perf-'+g,orig,code)
else:
 assert target=='gpu'
 code=donor
 cpp=(w/'donor/RedwoodGPU.cpp').read_text()
 cpp2=cpp.replace('2048ull << 20','512ull << 20').replace('/* 2 GiB: matches MTLDevice.maxBufferLength & 15.5 GiB Adreno 830 SMMU */','/* Dada V85 per-buffer limit */')
 cpp2=cpp2.replace('static uint64_t\nmicrosecondsUntil(const struct msm_timespec * when)','static TUNABLE(uint32_t, gGPUFenceUptime, "gpu_fence_uptime", 1);\nstatic uint64_t\nmicrosecondsUntil(const struct msm_timespec * when, bool uptime=false)').replace('waitOver(const struct msm_timespec * when, uint32_t fence)','waitOver(const struct msm_timespec * when, uint32_t fence, bool uptime=false)')
 for pos in ['microsecondsUntil(const struct msm_timespec','waitOver(const struct msm_timespec']:
  start=cpp2.index(pos)
  end=cpp2.index('\n}',start)
  cpp2=cpp2[:start]+cpp2[start:end].replace('mach_continuous_time()','uptime ? mach_absolute_time() : mach_continuous_time()')+cpp2[end:]
 cpp2=cpp2.replace('microsecondsUntil(&r.waitFence.timeout)','microsecondsUntil(&r.waitFence.timeout, gGPUFenceUptime)').replace('waitOver(&r.waitFence.timeout, r.waitFence.fence)','waitOver(&r.waitFence.timeout, r.waitFence.fence, gGPUFenceUptime)')
 diff('RedwoodGPU.cpp',cpp,cpp2)
 extra.append(unit('RedwoodGPU.cpp',cpp2))
for name in re.findall(r'^#define (hakios_dada_gpu_\w+) ',cpu,re.M):
 if name+'(' in code:
  decl=re.search(r'extern\s+([a-zA-Z0-9_]+)\s+'+name+r'\s*\(([^;]*)\)\s*__attribute__\(\(weak\)\);',(v85/'donor.c').read_text()).group()
  cpu=re.sub('^#define '+name+r' .*?\n','',cpu,flags=re.M)
  anchor='extern bool hakios_dada_gpu_set_speed'
  if anchor not in cpu:anchor='extern bool hakios_dada_panel_is_off'
  assert anchor in cpu
  cpu=cpu.replace(anchor,decl+'\n'+anchor,1)
diff(target+'-cpu.c',(v85/'hakios_dada_cpu.c').read_text(),cpu)
gp=compile86('bsd/DEVELOPMENT/hakios_dada_gpu.o','bsd/dev/'+g,code)
cp=compile86('bsd/DEVELOPMENT/hakios_dada_cpu.o','bsd/dev/hakios_dada_cpu.c',cpu)
for ob,fn in [(gp,'_hakios_dada_cpu_gpu_burst_hint'),(cp,'_hakios_dada_gpu_total_submits')]:
 assert fn in sp.check_output(['llvm-nm','-u',ob],text=True)
link(target,[gp,cp]+extra)

