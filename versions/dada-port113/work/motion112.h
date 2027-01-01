#pragma once
/* All operations under sensors_lck. Each history survives a diagnostic rollover. */
enum reason112 { QDARK,QGAP,QACC,QGYRO,QDG,QMAG,QQUAL,QCAL,QSRV,QBAD,QN };
struct stats112 {
    uint64_t quiet_ms,maxmag;
    unsigned reset[QN], enter, suppress, wake, beat;
};
struct state112 {
    struct quiet111 q;
    struct stats112 m;
    uint64_t last;
    bool quiet;
};
static inline void reset112(struct state112 *s, unsigned why, bool dark) {
    s->m.reset[why]++;
    quiet111_reset(&s->q,dark);
    s->quiet=false;
}
static inline bool report112(struct state112 *s, unsigned a, const int32_t *v,
                             uint64_t st, uint64_t ms, bool shadow) {
    struct quiet111 *q=&s->q;
    if (q->dark || a>=3 || !ms || !st || st>3) {
        reset112(s,q->dark?QDARK:QBAD,q->dark); s->m.wake++;return true;
    }
    for (unsigned i=0;i<3;i++) if ((q->seen&(1u<<i)) && (ms<q->at[i] || ms-q->at[i]>125)) {
        reset112(s,QGAP,false);break;
    }
    if(s->quiet && ms>=s->last) s->m.quiet_ms+=ms-s->last;
    s->last=ms;
    if(q->seen&(1u<<a)){
        uint64_t d=0,t=0;
        for(unsigned j=0;j<3;j++){
            d+=abs111((int64_t)v[j]-q->ref[a][j]); t+=abs111(v[j]);
        }
        if(a==2 && d>s->m.maxmag)s->m.maxmag=d;
        if(q->quality[a]!=st) reset112(s,QQUAL,false);
        else if(a==0 && d>260) reset112(s,QACC,false);
        else if(a==1 && t>42) reset112(s,QGYRO,false);
        else if(a==1 && d>24) reset112(s,QDG,false);
        else if(a==2 && d>((!shadow && st==1)?12000u:7500u)) reset112(s,QMAG,false);
    }
    if(!(q->seen&(1u<<a))){
        for(unsigned j=0;j<3;j++)q->ref[a][j]=v[j];
        q->quality[a]=(unsigned)st;q->seen|=1u<<a;if(q->seen==7)q->since=ms;
    }
    q->at[a]=ms;
    if(q->seen==7 && ms-q->since>=2000){
        if(!s->quiet)s->m.enter++;
        s->quiet=true;
        if(ms-q->notice<180){s->m.suppress++;return false;}
        s->m.beat++;
    }
    q->notice=ms;s->m.wake++;return true;
}
static inline bool same_cal112(bool have, unsigned oldstatus,unsigned status,
        const int32_t *bias,const int32_t *b,bool hc,bool nc,const int32_t *comp,const int32_t *c,
        bool hs,bool ns,const int32_t *scale,const int32_t *z) {
    if(!have || oldstatus!=status || hc!=nc || hs!=ns)return false;
    for(unsigned i=0;i<3;i++)if(bias[i]!=b[i] || (hs && scale[i]!=z[i]))return false;
    if(hc)for(unsigned i=0;i<9;i++)if(comp[i]!=c[i])return false;
    return true;
}
