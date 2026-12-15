from base96d import *
import sys
exec('def cell('+ (base/'build96.py').read_text().split('def cell(')[1].split('units=')[0])
assert len(files)==1146 and all(h(p)==manifest[str(p)] for p in files)
control='control' in sys.argv
objs=[]
for f in sorted((w/'orig').glob('*.c')):
 p=cell(w/'control' if control else w,f.name,(f if control else w/f.name).read_text(),base/'newinc')
 old=next(i for i in files if i.name==p.name)
 print(f.name,h(p)==h(old),flush=True)
 if control:continue
 assert h(p)!=h(old)
 assert 'ufs_write' not in sp.check_output(['llvm-nm','-u',p],text=True)
 objs.append(p)
if control:sys.exit()
seq=[next((p for p in objs if p.name==f.name),f) for f in files]
assert len(set(seq)-set(files))==4
a=link('radio96d',seq);assert link('radio96d',seq)==a
syms=sp.check_output(['llvm-nm','radio96d-kernel'],text=True)
for k in ['_hakios_bb_bridge_start','_hakios_bb_efs_load','_hakios_bb_qmux_from_host','_hakios_nx789j_modem_init','_governor_thread','_hakios_bb_bridge_qrtr_rx','_redwood_mpss_fat_info','_hakios_dada_fw_check']:assert k in syms,k
print('PASS 1142 unchanged, double link')
