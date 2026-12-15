from mod82 import *
import hashlib,json,shlex,sys
obj=v['XNU_OBJ'];libs=v['LIBS']
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
base=(w.parent/'cache.filelist').read_text().splitlines()
orig=json.loads((root/'dada-v80/inputs80.json').read_text())
for f in base:
 if f in orig:assert hashlib.sha256(Path(f).read_bytes()).hexdigest()==orig[f]
 else:assert Path(f).name=='RM-caches.o'
target=sys.argv[1]
names=['MiniIOMobileFramebuffer.cpo','hakios_dada_dpu.o','MiniAppleARMBacklight.cpo']
if target=='cell':
 names+=['hakios_nx789j_modem.o','hakios_nx789j_tftp.o','hakios_bb_efs.o','hakios_bb_qmux.o','hakios_ipa_v55.o','HakiosBaseband.cpo','hakios_soc.o','redwood_gps.o','redwood_adsp.o','redwood_ufs.o','redwood_image.o','redwood_input.o']
files=[f for f in base if Path(f).name not in names]+[str(w/n) for n in names]
for n in names:
 assert (w/n).is_file(),n
 dis=sp.check_output(['llvm-objdump','-d',w/n],text=True)
 assert not re.findall(r'\t(fadd|fsub|fmul|fdiv|scvtf|ucvtf|fcvtz|fmadd|fmsub|fcmp)\b',dis),n
ls=w/(target+'.filelist');ls.write_text('\n'.join(files)+'\n')
out=w/(target+'82-kernel')
rc=sp.call([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj)
assert not rc
syms=sp.check_output(['llvm-nm',out],text=True)
for name in ['MiniAppleARMBacklightStart','dada_o3_scan_ready','dcs_run','hakios_dada_panel_set_brightness']+(['_hakios_nx789j_modem_init','_hakios_ipa_hw_start'] if target=='cell' else []):
 print(name,name in syms)
print(target,hashlib.sha256(out.read_bytes()).hexdigest(),len(names))
