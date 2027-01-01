"""Only offline verification. Never invoke a device entrypoint without --check."""
from pathlib import Path
import sys,collections,hashlib
import pack_v103 as pack
import flow_report as flow
h=Path(__file__).resolve().parent.parent
m=Path('F:/dada106/outputs/V107-RAM-Max/logs/20261231-175634')
out=Path('F:/15ios/V116')
import subprocess,struct,hashlib
def macho(version):
 k=(out if version=='V116' else Path('F:/dada106/outputs')/version)/'radio103-dual32-kernel'
 b=k.read_bytes();syms={};segs=[];code=[]
 read=lambda f,off:struct.unpack_from('<'+f,b,off)
 pos=32
 for j in range(read('I',16)[0]):
  ty,sz=read('II',pos)
  if ty==2:
   st,n,tab,stsz=read('IIII',pos+8)
   for z in range(n):
    name,kind,idx,desc,adr=read('IBBHQ',st+16*z)
    if name:syms[b[tab+name:b.index(0,tab+name)].decode('ascii','replace')]=adr
  if ty==25:
   seg,addr,vs,fo,fs,pr,ip,ns=read('16sQQQQIII',pos+8);segs.append((addr,fo,fs))
   for j in range(ns):
    name,seg,va,len1,off,al,rel,nrel,flags=read('16s16sQQIIIII',pos+72+80*j)
    if flags&0x80000400:code.append((va,off,len1))
  pos+=sz
 print(version,hashlib.sha256(b).hexdigest()[:16],len(syms),hex(syms['_avail_end']-syms['_bootstrap_pagetables']))
 for sy in ['_preheat_min_bytes','_sched_string','_sched_default','_sched_name']:
  if sy in syms:
   for va,fo,fs in segs:
    if va<=syms[sy]<va+fs:
     print(sy,b[fo+syms[sy]-va:fo+syms[sy]-va+12])
     if sy=='_preheat_min_bytes': assert read('I',fo+syms[sy]-va)[0]==65536
 targets={u:t for t,u in syms.items() if any(q in t for q in ['___ubsan_handle','_machine_read_ccsidr64','_hakios_should_migrate_perf_to_prime','_flush_core_tlb','_hakios_pick_idle_cpu','_hakios_should_override_idle_hint'])}
 counts=collections.Counter();ins=collections.Counter()
 for va,off,ln in code:
  for j,(op,) in enumerate(struct.iter_unpack('<I',memoryview(b)[off:off+ln-ln%4])):
   if op&0x7c000000==0x14000000:
    to=va+4*j+(((op&0x3ffffff)^0x2000000)-0x2000000)*4
    if to in targets:counts[targets[to]]+=1
   if (op & 0xffffff00) in (0xd5088200,0xd5088600): ins["range_tlbi"]+=1
   if op&0xffffffe0 in [0xd51b42c0,0xd53b42c0,0xd5380740,0xd5380020]:ins[hex(op&0xffffffe0)]+=1
 print('calls',[(t,counts[t]) for t in targets.values()],'sysreg',ins)
 for sy in '__ZL23publishImage4Propertiesv _motion_service_enabled _sensors_ioctl _ssc_accel _ssc_gyro _ssc_mag _preheat_min_bytes _gARM_FEAT_TLBIRANGE _pmap_extra_count _pmap_extra_ram _pmap_extra_ram_bytes _hakios_cputop_start _dada_wifi_yield _dada_perf_snapshot _hakios_should_migrate_perf_to_prime _hakios_pick_idle_cpu _pmap_valid_page _pmap_enqueue_pages _vm_page_create_canonical _arm_vm_prot_finalize _phystokv _ml_static_vtop'.split():
  assert syms.get(sy),sy
  print(sy,hex(syms[sy]))
 assert syms['_avail_end']-syms['_bootstrap_pagetables']==0x20000
 assert ins['0xd51b42c0']==4 and ins['0xd53b42c0']==3 and ins['0xd5380740']==2 and counts['_machine_read_ccsidr64'] and ins['range_tlbi']==5
 assert not any(counts[n] for n in targets.values() if 'ubsan' in n)
 assert pack.disabled_analytics() in b
 for tok in (b'D112 quiet ',b'D112 wifi driver_peak_at_us=',b'D112 wifi step_peak_at_us=',b'D112 cal ',b'shadow7500',b'D113 veto ',b'D112 poll ',b'D112 link ',b'adsp_ssc_poll_ms',b'D111 thread',b'D111 V2',b'D111 D96',b'D111 W52',b'D111 ramp',b'D111 ADSP',b'D111 peak',b'D111 surf',b'sensors_v2_mode',b'dadagpu_llcc',b'dadagpu_w58',b'wifi_dark_unjoined_ms',b'D110 LLCC',b'D110 prime',b'D110 W52',b'D110 IMU',b'D110 GLINK',b'D110 wifi',b'D110 RAM',b'D110 pa',b'dada: invalid PA 0x',b'dada: invalid PAI ',b'dada: L2 collision',b'dada: invalid extra page',b'extra-ram-ranges',b'D108 wifi steps',b'D108 gpu_wait',b'cb_hit_off_arm_opp_load',b'dadabatt_src',b'dadagov_sustain_ms'):
  assert tok in b,tok
 pe=syms['__ZN12GenericARMPE5startEP9IOService']
 publish=syms['__ZL23publishImage4Propertiesv']
 end=min(x for x in syms.values() if pe<x and any(v<=x<v+s for v,_,s in code))
 va,off,ln=next(x for x in code if x[0]<=pe<x[0]+x[2])
 refs=[]
 for pc in range(pe,end,4):
  op=read('I',off+pc-va)[0]
  if op>>26==37 and pc+(((op&0x3ffffff)^0x2000000)-0x2000000)*4==publish: refs.append(pc)
 assert len(refs)==1, (hex(pe),hex(end),refs)
 assert all(t in b for t in (b'/chosen/manifest-properties', b'crypto-hash-method', b'sha2-384',b'chip-epoch',
  b'security-domain', b'mix-n-match-prevention-status', b'dada_imu_orient',b'D109 adsp cycles=8192'))
 print('PASS GenericARMPE::start BL',hex(refs[0]),'to',hex(publish),'Image4 markers, 0 UBSan calls')
 print("PASS binary instructions and telemetry markers, analytics job")
macho('V116')
import re
cpu=(h/'src/bsd/dev/hakios_dada_cpu.c').read_text(encoding='utf8')
for fmt in re.findall(r'say\("(D(?:108|110) [^"]+)"',cpu+(h/"work/diag110.inc").read_text()):
 text=fmt.replace('%llu','9'*20).replace('%u','9'*10).replace('%d','-'+'9'*10).replace('\\n','\n')
 assert len(text)<192, (len(text),fmt)
 print('PASS worst-case CPU log bytes incl NUL',len(text)+1,fmt.split()[1:3])
assert cpu.count('say("D108 ')==3
# redwood_input.c formats into a 192-byte buffer. Count prefixes and the NUL too.
lengths=[]
for filename,prefix in [('bsd/dev/hakios_dada_cpu.c',6),('bsd/dev/hakios_dada_wifi.c',7),
 ('bsd/dev/redwood_adsp.c',0),('bsd/dev/top111.inc',0),('iokit/Kernel/surface111.inc',0),
 ('bsd/dev/v103_sensors_inc/annibale_sensors_v103.c',16)]:
 for fmt in re.findall(r'(?:say|redwood_tl)\("(D111 [^"]+)"',(h/'src'/filename).read_text('utf8')):
  rendered=fmt.replace('%llu','9'*20).replace('%u','9'*10).replace('%d','-'+'9'*10).replace('%s','X'*23).replace('\\n','\n')
  assert '%' not in rendered and len(rendered)+prefix+1<=192,fmt
  lengths.append(len(rendered)+prefix+1)
assert len(lengths)==13,lengths
print('PASS D111 worst-case fixed log lines',len(lengths),'max bytes including prefix/NUL',max(lengths))
for modes in ('--adsp-ssc-2ms --sample --diag --extra-ram-10g --gpu-llcc --single-ring --ui-flow --frame-info --sensors-v2 2','--sample --diag','--sensors-v2 0 --diag','--sensors-v2 2 --sample --diag --gpu-llcc --extra-ram-10g --ui-flow --frame-info','--gpu-llcc','--extra-ram-10g --gpu-llcc --diag --ui-flow --frame-info','','--extra-ram','--extra-ram-10g','--single-ring','--diag','--extra-ram --diag','--dadabatt-src 0','--dadabatt-src 2 --diag','--dadagov-sustain-ms 0 --diag','--extra-ram-10g --single-ring --diag','--extra-ram-10g --diag --ui-flow --frame-info'):
 print('Checking --check',modes,flush=True)
 subprocess.run([sys.executable,'-B','-X','utf8',str(out/'launch_v103_7core.py'),'--check',*modes.split()],check=True)
for name in ('V116','V115','V114','V113','V112','V111','V110','V109','V108','V107','V107-GB-install','V107-RAM','V107-RAM-Max'):
 root=(out.parent if name in ('V108','V109','V110','V111','V112','V113','V114','V115','V116') else Path('F:/dada106/outputs'))/name
 rows=(root/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines()
 for row in rows:
  sha,fn=row.split(None,1)
  p=root/fn
  assert p.parent==root and hashlib.sha256(p.read_bytes()).hexdigest()==sha,(name,fn)
 print('PASS SHA256',name,len(rows))
import tempfile
live=pack.unpack_xnup((out/'v103-dual32-cell-7core.bin').read_bytes())
standalone,parts,crc=pack.unwrap_dadaboot((out/'v103-dual32-standalone-cell.img').read_bytes())
assert standalone==(out/'v103-dual32-standalone-cell.bin').read_bytes()
assert live['kernel']==parts['kernel']==(out/'radio103-dual32-kernel').read_bytes()
assert live['ramdisk']==parts['ramdisk']
for arr in (live,parts):
 cmd=arr['cmdline'].rstrip(b'\0')
 assert len(cmd)<=920 and {b'caenv=CA_DISABLE_FILTER_MERGING=1',b'caenv=CA_DISABLE_INLINE_SDFS=1',
      b'dadagpu_preempt=1',b'dada_imu_orient=1',b'cam=5'} <= set(cmd.split())
with tempfile.TemporaryDirectory(dir=h) as td:
 disk=Path(td)/'verify.apfs'
 disk.write_bytes(live['ramdisk'])
 with pack.volume(disk) as v:
  pack.verify_v109(v,live['kernel'],out)
  chrono=pack.inode(v,'/lib/c.dylib').contents()
  assert hashlib.sha256(chrono).hexdigest().startswith('6d4e7add3e54f0c7') and chrono==pack.inode(v,'/lib/libredwood26_chrono.dylib').contents()
print('PASS 7+8 core kernel / ramdisk / envelope / CRC / V108 Chrono and CA')
logs=Path('F:/dada106/outputs/V107/logs/20261231-172747')
samples=[(logs/f).read_bytes().decode('utf8','ignore') for f in ['boot-90s.log','manual-173303.log','manual-173631.log']]
merged=flow.merge_snapshots(samples)
length=lambda s: len(s.replace('\r\n','\n').rstrip('\n').split('\n'))
counts=list(map(length,samples))
assert max(counts)<length(merged)<sum(counts)
print('PASS ring snapshots', counts, 'merged',length(merged),'deduplicated',sum(counts)-length(merged))

