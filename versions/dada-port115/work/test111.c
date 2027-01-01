#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <pthread.h>
#include "motion111.h"
#include "top111.h"
#include "net111.h"
#include "surface111.h"
#include "dada_perf.h"
#include "cpu.inc"
#include "cpu111.h"
#include "governor111.inc"
#include "caps111.h"
static const int32_t desk[3][3]={{-66,76,9767},{-10,-1,-2},{-12600,22950,69600}};
static struct quiet111 q;
#include <errno.h>
static uint32_t sensor_reports=UINT32_MAX-2,seq[3]={UINT32_MAX-2,UINT32_MAX-2,UINT32_MAX-2};
static pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv=PTHREAD_COND_INITIALIZER,ready=PTHREAD_COND_INITIALIZER;
static bool done;
static unsigned events,waiting,responded;
#define D110_SAMPLE(i) ((void)0)
#define sensors_lck lock
#define lck_mtx_lock pthread_mutex_lock
#define lck_mtx_unlock pthread_mutex_unlock
typedef int wait_result_t;
typedef uint32_t *event_t;
enum { THREAD_AWAKENED=0, LCK_SLEEP_DEFAULT=0, THREAD_ABORTSAFE=1 };
static void thread_wakeup(event_t e){
    assert(e==&sensor_reports);pthread_cond_broadcast(&cv);
}
static int lck_mtx_sleep(pthread_mutex_t *m,int opt,event_t e,int mode){
    assert(m==&lock && !opt && e==&sensor_reports && mode==1);
    if(done)return 1;
    waiting++;pthread_cond_broadcast(&ready);
    pthread_cond_wait(&cv,m);
    waiting--;
    return done;
}
#include "wait111.inc"
static void *waiter(void *ptr){
    uint32_t last=UINT32_MAX-2;
    for(;;){
        uint32_t prev=last;
        int err=kernel_wait(&last);
        if(err){assert(err==EINTR);break;}
        assert(prev!=last);
        if(++(*(unsigned *)ptr)==1){
            pthread_mutex_lock(&lock);responded++;pthread_cond_broadcast(&ready);pthread_mutex_unlock(&lock);
        }
    }
    return NULL;
}
static void motion(void){
    unsigned wakes=0,previous=0;
    for(unsigned ms=1;ms<=12001;ms+=10)for(unsigned a=0;a<3;a++){
        bool sent=quiet111_report(&q,a,desk[a],3,ms);
        if(ms<=2000)assert(sent);
        else if(sent){assert(!previous || (ms-previous>=180 && ms-previous<=200)); previous=ms;wakes++;}
    }
    assert(wakes>=54 && wakes<=56);
    struct quiet111 held=q;
    for(unsigned a=0;a<3;a++){
        int32_t v[3];memcpy(v,desk[a],sizeof(v));q=held;
        v[0]+=a==0?400:a==1?60:9000;
        assert(quiet111_report(&q,a,v,3,12002) && q.seen!=7);
    }
    q=held;
    for(unsigned i=1;i<=9;i++){
        int32_t v[3]={desk[2][0]+(int)i*900,22950,69600};
        bool send=quiet111_report(&q,2,v,3,12001+i*10);
        if(i==9)assert(send && q.seen!=7);
    }
    q=held;assert(quiet111_report(&q,1,desk[1],3,12200) && q.seen!=7);
    q=held;assert(quiet111_report(&q,0,desk[0],3,12000) && q.seen!=7);
    q=held;assert(quiet111_report(&q,2,desk[2],2,12002) && q.seen!=7);
    q=held;quiet111_reset(&q,true);assert(quiet111_report(&q,0,desk[0],3,12002));
    quiet111_reset(&q,false);assert(quiet111_report(&q,1,desk[1],3,12003));
    int32_t bad[3]={INT32_MIN,INT32_MAX,INT32_MIN};
    assert(quiet111_report(&q,1,bad,3,12004));
    assert(quiet111_report(&q,1,bad,0,12005) && !q.seen);
    pthread_t th[3];unsigned got[3]={0};
    for(unsigned k=0;k<3;k++)assert(!pthread_create(&th[k],NULL,waiter,&got[k]));
    pthread_mutex_lock(&lock);
    while(waiting!=3)pthread_cond_wait(&ready,&lock);
    pthread_mutex_unlock(&lock);
    for(unsigned i=0;i<60000;i++){
        unsigned a=i%3;
        pthread_mutex_lock(&lock);
        seq[a]++;
        bool send=quiet111_report(&q,a,desk[a],3,1+i*6);
        if(send || !(i%703)){sensor_reported_locked();events++;}
        pthread_mutex_unlock(&lock);
    }
    pthread_mutex_lock(&lock);while(waiting!=3 || responded!=3)pthread_cond_wait(&ready,&lock);done=true;pthread_cond_broadcast(&cv);pthread_mutex_unlock(&lock);
    for(unsigned i=0;i<3;i++){pthread_join(th[i],NULL);assert(got[i] && seq[i]==19997);}
    assert(sensor_reports==events-3 && events<6000);
    printf("PASS IMU static %u/10s, turn, slow drift, mag, drop, calibration, extremes, dark, initial, clock, 3 WAIT wrap, raw=60000 notify=%u\n",wakes,events);
}
static unsigned calls,values[2];
static uint32_t read111(uintptr_t addr){assert(addr==7 && calls<2);return values[calls++];}
static void cpu(void){
    unsigned valid=1u<<21;
    for(unsigned x=0;x<8;x++)for(unsigned b=0;b<=4;b++)for(int diag=0;diag<=1;diag++){
        calls=0;values[0]=(x&2)?valid|770:0;values[1]=(x&4)?valid|799:0;
        unsigned limit=b;struct cpu111 stats={0};
        unsigned raw=valid111(x&1?valid|900:0,&limit,diag?&stats:NULL,read111,7);
        unsigned n=x&1?0:!b?0:x&2?1:b==1?1:2;
        assert(n==calls && limit==b-n && raw==(n?values[n-1]:x&1?valid|900:0));
        if(diag) assert(stats.invalid==stats.first+stats.second+stats.failed);
        struct d96_sample sample={.stamp=10,.valid=true,.t=600};struct d96_heat h={0};int32_t t;
        assert(d96_measure(&sample,210,raw,&t,&h)==!!raw);
        if(!raw)assert(t==600 && h.reused==1 && !d96_measure(&sample,211,raw,&t,&h) && t==INT32_MIN);
    }
    struct cpu111 diag={0};
    uint32_t k[16]={0};for(unsigned i=0;i<13;i++)k[i]=400000+250000*i;
    k[13]=4089600;k[14]=4204800;k[15]=4320000;
    uint32_t out[14]={0};
    struct dada_therm_smooth_state_w66 control={0},live={0},shadow={0};
    unsigned a=0,b=0,c=0;
    for(unsigned i=0;i<131072;i++){
#define ARGS !(i&1),(i&2)?0:1+(i>>2&1),i&8,!(i&16),11+((i>>5)&1),12,13,16,k,i&128,(i&256)?1501:1500,(i&512)?1251:1250,700+(int)(i>>10&7)*60,(i&8192)?480:350,i>>14&1,(i&32768)?50:0
        unsigned want=reference109(ARGS);
        reasons111(&diag,!(i&1),(i&2)?0:1+(i>>2&1),i&8,!(i&16),11+((i>>5)&1),12,i&128,
            (i&256)?1501:1500,(i&512)?1251:1250,700+(int)(i>>10&7)*60,(i&8192)?480:350,i>>14&1,i&32768,i&65536);
        assert(want==dada_cpu_prime_sc_turbo_cap_w52(ARGS,out) && want==dada_cpu_prime_sc_turbo_cap_w52(ARGS,NULL));
        unsigned cur=i%16,req=(i>>4)%16;
        int32_t heat=720+(i%202);
#define RAMP 1,1,1,false,i%13==0,heat,0,cur,req,4,15,k,(i&8)!=0
        unsigned r=dada_cpu_prime_ramp_damp_lvl_w46(RAMP);
        unsigned lost=diag.steps+diag.softs;
        ramp111(&diag,req,r,cur,4,heat);
        assert(r==dada_cpu_prime_ramp_damp_lvl_w46(RAMP) && diag.steps+diag.softs-lost==req-r);
        struct dada_sample s={1,380+(int)(i%65),320+(int)(i%80),true,!(i&128),!(i&512)};
        unsigned why;unsigned age=i%14000;
        int32_t temp=dada_cpu_temp(s,age,s.mca,1,&why);
        a=dada_batt_therm_tier_w66(&control,true,true,1,0,temp,80,a);
        int32_t alt=shadow111(s,1,age,s.mca,temp);
        if(alt!=temp)assert(why==SRC_DELTA && s.mca<430 && s.mca-alt==20 && s.mca-s.bq<=80);
        c=dada_batt_therm_tier_w66(&shadow,true,true,1,0,alt,80,c);
        b=dada_batt_therm_tier_w66(&live,true,true,1,0,temp,80,b);
        assert(a==b && !memcmp(&control,&live,sizeof live));
    }
    assert(diag.checks==131072 && diag.step && diag.soft && diag.gap_raise && diag.flags[3] && diag.flags[8]);
    printf("PASS D96 80 cases, W52/ramp/USB 131072 equivalent, step=%u W24=%u gap_eligible=%u\n",diag.steps,diag.softs,diag.gap_raise);
}
static void counters(void){
    static struct t111 map[T111_MAX],best[3];
    for(unsigned i=1;i<=40;i++){
        uint64_t id=(uint64_t)i*4096;struct t111 *v=lookup111(map,id);
        /* Sequential strides now mix into distinct buckets. */
        assert(v);*v=(struct t111){id,30,5};
        rank111(best,(struct t111){id,i+30,10},v);
    }
    assert(best[0].tid==40*4096 && best[1].usr==39 && best[2].usr==38);
    struct t111 a={1,10000,10000},before[3];memcpy(before,best,sizeof best);
    rank111(best,a,NULL);rank111(best,a,map);
    rank111(best,(struct t111){1,2,999999},&a);assert(!memcmp(before,best,sizeof best));
    struct surface111 surf={0};
    for(int i=1;i<=65;i++)surf111_add(&surf,i,0,0,0,0,false,0,0);
    for(unsigned i=1;i<=4;i++)surf111_add(&surf,1,i,i,0,0,false,0,0);
    for(unsigned i=0;i<3;i++)surf111_add(&surf,1,6,0,31,i/2,true,0,0);
    surf111_add(&surf,1,5,0,0,0,false,4194304,999);
    struct row111 r=surf.rows[0];
    for(unsigned i=0;i<5;i++)assert(r.op[i]==1);
    for(unsigned i=0;i<4;i++)assert(r.errors[i]==1);
    assert(surf.overflow==1 && r.big==1 && r.bytes==4194304 && r.ticks==999 && r.same==1 && r.all==3);
    struct net111 s={.sa=5,.ca=3},busy={0};
    net111_wait(&s,true,250000);net111_wait(&s,false,9500);
    net111_end(&s,263000,100,3600,6,4);net111_end(&busy,263000,20,263020,5,5);
    assert(s.ns==1 && s.np==1 && s.settle==250000 && s.plat==9500 && s.wall==busy.wall && s.cpu==3500 && busy.cpu==263000 && s.sb==6 && s.cb==4);
    puts("PASS TID top3 collision/overflow/new/rollback, IOSurface PID64 op/seed/errors/bytes, WiFi synthetic 263ms wait vs busy");
}
int main(void){motion();cpu();counters();return 0;}
