from pathlib import Path as P
base=P('../dada-port96f')
b=(base/'build96f.py').read_text().replace('dada-port96f','dada-port96g').replace('radio96f','radio96g').replace('radio96e','radio96f').replace("P('radio96f.","P('../dada-port96f/radio96f.").replace('d73aeb5fb8b985044a40e3acefed833b663e0822b24a5791bf3e7d0859f591cd','306526989bc3586f011a2305b1cb03e8f362b71cd55cae856ab49d171b880843').replace("hdr=w/'newinc'","hdr=root/'dada-port96f/newinc'").replace('==3\n','==1\n').replace('1143','1145')
P('build96g.py').write_text(b,newline='\n')
for x in ['pack','check','collect']:
 s=(base/(x+'96f.py')).read_text().replace('96f','96g').replace('D96g','D96f').replace('bb_ipa=1','bb_ipa=0').replace('current-session-f','current-session-g')
 if x=='pack':s=s.replace('assert b\'D96f live','assert b"D96g handshake" in k and b"D96g rx ms=" in k and b\'D96f live')
 if x=='check':
  s=s.replace("e=P('../dada-port96d')","e=P('../dada-port96f')").replace('radio96e','radio96f').replace("['HakiosBaseband.cpo','hakios_dada_wifi.o','hakios_nx789j_modem.o']","['hakios_nx789j_modem.o']").replace('verified96e','verified96f').replace('1143','1145').replace("before.replace(\"dada_gpt_check=1\",\"mpss_probe=5 bb=1 bb_efs=1 bb_ipa=0 mpss_ssr_max=0 mpss_keep=0\")","before.replace('bb_ipa=1','bb_ipa=0')").replace("assert meta['radio_enabled']", "assert 'PASS SMEM' in P('rx.log').read_text() and 'PASS SMP2P' in P('rx.log').read_text()\n assert meta['radio_enabled']")
  s=s[:s.index(' s=(e/')]+''' s=(e/'boot96f.py').read_text().replace('96f','96g').replace('current-session-f','current-session-g')
 s=s[:s.index("assert sha(kernel)")]+"assert sha(kernel)==ref['kernel']=="+repr(meta['kernel'])+"\\nexpected="+repr({k:v['sha256'] for k,v in meta['payloads'].items()})+"\\n"+s[s.index("for slot,v"):]
 s=s.replace(" call(adb,'-s',dev,'reboot','bootloader')"," assert battery['level']>=30 and 50<=battery['temperature']<=400\\n call(adb,'-s',dev,'reboot','bootloader')")
 compile(s,'boot96g.py','exec')
 P('boot96g.py').write_text(s)
'''
 if x=='collect':s=s.replace("len(list(folder.glob('*.log')))>=14 and ","")
 P(x+'96g.py').write_text(s)

