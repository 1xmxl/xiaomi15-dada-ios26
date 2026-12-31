"""Only offline verification. Never invoke a device entrypoint without --check."""
from pathlib import Path
import sys,collections,hashlib
import pack_v103 as pack
import flow_report as flow
h=Path(__file__).resolve().parent.parent
m=h.parent/'outputs/V107-RAM-Max/logs/20261231-175634'
out=h.parent/'outputs/V108'
import subprocess,struct,hashlib
def macho(version):
 k=m.parents[2]/version/'radio103-dual32-kernel'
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
 for sy in '_preheat_min_bytes _gARM_FEAT_TLBIRANGE _pmap_extra_count _pmap_extra_ram _pmap_extra_ram_bytes _hakios_cputop_start _dada_wifi_yield _dada_perf_snapshot _hakios_should_migrate_perf_to_prime _hakios_pick_idle_cpu _pmap_valid_page _pmap_enqueue_pages _vm_page_create_canonical _arm_vm_prot_finalize _phystokv _ml_static_vtop'.split():
  assert syms.get(sy),sy
  print(sy,hex(syms[sy]))
 assert syms['_avail_end']-syms['_bootstrap_pagetables']==0x20000
 assert ins['0xd51b42c0'] and ins['0xd53b42c0'] and ins['0xd5380740'] and counts['_machine_read_ccsidr64'] and ins['range_tlbi']>=4
 assert not any(counts[n] for n in targets.values() if 'ubsan' in n)
 assert pack.disabled_analytics() in b
 for tok in (b'dada: invalid PA 0x',b'dada: invalid PAI ',b'dada: L2 collision',b'dada: invalid extra page',b'extra-ram-ranges',b'D108 wifi steps',b'D108 gpu_wait',b'cb_hit_off_arm_opp_load',b'dadabatt_src',b'dadagov_sustain_ms'):
  assert tok in b,tok
 print("PASS binary instructions and telemetry markers, analytics job")
macho('V108')
import re
cpu=(h/'src/bsd/dev/hakios_dada_cpu.c').read_text(encoding='utf8')
for fmt in re.findall(r'say\("(D108 [^"]+)"',cpu):
 text=fmt.replace('%llu','9'*20).replace('%u','9'*10).replace('%d','-'+'9'*10).replace('\\n','\n')
 assert len(text)<192, (len(text),fmt)
 print('PASS worst-case CPU log bytes incl NUL',len(text)+1,fmt.split()[1:3])
assert cpu.count('say("D108 ')==3
for modes in ('','--extra-ram','--extra-ram-10g','--single-ring','--diag','--extra-ram --diag','--dadabatt-src 0','--dadabatt-src 2 --diag','--dadagov-sustain-ms 0 --diag','--extra-ram-10g --single-ring --diag','--extra-ram-10g --diag --ui-flow --frame-info'):
 print('Checking --check',modes,flush=True)
 subprocess.run([sys.executable,'-B','-X','utf8',str(out/'launch_v103_7core.py'),'--check',*modes.split()],check=True)
for name in ('V108','V107','V107-RAM','V107-RAM-Max'):
 root=out.parent/name
 rows=(root/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines()
 for row in rows:
  sha,fn=row.split(None,1)
  p=root/fn
  assert p.parent==root and hashlib.sha256(p.read_bytes()).hexdigest()==sha,(name,fn)
 print('PASS SHA256',name,len(rows))
logs=out.parent/'V107/logs/20261231-172747'
samples=[(logs/f).read_bytes().decode('utf8','ignore') for f in ['boot-90s.log','manual-173303.log','manual-173631.log']]
merged=flow.merge_snapshots(samples)
length=lambda s: len(s.replace('\r\n','\n').rstrip('\n').split('\n'))
counts=list(map(length,samples))
assert max(counts)<length(merged)<sum(counts)
print('PASS ring snapshots', counts, 'merged',length(merged),'deduplicated',sum(counts)-length(merged))

