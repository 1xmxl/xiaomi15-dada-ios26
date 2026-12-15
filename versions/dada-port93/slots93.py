from pathlib import Path as P
import subprocess as sp
s=P('hakios_dada_dpu.c').read_text()
def take(a,b):
 i=s.index(a);return s[i:s.index(b,i)]
code=r'''
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <thread>
#include <atomic>
#define BUFFERS 3
#define BUFFERS_COPY 2
#define say(...) ((void)0)
static struct {
 bool ready,on_panel,pending,sample_latch;
 int shown,copy_next;
 uint32_t display_owned,after_latch,zc_claimed,zc_slots,buffer_bytes,buffer_pa[3];
 uint8_t *buffer[3];
 unsigned waits_long;
} sc;
static int scan_zc_cfg=1;
static bool confirmed;
static bool flush_taken(unsigned){return confirmed;}
static void pipes_to_panel(){sc.on_panel=true;}
'''
code+=take('static inline int\ndada_dpu_zc_select_slot','\tif (sc.sample_latch) {')+'return true;\n}\n'
code+=take('uint8_t *hakios_dada_scanout_buffer','static TUNABLE(uint32_t, scan_zc_cfg')
code+=take('int hakios_dada_scanout_claim_slot','bool hakios_dada_scanout_wait_latch')
code+=take('bool hakios_dada_scanout_panel(void);','/*\n * The run is about to end')
code+=r'''
static int claim(){return hakios_dada_scanout_claim_slot(128,nullptr,nullptr,nullptr);}
static std::atomic<unsigned> owners[3];
static void contender(){
 for(int i=0;i<30000;i++){
   int k=claim();if(k<0)continue;
   assert(owners[k].fetch_add(1)==0);
   assert(owners[k].fetch_sub(1)==1);
   hakios_dada_scanout_release_slot(k);
 }
}
int main(){
 uint8_t mem[3]={};
 for(int k=0;k<3;k++)sc.buffer[k]=mem+k;
 for(unsigned n=2;n<=3;n++)for(unsigned mask=0;mask<8;mask++)for(int p=0;p<2;p++){
  int slot=dada_dpu_zc_select_slot(mask,n,p);
  int expect=-1;for(int i=0;i<int(n);i++)if(!(mask&(1u<<i))&&(!p||i!=2)){expect=i;break;}
  assert(slot==expect);
 }
 sc.zc_slots=3;sc.ready=true;sc.on_panel=true;sc.shown=-1;sc.buffer_bytes=128;
 assert(hakios_dada_scanout_hold_panel());sc.after_latch=4;
 assert(claim()==0&&claim()==1&&claim()==-1);
 sc.pending=true;sc.on_panel=false;sc.shown=0;sc.after_latch=0;
 assert(!await_scanout_flush(12000) && claim()==-1);
 confirmed=true;assert(await_scanout_flush(12000));assert(claim()==2);
 assert(!hakios_dada_scanout_hold_panel()&&!hakios_dada_scanout_panel());
 assert(!hakios_dada_scanout_buffer(128));
 hakios_dada_scanout_release_slot(2);
 assert(hakios_dada_scanout_hold_panel());hakios_dada_scanout_cancel_panel();assert(claim()==2);
 hakios_dada_scanout_release_slot(2);
 confirmed=false;assert(!hakios_dada_scanout_panel()&&sc.pending&&claim()==-1);
 confirmed=true;assert(hakios_dada_scanout_panel()&&!sc.pending&&claim()==-1);
 hakios_dada_scanout_release_slot(1);
 assert(hakios_dada_scanout_buffer(128)==mem+1 && claim()==-1);
 sc.pending=true;sc.on_panel=false;sc.shown=1;sc.after_latch=2;
 confirmed=false;assert(!await_scanout_flush(1)&&claim()==-1);
 confirmed=true;assert(await_scanout_flush(1)&&claim()==2);
 hakios_dada_scanout_release_slot(2);
 hakios_dada_scanout_release_slot(0);
 dada_drop_display_except(0);sc.after_latch=0;
 assert(sc.zc_claimed==0);
 std::thread a(contender),b(contender),c(contender);
 for(unsigned i=0;i<90000;i++){
  unsigned slot=i%3;
  if(dada_hold_display(1u<<slot)){
   assert(owners[slot].fetch_add(1)==0);
   assert(owners[slot].fetch_sub(1)==1);
   dada_drop_display_except(0);
  }
 }
 a.join();b.join();c.join();assert(sc.zc_claimed==0);
 puts("PASS 32 slot tables, panel/copy/timeout, four threads 180000 attempts");
}
'''
P('slots93.cpp').write_text(code)
for cc in ['clang++','g++']:
 sp.run([cc,'-std=c++17','-O1','-pthread','-no-pie','-fsanitize=address,undefined','-fno-sanitize-recover=all','slots93.cpp','-o','s93'],check=True)
 sp.run(['./s93'],check=True)
tr=P('transition91.py').read_text().replace('static bool fScan=true;', '''static bool fScan=true;
static unsigned fPanelBusy, fStatLost;
static bool hakios_dada_scanout_hold_panel(){events+="H";return e&16;}
static void hakios_dada_scanout_cancel_panel(){events+="X";}''').replace('e<16','e<32').replace('!(e&4)?"RWCU":!(e&8)?"RWCBPU":"RWCBPKD"','!(e&16)?"RWHU":!(e&4)?"RWHCXU":!(e&8)?"RWHCBPU":"RWHCBPKD"').replace('e==15','e==31').replace('all 16','all 32').replace('transition91','transition93')
exec(tr)

