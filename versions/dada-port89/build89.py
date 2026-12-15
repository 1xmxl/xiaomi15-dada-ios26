from pathlib import Path
s=Path('../dada-port85/build85.py').read_text()
exec(s[:s.index('hdr=')])
exec(s[s.index('def link('):s.index("link('display'")].replace("target=='cell'","target=='merged'").replace("+'85-kernel'","+'89-kernel'").replace("if f.name not in names","if f.name.removeprefix('port85-') not in names"))
rm=root/'dada-port86/rm/patches/xnu-12377'
base=list(map(Path,(root/'dada-port88/merged.filelist').read_text().splitlines()))
old=json.loads((root/'dada-port88/merged.json').read_bytes())
for i in base:assert hashlib.sha256(i.read_bytes()).hexdigest()==old[str(i)],i
cpu0=(root/'dada-port87/hakios_dada_cpu.c').read_text()
assert cpu0.count('is_nx789j_board(')==5
cpu=cpu0.replace('is_nx789j_board(', 'dada_uses_rm_governor(').replace('extern const char *hakios_soc_device(void);','''extern const char *hakios_soc_device(void);
extern bool hakios_soc_is_sm8750(void);

/* Governor only. Do not change hardware discovery or report active cooling on dada. */''')
cpu=cpu.replace('return dev != NULL && strcmp(dev, "nx789j") == 0;', '''return dev != NULL && (strcmp(dev, "nx789j") == 0 ||
	    (strcmp(dev, "dada") == 0 && hakios_soc_is_sm8750()));''')
assert cpu.count('hakios_soc_is_sm8750()')==1
diff('hakios_dada_cpu.c',cpu0,cpu)
cp=Path(cc(('bsd/DEVELOPMENT/hakios_dada_cpu.o','bsd/dev/hakios_dada_cpu.c',cpu,['-I',str(rm/'added/bsd')]))[1])
units=[cp]
for name in ['osfmk/arm/pmap/pmap.c','osfmk/arm/arm_init.c']:
 pt=Path('arm64-perf-w51.patch').read_text().split('--- a/'+name)[1].split('diff --git')[0]
 pf=Path(Path(name).name+'.patch')
 pf.write_text('--- a/'+name+pt)
 delta=sp.check_output(['patch','--fuzz=0','--batch','-s','-o','-',str(src/name),str(pf)],text=True)
 extra=['-Xclang','-target-feature','-Xclang','+tlb-rmi','-D__ARM_RANGE_TLBI__=1'] if name.endswith('/pmap.c') else []
 units.append(Path(cc(('osfmk/DEVELOPMENT/'+Path(name).stem+'.o',name,delta,extra))[1]))
exec(Path('fb89.py').read_text())
assert all(sum(f.name==file.name for f in base)==1 for file in units)
link('merged',units)
assert len(base)==len(Path('merged.filelist').read_text().splitlines())
sym=sp.check_output(['llvm-nm','merged89-kernel'],text=True)
for n in ['_hakios_battmgr_telemetry','_redwood_battery_temperature','_hakios_soc_is_sm8750','_gARM_FEAT_TLBIRANGE','_hakios_should_migrate_perf_to_prime','_hakios_pick_idle_cpu']:
 assert n in sym,n
dis=sp.check_output(['llvm-objdump','-d','--mattr=+tlb-rmi','pmap.o'],text=True)
lines=[i for i in dis.splitlines() if re.search(r'tlbi\s+r|ID_AA64ISAR0_EL1',i)]
assert any('ID_AA64ISAR0_EL1' in i for i in lines) and any('tlbi' in i for i in lines),lines
Path('range89.log').write_text('\n'.join(lines))
print('PASS',len(lines),'range/CPU feature sites')

