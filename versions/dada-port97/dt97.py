from pathlib import Path as P
import json,re
s=P('HakiosBaseband.cpp').read_text()
b=json.loads(P('v53-board.json').read_bytes())['/device-tree/baseband']
assert bytes.fromhex(b['compatible'])==b'baseband,n41\0'
s=s.replace('"baseband,mav25"','"baseband,n41"')
s=re.sub(r'^\t\tbb_dt_set_\w+\(props, "(?:baseband-chipset|model|transport-type|chip-id|chip-rev)", .*?;\n','',s,flags=re.M)
s=s.replace('props->getCount() == 10U','props->getCount() == 5U')
v={k:(x+'\0').encode().hex() for k,x in re.findall(r'bb_dt_set_str\(props, "(.*?)", "(.*?)"\);',s)}
v.update({k:int(x).to_bytes(4,'little').hex() for k,x in re.findall(r'bb_dt_set_u32\(props, "(.*?)", (\d+)U\);',s)})
assert v==b and s.count('props->getCount() == 5U')==1
P('HakiosBaseband.cpp').write_text(s)
p=P('test.py');p.write_text(p.read_text().replace('props->getCount() == 10U','props->getCount() == 5U').replace("b.count('bb_dt_set_u32(props,')==10","b.count('bb_dt_set_u32(props,')==5"))
print('PASS V53AP baseband properties',list(v))
