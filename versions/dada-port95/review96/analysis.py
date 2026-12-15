from pathlib import Path as P
import re,csv,json,collections,hashlib
def save(name,ls):
 with open(name+'.csv','w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(ls[0]));w.writeheader();w.writerows(ls)
def raw(file):return P(file+'.txt').read_text(encoding='utf-8-sig')
def fs(a):return dict(zip(['p_now','x_now','p_cap','x_cap'],map(int,a)))
S=[];H=[];Z=[];T=[]
for part in raw('android').split('SAMPLE\n')[1:]:
 a=part.splitlines()
 if len(a)<14:continue
 t=float(a[0].split()[0]); stat=list(map(int,a[5].split()[1:9]))
 assert a[13].startswith('cpu7 ')
 S.append(dict(t=t,**fs(a[1:5]),total=sum(stat),active=sum(stat)-stat[3]-stat[4]))
 if 'TIS' not in a or len(a)<48:continue
 states=[tuple(map(int,x.split())) for x in a[15:47]]
 assert len(states)==32
 T.append((t,states))
 if 'Thermal Status:' not in part:continue
 temp={name:float(v) for v,name in re.findall(r'Temperature\{mValue=([\d.]+), mType=\d+, mName=(CPU\d|skin|battery),',part)}
 cd=[int(x) for x in re.findall(r'CoolingDevice\{mValue=(\d+), mType=2, mName=cpufreq-cpu[06]\}',part)]
 if len(cd)==2:H.append(dict(t=t,skin=temp['skin'],battery=temp['battery'],p=max(temp['CPU'+str(i)] for i in range(6)),x=max(temp['CPU6'],temp['CPU7']),cd0=cd[0],cd6=cd[1],status=int(re.search('Thermal Status: (\\d+)',part)[1])))
for part in raw('tsens').split('TS\n')[1:]:
 a=part.splitlines()
 if len(a)!=26:continue
 t=float(a[0].split()[0]);v=[int(x)/1000 for x in a[1:22]]
 Z.append(dict(t=t,p=max(v[:14]),x=max(v[14:20]),board=v[20],**fs(a[22:])))
for name,A in [('policy',S),('hal',H),('sensors',Z)]:
 save(name,A)
 print(name,len(A),A[0]['t'],A[-1]['t'],max(b['t']-a['t'] for a,b in zip(A,A[1:])))
def util(a,b):return round(100*(b['active']-a['active'])/(b['total']-a['total']))
def tis(start,end,d):
 a,b=[min(T,key=lambda x:abs(x[0]-t)) for t in (start,end)]
 hist=[(b[1][i][0],b[1][i][1]-a[1][i][1]) for i in range(d*16,d*16+16)]
 assert min(v for k,v in hist)>=0
 return hist
if __name__=='__main__':
 for start in range(234,360,4):
  s=[i for i in S if start<=i['t']<start+4]; z=[i for i in Z if start<=i['t']<start+4]
  print(start,util(s[0],s[-1]),min(i['p_cap'] for i in s)//1000,min(i['x_cap'] for i in s)//1000,sum(i['x_cap']<4320000 for i in s),max((i['p'] for i in z),default=0),max((i['x'] for i in z),default=0))
 print('extremes',*[max(i[k] for i in H) for k in ['skin','battery','p','x','cd0','cd6','status']])
 print('min',min(S,key=lambda x:x['x_cap']),max(Z,key=lambda x:x['x']))

