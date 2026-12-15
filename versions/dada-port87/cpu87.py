from pathlib import Path
s=Path('../dada-port85/build85.py').read_text()
exec(s[:s.index('hdr=')])
exec(s[s.index('def link('):s.index("link('display'")].replace("target=='cell'","target=='gpu'").replace("+'85-kernel'","+'87-kernel'").replace("if f.name not in names","if f.name.removeprefix('port85-') not in names"))
v86=root/'dada-port86-gpu';rm=v86/'rm/patches/xnu-12377'
base=list(map(Path,(v86/'gpu.filelist').read_text().splitlines()))
code=Path('donor/psci_smp.c').read_text()
for ret,fn,args in [('bool','redwood_ufs_core0_is_suspended','void'),('void','redwood_ufs_set_c0_xnu_idle','uint32_t idle'),('void','hakios_fb_touch_kick','void')]:
 a=f'extern {ret} {fn}({args}) __attribute__((weak));'
 assert a in code
 code=code.replace(a,f'#define {fn} (({ret} (*)({args}))0)')
diff('psci_smp.c',Path('donor/psci_smp.c').read_text(),code)
psci=Path(cc(('osfmk/DEVELOPMENT/psci_smp.o','osfmk/arm64/psci_smp.c',code,['-I',str(w/'donor')]))[1])
cpu=(v86/'hakios_dada_cpu.c').read_text()
donor=(root/'dada-port85/donor.c').read_text()
hooks=re.findall(r'^#define ((?:psci_|hakios_psci_)\w+) ',cpu,re.M)
assert len(hooks)==9
for name in hooks:
 assert name+'(' in code
 decl=re.search(r'extern\s+([a-zA-Z0-9_]+)\s+'+name+r'\s*\(([^;]*)\)\s*__attribute__\(\(weak\)\);',donor).group()
 cpu=re.sub('^#define '+name+r' .*?\n','',cpu,flags=re.M)
 anchor='extern bool hakios_dada_gpu_set_speed'
 cpu=cpu.replace(anchor,decl+'\n'+anchor,1)
diff('cpu87.c',(v86/'hakios_dada_cpu.c').read_text(),cpu)
cp=Path(cc(('bsd/DEVELOPMENT/hakios_dada_cpu.o','bsd/dev/hakios_dada_cpu.c',cpu,['-I',str(rm/'added/bsd')]))[1])
sched=(src/'osfmk/kern/sched_prim.c').read_text()
s2=sched.replace('extern bool hakios_should_promote_running_thread(int cpu, uint64_t idle_map, int pri);','extern bool hakios_should_migrate_perf_to_prime(int cpu, uint64_t idle_map, int pri, bool count_mig);').replace('hakios_should_promote_running_thread(processor->cpu_id, idle, pri);','hakios_should_migrate_perf_to_prime(processor->cpu_id, idle, pri, false);')
s2=s2.replace('promote_to_prime = hakios_sched_promote_current(pset, processor, thread);','''extern bool hakios_should_migrate_perf_to_prime(int cpu, uint64_t idle_map, int pri, bool count_mig);
			if (!avoid_processor && thread->bound_processor == PROCESSOR_NULL && thread->sched_pri < BASEPRI_RTQUEUES) {
				promote_to_prime = hakios_should_migrate_perf_to_prime(processor->cpu_id,
				    pset->cpu_state_map[PROCESSOR_IDLE] & pset->recommended_bitmask,
				    MAX(thread->base_pri, thread->sched_pri), true);
			}''')
assert 'idle, pri, false)' in s2 and 'thread->sched_pri), true)' in s2
diff('sched_prim.c',sched,s2)
schedobj=Path(cc(('osfmk/DEVELOPMENT/sched_prim.o','osfmk/kern/sched_prim.c',s2,[]))[1])
link('gpu',[psci,cp,schedobj])
syms=sp.check_output(['llvm-nm','gpu87-kernel'],text=True)
for name in hooks:assert ' _'+name+'\n' in syms
print('verified',hooks)
