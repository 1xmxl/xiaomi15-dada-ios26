"""Report distinct WK registration stages and launch events across overlapping logs."""
import re,sys
from pathlib import Path
def collect(paths):
    stages={}
    launches=set()
    for path in paths:
        for n,line in enumerate(Path(path).read_bytes().decode(errors='replace').split('\n'),1):
            match=re.search(r'DADA_WK_([A-Z]) com.apple.WebKit\.(\w+) (.*)',line)
            if match:
                ver,name,stage=match.groups()
                stages.setdefault((ver,name),{}).setdefault(stage.strip(),(Path(path).name,n))
            for item in re.findall(r'Successfully spawned ((?:MobileSafari|WebContent\w*|NetworkingExtension|GPUExtension|com.apple.WebKit.[\w.]+)\[\d+\])',line):
                launches.add(item)
    for key,events in sorted(stages.items()):
        print(*key)
        for event,where in events.items():
            print(' ',event,*where)
    print('launches',sorted(launches))
if __name__=='__main__':collect(sys.argv[1:])
