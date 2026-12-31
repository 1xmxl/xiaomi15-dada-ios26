"""Re-extract from the V110 staging tree. No connection outside the existing build VM."""
import os, sys, re, shutil, tarfile, subprocess, tempfile
from pathlib import Path
from build_vm import build
from emit_floor import function
work=Path(__file__).resolve().parent
h=work.parent
ref=Path('F:/dada106/v107')
src=h/'src'
flat=h/'flat'
flat.mkdir(exist_ok=True)
for f in src.rglob('*'):
    if f.is_file() and f.suffix in ['.h','.c','.cpp','.inc']: shutil.copyfile(f,flat/f.name)
for script in sorted(work.glob('emit_*.py')):
    args=[sys.executable,'-B','-X','utf8',str(script),str(flat)]
    if script.stem=='emit_floor': args+=[str(ref/'refs/hakios_dada_cpu.c')]
    subprocess.run(args,check=True)
print('Extracted V110 test sources',flush=True)
vm=(flat/'arm_vm_init.c').read_text(encoding='utf8')
cpu=(flat/'hakios_dada_cpu.c').read_text(encoding='utf8')
assert 'short_sample ? gburst_f21[d].held : govern_held_f21(' in cpu
assert 'g_gov_sustain_ms_f21 = 3000u;' in cpu
assert 'dada_wifi_budget(end108 - active108, ++turns108, budget108)' in (flat/'hakios_dada_wifi.c').read_text(encoding='utf8')
f21=cpu[cpu.index('struct gov_burst_f21 {'):cpu.index('static inline int\ndada_cpu_default_boot_profile')]
pd=(flat/'pmap_data.c').read_text(encoding='utf8')
assert 'ptoa((uint64_t)pa_index(ptoa(VM_PAGE_GET_PHYS_PAGE(mem))))' in pd
assert 'vm_page_lookup(pmap_object, (vm_object_offset_t)ptoa((uint64_t)pa_index(pa)))' in pd
# Compile the reader, local initializer and locked commit from the actual staged driver.
adsp=(flat/'redwood_adsp.c').read_text(encoding='utf8')
assert adsp.count('d108_sample') == 3 and adsp.count('d108_sample = perf;') == 1
i=adsp.index('static struct dada_sample d108_sample;')
reader=adsp[i:adsp.index('\n}',i)+2]
i=adsp.index('struct dada_sample perf = ')
init=adsp[i:adsp.index(';',i)+1]
j=adsp.index('perf.usb = good && b.external;',i)
unlock='lck_mtx_unlock(&battmgr_lock);'
commit=adsp[j:adsp.index(unlock,j)+len(unlock)]
assert ' '.join(commit.split()) == ('perf.usb = good && b.external; lck_mtx_lock(&battmgr_lock); '
                                    'perf.stamp = mach_absolute_time(); d108_sample = perf; '+unlock)
assert i < adsp.index('perf.bq_ok = have_temp;',i) < adsp.index('b.external = bus_valid && bus > 4000000U;',i) < adsp.index('perf.bq_ok = gauge &&',i) < j
assert '\n\t\t}\n\t\t/* Both success and failure' in adsp[i:j]
assert not re.search(r'\b(?:return|continue|goto)\b',adsp[i:j])
assert cpu.index('dada_perf_snapshot(&ds);') < cpu.index('uint64_t sampled108 = mach_absolute_time();') < cpu.index('absolutetime_to_nanoseconds(sampled108 - ds.stamp, &age108);')
fixture=reader+"""
static struct dada_sample begin_sample(int32_t mca, bool good) {
    struct { int32_t raw_batt_deci_c; } battmgr = { mca };
    """+init+"""
    return perf;
}
static void finish_sample(struct dada_sample perf, bool good, bool external) {
    struct { bool external; } b = { external };
    """+commit+"""
}
"""
extract=''.join(function(vm,n) for n in ('phystokv','phystokv_range','ml_static_vtop'))+f21
dt=Path('F:/dada106/outputs/V107-RAM-Max/logs/20261231-175634/firmware-map.log')
ranges=[(int(a,16),int(b,16)) for a,b in re.findall(r'(?mi)^\s*([a-f0-9]+) - ([a-f0-9]+)\s+type 7\b',dt.read_text(encoding='utf8'))]
whitelist=[(int(a,16),int(a,16)+(int(m)<<20)) for a,m in re.findall(r'(0x\w+?)ULL, (\d+)ULL << 20',(work/'dada_ranges.h').read_text())]
assert len(whitelist)==4
whitelist.append((0x8c0000000,0xb00000000))
for i,(a,b) in enumerate(whitelist):
    assert (a|b)%0x200000==0 and any(lo<=a<b<=hi for lo,hi in ranges)
    assert all(a>=hi or b<=lo for lo,hi in whitelist[:i])
    print('type 7 OK',hex(a),hex(b),(b-a)>>20,flush=True)

with tempfile.TemporaryDirectory(dir=h) as tmp:
    root=Path(tmp)
    def put(name,data):
        f=root/name; f.parent.mkdir(exist_ok=True,parents=True); f.write_bytes(data)
    with tarfile.open(ref/'suite.tgz') as tf:
        for m in tf:
            if m.name.startswith('frame-test/') and m.isfile():
                assert '..' not in m.name
                data=tf.extractfile(m).read()
                if m.name.endswith('run.sh'): data=data.replace(b'gcc -fsanitize',b'gcc -no-pie -fsanitize')
                put(m.name,data)
    with tarfile.open(work/'v103-cam-src.tgz') as tf:
        put('staged/media_video_caps.inc',tf.extractfile('media_video_caps.inc').read())
        put('frame-test/camera_device_native.inc',tf.extractfile('camera_device_native.inc').read())
    for f in work.glob('*-tests/*'):
        if f.suffix in ('.c','.h','.inc','.cpp'): put(f.relative_to(work),f.read_bytes())
    for name in ('test_dada.c','test_rotate.c','test_window.c','test_v108.c','test_v103_host.c','test_preview.py',
                 'dada_motion.h','dada_ak7316.inc','dada_rotate.h','dada_window.h','test_ring.cpp'):
        put(name,(work/name).read_bytes())
    for name in ('dada_ranges.h','dada_perf.h','dada_memory.h','dada_vm.inc'): put(name,(src/name).read_bytes())
    put('v108_extract.inc',extract.encode())
    put('d108_snapshot.inc',fixture.encode())
    from build_v103 import AUD
    for inc in ['pandora_haptic_feel.h','pandora_touch_hold.h']: put('audit/'+inc,(AUD/inc).read_bytes())
    script=(ref/'suite.sh').read_text()
    script='\n'.join(s for s in script.splitlines() if not s.startswith('cd /dev/shm'))
    script=script.replace('flags="-O2','flags="-no-pie -O2 -pthread -DCHECK_RM_THERMAL').replace('test_window.c ;do','test_window.c test_v103_host.c test_v108.c ;do').replace('test_window test_surfaces','test_window test_v103_host test_v108 test_surfaces')
    script+='''
gcc $flags -DSHIFT=12 test_v108.c -o test_4k
./test_4k
python3 test_preview.py
echo ASAN_UBSAN_OK > ok
'''
    tsan='''set -eu
export TSAN_OPTIONS="halt_on_error=1:exitcode=66"
for test in test_ring.cpp surface-tests/test_surfaces.cpp refs-tests/test_refs.cpp sync-tests/test_sync.cpp test_v108.c; do
    echo "TSan $test"
    if [ "$test" = test_v108.c ]; then
        gcc -std=gnu11 -O1 -g -no-pie -pthread -fsanitize=thread "$test" -o ts
    else
        g++ -std=c++17 -O1 -g -no-pie -pthread -fsanitize=thread "$test" -o ts
    fi
    i=0
    while :; do
        if ./ts 10 > ts.log 2>&1; then cat ts.log; break; else rc=$?; fi
        i=$((i+1))
        if [ $i -gt 12 ] || ! grep -q 'unexpected memory mapping' ts.log; then cat ts.log; exit $rc; fi
        echo "TSan shadow reservation failed, retry $i"
    done
done
echo TSAN_OK > ok
'''
    put('asan.sh',script.encode());put('tsan.sh',tsan.encode())
    tgz=h/'suite108.tgz'
    with tarfile.open(tgz,'w:gz') as tf:
        for f in sorted(root.rglob('*')):
            if f.is_file(): tf.add(f,arcname=f.relative_to(root).as_posix())
    for name in (sys.argv[1:] or ['asan','tsan']):
        assert name in ('asan','tsan')
        print(build(tgz,'sh '+name+'.sh',['ok'])['ok'].decode(),flush=True)

