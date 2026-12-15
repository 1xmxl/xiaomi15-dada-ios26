"""Read-only log collection after the 7-core payload has started. Never stages an image."""
from pathlib import Path
from datetime import datetime
import subprocess, time, argparse, runpy, json
def capture(folder,fb,run=subprocess.run):
    if not fb.is_file():raise FileNotFoundError(fb)
    def call(*args):
        return run([str(fb),*args],capture_output=True,timeout=15,check=True)
    devices=call('devices').stdout.splitlines()
    if sum(bool(x.split()) and x.split()[0]==b'xnuloader' for x in devices)!=1:
        raise RuntimeError('Expected one xnuloader USB connection.')
    path=folder/(datetime.now().strftime('%H%M%S-%f')+'.log')
    call('-s','xnuloader','oem','log')
    call('-s','xnuloader','get_staged',str(path))
    if not path.is_file() or not path.stat().st_size:raise RuntimeError('Empty log.')
    return path
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--fastboot',type=Path,default=Path('G:/15系统/fastboot_build/tools/platform-tools/fastboot.exe'))
    ap.add_argument('--minutes',type=int,default=20,choices=range(1,61))
    args=ap.parse_args()
    root=Path(__file__).resolve().parent
    parse=runpy.run_path(str(root/'parse-v73-log.py'))['parse']
    folder=root/datetime.now().strftime('logs-v73-%Y%m%d-%H%M%S')
    folder.mkdir()
    print(folder,flush=True)
    end=time.monotonic()+60*args.minutes
    paths=[]
    try:
        while True:
            p=capture(folder,args.fastboot)
            paths.append(p)
            r=parse([p.read_bytes().decode('utf8','replace')])
            print(p.name,{k:v['windows'] for k,v in r.items()},flush=True)
            if time.monotonic()>=end:break
            time.sleep(min(30,max(0,end-time.monotonic())))
    except KeyboardInterrupt:pass
    finally:
        if paths:
            summary=parse([p.read_bytes().decode('utf8','replace') for p in paths])
            (folder/'summary.json').write_text(json.dumps(summary,indent=2))
            print('Saved',len(paths),'snapshots to',folder)
