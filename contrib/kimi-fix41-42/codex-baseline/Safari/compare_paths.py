"""Compare paired file observations from the same 27x snapshot."""
from pathlib import Path
import re,sys,plistlib
from collections import defaultdict
def compare(log):
    base=Path(__file__).resolve().parents[2]/'ipsw-work/dsu-support-root/private/preboot/Cryptexes/OS/System/Library/ExtensionKit/Extensions'
    local={}
    for path in base.glob('*.appex/Info.plist'):
        name=plistlib.loads(path.read_bytes())['CFBundleExecutable']
        local[name]=(path.parent/name).stat().st_size
    seen=defaultdict(dict)
    for line in Path(log).read_bytes().decode(errors='replace').splitlines():
        m=re.search(r'DADA_WK_X (\S+) stat=(-?\d+) dev=(\d+) ino=(\d+) size=(\d+) path=(\S+) real=(\S+)',line)
        if m:
            name,rc,dev,ino,size,path,real=m.groups()
            seen[name][path]=(int(rc),dev,ino,int(size),real)
    print(Path(log).name,len(seen),'binaries')
    for name,entries in sorted(seen.items()):
        rows=list(entries.values())
        pair=len(rows)==2 and all(r[0]==0 for r in rows)
        print(name,'pair',pair,'same dev+ino',pair and rows[0][1:3]==rows[1][1:3],'same realpath',pair and rows[0][4]==rows[1][4]!='?','size matches local',pair and all(r[3]==local.get(name) for r in rows))
if __name__=='__main__':
    for arg in sys.argv[1:]:compare(arg)
