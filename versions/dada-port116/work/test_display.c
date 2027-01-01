/* Synthetic clock and DPU. Compare wait policy, never estimate device FPS. */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#define CTL(n) (100u+(n))
#define CTL_FLUSH 24u
#define NSEC_PER_USEC 1000u
#define TUNABLE(type,name,arg,value) type name = value
#define say(...) ((void)0)
static struct {
    bool pending, sample_latch;
    uint32_t ctl,flush,after_latch;
    uint64_t programmed_at,waits_long;
} sc={.ctl=3,.flush=0x20003,.after_latch=5};
static uint64_t ticks, active_until, max_wakeup, jitter;
static unsigned reads, drops, diagnostic;
static uint64_t mach_absolute_time(void){return ticks;}
static void nanoseconds_to_absolutetime(uint64_t ns,uint64_t *x){*x=ns*192/10000;}
static void absolutetime_to_nanoseconds(uint64_t x,uint64_t *ns){*ns=x*10000/192;}
static uint64_t us_ticks(uint32_t us) {
    uint64_t result;
    nanoseconds_to_absolutetime((uint64_t)us*1000,&result);
    return result;
}
static uint32_t dpu(uint32_t reg){
    assert(reg==CTL(sc.ctl)+CTL_FLUSH);
    assert(++reads<1200);
    return (ticks<active_until ? 2u:0u)|0x40u;
}
static void delay(uint32_t us){ticks+=us_ticks(us);}
static void IOSleep(uint32_t ms){ticks+=us_ticks(1000u*ms)+jitter;}
static void clock_delay_until(uint64_t when){
    assert(when>ticks);
    assert(when<=max_wakeup);
    ticks=when+jitter;
}
static void dada_drop_display_except(uint32_t keep){
    assert(sc.pending && keep==5 && ticks>=active_until);
    drops++;
}
static bool hakios_dada_mdss_diag_recover(const char *why){(void)why;diagnostic++;return false;}
#include "poll.inc"
#include "retire.inc"
#ifdef CHECK_NX
#include "nx_poll.inc"
#endif
static bool simulate(uint32_t step,uint32_t limit,uint32_t ready,uint32_t lag){
    scan_poll_us=step;
    reads=0;
    ticks=0;
    max_wakeup=us_ticks(limit);
    active_until=us_ticks(ready);
    jitter=us_ticks(lag);
    bool ok=flush_taken(limit);
    assert(ok==(ticks>=active_until));
    if(step && step<1000) {
        assert(ticks<=max_wakeup+jitter);
        if(!ok)assert(ticks>=max_wakeup);
    }
    return ok;
}
int main(void){
#ifdef CHECK_NX
    for(unsigned n=0;n<=20000;n+=10)
        for(unsigned step=0;step<=1100;step++)
            assert(dada_dpu_flush_poll_us(n,step)==nx_poll_us(n,step));
#endif
    uint64_t old_sum=0,new_sum=0;
    for(unsigned ready=0;ready<=8333;ready++){
        assert(simulate(1000,12000,ready,0));
        old_sum+=ticks-active_until;
        assert(simulate(200,18000,ready,0));
        new_sum+=ticks-active_until;
        assert(ticks-active_until<us_ticks(400));
    }
    assert(new_sum<old_sum);
    printf("simulated 0..8333us mean observation lag: old %.1f us, new %.1f us\n",
         old_sum/(8334.0*19.2),new_sum/(8334.0*19.2));
    for(unsigned limit=0;limit<=50000;limit+=37){
        for(unsigned lag=0;lag<=1250;lag+=125){
            simulate(200,limit,limit+2000,lag);
            simulate(200,limit,limit/2,lag);
            simulate(50,limit,limit,lag);
        }
    }
    assert(simulate(200,18000,16667,0));
    assert(!simulate(200,18000,60000,430));
    sc.pending=true;
    ticks=reads=0;
    assert(!await_scanout_flush(18000));
    assert(sc.pending && !drops && sc.waits_long==1 && diagnostic==1);
    active_until=ticks+us_ticks(120);
    max_wakeup=ticks+us_ticks(20000);
    assert(await_scanout_flush(20000));
    assert(!sc.pending && drops==1);
    unsigned previous=reads;
    assert(await_scanout_flush(20000) && previous==reads && drops==1);
    puts("display wait, delayed wake, timeout, retry, release once OK");
    return 0;
}
