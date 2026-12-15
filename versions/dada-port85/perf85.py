from pathlib import Path
s=Path('build85.py').read_text()
exec(s[:s.index('hdr=')])
exec(s[s.index('base=['):s.index('gpu=[')])
exec(s[s.index('def link('):s.index("link('display'")].replace("target=='cell'","target in ('perf','radio')"))
idle=Path('idle85.c').read_text()
i='osfmk/arm64/hakios_cpu_idle.c'
code=idle+'''
bool hakios_should_promote_running_thread(int cpu, uint64_t idle_map, int pri);
bool hakios_should_promote_running_thread(int cpu, uint64_t idle_map, int pri) {
 return hakios_should_migrate_perf_to_prime(cpu, idle_map, pri, false);
}
'''
io=Path(cc(('osfmk/DEVELOPMENT/hakios_cpu_idle.o',i,code,[]))[1])
cpu=Path('donor.c').read_text()
# Use the donor's NULL branch for optional hooks absent from the Xiaomi kernel.
unavailable=re.findall(r'^  "_(\w+)", referenced',Path('weak.log').read_text(),re.M)
for name in unavailable:
 if name in idle and (name.startswith('hakios_cpu_idle_') or name=='hakios_prime_sched_stats_w46'):continue
 pat=r'extern\s+([a-zA-Z0-9_]+)\s+'+name+r'\s*\(([^;]*)\)\s*__attribute__\(\(weak\)\);'
 decls=re.findall(pat,cpu)
 assert decls,name
 ret,args=decls[0]
 args=" ".join(args.split())
 cpu=re.sub(pat,'',cpu)
 cpu='#define '+name+' (('+ret+' (*)('+args+'))0)\n'+cpu
path=Path(cc(('bsd/DEVELOPMENT/hakios_dada_cpu.o','bsd/dev/hakios_dada_cpu.c',cpu,['-I',str(rm/'added/bsd')]))[1])
base=list(map(Path,Path('cell.filelist').read_text().splitlines()))
link('perf',[path,io])
