"""Collect XNULoader logs for one boot. No image staging, partition writes or reboot commands."""
from pathlib import Path
from datetime import datetime
import os,sys
import subprocess,time,argparse,runpy,json

def capture(folder,fb,run=subprocess.run):
    if not fb.is_file():raise FileNotFoundError(fb)
    def call(*args):
        return run([str(fb),*args],capture_output=True,timeout=15,check=True)
    devices=call("devices").stdout.splitlines()
    if sum(bool(x.split()) and x.split()[0]==b"xnuloader" for x in devices)!=1:
        raise RuntimeError("Expected one xnuloader USB connection.")
    path=folder/(datetime.now().strftime("%H%M%S-%f")+".log")
    call("-s","xnuloader","oem","log")
    part=path.with_suffix(".partial")
    call("-s","xnuloader","get_staged",str(part))
    if not part.is_file() or not part.stat().st_size:raise RuntimeError("Empty log.")
    part.replace(path)
    return path

def save(folder,helpers):
    paths=sorted(folder.glob("*.log"),key=lambda p:p.stat().st_mtime_ns)
    if not paths:return
    texts=[p.read_bytes().decode("utf-8","replace") for p in paths]
    summary=helpers["parse"](texts)
    from parse94 import parse
    raw="\n".join(texts)
    decoded=parse(raw,'D94S ' in raw or 'sched' in folder.name)
    result={"cpu94":decoded,"events":helpers["diagnostics"](texts),"summary":summary,"timeline":helpers["timeline"](texts),
            "benchmarks":helpers["benchmark_processes"](texts,summary)}
    for name,data in result.items():
        part=folder/(name+".tmp")
        part.write_text(json.dumps(data,indent=2),encoding="utf-8")
        part.replace(folder/(name+".json"))
    print("Saved",len(paths),"snapshots to",folder,flush=True)

def main():
    sys.dont_write_bytecode=True
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fastboot",type=Path,default=Path("G:/15系统/fastboot_build/tools/platform-tools/fastboot.exe"))
    ap.add_argument("--minutes",type=int,default=30,choices=range(1,61),metavar="1-60")
    args=ap.parse_args()
    work=Path("F:/dada-port94")
    temp=work/"tmp"
    temp.mkdir(parents=True,exist_ok=True)
    for key in ("TEMP","TMP","TMPDIR"):os.environ[key]=str(temp)
    os.environ["PYTHONDONTWRITEBYTECODE"]="1"
    fb=args.fastboot.resolve()
    if not fb.is_file():raise FileNotFoundError(fb)
    root=Path(__file__).resolve().parent
    os.chdir(temp)
    helpers=runpy.run_path(str(root/"parse-v80-log.py"))
    folder=Path((work/"current-session.txt").read_text().strip())
    assert folder.resolve().parent==work.resolve() and folder.name.startswith("logs-v94-")
    assert (folder/"started.txt").exists() and not (folder/"stop").exists()
    print(folder,flush=True)
    end=time.monotonic()+60*args.minutes
    last=None
    failures=0
    try:
        while time.monotonic()<end and not (folder/"stop").exists():
            try:
                p=capture(folder,fb)
            except (RuntimeError,subprocess.SubprocessError,OSError) as e:
                failures+=1
                print("USB read failed",failures,str(e)[:180],flush=True)
                if failures>=4:raise
                time.sleep(5)
                continue
            failures=0
            t=p.read_bytes().decode("utf-8","replace")
            data=helpers["parse"]([t])
            stamp=data["cpu"].get("last_us")
            if last is not None and stamp is not None and stamp<last:
                p.rename(p.with_suffix(".next-boot"))
                print("Clock moved backwards. Stopped before combining two boots.",flush=True)
                break
            if stamp is not None:last=stamp
            print(p.name,"CPU",data["cpu"]["windows"],"GPU",data["gpu"]["windows"],"sync",data["sync"]["windows"],"events",len(helpers["diagnostics"]([t])),flush=True)
            if len(list(folder.glob("*.log"))) in (3,6) or len(list(folder.glob("*.log")))%6==0:
                try:save(folder,helpers)
                except Exception as ex:print("Summary postponed",type(ex).__name__,flush=True)
            time.sleep(min(6 if last is None else 12,max(0,end-time.monotonic())))
    except KeyboardInterrupt:
        pass
    finally:
        save(folder,helpers)

if __name__=="__main__":main()




