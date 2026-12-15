from base95 import *
import sys
def cell(d,f,src,hdr):
 d.mkdir(exist_ok=True);cc.__globals__['WORK']=d
 cpp=f.endswith('.cpp')
 target='iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo' if cpp else 'bsd/DEVELOPMENT/hakios_dada_dpu.o'
 path=P(cc((target,('iokit/Kernel/' if cpp else 'bsd/dev/')+f,src,['-I',str(hdr),'-I',str(hdr/'dev')]))[1])
 dst=d/('port85-'+P(f).stem+path.suffix);path.replace(dst)
 return dst
units=['redwood_input.c','hakios_bb_efs.c','hakios_bb_qmux.c','HakiosBaseband.cpp','hakios_nx789j_modem.c']
assert len(files)==1146 and all(h(p)==manifest[str(p)] for p in files)
def prior(p):return next(f for f in files if p.name==f.name)
def makeufs(d,c):
 d.mkdir(exist_ok=True)
 cc.__globals__['WORK']=d
 return P(cc(('bsd/DEVELOPMENT/redwood_ufs.o','bsd/dev/redwood_ufs.c',c,[]))[1])
if 'baseline' in sys.argv:
 assert h(makeufs(w/'control',(w/'orig/redwood_ufs.c').read_text()))==h(prior(P('redwood_ufs.o')))
 for f in units:
  p=cell(w/'control',f,(w/'orig'/f).read_text(),w/'include')
  print(f,h(p)==h(prior(p)),flush=True)
  assert h(p)==h(prior(p))
 assert h(cpu('dada-port96c/control',(base/'hakios_dada_cpu.c').read_text()))==h(prior(P('hakios_dada_cpu.o')))
 print('PASS original 7 objects')
 sys.exit()
objs=[cpu('dada-port96c',P('hakios_dada_cpu.c').read_text())]
for f in units: objs.append(cell(w,f,P(f).read_text(),w/'newinc'))
objs.append(makeufs(w,P('redwood_ufs.c').read_text()))
for p in objs:
 def undef(f):return set(sp.check_output(['llvm-nm','-u',f],text=True).splitlines())
 print(p.name,'extra symbols',sorted(undef(p)-undef(prior(p))))
 assert h(p)!=h(prior(p))
 assert not any('ufs_write' in n for n in undef(p))
seq=[next((p for p in objs if p.name==f.name),f) for f in files]
assert len(set(seq)-set(files))==7
a=link('perf96',seq);assert link('perf96',seq)==a
syms=sp.check_output(['llvm-nm','perf96-kernel'],text=True)
for k in ['_hakios_bb_bridge_start','_hakios_bb_efs_load','_hakios_bb_qmux_from_host','_hakios_nx789j_modem_init','_governor_thread','_hakios_bb_bridge_qrtr_rx']:
 assert k in syms
print('PASS rebuilt 7, 1139 unchanged, double link')

