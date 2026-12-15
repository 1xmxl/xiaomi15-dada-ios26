if __name__=='__main__':
 from pathlib import Path
 import os,time,sys,runpy,tempfile,hashlib,json
 z=Path('F:/dada-port85')
 w=z.parent/'dada-port81'
 sys.path.insert(0,'F:/dada-v75-work')
 os.chdir('G:/15系统/ios26-dada')
 t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py');ref=runpy.run_path('F:/dada-v64-work/pack-v64.py')
 unpack=t['ctx']['unpack'];inv=t['ctx']['read_inventory']
 import inspect
 print(inspect.getsource(inv)[:1400])
 print(inspect.getsource(inv.__globals__['inventory'])[:1450])
