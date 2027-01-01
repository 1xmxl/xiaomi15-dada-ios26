"""Generate host fixtures from the exact XNU inputs. Only use the local build VM."""
from pathlib import Path
import re,hashlib
from build_vm import build
work=Path(__file__).resolve().parent
root=work.parent
src=root/'src'
dev=src/'bsd/dev'
io=src/'iokit/Kernel'
tests=root/'host110'
tests.mkdir(exist_ok=True)
files=[]
def send(p): files.append(p)
def emit(name,code):
    path=tests/name
    path.write_text(code,encoding='utf8',newline='\n')
    send(path)
def cut(s,a,b):
    i=s.index(a)
    return s[i:s.index(b,i)]
def fn(s,a):
    i=s.index(a)
    return s[i:s.index('\n}',i)+2]+'\n'
def read(p): return p.read_text('utf8')
for f in ('llcc110.h','w58_110.h','wifi110.h','diag110.h','diag110.inc','dada_ranges.h'):
    assert read(work/f)==read(dev/f)
    send(dev/f)
assert read(work/'surface110.h')==read(io/'surface110.h')
send(io/'surface110.h')
for f in ('test110.c','test_mca110.c','test_surface110.cpp'): send(work/f)
icon=read(work/'dada_icon_flat.m')
block=cut(icon,'if (!strcmp(getprogname(),"Spotlight"))','if (!strcmp(getprogname(),"Preferences")')
assert 'return;' in block and 'FORCE_SOFTWARE_RENDERER' in block and not re.search(r'flow_|calendar|install_home|setDisplayed',block)
emit('icon.inc',fn(icon,'static unsigned spotlight_flat')+fn(icon,'static int spotlight_enabled'))
surf=read(io/'MiniIOSurface.cpp')
assert surf.count('->syncBulkValuesSize();')==4 and 'IOSurfaceBulkAttachments' in surf
emit('surface.inc','#define dada_diag110 0\n#define record111(...) ((void)0)\n'+cut(surf,'static const struct {\n\tuint8_t from, to;', 'static OSArray * gCoreVideoBridgedKeys')+
    fn(surf,'void MiniIOSurface::syncBulkValuesSize')+fn(surf,'void\nMiniIOSurface::updateValuesState')+
    fn(surf,'static unsigned surface_key_offset')+fn(surf,'static IOReturn\nreturnSeed')+
    ''.join(fn(surf,'IOReturn\nIOSurfaceRootUserClient::'+name+'(') for name in
    ('methodSetValue','methodCopyValue','methodRemoveValue','methodSetBulkAttachments',
     'trapRemoveBulkAttachments','trapRemoveCoreVideoBridgedValues')))
cpu=read(dev/'hakios_dada_cpu.c')
base=read(Path('F:/15ios/v109-build/src/bsd/dev/hakios_dada_cpu.c'))
def cpu_fn(s,name):
    i=s.index('\n'+name+'(')
    return fn(s,s[s.rfind('\n',0,i)+1:i+len(name)+2])
for f in ['static bool d96_measure','static int32_t d96_scan']:
    s=fn(cpu,f)
    if f.endswith("d96_scan"):
        a=s.index('        if (c<2 && s && !(v')
        s=s[:a]+s[s.index('\n',s.index('reread111,',a))+1:]
        s=s.replace('\n\tunsigned retry111=4;','')
    assert s==fn(base,f)
for f in ['dada_cpu_prime_ramp_damp_lvl_w46','dada_cpu_prime_sc_boost_cap_w46']:
    assert cpu_fn(cpu,f)==cpu_fn(base,f)
turbo='dada_cpu_prime_sc_turbo_cap_w52'
emit('cpu.inc','\n'.join(l for l in cpu.splitlines() if l.startswith(('#define DADA_PRIME_TURBO_','#define DADA_PRIME_SC_MAX_')))+'\n'+
    cut(cpu,'struct d96_sample {','static struct d96_sample seen96')+fn(cpu,'static bool d96_measure')+
    cpu_fn(cpu,'dada_cpu_level_for_max_khz')+cpu_fn(cpu,'dada_cpu_prime_sc_boost_cap_w46')+
    cpu_fn(base,turbo).replace(turbo,'reference109')+cpu_fn(cpu,turbo))
gpu=read(dev/'hakios_dada_gpu.c')
assert '0x6400c' not in gpu and '0x24800000' not in gpu
assert 'll110' not in fn(gpu,'dada_gpu_quiesce(')
assert gpu.count('ll110_off(&gpu_cache)')==2 and 'll110_on(&gpu_cache, (granted & (1u << 31)) != 0)' in gpu
assert 'gpu_llcc_mode > 2' in gpu and '0x26864000ull' in gpu
emit('boot.inc',fn(gpu,'static void gpu_llcc_boot'))
ad=read(dev/'redwood_adsp.c')
a0=read(Path('F:/15ios/v109-build/src/bsd/dev/redwood_adsp.c'))
# Revert only the two exact V112 polling additions before the V109 comparison.
prefix112=ad[:ad.index('uint32_t diag109')]
for updated,base in [('#include "poll112.h"\nstatic unsigned experiment112;\n/* Only the link thread dispatches qrtr_input and its synchronous SSC callback. */\nstatic unsigned packet112_mark[4];\nvoid dada_ssc_packet112(unsigned);\nvoid dada_ssc_packet112(unsigned k) {\n    if(k<4)packet112_mark[k]++;\n}\n', ''), ('\t\tif (playkick112(is_play_write,__atomic_load_n(&experiment112,__ATOMIC_ACQUIRE),\n                __atomic_load_n(&link_idle_loops_atomic,__ATOMIC_ACQUIRE),\n                __atomic_load_n(&apr_sync_waiters,__ATOMIC_ACQUIRE))) {\n            adsp_link_wake(!is_play_write);\n', '\t\tif (!is_play_write) {\n\t\t\tadsp_link_wake(true);\n\t\t} else if (__atomic_load_n(&link_idle_loops_atomic, __ATOMIC_ACQUIRE) >= 50u ||\n\t\t    __atomic_load_n(&apr_sync_waiters, __ATOMIC_ACQUIRE) != 0u) {\n\t\t\tadsp_link_wake(false);\n')]:
    assert prefix112.count(updated)==1
    prefix112=prefix112.replace(updated,base)
assert prefix112 == a0[:a0.index('uint32_t diag109')]

emit('mca_defs.inc','\n'.join(t for t in ad.splitlines() if t.startswith(('#define MCA_','#define BATTMGR_OWNER ','#define BATTMGR_REQUEST ')))+'\n'+
     fn(ad,'struct battmgr_message {').rstrip()+';\n'+cut(ad,'struct dada_limits {','static unsigned\ndada_charge_band'))
ack=cut(ad,'\tif (dada && (!hakios_soc_device() || strcmp(hakios_soc_device(), "nx789j") != 0) &&\n\t    (m.opcode == MCA_READ', '\n\tlck_mtx_lock(&battmgr_lock);\n\tbattmgr.opcode = m.opcode;')
emit('mca.inc',fn(ad,'static bool\nmca_read_value')+'''
static void receive(const uint8_t *data, uint32_t length) {
    struct battmgr_message m={0};
    memcpy(&m,data,MIN(length,sizeof(m)));
    if (m.owner!=BATTMGR_OWNER || length<12) return;
''' +ack+'\n}\n'+''.join(fn(ad,'static '+ret+'\n'+f+'(') for ret,f in [
    ('bool','dada_mca_request_raw'),('bool','dada_mca_request'),('bool','mca_get'),('bool','dada_mca_set'),
    ('void','dada_stop_charge'),('bool','dada_apply_limits')])+'''
static bool retry_stop(struct dada_supply *s) {
'''+cut(ad,'\tif (s->pending_stop) {\n\t\tdada_stop_charge(s);','\tif (!gauge || !limit_valid')+'return false;\n}\n')
script=r"""
set -eu
flags="-O1 -g -no-pie -pthread -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all"
for cc in gcc clang-14; do
    $cc --version | head -1
    if [ "$cc" = gcc ]; then cxx=g++; else cxx=clang++-14; fi
    for t in test110 test_mca110; do
        $cc $flags -std=gnu11 "$t.c" -o test
        ./test
    done
    $cxx $flags -std=c++17 test_surface110.cpp -o surface
    ./surface
done
gcc -O1 -g -no-pie -pthread -fsanitize=thread test110.c -o ts
retry=0
while :; do
    if TSAN_OPTIONS=halt_on_error=1 ./ts > ts.log 2>&1; then cat ts.log; break; else rc=$?; fi
    retry=$((retry+1))
    if [ "$retry" -gt 12 ] || ! grep -q 'unexpected memory mapping' ts.log; then cat ts.log; exit "$rc"; fi
done
echo 'PASS V110 GCC Clang ASan UBSan and GCC TSan' > ok
"""
print(build(files,script,['ok'])['ok'].decode())
