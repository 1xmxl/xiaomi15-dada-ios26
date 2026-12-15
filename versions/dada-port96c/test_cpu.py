from pathlib import Path as P
import csv,subprocess as sp
c=P('hakios_dada_cpu.c').read_text()
def fn(f):
 i=c.index('\n'+f+'(');return c[i:c.index('\n}',i)+2]
a=P('policy96.inc').read_text()
assert a in c
src=r'''#include <stdio.h>
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
#define DADA_THERM_CRIT_HALVE_DC_W52 1150
'''+a+'\nstatic uint32_t '+fn('dada_cpu_thermal_step_cap_w52')+r'''
static uint32_t step(int d,int t,int soc,int cap){
 return dada_cpu_thermal_step_cap_w52(true,true,2,0,d,t,soc,950,870,1020,1120,cap,d?13:15);
}
static int update(int d,int t,int soc,int cur,int clean,int allow){
 struct d96_heat *h=heat96+d;
 uint32_t ref=step(d,t,soc,h->initialized?(int)h->shadow:cur);
 uint32_t base=step(d,t,soc,cur);
 int next=d96_adjust(h,cur,base,ref,d?13:15,t,soc,clean,allow,!d);
 assert(next>=0 && next<=(d?13:15) && next<=ref+1);
 if(!clean || !allow || soc>1040 || t>1020)assert(next<=ref);
 if(!clean)assert(next<=cur);
 if(t>=1150 || soc>=1150)assert(next<=(d?6:7));
 return next;
}
int main(void) {
 uint32_t freq[64], out[]={0,0},e[5]={0};struct d96_map *m=keys96;
 for(unsigned n=0;n<64;n++){
  e[3]=(64-n)*1000;e[4]=10+3*n;
  assert(d96_add(freq,m,n,e,5,true));
 }
 for(unsigned n=0;n<64;n++){
  assert(freq[n]==(n+1)*1000);
  out[1]=10+(63-n)*3;
  assert(d96_decode(m,64,0,out,2)==n);
 }
 assert(!d96_add(freq,m,64,e,5,true));
 assert(!d96_add(freq,m,1,e,5,true));
 assert(d96_decode(m,64,-1,out,2)==-1 && d96_decode(m,64,0,out,1)==-1);
 out[0]=1; assert(d96_decode(m,64,0,out,2)==-1);out[0]=0;out[1]=18;
 assert(d96_decode(m,64,0,out,2)==-1);
 e[0]=3072000;assert(d96_add(freq,m,0,e,3,false)&&m->key[0]==3072000);
 struct d96_sample *p=seen96[0]; int v;uint32_t valid=1U<<21;
 assert(!d96_measure(p,0,0,&v,heat96)&&v==INT32_MIN);
 assert(d96_measure(p,1,valid+1010,&v,heat96)&&v==1010);
 assert(!d96_measure(p,201,0,&v,heat96)&&v==1010);
 assert(!d96_measure(p,202,0,&v,heat96)&&v==INT32_MIN);
 assert(!d96_measure(p,203,valid+1500,&v,heat96)&&v==INT32_MIN);
 assert(d96_measure(p,204,valid+4090,&v,heat96)&&v==-6);
 assert(!d96_measure(p,203,0,&v,heat96)&&v==INT32_MIN);
 assert(update(0,1010,1010,15,1,1)==14);
 assert(update(0,1000,1000,14,1,1)==14);
 assert(update(0,1000,1000,14,1,1)==13);
 assert(update(0,1050,1050,13,1,1)==11);
 assert(update(1,950,960,6,1,1)==6);
 assert(update(1,800,800,6,1,1)==9);
 assert(update(1,800,800,9,1,1)==11);
 assert(update(1,800,800,11,0,1)==11);
 memset(heat96,0,sizeof(heat96));
 assert(update(1,950,960,6,1,1)==6);
 assert(update(1,800,920,6,1,1)==8);
 memset(heat96,0,sizeof(heat96));
 for(int i=0;i<1000000;i++){
  int d=i&1,t=rand()%950+300,s=t+rand()%80;
  static int cur[]={11,13};
  cur[d]=update(d,t,s,cur[d],i%13!=1,i%11!=0);
 }
 puts("PASS SCMI 64 level inverse, bad replies, TSENS 200ms, 1000000 steps");
 memset(heat96,0,sizeof(heat96));
 int a,b,n=0,cur[]={15,13},plus[]={0,0},delta[]={0,0};
 while(scanf("%d %d",&a,&b)==2){
  n++;
  for(int d=0;d<2;d++){
   cur[d]=update(d,d?b:a,MAX(a,b),cur[d],1,1);
   int diff=cur[d]-(int)heat96[d].shadow;
   plus[d]+=diff>0;delta[d]+=diff;
  }
 }
 assert(n==426);
 for(int d=0;d<2;d++)printf("replay d=%d n=%d higher=%d net=%d hold=%u recovery=%u\n",d,n,plus[d],delta[d],heat96[d].held,heat96[d].recovered);
}
'''
P('host96.c').write_text(src)
for compiler in ['clang-21','gcc']:
 flags=['-fsanitize=address,undefined','-no-pie','-fno-sanitize-recover=all'] if compiler=='gcc' else []
 sp.run([compiler,'-O2',*flags,'host96.c','-o','host96'],check=True)
 with P('samples').open() as f:sp.run(['./host96'],stdin=f,check=True)

