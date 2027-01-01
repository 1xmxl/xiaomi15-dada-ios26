from pathlib import Path
from build_vm import build
from flow_report import samples112
import subprocess,sys,tempfile
w=Path(__file__).resolve().parent
files=[w/n for n in ('scene114.h','test114.c','gate112.h')]
src=(w/'scene114.m').read_text()
assert 'dladdr' not in src and 'STRIP112(__builtin_return_address(0))' in src
assert 'static __weak id owners' in src and 'objc_precise_lifetime' in src
assert src.index('if(disabled)return;') < src.index('_dyld_register_func_for_add_image')
assert src.count('method_setImplementation(')==3 and 'if(!installable114(' in src
assert 'orig[ACT])(d,selectors[ACT],scene)' in src and 'get(scene,"delegate")==d' in src
assert 'if(diag){' in src and 'diag=gate112(args)' in src
records=['D112 S p=9 t=272 r=1 n=1 h=0 proc=SpringBoard',
         'D113 P p=9 w=1 n=1 proc=SpringBoard',
         'D114 B p=9 n=1 slot=0 delay=250 fail=3 id=test err=-/0',
         'D114 R p=9 n=2 slot=0 recovered id=test',
         'D114 S p=9 n=3 ms=5001 cpu_us=123 still=1',
         'D114 C p=9 n=4 unseen=0',
         'D114 E p=9 n=5 depth=1 err=domain/1',
         'D114 S p=10 n=3 ms=5001 cpu_us=23 still=1']
assert list(samples112('\n'.join(records+records)))==records
with tempfile.TemporaryDirectory(dir='F:/15ios/tmp') as td:
    paths=[Path(td)/name for name in ('a.log','b.log')]
    for path,rows in zip(paths,[records[:6],records[2:]+records]):
        path.write_text('\n'.join(rows)+'\n')
    result=subprocess.check_output([sys.executable,'-B',str(w/'flow_report.py'),'--samples','--merge',*map(str,paths)],text=True)
    assert result.splitlines()==records,result
print('PASS D112 S / D113 P / D114 B R S C E CLI merge and deduplication, constructor and hook scope')
print(build(files,r'''
set -eu
for cc in gcc clang-14; do
 $cc -std=gnu11 -O1 -g -Wall -Wextra -Werror -no-pie -pthread -fsanitize=address,undefined -fno-sanitize-recover=all test114.c -o test114
 echo "$cc ASan UBSan"
 ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 ./test114
done
gcc -std=gnu11 -O1 -g -no-pie -pthread -fsanitize=thread test114.c -o t114
n=0
while :; do
 if TSAN_OPTIONS=halt_on_error=1 ./t114 > ts.log 2>&1;then cat ts.log;break;else rc=$?;fi
 n=$((n+1))
 if [ "$n" -ge 12 ] || ! grep -q 'unexpected memory mapping' ts.log;then cat ts.log;exit "$rc";fi
done
echo 'PASS V114 GCC/Clang ASan UBSan + GCC TSan' > ok
''',['ok'])['ok'].decode())
