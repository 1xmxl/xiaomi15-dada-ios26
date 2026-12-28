import subprocess,time
from pathlib import Path
from check import inspect
root=Path(__file__).resolve().parent.parent/'logs'
def capture(start):
    for offset in (90,105,130):
        out=root/f'fix40-27s-{int(start)}-{offset}.log'
        if out.exists():raise FileExistsError(out)
        time.sleep(max(0,start+offset-time.monotonic()))
        for args in [['oem','log'],['get_staged',str(out)]]:
            subprocess.run(['fastboot','-s','xnuloader',*args],timeout=5,check=True)
        inspect(out)
