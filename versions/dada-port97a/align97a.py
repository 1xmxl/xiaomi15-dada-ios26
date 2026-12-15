from pathlib import Path as P
import difflib,shutil
w=P.cwd();prev=w.parent/'dada-port97';name='hakios_nx789j_modem.c'
P('orig').mkdir(exist_ok=True)
shutil.copyfile(prev/name,P('orig')/name)
s=(prev/name).read_text()
a='return (bb_bridge_enabled && mode >= 5U) ? MPSS_L1_BB_DEFAULT_DELAY_S : MPSS_L1_DEFAULT_DELAY_S_VAL;'
assert s.count(a)==1
t=s.replace(a,'''/* Use the same startup schedule for standalone M2 as for M1 + CommCenter. */
	return (mode == 6U || (bb_bridge_enabled && mode >= 5U)) ?
	    MPSS_L1_BB_DEFAULT_DELAY_S : MPSS_L1_DEFAULT_DELAY_S_VAL;''')
P(name).write_text(t)
P('delay.patch').write_text(''.join(difflib.unified_diff(s.splitlines(True),t.splitlines(True),'a/'+name,'b/'+name)))
b=(prev/'build97.py').read_text().replace('dada-port97','dada-port97a').replace('radio97','radio97a').replace('96j','97').replace('5fd05535e31f8b3e1ceef121066fc10d1c73959bae34f2cda33aa807dcd41ba6','f02d7ec8b1e2c289437f8a9997c11d03c24135f49df0f2877be7370804e48172').replace('==5\nassert link','==1\nassert link').replace('1141 unchanged','1145 unchanged')
P('build97a.py').write_text(b)
P('delay.c').write_text('#include <stdint.h>\n#include <stdbool.h>\n#include <assert.h>\n'+t[t.index('#define MPSS_L1_DEFAULT_DELAY_S_VAL'):t.index('struct mpss_bb_ready_gate {')]+'''
int main(void){
 for(unsigned i=0;i<=6;i++) for(int b=0;b<2;b++)
 assert(mpss_l1_default_delay_s(i,b)==((i==6||(i==5&&b))?50:45));
 return 0;
}
''')
