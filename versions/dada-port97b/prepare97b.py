from pathlib import Path as P
import hashlib,json
from check97b import check
v=check()
k=P('../dada-port96k')
s=(k/'boot96k.py').read_text().replace('96k','97b').replace('current-session-k','current-session-97b')
s=s[:s.index('assert check()==ref')]+"""assert sha(w/'verified97b.json')=='"""+hashlib.sha256(P('verified97b.json').read_bytes()).hexdigest()+"""'
assert check()==ref
import sys
if len(sys.argv)==1:
 print("V97b integrity OK, offline only")
 raise SystemExit(0)
if len(sys.argv)!=3 or sys.argv[1]!='--temporary-usb' or sys.argv[2] not in ['daily','bridge','registration']:
 raise SystemExit('expected explicit temporary boot and profile')
profile=sys.argv[2]
"""+s[s.index('dev='):]
s=s.replace("if sys.argv[1:]!=['--temporary-usb']: raise SystemExit('offline check only')\n",'').replace("android=sys.argv[1:]==['--temporary-usb'] and not call","android=not call")
s=s.replace("payload=w/'internal'/ref['payloads'][slots[0]]['file']\nassert sha(payload)==expected[slots[0]]","key='daily' if profile=='daily' else profile+'-'+slots[0]\npayload=w/'internal'/ref['payloads'][key]['file']\nassert sha(payload)==ref['payloads'][key]['sha256']").replace('dict(start=', 'dict(profile=profile,start=')
assert "call(fb,'-s',dev,'boot',loader" in s and 'flash' not in s and 'erase' not in s
P('boot97b.py').write_text(s)
s=(k/'collect96k.py').read_text().replace('96k','97b').replace('current-session-k','current-session-97b')
s=s.replace("import hashlib\nfolder=","import hashlib\nif sys.argv[1:]!=['--collect']: raise SystemExit('offline only')\nfolder=")
P('collect97b.py').write_text(s)

