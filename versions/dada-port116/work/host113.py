from pathlib import Path
from build_vm import build
from flow_report import samples112
from profiles113 import init_header
w=Path(__file__).resolve().parent
base=w.parent
h=base/'init-src/profile113.h'
assert h.read_text('ascii')==init_header()
files=[h]+[w/n for n in ('test113.c','ssc113.h','gate112.h','poster113.h','sample112.h','stats113.h','motion111.h','motion112.h','poll112.h')]
for n in ('ssc113.h','motion111.h','motion112.h','poll112.h'):
    assert (w/n).read_bytes()==(base/'src/bsd/dev'/n).read_bytes()
p=(w/'inject_poster26.c').read_text()
assert p.count('install_snap113();')==1 and 'if(enabled113()){\n        install_snap113();' in p
assert 'g_pui_patched=(mask==3u)' in p
assert 'gate112(args)' in (w/'poster113.inc').read_text()
# Compile exact factory branch and profile selection under typed host stubs.
f=p[p.index('if (!g_pui_patched) {'):p.index('if (g_is_posterboard && g_v29_poster_fix)',p.index('if (!g_pui_patched) {'))]
c=(base/'init-src/init.c').read_text()
i=c.index('long n=-1;',c.index('int diag112='))
choice=c[i:c.index('if (n < 0)',i)]
m=base/'mock113.inc'
m.write_text('static void apply_factory(void){\n'+f+'}\nstatic void select_profile(int diag112){char conf[4096];\n'+choice+'chosen=n; (void)conf;}\n',encoding='utf8',newline='\n')
files.append(m)
s='D113 P p=9 w=1 n=1 stage=1'
lines=[s,s,s.replace('w=1','w=2'),'D112 S p=9 t=9 r=1 n=1 h=0 proc=SB']
assert len(list(samples112('\n'.join(lines))))==3
print('PASS diag-only constructor, dual controls and separate poster/stack deduplication')
print(build(files,r'''
set -eu
for cc in gcc clang-14; do
 $cc -std=gnu11 -O1 -g -Wall -Wextra -Werror -no-pie -pthread -fsanitize=address,undefined -fno-sanitize-recover=all test113.c -o test113
 echo "$cc ASan UBSan"
 ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 ./test113
done
gcc -std=gnu11 -O1 -g -no-pie -pthread -fsanitize=thread test113.c -o t113
n=0
while :; do
 if TSAN_OPTIONS=halt_on_error=1 ./t113 > ts.log 2>&1;then cat ts.log;break;else rc=$?;fi
 n=$((n+1))
 if [ "$n" -ge 12 ] || ! grep -q 'unexpected memory mapping' ts.log;then cat ts.log;exit "$rc";fi
done
echo 'PASS V113 GCC/Clang ASan UBSan + GCC TSan' > ok
''',['ok'])['ok'].decode())
