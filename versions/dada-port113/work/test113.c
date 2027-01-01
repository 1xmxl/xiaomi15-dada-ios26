#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <pthread.h>
#include "profile113.h"
#include "poster113.h"
#include "sample112.h"
#include "motion111.h"
#include "motion112.h"
#include "poll112.h"
#include "ssc113.h"
static void set16(uint8_t *p,unsigned n){p[0]=(uint8_t)n;p[1]=(uint8_t)(n>>8);}
static size_t frame(uint8_t *p,unsigned id,unsigned len,bool rev){
    memset(p,0,11000);
    p[0]=4;set16(p+3,id);set16(p+5,len+16);
    uint8_t *a=p+7+(rev?5+len:0),*b=p+7+(rev?0:11);
    a[0]=1;set16(a+1,8);b[0]=2;set16(b+1,len+2);set16(b+3,len);
    return len+23;
}
static void link113(void){
    uint8_t p[11000];unsigned ntrunc=0;
    for(unsigned id=33;id<=34;id++)for(int r=0;r<=1;r++){
        unsigned max=id==33?1000:10240;
        size_t n=frame(p,id,max,r);
        assert(envelope113(p,n,true)&&!envelope113(p,n,false));
        for(size_t i=0;i<n;i++){
            if(i>=7)set16(p+5,(unsigned)i-7);
            assert(!envelope113(p,i,true));ntrunc++;
        }
        set16(p+5,(unsigned)n-7+1);assert(!envelope113(p,n+1,true));
        set16(p+5,(unsigned)n-7);assert(!envelope113(p,n+1,true));
        assert(!envelope113(p,frame(p,id,max+1,r),true));
        assert(!envelope113(p,frame(p,id,0,r),true));
        for(unsigned l=1;l<=max;l++)assert(envelope113(p,frame(p,id,l,r),true));
        n=frame(p,id,3,r);unsigned a=r?15:7,b=r?7:18;
        for(unsigned j=0;j<256;j++)if(j!=1){p[a]=(uint8_t)j;assert(!envelope113(p,n,true));}
        p[a]=1;
        for(unsigned j=0;j<256;j++)if(j!=2){p[b]=(uint8_t)j;assert(!envelope113(p,n,true));}
        p[b]=2;set16(p+a+1,7);assert(!envelope113(p,n,true));
        n=frame(p,id,3,r);p[b+3]=4;assert(!envelope113(p,n,true));
        n=frame(p,id,3,r);p[b+2]=255;assert(!envelope113(p,n,true));
        n=frame(p,id,3,r);p[0]=2;assert(!envelope113(p,n,true));
        n=frame(p,id,3,r);p[3]=32;assert(!envelope113(p,n,true));
        n=frame(p,id,3,r);set16(p+5,n-7+3);p[n]=1;set16(p+n+1,8);
        assert(!envelope113(p,n+3,true));
        for(unsigned j=0;j<2;j++){
            n=frame(p,id,3,r);unsigned sz=j?8:11;
            memcpy(p+n,p+(j?b:a),sz);set16(p+5,n-7+sz);
            assert(!envelope113(p,n+sz,true));
        }
    }
    assert(class112(1,2,2,0)==P_MOTION);
    assert(class112(1,2,1,0)==P_SSC&&class112(1,2,2,1)==P_SSC);
    assert(class112(0,0,0,0)==P_OTHER && class112(1,0,0,0)==P_SSC);
    struct link112 totals={0};
    for(unsigned i=0;i<32;i++){
        bool d=i&1,s=i&2,pb=i&4,k=i&8,n=i&16;
        reasons113(&totals,d,s,pb,k,n);
        struct link112 x={.last=99,.streak=4};
        if(n)qualify112(&x,100,false,true);
        assert(interval112(&x,101,1000,2,d,s,pb,k,1)==(i?1000u:2000u));
        assert(interval112(&x,102,1000,0,d,s,pb,k,1)==1000);
    }
    assert(totals.dark==16&&totals.sync==16&&totals.play==16&&totals.kick==16&&totals.nonmotion==16);
    printf("PASS QMI 0x21/22 both orders 22480 lengths %u truncations + bad, mixed, duplicate, tail, 32 veto masks\n",ntrunc);
}
static void motion113(void){
    const int test[]={7499,7500,7501,11999,12000,12001};
    for(unsigned st=1;st<=3;st++)for(unsigned i=0;i<6;i++)for(int dir=-1;dir<=1;dir+=2){
        int32_t v[3]={0};struct state112 r={0},s={0};struct quiet111 q={0};
        for(unsigned a=0;a<3;a++){
            quiet111_report(&q,a,v,st,1);report112(&r,a,v,st,1,false);report112(&s,a,v,st,1,true);
        }
        v[1]=test[i]*dir;
        quiet111_report(&q,2,v,st,2);report112(&r,2,v,st,2,false);report112(&s,2,v,st,2,true);
        assert((q.seen!=7)==(test[i]>(st==1?12000:7500)));
        assert(r.q.seen==q.seen&&s.m.reset[QMAG]==(unsigned)(test[i]>7500));
    }
    struct state112 q={0};int32_t x[3]={0};
    for(int i=0;i<=121;i++){x[0]=i*100;report112(&q,2,x,1,(uint64_t)i+1,false);}
    assert(q.m.reset[QMAG]==1);
    report112(&q,2,x,2,124,false);assert(q.m.reset[QQUAL]==1);
    puts("PASS mag 36 signed cases, slow yaw, quality transition");
}
typedef const char *Class;
typedef void (*IMP)(void);
typedef struct method113 {const char *type;IMP imp;} *Method;
static struct method113 factory[3];
static unsigned installed,available,factories113;
static bool g_pui_patched;
static int pui_hooked;
static void rw_poster_png_format(void){}
static void rw_poster_png_format_sized(void){}
static Method class_getClassMethod(Class c,const char *sel){
    assert(!strcmp(c,"PUIImageOnDiskFormat"));
    unsigned i=!strcmp(sel,"png")?0:!strcmp(sel,"defaultATX")?1:2;
    return (available&(1u<<i))?factory+i:NULL;
}
#define Nil NULL
#define objc_getClass(x) (x)
#define sel_registerName(x) (x)
#define method_getTypeEncoding(m) ((m)->type)
#define method_getImplementation(m) ((m)->imp)
static void method_setImplementation(Method m,IMP f){installed++;m->imp=f;}
static long chosen,sample_size,ordinary_size;
#define in_image(x) (x)
#define read_whole(path,buf,n) (strstr((path),"sample")?sample_size:ordinary_size)
#include "mock113.inc"
static void stages113(void){
    factory[0].type=factory[1].type="@16@0:8";factory[2].type="@24@0:8I16B20";
    available=6;apply_factory();assert(!installed&&!g_pui_patched);
    available=3;apply_factory();assert(installed==1&&factories113==1&&!g_pui_patched);
    available=7;factory[2].type="@28@0:8q16B24";apply_factory();assert(installed==1&&!g_pui_patched);
    factory[2].type="@24@0:8I16B20";apply_factory();apply_factory();
    assert(installed==2&&factories113==3&&g_pui_patched&&pui_hooked==2);
    for(long sz=-1;sz<4200;sz++){
        ordinary_size=3630;sample_size=sz;chosen=0;select_profile(1);
        assert(chosen==(sz==3651?3651:3630));
        ordinary_size=sz;chosen=0;select_profile(0);assert(chosen==(sz==3630?3630:0));
    }
    puts("PASS extracted init fallback/oversize, PNG absent/partial/wrong ABI/late/2 of 2/idempotent");
    assert(gate112("s2=1 cputop=15") && !gate112("sample=0") && !gate112("s2=1") && !gate112("cputop=15"));
    for(long n=-1;n<4200;n++)assert(diag_valid113(n)==(n==3651)&&normal_valid113(n)==(n==3630));
    assert(factory113("@16@0:8",0)&&factory113("@24@0:8I16B20",1)&&!factory113("@28@0:8q16B24",1));
    assert(!factory113(NULL,1));
    const char *enc[]={"@40@0:8@16@24o^@32","@24@0:8@16","v24@0:8@16","v40@0:8@16@24@32","B32@0:8@16o^@24","@24@0:8@16"};
    struct snapshots113 s={0};
    for(unsigned i=0;i<STAGES113;i++){
        assert(signature113(i,enc[i])&&!signature113(i,NULL)&&!signature113(i,"v16@0:8"));
        count113(&s,i,i!=ERROR113,true,44);count113(&s,i,false,false,0);
    }
    assert(s.stage[REPLY113].offered==1 && s.stage[FINAL113].ok==0&&s.stage[INGEST113].ok==1);
    assert(s.stage[DONE113].fail==1 && s.descriptors==2&&s.duplicates==1&&s.unknown==2);
    for(unsigned i=1;i<=66;i++)count113(&s,REPLY113,true,true,i);
    assert(s.n==64&&s.overflow==2);
    puts("PASS 2 PNG ABIs, gate, 4201 config lengths, 6 stage ABIs, async/failed/ok, overflow and duplicates");
}
static void *trial113(void *arg){
    assert(!fire113(0,1,0,0,-1) && fire113(0,2,0,0,-1));
    assert(!fire113(1,2,4999999,5000000,1) && fire113(1,2,5000000,5000000,1));
    assert(!fire113(1,2,5000000,5000000,-1) && fire113(1,0,30000000,5000000,0));
    assert(!fire113(2,100,30000000,0,1));
    struct trace112 t={0};struct summary113 groups={0};
    uintptr_t pc[3]={88,0,0};assert(!trim113(pc,3));pc[1]=100;assert(trim113(pc,3)==2);
    for(unsigned tid=1;tid<=11;tid++)for(unsigned j=0;j<3;j++)record_stack112(&t,tid,pc,2);
    pc[1]++;record_stack112(&t,2,pc,2);group113(&groups,&t,1);
    assert(groups.nc==2&&groups.chain[0].hits==30&&groups.chain[0].tids==10&&groups.leaf[0].hits==34);
    struct repeat113 r={0};double x[6]={0};
    for(int i=0;i<2;i++)transform113(&r,4,12,2,x,sizeof(x));
    x[0]=1;transform113(&r,4,12,2,x,sizeof(x));transform113(&r,4,16,2,x,sizeof(x));
    assert(r.same==1 && r.compared==2);
    memset(&r,0,sizeof(r));transform113(&r,4,12,2,x,sizeof(x));assert(!r.same&&!r.compared);
    return arg;
}
int main(void){
    stages113();motion113();link113();
    pthread_t a[4];
    for(int i=0;i<4;i++)assert(!pthread_create(a+i,NULL,trial113,NULL));
    for(int i=0;i<4;i++)assert(!pthread_join(a[i],NULL));
    puts("PASS 2 bursts, 5s/25s timeout, empty tail, 10 worker aggregation, leaf and transform windows");
    return 0;
}
