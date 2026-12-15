from pathlib import Path
import subprocess as sp,difflib,shutil,sys
p=Path('rm/scripts/kernel')
for f in ['test_sysopt_w29_host.py','test_gpu_cpu_w23e_host.py']:
 a=Path(f).read_text()
 b=a.replace('hakios_should_override_idle_hint_v54(hint_cpu, idle_map, pmask, pri, mode, dark, touch)','hakios_should_override_idle_hint_w46(hint_cpu, idle_map, pmask, pri, mode, dark, touch, cburst)').replace('hakios_pick_idle_cpu_v54(idle_map, pmask, pri, mode, rr_cursor, dark, touch)','hakios_pick_idle_cpu_w46(idle_map, pmask, pri, mode, rr_cursor, dark, touch, cburst)').replace('gpu_s)) == 15','gpu_s)) == 16\n    assert \'gpu_iocoher_arg, "dadagpu_iocoher", 1\' in gpu_s')
 assert b!=a
 (p/f).write_text(b)
 Path(f+'.port.patch').write_text(''.join(difflib.unified_diff(a.splitlines(True),b.splitlines(True))))
for f in sorted(p.glob("test*.py")):
 log=Path(f.stem+'.final.log')
 ret=sp.run([sys.executable,str(f)],stdout=log.open('w'),stderr=sp.STDOUT)
 print(f.stem,ret.returncode,log.read_text()[-260:] if ret.returncode else 'PASS',flush=True)
