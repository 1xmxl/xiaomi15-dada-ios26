#pragma once
static inline int32_t shadow111(struct dada_sample s,unsigned mode,uint64_t age,int32_t raw,int32_t live)
{
    if(mode==1 && age<=12000 && s.stamp && s.usb && s.mca_ok && s.bq_ok &&
       s.mca==raw && s.mca<430 && s.mca-s.bq>50 && s.mca-s.bq<=80)
        return s.mca-20;
    return live;
}
static inline void reasons111(struct cpu111 *d,bool on,int profile,bool dark,bool burst,
    unsigned cap,unsigned top,unsigned override,unsigned perf,unsigned prime,int32_t die,
    int32_t batt,unsigned tier,bool fan,bool covered)
{
    bool bad[]={ !on,dark,override!=0,tier!=0,profile!=1 && profile!=2,
        profile==1 && !burst,cap<top,prime>1250,perf>1500,
        batt<1500 && batt>= (fan?DADA_PRIME_TURBO_BATT_FAN_W52:DADA_PRIME_TURBO_BATT_PAS_W52),
        die<0 || die>=(fan?DADA_PRIME_TURBO_L13_FAN_DC_W52:DADA_PRIME_TURBO_L13_PAS_DC_W52) };
    unsigned any=0;
    for(unsigned i=0;i<11;i++){d->flags[i]+=bad[i];any|=bad[i];}
    d->checks++;
    if(!covered && !any)d->gap_raise++;
}
static inline void ramp111(struct cpu111 *d,unsigned want,unsigned result,unsigned cur,unsigned knee,int32_t soc)
{
    if(result>=want)return;
    unsigned step=soc<1500 && soc>=DADA_PRIME_RAMP_HOT_DC_W24?1:2;
    unsigned limit=(cur>knee?cur:knee)+step;
    unsigned mid=want<limit?want:limit;
    if(mid<result)mid=result;
    d->step+=mid<want; d->steps+=want-mid;
    d->soft+=result<mid; d->softs+=mid-result;
}
