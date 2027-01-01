#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <pthread.h>
#include <stdlib.h>
#include "sample112.h"
#include "net111.h"
#include "peak112.h"
#include "poll112.h"
#include "motion111.h"
#include "motion112.h"
typedef int thread_t,kern_return_t;
typedef uintptr_t vm_size_t,vm_address_t;
typedef unsigned mach_msg_type_number_t;
typedef struct {uintptr_t pc,lr,fp;} arm_thread_state64_t;
typedef arm_thread_state64_t *thread_state_t;
enum {KERN_SUCCESS,KERN_INVALID_ARGUMENT,ARM_THREAD_STATE64,ARM_THREAD_STATE64_COUNT};
#define __darwin_arm_thread_state64_get_pc(s) (s).pc
#define __darwin_arm_thread_state64_get_lr(s) (s).lr
#define __darwin_arm_thread_state64_get_fp(s) (s).fp
#define mach_task_self() 0
static unsigned fault,paused,resumes;
static int thread_suspend(int n){assert(n==1&&!paused);if(fault==1)return 1;paused=1;return 0;}
static int thread_get_state(int n,int flavor,thread_state_t s,unsigned *ct){
    assert(n==1&&flavor==ARM_THREAD_STATE64&&paused);
    if(fault==2)return 1;
    if(fault==3)*ct=0;
    *s=(arm_thread_state64_t){99,88,0x1000};return 0;
}
static int vm_read_overwrite(int task,uintptr_t fp,vm_size_t size,vm_address_t addr,vm_size_t *copied){
    assert(!task&&paused&&fp>=4096&&size==16);
    uintptr_t *p=(uintptr_t *)addr;
    if(fault==4)return 1;
    *copied=fault==5?8:16;
    p[0]=fault==6?fp:fp+16;p[1]=42;return 0;
}
static int thread_resume(int n){
    assert(n==1&&paused);
    if(fault==7&&!resumes++)return 2;
    paused=0;return 0;
}
#include "capture112.inc"
typedef const char *SEL;
typedef void *id;
#define CALLER112() 0x4242u
static void *object_getClass(id x){return x;}
static void pthread_threadid_np(void *p,uint64_t *v){(void)p;*v=11;}
#include "mockhooks.inc"
static unsigned starts,fin,affs,trs;
static void start0(id o,SEL s){assert(o&&s);starts++;}
static void stop0(id o,SEL s,bool ok){assert(o&&s);fin+=ok?1:2;}
static void aff0(id o,SEL s,Aff112 x){assert(x.ty==6&&x.b==2);affs++;stop112(o,s,false);}
static void tr0(id o,SEL s,Tr112 x){assert(o&&s&&x.a[15]==9);trs++;}
static void *writer(void *unused){
    for(unsigned i=0;i<10000;i++){note112(NULL,0,false,0);depth112--;}
    return unused;
}
static void samples(void){
    for(fault=0;fault<8;fault++){
        uintptr_t pcs[18];unsigned n;
        bool ok=readframes112(1,4096,8192,pcs,&n);
        assert(!paused && ok==(fault==0||fault>=4));
        assert(n==(fault==0||fault==7?18:fault==6?3:fault>=4?2:0));
    }
    assert(!frame112(UINTPTR_MAX-7,1,UINTPTR_MAX)&&!frame112(64,96,100));
    unsigned idx[3]={0};uint64_t scores[3]={0};
    for(unsigned i=1;i<=20;i++)top112((i*13)%21,i,idx,scores);
    assert(scores[1]==20&&scores[2]==19&&idx[1]!=idx[2]);
    assert(busy112(100,60,60)&&!busy112(100,59,60)&&busy112(100,9,9));
    struct trace112 t={0};uintptr_t pc[]={8,9};
    record_stack112(&t,0,pc,2);record_stack112(&t,1,pc,2);record_stack112(&t,1,pc,2);
    for(unsigned i=2;i<=145;i++)record_stack112(&t,i,pc,2);
    assert(t.row[0].hits==2&&t.used==144&&t.overflow==1&&t.failed==1);
    puts("PASS 1 capture suspend/state/short read/loop/resume faults, TID hash, 18 frames, 144 stacks, busy ranking");
    const char *types[]={"v16@0:8","v20@0:8B16","v64@0:8{CGAffineTransform=dddddd}16","v144@0:8{CATransform3D=dddddddddddddddd}16"};
    for(unsigned i=0;i<4;i++){assert(abi112(types[i],i)&&!abi112(types[i],(i+1)%4)&&!abi112(NULL,i));}
    start_imp112=start0;stop_imp112=stop0;aff_imp112=aff0;tr_imp112=tr0;
    id o=(id)42;hook_mask112=0;
    if(!gate112("sample=0 cputop=15"))start0(o,"x");
    assert(starts==1&&!hist112.count[0]&&!hook_mask112);
    start112(o,"x");stop112(o,"x",true);aff112(o,"x",(Aff112){1,2,3,4,5,6});tr112(o,"x",(Tr112){.a={[15]=9}});
    assert(starts==2&&fin==3&&affs==1&&trs==1&&finished112==1&&aborted112==1&&hist112.depth==1&&!depth112);
    pthread_t w[4];
    for(int i=0;i<4;i++)assert(!pthread_create(&w[i],NULL,writer,NULL));
    for(int i=0;i<4;i++)assert(!pthread_join(w[i],NULL));
    assert(hist112.count[0]+loss112==40001);
    for(unsigned i=0;i<256;i++)add_hit112(&hist112,2,0,i,8,11);
    assert(hist112.drop>0);
    puts("PASS 2 ABI x4, disabled forwarding, nested original callbacks, exact args, contention 40000");
    assert(gate112("cputop=15 s2=1")&&gate112(" a=0  s2=1 cputop=15 "));
    const char *bad[]={"","s2=1","cputop=15","s2=1 cputop=15 sample=0","s2=1 s2=1 cputop=15","s2=10 cputop=15","s2=1 cputop=150","xs2=1 cputop=15"};
    for(unsigned i=0;i<8;i++)assert(!gate112(bad[i]));
    puts("PASS 3 exact init/activity gate, default + duplicates + malformed");
    char line[192],longline[400];memset(longline,'a',399);longline[33]='\n';longline[399]=0;
    struct line112 h={.pid=123,.round=2};
    for(int i=0;i<64;i++){
        assert(line112_make(&h,line,1234,0x1234,longline)==192);
        assert(line[191]=='\n'&&!memchr(line,'\n',191));
    }
    assert(h.bytes==12288&&h.seq==64&&!line112_make(&h,line,1,2,"x"));
    puts("PASS 4 line <=192 bytes incl LF, 64 full lines = 12288 bytes hard stop");
}
static void motion(void){
    struct quiet111 q={0};struct state112 r={0},s={0};
    int32_t samples[3][3]={{234,28,9753},{-9,-2,-2},{28680,15990,1771}};
    for(unsigned n=0;n<240000;n++){
        unsigned a=n%3;uint64_t ms=100+n*6;
        int32_t v[3];memcpy(v,samples[a],sizeof(v));
        if(a==2 && n%1200>=650)v[0]+=9000;
        if(n%3401==0)v[1]+=1000;
        unsigned st=a==2?1:3;
        bool live=quiet111_report(&q,a,v,st,ms);
        assert(report112(&r,a,v,st,ms,false)==live);
        (void)report112(&s,a,v,st,ms,true);
        assert(q.seen==r.q.seen&&q.notice==r.q.notice&&q.since==r.q.since);
    }
    assert(s.m.reset[QMAG]>r.m.reset[QMAG] && r.m.suppress>s.m.suppress);
    int32_t mat[9]={0},v[9]={0};bool same;
    for(unsigned i=0;i<9;i++){
        v[i]=1;
        same=same_cal112(true,1,1,mat,mat,true,true,mat,v,true,true,mat,mat);assert(!same);
        v[i]=0;
    }
    assert(same_cal112(true,1,1,mat,v,false,false,mat,v,false,false,mat,v));
    assert(!same_cal112(true,1,2,mat,v,false,false,mat,v,false,false,mat,v));
    assert(!same_cal112(false,1,1,mat,v,false,false,mat,v,false,false,mat,v));
    for(unsigned st=1;st<=3;st++)for(int d=7500;d<=12001;d++){
        struct state112 a={0};int32_t x[3]={0};
        report112(&a,2,x,st,1,false);x[0]=d;report112(&a,2,x,st,2,false);
        assert(a.m.reset[QMAG]==(unsigned)(d>(st==1?12000:7500)));
    }
    printf("PASS 5 calibration and shadow equivalence 240000, boundaries 13506 real=%u shadow=%u\n",r.m.suppress,s.m.suppress);
}
static void linktest(void){
    assert(class112(1,2,2,false)==P_MOTION&&class112(1,2,1,false)==P_SSC);
    assert(class112(0,1,1,false)==P_OTHER&&class112(1,0,0,false)==P_SSC&&class112(1,1,1,true)==P_SSC);
    for(unsigned i=0;i<512;i++){
        struct link112 l={0};
        for(unsigned j=1;j<=4;j++)qualify112(&l,6000*j,true,false);
        unsigned base=(i&1)?1000:10000,mode=(i&2)?2:0;
        bool dark=i&4,sync=i&8,play=i&16,kick=i&32,idle=i&64,late=i&128,veto=i&256;
        if(veto)qualify112(&l,24001,true,true);
        unsigned t=interval112(&l,late?51000:25000,base,mode,dark,sync,play,kick,idle);
        assert(t==((i==67)?2000u:base));
        assert(playkick112(play,mode,idle,sync)==(!play||mode==2||sync));
    }
    assert(playkick112(true,0,50,0));
    puts("PASS 6 SSC/mixed/unknown + 512 poll, holdoff, APR, play, sync and kick decisions");
    struct net111 st={.sa=2,.ca=0};
    net111_end(&st,583551,1000,66651,5,0);
    struct peak112 step=capture112(500,&st,st.sb,st.cb),total=capture112(800,&st,6,1);
    assert(step.when==500&&step.sa==2&&step.sb==5&&!step.cb&&total.when==800&&total.sb==6&&total.cb==1);
    puts("PASS 7 independent Wi-Fi timestamps, stage and scan boundaries");
}
int main(void){samples();motion();linktest();return 0;}
