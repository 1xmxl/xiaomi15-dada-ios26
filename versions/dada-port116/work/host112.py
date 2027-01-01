from pathlib import Path
from build_vm import build
from flow_report import samples112
w=Path(__file__).resolve().parent
b=w.parent
mock=b/'mockhooks.inc'
mock.write_text((w/'hooks112.inc').read_text('utf8').split('static void install112')[0],encoding='utf8',newline='\n')
files=[mock]+[w/k for k in ('test112.c','stats113.h','gate112.h','sample112.h','capture112.inc','motion111.h','motion112.h','net111.h','peak112.h','poll112.h')]
for f in files[-5:]:assert f.read_bytes()==(b/'src/bsd/dev'/f.name).read_bytes()
burst=(w/'burst112.inc').read_text()
assert burst.count('write(fd112,')==1 and 'fd112=fd<0?2:fd;' in burst
assert all(op not in mock.read_text() for op in ('dladdr','malloc','printf','write('))
line='D112 S p=247 t=100 r=1 n=2 h=b frame'
assert len(list(samples112('\n'.join((line,line,line.replace('r=1','r=2'),line.replace('p=247','p=9'),line.replace('n=2','n=3'))))))==4
print('PASS per-process/round/sequence duplicate suppression, single log sink')
print(build(files,r'''
set -eu
for cc in gcc clang-14; do
 $cc -std=gnu11 -O1 -g -Wall -Wextra -Werror -no-pie -pthread -fsanitize=address,undefined -fno-sanitize-recover=all test112.c -o test112
 echo "$cc ASan UBSan"
 ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 ./test112
done
gcc -std=gnu11 -O1 -g -no-pie -pthread -fsanitize=thread test112.c -o t112
n=0
while :; do
 if TSAN_OPTIONS=halt_on_error=1 ./t112 > ts.log 2>&1;then cat ts.log;break;else rc=$?;fi
 n=$((n+1))
 if [ "$n" -ge 12 ] || ! grep -q 'unexpected memory mapping' ts.log;then cat ts.log;exit "$rc";fi
done
echo 'PASS V112 GCC/Clang ASan UBSan + GCC TSan' > ok
''',['ok'])['ok'].decode())
