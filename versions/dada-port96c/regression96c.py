from pathlib import Path as P
import json,subprocess as sp,sys
base=P('../dada-port96b')
d=P(P('current-session.txt').read_text().strip())
j=json.loads((d/'checks96.json').read_bytes())
last=j[max(j)]
assert last['complete_gpt_record'] and last['layout']=={'modemst1':[256,2048],'modemst2':[2304,2048],'fsg':[4352,2048],'fsc':[6400,256]}
text=(d/max(j)).read_text(errors='ignore')
assert 'D96c GPT blocks=16384 alternate=16383 last=16376 count=32' in text and 'D96c GPT table=16377 blocks=1' in text
out=[]
for ver,src,expected in [('96b',base,'EINVAL'),('96c',P('.'),'0')]:
 s=(src/'test_efs.c').read_text().split('int main(void)')[0]
 s=s.replace('8191u','16383u').replace('96+2048*i','256+2048*i')
 s=s.replace('L-2,8','L-7,8').replace('L-1','L-6').replace('put(p+40,4,8)','put(p+40,256,8)')
 s=s.replace('#include "hakios_bb_efs.c"',f'#include "{src.resolve().as_posix()}/hakios_bb_efs.c"')
 s+='''int main(void){
 setup();
 int rc=hakios_bb_efs_check_layout();
 assert(rc==EXPECTED && !payload && !hakios_bb_efs_ready());
 printf("synthetic dada 16384 blocks table=16377 header=16383 rc=%d payload=%d\\n",rc,payload);
 return 0;
}'''.replace('EXPECTED',expected)
 path=P('tmp')/('regression'+ver+'.c')
 path.write_text(s)
 exe=path.with_suffix('.exe')
 sp.run([sys.executable,'-m','ziglang','cc','-O2','-UNDEBUG','-Inewinc','-Inewinc/sys',path,'-o',exe],check=True)
 out.append(ver+' '+sp.check_output([exe],text=True))
print(''.join(out))
P('regression.log').write_text(''.join(out))
