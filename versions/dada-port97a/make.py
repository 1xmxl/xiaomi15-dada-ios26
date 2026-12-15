from pathlib import Path as P
import hashlib
prior=P('../dada-port97')
old='f02d7ec8b1e2c289437f8a9997c11d03c24135f49df0f2877be7370804e48172'
new='104d70aa857e4943d287f7e19108652aee6222b6676248fc7e5ce20d7a7d30cc'
assert hashlib.sha256(P('radio97a-kernel').read_bytes()).hexdigest()==new
for n in ['pack','check','prepare','audit']:
 s=(prior/(n+'97.py')).read_text()
 if n=='prepare':s=s.replace('97','97a')
 elif n=='audit':s=s.replace("'97'","'97a'").replace('audit97.json','audit97a.json')
 else:
  for x,y in [(old,new),('radio97','radio97a'),('dada-port97/','dada-port97a/'),('dada97-','dada97a-'),('verified97.json','verified97a.json'),('V97','V97a'),('dada-port96j','dada-port97'),('radio96j','radio97'),('len(changed)==5','len(changed)==2'),('1141 inputs identical, 5','1144 inputs identical, 2')]:s=s.replace(x,y)
 P(n+'97a.py').write_text(s)
