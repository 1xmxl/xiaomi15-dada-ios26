"""Compile the actual staged routines with host interfaces, without any device access."""
from pathlib import Path
from build_vm import build
import re
work=Path(__file__).resolve().parent
src=work.parent/'src'
dst=work.parent/'host109'
dst.mkdir(exist_ok=True)
def body(s,start):
    pos=s.index(start)
    return s[pos:s.index('\n}',pos)+2]+'\n'
def cut(s,left,right):
    i=s.index(left)
    return s[i:s.index(right,i)]
def emit(name,text):
    (dst/name).write_text(text,encoding='utf8',newline='\n')
inc=src/'bsd/dev/v103_sensors_inc'
sens=(inc/'annibale_sensors_v103.c').read_text()
ssc=(inc/'annibale_sensors_ssc.inc').read_text()
hdr=(src/'bsd/sys/annibale_sensors.h').read_text()
text='struct quiet111{bool dark;}; static struct quiet111 q111; static void quiet111_reset(struct quiet111 *p,bool d){p->dark=d;}\n#define D110_SAMPLE(k) ((void)0)\n'+cut(hdr,'struct annibale_accel_snapshot_v1 {','#define ANNIBALE_SENSORS_GET_MAG_V1')+next(x for x in hdr.splitlines() if x.startswith('#define ANNIBALE_SENSORS_GET_MAG_V1'))+'\n'
text+=cut(hdr,'struct annibale_motion_snapshot_v2 {','#define ANNIBALE_SENSORS_SET_SPU_ID')
text+=next(x for x in hdr.splitlines() if x.startswith('#define ANNIBALE_SENSORS_WAIT'))+'\n'
text+=cut(ssc,'struct ssc_suid {','static struct annibale_qrtr_port')
text+=next(x for x in ssc.splitlines() if x.startswith('static struct ssc_suid ssc_als_suid'))+'\n'
text+=cut(ssc,'static struct ssc_motion_stream {','static int\nssc_motion_snapshot')
text+='#define motion_reset112(why,dark) ((void)0)\n'
text+=body(ssc,'static int\nssc_motion_snapshot')+body(ssc,'static void\nssc_follow_demand')
text+=body(sens,'static void\nsensor_reported_locked')
text+='static int get(unsigned long cmd, void *data) { switch (cmd) {\n'
text+=cut(sens,'case ANNIBALE_SENSORS_GET_ACCEL_V1:', 'case ANNIBALE_SENSORS_GET_ENVIRONMENT_V1:')
text+=cut(sens,'case ANNIBALE_SENSORS_WAIT:','case ANNIBALE_SENSORS_PROX_MODE:')
text+='default: return ENOTTY; } }\n'
for ax in ('gyro','mag'):
    assert 'motion_service_enabled || '+ax+'_diag_enabled == 1' in ssc
    assert '!motion_service_enabled && '+ax+'_diag_enabled != 1' in ssc
assert 'PE_parse_boot_argn("dada_imu_orient", &motion_service_enabled' in sens
emit('sensors.inc',text)
pe=(src/'iokit/Kernel/GenericARMPE.cpp').read_text()
assert (work/'image4_v109.inc').read_text() in pe
start=pe.index('GenericARMPE::start(IOService')
assert start < pe.index('super::start(provider)',start) < pe.index('publishImage4Properties();',start) < pe.index('registerService();',start)
poster=(work/'inject_poster26.c').read_text()
# Substitute only the runtime message dispatch with typed mocks. Keep the actual
# filtering branches, IMP loads, callback forwarding and setter decision intact.
test=body(poster,'static id\nrw_poster_filter_descriptors_dict')+body(poster,'static void\nrw_pbf_basic_fetch_layout')
for cast,fn in [('id (*)(id, SEL)','object'),('unsigned long (*)(id, SEL)','count'),
    ('id (*)(id, SEL, unsigned long)','index_or_cap'),('id (*)(id, SEL, id)','lookup'),
    ('id (*)(id, SEL, rw_nsrange_t)','slice'),('void (*)(id, SEL, id, id)','insert')]:
    test=test.replace('(('+cast+')objc_msgSend)',fn)
assert 'objc_msgSend' not in test
test+=body(poster,'static bool\nrw_install_basic')
emit('poster.inc',test)
files=[work/s for s in ['image4_v109.inc','inject_poster26.c','test_poster109.c','test_sensors109.c','test_image4_109.cpp']]
files+=[dst/'sensors.inc',dst/'poster.inc']
script=r"""
set -eu
flags="-O1 -g -no-pie -pthread -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all"
for name in test_poster109 test_sensors109; do
  gcc -std=gnu11 $flags "$name.c" -o "$name"
  ./"$name"
done
g++ -std=c++17 $flags test_image4_109.cpp -o img
./img
gcc -std=gnu11 -g -O1 -no-pie -pthread -fsanitize=thread test_sensors109.c -o sensor-tsan
tries=0
while :; do
  if TSAN_OPTIONS=halt_on_error=1 ./sensor-tsan > ts.log 2>&1; then cat ts.log; break; else rc=$?; fi
  tries=$((tries+1))
  if [ "$tries" -ge 12 ] || ! grep -q 'unexpected memory mapping' ts.log; then cat ts.log; exit "$rc"; fi
done
echo 'PASS V109 ASan UBSan and sensors TSan' > ok
"""
print(build(files,script,['ok'])['ok'].decode())
