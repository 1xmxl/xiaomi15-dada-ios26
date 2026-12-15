import sys
sys.path.insert(0,'F:/dada-port96d')
from inspect_cc import *
import inspect
print(ctx['read_inventory'].__globals__['apfs'].__file__)
t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py')
print(t['mkapfs'].__file__)
p=ctx['unpack'](z/'internal/dada96j-bounded-a.bin')
print(len(p['kernel']),len(p['ramdisk']))
nodes,props,vol=ctx['read_inventory'](p['ramdisk'],z/'tmp/ramcheck.apfs')
print(props,vol)
for name,v in nodes.items():
 data=v[3]
 if not isinstance(data,bytes):continue
 if b'preboot' in data or name=='/sbin/init':
  print(name,len(data),[x[:135] for x in re.findall(rb'[ -~]{4,}',data) if any(y in x for y in [b'preboot',b'/redwood',b'/dev/md',b'private/var',b'/System/Volumes'])][:14])
print(sorted(((len(v[3]),n) for n,v in nodes.items() if isinstance(v[3],bytes)),reverse=True)[:6])
