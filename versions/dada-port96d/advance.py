from pathlib import Path as P
s=P('pack96d.py').read_text().replace('radio96d','radio96e').replace('verified96d','verified96e').replace('dada96d-check','dada96e-check')
a=s.index('  for n,b in jobs.items()')
b=s.index('  args=',a)
s=s[:a]+'''  assert all(b in k for b in jobs.values())
  data=base['ramdisk'];ram=d/'before.apfs'; assert ram.read_bytes()==data
'''+s[b:]
s=s.replace("args]+['dada_slot=", "args]+['dada_cc=1','dada_slot=")
P('pack96e.py').write_text(s)
s=P('launcher.py').read_text().replace('radio96d','radio96e').replace('verified96d','verified96e').replace('boot96d','boot96e').replace('collect96d','collect96e').replace('logs-v96d','logs-v96e').replace("P('boot96e.py').write_text(s)","P('boot96e.py').write_text(s.replace('current-session.txt','current-session-e.txt'))").replace("P('collect96e.py').write_text(s)","P('collect96e.py').write_text(s.replace('current-session.txt','current-session-e.txt').replace('>=7','>=12'))")
P('launcher-e.py').write_text(s)
s=P('test-fw.py').read_text().replace("P('redwood_image.c')","P('next/out/redwood_image.c')").replace("P('hakios_nx789j_modem.c')","P('next/out/hakios_nx789j_modem.c')").replace("m.index('static void\\nstep2_scan_modem_firmware')","m.index('static int\\nd96_ipa_inventory')")
s=s.replace('int radio=!strncmp','if(fault==3)return EIO;\n int radio=!strncmp').replace('uint8_t *bounce=malloc','if(fault==3){assert(redwood_modem_fat_info(part,16,0,0,0));fault=0;}\n uint8_t *bounce=malloc').replace('(2,2)]','(2,2),(1,3)]')
P('test-fw-e.py').write_text(s)
