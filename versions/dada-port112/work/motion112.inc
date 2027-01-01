#include "../motion112.h"
extern void redwood_tl(const char *,...) __printflike(1,2);
static struct state112 history112[2];
static struct summary112 { unsigned same,changed,src[5]; } sums112;
static void motion_reset112(unsigned why,bool dark) {
    if(dada_diag110)for(unsigned j=0;j<2;j++)reset112(&history112[j],why,dark);
}
static void motion_dump112(void) {
    static uint64_t last;
    if(!dada_diag110)return;
    uint64_t now=mach_absolute_time(),ns;
    if(!last){last=now;return;}
    absolutetime_to_nanoseconds(now-last,&ns);
    if(ns<10000000000ull)return;
    last=now;
    struct stats112 snap[2];
    lck_mtx_lock(&sensors_lck);
    struct summary112 t=sums112;
    bzero(&sums112,sizeof(sums112));
    for(unsigned j=0;j<2;j++){
        snap[j]=history112[j].m;
        bzero(&history112[j].m,sizeof(snap[j]));
    }
    lck_mtx_unlock(&sensors_lck);
    for(unsigned j=0;j<2;j++){
        const char *label=j?"shadow12000":"real";
        struct stats112 *m=&snap[j];unsigned *r=m->reset;
        redwood_tl("D112 quiet %s ms=%llu enter=%u quiet_ms=%llu suppress=%u wake=%u beat=%u max_mag_delta=%llu\n",
            label,ns/1000000,m->enter,m->quiet_ms,m->suppress,m->wake,m->beat,m->maxmag);
        redwood_tl("D112 reset %s dark=%u gap=%u accel=%u gyro_abs=%u gyro_delta=%u mag=%u qual=%u\n",
            label,r[QDARK],r[QGAP],r[QACC],r[QGYRO],r[QDG],r[QMAG],r[QQUAL]);
        redwood_tl("D112 reset %s cal=%u service=%u invalid=%u\n",label,r[QCAL],r[QSRV],r[QBAD]);
    }
    redwood_tl("D112 cal same=%u changed=%u\n",t.same,t.changed);
    redwood_tl("D112 wake motion=%u als=%u prox=%u cct=%u ped=%u\n",t.src[0],t.src[1],t.src[2],t.src[3],t.src[4]);
}
