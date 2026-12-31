"""Extract gesture windows and Metal counter deltas from ONE continuous boot log."""
from pathlib import Path
import sys, re, csv
def read(log):
    rows=[]
    prev={}
    for n,line in enumerate(log.split('\n'),1):
        header=re.search(r'(\d+) frames in (\d+) ms \((\d+) a second\), (\d+) us each in the driver, after (\d+) us',line)
        if header:
            prev=(n,list(map(int,header.groups())))
        m=re.search(r'gesture-active frame intervals: (\d+) times under 10 ms, (\d+) under 18, (\d+) under 26, (\d+) under 35, (\d+) longer \(the longest (\d+) ms\)',line)
        if m and prev and n-prev[0]<=2:
            a,b,c,d,e,peak=map(int,m.groups())
            rows.append([n,*prev[1],a+b+c+d+e,c+d+e,d+e,e,peak])
            prev=None
    return rows

def metal(log):
    last={}
    for key,kind,bins in re.findall(r'backboardd\[\d+:\d+\] redwood-metal T(\d+) H frame-(enc|gpu) ([^\n]+)',log):
        values=[int(x) for x in re.findall(r'=(\d+)',bins)]
        if len(values)!=10:continue
        if kind in last:
            p,old=last[kind]
            delta=[x-y for x,y in zip(values,old)]
            if int(key)==p+1 and min(delta)>=0:
                print(f'T{p}-T{key} {kind} n={sum(delta)} >=16ms={sum(delta[5:])} >=32ms={sum(delta[6:])} >=64ms={sum(delta[7:])}',file=sys.stderr)
        last[kind]=int(key),values

if __name__=='__main__':
    from flow_report import read_captures, monotonic_report
    args=sys.argv[1:]
    merged='--merge' in args
    log=read_captures(args if merged or '--mono' in args else args[:1])
    if '--mono' in args:
        monotonic_report(log,sys.stdout)
        raise SystemExit(0)
    out=csv.writer(sys.stdout,lineterminator='\n')
    out.writerow('line frames ms fps driver_us wait_us gesture_intervals ge18ms ge26ms ge35ms max_ms'.split())
    for row in read(log):
        if merged or len(sys.argv)==2 or row[0] in list(map(int,sys.argv[2:])):out.writerow(row)
    metal(log)
    for x in re.findall(r'dada: (?:drag|latch) swap=[\d a-z_=]+',log):print(x,file=sys.stderr)

