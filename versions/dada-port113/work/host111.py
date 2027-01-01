"""Execute exact V111 headers and extracted governor paths on the offline build VM."""
from pathlib import Path
import re
from build_vm import build
w=Path(__file__).resolve().parent
b=w.parent
d=b/'src/bsd/dev'
t=b/'host111'
t.mkdir(exist_ok=True)
files=[w/'test111.c',b/'host110/cpu.inc']
for f in ('top111.h','motion111.h','cpu111.h','caps111.h','net111.h','surface111.h','dada_perf.h'):
    p=(b/'src/iokit/Kernel' if f=='surface111.h' else b/'src' if f=='dada_perf.h' else d)/f
    assert p.read_bytes()==(w/f).read_bytes()
    files.append(p)
s=(d/'hakios_dada_cpu.c').read_text('utf8')
baseline=Path('F:/15ios/v110-build/src/bsd/dev/hakios_dada_cpu.c').read_text('utf8')
def func(s,n):
    a=s.index('\n'+n+'(')
    return s[s.rfind('\n',0,a)+1:s.index('\n}',a)+2]+'\n'
defs='\n'.join(l for l in s.splitlines() if l.startswith(('#define DADA_PRIME_RAMP_HOT_','#define DADA_PRIME_SOFT_','#define DADA_PRIME_DAMP_COOL_','#define DADA_THERM_W66_','#define DADA_BOOT_THERM_WINDOW_')))+'\n'
a=s.index('struct dada_therm_smooth_state_w66 {')
defs+=s[a:s.index('};',a)+2]+'\n'
for n in ('dada_batt_therm_tier_w66','dada_cpu_prime_ramp_damp_lvl_w24','dada_cpu_prime_ramp_damp_lvl_w46'):
    assert func(s,n)==func(baseline,n)
    defs+=func(s,n)
for n in ('dada_cpu_prime_sc_turbo_cap_w52','dada_cpu_thermal_soft_cap_lvl_w46'):
    assert func(s,n)==func(baseline,n)
(t/'governor111.inc').write_text(defs,encoding='utf8',newline='\n')
files.append(t/'governor111.inc')
sc=d/'v103_sensors_inc'
ss=(sc/'annibale_sensors_ssc.inc').read_text('utf8')
assert ss.index('++stream->sample.sequence') < ss.index('quiet111_report(')
assert ss.count('record_environment_locked(')==3 and 'sensor_reported_locked();' in (sc/'annibale_sensors_ssc_extra.inc').read_text('utf8')
assert 'quiet111_reset(&q111' in (sc/'annibale_sensors_ssc_extra.inc').read_text('utf8')
core=(sc/'annibale_sensors_v103.c').read_text('utf8')
a=core.index('case ANNIBALE_SENSORS_WAIT: {')
z=core.index('case ANNIBALE_SENSORS_PROX_MODE:',a)
a1=core.index('static void\nsensor_reported_locked(void)')
code=core[a1:core.index('\n}',a1)+2]+'\n'
code+='static int kernel_wait(void *data) {\n'+core[core.index('{',a):z]+'}\n'
assert 'sensor_reports++;' in code and 'lck_mtx_sleep' in code
(t/'wait111.inc').write_text(code,encoding='utf8',newline='\n')
files.append(t/'wait111.inc')
for token in ('if (!mode111) motion_service_enabled=0;', 'mode111>2', '"sensors_v2_mode"','"sv"'):
    assert token in core
assert 'mode111==1 && motion_service_enabled' in ss
assert 'if (!now111 || quiet111_report' in ss
assert 'if (!motion_service_enabled && gyro_diag_enabled != 1)' in ss
assert 'if (!motion_service_enabled && mag_diag_enabled != 1)' in ss
print(build(files,r'''
set -eu
for cc in gcc clang-14; do
 $cc -O1 -g -std=gnu11 -Wall -Wextra -Werror -no-pie -pthread -fsanitize=address,undefined -fno-sanitize-recover=all test111.c -o t111
 echo "$cc ASan UBSan"
 ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 ./t111
done
gcc -O1 -g -no-pie -pthread -fsanitize=thread test111.c -o t111-tsan
n=0
while :; do
 if TSAN_OPTIONS=halt_on_error=1 ./t111-tsan >ts.log 2>&1; then cat ts.log; break; else rc=$?; fi
 n=$((n+1))
 if [ "$n" -ge 12 ] || ! grep -q 'unexpected memory mapping' ts.log; then cat ts.log;exit "$rc";fi
done
echo "PASS V111 ASan UBSan GCC + Clang and GCC TSan" > ok
''',['ok'])['ok'].decode())
