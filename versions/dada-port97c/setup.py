from pathlib import Path as P
for n in ['check','pack','prepare','audit']:
 s=P('../dada-port97b/'+n+'97b.py').read_text().replace('cc85ed1f9fc278afc7803c20a676f9c389d9f1d5a053e82100f275a2523b26c5','8c15eb66e980625f46597e5fed3761066526002e013e456b1a8314f6032df8f1')
 for a in ['V97b','radio97b','dada-port97b','dada97b-','verified97b','prepare97b','collect97b','boot97b','audit97b','check97b',"'97b'","session-97b"]:s=s.replace(a,a.replace('97b','97c'))
 if n=='check':s=s.replace("dada-port97a","dada-port97b").replace('radio97a','radio97b').replace("'redwood_adsp.o'","'apfs_vfsops.o'").replace("'hakios_dada_touch.o'","'apfs_vnops.o'")
 if n=='pack':s=s.replace("['D97b handshake'", "['D97c preboot link installed','D97c source=', 'D97b handshake'")
 if n=='audit':s=s.replace("return dict(power_requested=",r"""return dict(link_installed='D97c preboot link installed' in s,source_visible='D97c source=0 ' in s,opens=re.findall(r'D96j opens [a-z0-9_= ]+',s),power_requested=""")
 P(n+'97c.py').write_text(s)
