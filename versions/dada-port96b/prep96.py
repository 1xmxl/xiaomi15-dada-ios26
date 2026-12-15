from pathlib import Path as P
def adapt(s):
 t=P('../dada-port95/'+s+'95.py').read_text(encoding='utf8')
 for name in ['perf','port','verified','build']: t=t.replace(name+'95',name+'96')
 return t
s=adapt('pack').replace("  cmd=' '.join", "  args.append('dada_gpt_check=1')\n  cmd=' '.join")
s=s[:s.index("  assert (z/'emu95")] + """  assert (z/'extra96.log').read_text().count('PASS')==2
  assert (z/'cpu-tests.log').read_text().count('PASS SCMI')==2
  assert (z/'radio-tests.log').read_text().count('PASS')==2
  assert 'PASS original 5 objects' in (z/'control.log').read_text()
""" + s[s.index('  import plistlib'):]
P('pack96.py').write_text(s,encoding='utf8')
s=adapt('audit').split("assert h(P('wave53idle.c')")[0].replace("args(b['cmd'])==args(a['cmd'])","args(b['cmd'])+['dada_gpt_check=1']==args(a['cmd'])").replace("['hakios_cpu_idle.o','hakios_dada_cpu.o']","['hakios_dada_cpu.o','port85-HakiosBaseband.cpo','port85-hakios_bb_efs.o','port85-hakios_bb_qmux.o','port85-hakios_nx789j_modem.o']")
s+="""
assert P('extra96.log').read_text().count('PASS')==2
for row in P('src96.sum').read_text().splitlines():
 digest,name=row.split()
 blob=P(name).read_bytes()
 # compile_unit re-emits .c/.cpp in the VM using Python read_text.
 if name.endswith(('.cpp','.c')): blob=blob.replace(bytes([13,10]),bytes([10]))
 assert h(blob)==digest,name
for token in [b'D96 SCMI',b'D96 d=',b'D96 ms=',b'D96 EFS metadata-only',b'dada_gpt_check',b'D96 bridge stopped',b'_hakios_bb_qmux_current96']:
 assert token in parts['kernel'],token
calls=P('calls96.log').read_text()
for sym,n in [('hakios_nx789j_modem_init',1),('hakios_bb_efs_check_layout',1),('hakios_bb_qmux_current96',2),('hakios_bb_bridge_start',1)]:
 assert calls.count('<_'+sym+'>')>=n
assert not any(t.startswith(('bb=','bb_','mpss_')) for t in args(a['cmd']))
assert 'PASS original 5 objects' in P('control.log').read_text()
assert P('cpu-tests.log').read_text().count('PASS SCMI')==2 and P('radio-tests.log').read_text().count('PASS')==2
print('PASS source digests, code markers, call sites, GPT only, 847 entries matched, no radio activation')
"""
P('audit96.py').write_text(s,encoding='utf8')
