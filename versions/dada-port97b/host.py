import subprocess as sp,sys,shutil
from pathlib import Path as P
for n in ['test.py','test_rx.py','test_guard.c','hakios_dada_wifi.c','HakiosBaseband.cpp']:shutil.copyfile(P('../dada-port97')/n,P(n))
s=P('../dada-port96h/board.py').read_text().replace(' if(!strcmp(key,"CE0"))', ' if(!strcmp(key,"ACV")){assert(!keep&&x==y&&x<=1);return !(fail&32);}\n if(!strcmp(key,"CE0"))').replace('<32;','<64;').replace('31&','63&').replace('mask,31,','mask,63,').replace('2048 RPMh','8192 RPMh')
P('board.py').write_text(s)
for f in ['board','test_rx','test']:sp.run([sys.executable,f+'.py'],check=True)
sp.run([sys.executable,'-m','ziglang','cc','-O2','-UNDEBUG','-I../dada-port96c/newinc','-I../dada-port96c/newinc/sys','test_guard.c','-o','tmp/guard.exe'],check=True)
sp.run(['tmp/guard.exe'],check=True)
