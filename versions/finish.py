from pathlib import Path
import json,subprocess
w=Path('xnu-v64').resolve()
r=json.loads((w/'obj/DEVELOPMENT_ARM64_BCM2837/osfmk/DEVELOPMENT/thread.o.json').read_text().strip().rstrip(','))
args=r['arguments']
args[0]='/usr/bin/clang-21'
out=w/'v64_dev_stubs.o'
args[args.index(r['file'])]=str(w/'v64_dev_stubs.c')
for key in ('-o','-MF','-MJ'):
 if key in args:args[args.index(key)+1]=str(out)+('' if key=='-o' else key)
subprocess.run(args,cwd=r['directory'],check=True)
p=w/'link-v64.filelist'
lines=p.read_text().splitlines()
if str(out) not in lines:p.write_text('\n'.join(lines+[str(out)])+'\n')
