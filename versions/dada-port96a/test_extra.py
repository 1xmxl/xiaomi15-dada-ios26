from pathlib import Path as P
import subprocess as sp
def test(name,s):
 P(name+'.c').write_text(s)
 sp.run(['gcc','-O1','-g','-fno-sanitize-recover=all','-no-pie','-fsanitize=address,undefined',name+'.c','-o',name],check=True)
 sp.run(['./'+name],check=True)
c=P('hakios_nx789j_modem.c').read_text()
pre='''#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#define MIN(a,b) ((a)<(b)?(a):(b))
'''
assert P('gate96.inc').read_text().strip() in c
test('gate96',pre+c[c.index('#define MPSS_BB_READY_STABLE_MS'):].split('\n')[0]+'\n'+c[c.index('struct mpss_bb_ready_gate {'):c.index('\n}',c.index('mpss_bb_ready_eval('))+2]+r'''
int main(void){
 struct mpss_bb_ready_gate g={0};
 for(int i=0;i<16;i++){
  bool ok=d96_gate_valid(&g,i&1,i&2,i&4,i&8);
  assert(ok==((i&3)==3 && (!(i&4)||(i&8))));
 }
 assert(!mpss_bb_ready_eval(&g,0));
 assert(!mpss_bb_ready_eval(&g,499));
 assert(mpss_bb_ready_eval(&g,500));
 assert(!d96_gate_valid(&g,1,1,1,0)&&!g.published);
 assert(d96_gate_valid(&g,1,1,1,1));
 assert(!mpss_bb_ready_eval(&g,10001));
 assert(!mpss_bb_ready_eval(&g,10000));
 assert(!mpss_bb_ready_eval(&g,10499));
 assert(mpss_bb_ready_eval(&g,10500));
 assert(!d96_gate_valid(&g,0,1,1,1)&&!g.published);
 puts("PASS gate 16 combinations, data loss, reconnect, clock rollback, 500ms dwell");
}''')
c=P('hakios_dada_cpu.c').read_text()
a=c.index('static const uint64_t tsens_tm[]')
test('scan96',pre+P('policy96.inc').read_text()+r'''
typedef uint64_t vm_offset_t;
static int reads,hot_where;
static uint32_t fake[4][16];
static vm_offset_t ml_io_map(uint64_t addr,unsigned n){return addr;}
static uint32_t rd(vm_offset_t addr){
 unsigned c=(addr-0xc228000)>>12, s=((addr&4095)-0xa0)/4;
 reads++;return fake[c][s];
}
'''+c[a:c.index('\n}',c.index('static int32_t d96_scan(',a))+2]+r'''
int main(void){
 for(int c=0;c<4;c++)for(int s=0;s<16;s++)fake[c][s]=(1u<<21)+c*100+400+s;
 int32_t t=INT32_MIN;
 assert(d96_scan(0,1,&t)==414 && d96_covered[0]);
 assert(d96_scan(1,1,&t)==506 && d96_covered[1]);
 assert(d96_scan(2,1,&t)==608);
 assert(d96_scan(3,1,&t)==708);
 assert(t==708 && hot_where==308 && reads==47);
 fake[1][6]=0;
 assert(d96_scan(1,201,NULL)==506 && !d96_covered[1] && reads==53);
 assert(d96_scan(1,202,NULL)==505 && !d96_covered[1]);
 fake[1][6]=(1u<<21)+500;
 assert(d96_scan(1,203,NULL)==505 && d96_covered[1]);
 memset(fake,0,sizeof(fake));t=INT32_MIN;
 for(int c=0;c<4;c++)assert(d96_scan(c,504,&t)==INT32_MIN);
 assert(!d96_covered[0]&&!d96_covered[1]&&t==INT32_MIN);
 puts("PASS sensor scan 47 full + 6 prime, GPU boundaries, loss and restore");
}''')

