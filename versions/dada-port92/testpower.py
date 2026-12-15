from pathlib import Path as P
import subprocess as sp
s=P('dada92.c').read_text()
def part(a,b):
 i=s.index(a)
 return s[i:s.index(b,i)]
test=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdbool.h>
#define print(...) ((void)0)
#define EFI_ERROR(x) ((x)<0)
struct payload_info { const char *cmdline; const void *kernel; };
static const char *args;
static int parse_payload(struct payload_info *p,int v){p->cmdline=args;p->kernel=args;return !!args;}
static int starts_with(const char *s,const char *a){return !strncmp(s,a,strlen(a));}
static int stop_rc;
static int stop(void){return stop_rc;}
struct usb { int (*stop)(void); };
static struct usb dev={stop}, *USB;
int usb_connected;
int handoff(int have_cp,int usb_rx_queued){
''' +part('int ram_run = 0;', '#endif')+r'''
return ram_run;}
static int sm8750,platform_dada,*PLAT=&platform_dada;
static int64_t feat,sfeat,rc;
static unsigned calls;
#define PSCI_FEATURES 1
#define PSCI_CPU_SUSPEND 2
#define PSCI_SET_SUSPEND_MODE 3
static int64_t psci_call(int f,int a,int b,int c){
 if(f==PSCI_FEATURES)return a==PSCI_CPU_SUSPEND?feat:sfeat;
 assert(f==PSCI_SET_SUSPEND_MODE);++calls;return rc;}
static uint64_t core0_find_gicr_pa(uint64_t t){return t==0?0x1000:0;}
'''+part('static uint32_t core0_idle_requested;','/* H1_CORE0_IDLE_PURE_END')+part('static void\ncore0_idle_prepare(', 'struct core0_gic_saved {')+r'''
int main(void){
 for(int h=0;h<=1;h++)for(int q=0;q<=1;q++)for(int k=0;k<6;k++)for(int fail=0;fail<2;fail++){
  const char *a[]={NULL,"core0_idle=2","xcore0_idle=2","foo core0_idle=2 bar","core0_idle=20","core0_idle=1"};
  args=a[k];USB=&dev;stop_rc= -fail; usb_connected=1;
  int ok=!h&&!q&&!fail&&(k==1||k==3);
  assert(handoff(h,q)==ok);assert((USB==NULL)==ok);assert(usb_connected==!ok);
 }
 for(int m=0;m<=2;m++)for(int f=-1;f<=3;f++)for(int sf=-1;sf<=1;sf++)for(int r=-1;r<=0;r++){
  core0_idle_requested=m;feat=f;sfeat=sf;rc=r;calls=0;loader_psci_osi_state=0;
  core0_idle_prepare(0,0);assert(!calls);core0_idle_prepare(0,0x200);
  int request=m==2&&f>=0&&(f&1)&&sf>=0;
  assert(calls==request);assert((loader_psci_osi_state==1)==(request&&r==0));
  assert(core0_psci_feat_ok==(m&&f>=0));core0_idle_restore_pc("test");assert(loader_psci_osi_state!=1);
 }
 for(unsigned m=0;m<3;m++)for(unsigned o=0;o<2;o++)for(unsigned dis=0;dis<2;dis++)
 for(unsigned sibling=0;sibling<2;sibling++)for(unsigned us=0;us<20000;us++){
  struct core0_idle_sm st={.mode=m,.osi_active=o,.cl5_disabled=dis};
  uint32_t ret=core0_select_psci_state_pure(&st,sibling,us,1000000);
  assert(ret==((m==2&&o&&!dis&&sibling&&us>=10000)?0x01000054:4));
 }
 struct core0_idle_sm st={0};
 assert(core0_handle_psci_rc_pure(&st,0x01000054,-3)==1&&!st.cl5_disabled);
 assert(core0_handle_psci_rc_pure(&st,0x01000054,-2)==1&&st.cl5_disabled);
 assert(core0_handle_psci_rc_pure(&st,4,-1)==-1&&st.fallback);
 st=(struct core0_idle_sm){0};
 assert(!core0_account_irq_pure(&st,2,100,10000));assert(!core0_account_irq_pure(&st,27,100,10000));
 for(int i=0;i<32;i++)assert(!core0_account_irq_pure(&st,20,100+i,10000));
 assert(core0_account_irq_pure(&st,20,132,10000)&&st.fallback);
 assert(core0_next_wake_tick_pure(5010000,0,1000000,1)==0);
 puts("PASS USB handoff, OSI negotiation/restore, 480000 residency cases, PSCI fallback, IRQ and timer");
}
'''
P('power92.c').write_text(test)
for c in ['clang','gcc']:
 sp.run([c,'-O1','-fsanitize=undefined,address','-fno-sanitize-recover=all','-no-pie','power92.c','-o','p92'],check=True)
 sp.run(['./p92'],check=True)

