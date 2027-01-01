/* Offline repeat of the emitted Dada touch, guard, polling and governor code.
 * Only the OS calls, monotonic clock and event sink are simulated. */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "pandora_touch_hold.h"
#define MAX(a,b) ((a) > (b) ? (a) : (b))
#define MIN(a,b) ((a) < (b) ? (a) : (b))
#define REDWOOD_TOUCH_DOWN 1u
#define REDWOOD_TOUCH_MOVE 2u
#define REDWOOD_TOUCH_UP 3u
#define REDWOOD_BUTTON_DOWN 4u
#define REDWOOD_BUTTON_UP 5u
#define REDWOOD_BUTTON_LOCK 1u
#define NSEC_PER_MSEC 1000000ull
#define touch_lock_guard_enabled() true
static uint64_t tick = 1000000000ull;
static uint64_t mach_absolute_time(void) { return tick; }
static void absolutetime_to_nanoseconds(uint64_t t, uint64_t *out) { *out=t; }
static int touch_lock, touch_queue;
static void lck_mtx_lock(int *l) { assert(!*l); *l=1; }
static void lck_mtx_unlock(int *l) { assert(*l); *l=0; }
static void delay_for_interval(uint32_t n,uint64_t scale) { assert(!touch_lock); tick+=n*scale; }
static unsigned hints, wakes, posts, last_type, last_finger, last_x_post, last_y_post;
static void wakeup(int *q) { assert(!touch_lock && q==&touch_queue); ++wakes; }
static void touch_enqueue_locked(uint32_t type, uint32_t f,uint32_t x,uint32_t y,
                                 uint64_t now, bool driver) {
    assert(touch_lock && now <= tick && (type!=2 || driver || f<16));
    posts++;
    last_type=type; last_finger=f; last_x_post=x; last_y_post=y;
}
uint64_t redwood_touch_last, redwood_touch_activity, dada_bench_start, dada_bench_up, dada_motion_tick;
uint32_t dada_flow_enabled, dada_bench_round, dada_bench_seq;
#include "input_under_test.inc"
void hakios_dada_cpu_touch_hint(void) { assert(!touch_lock && redwood_touch_last==tick); hints++; }
static uint64_t dada_last_contact_ms, dada_last_move_ms;
static bool down[10];
static uint32_t last_x[10],last_y[10],touch_hold_en=1;
static struct touch_hold hold_state[10];
static void contact(unsigned i,uint32_t x,uint32_t y) {
    uint64_t now_ms=tick/NSEC_PER_MSEC;
#include "contact_under_test.inc"
    down[i]=true;
}
static uint32_t poll_delay(unsigned poll_us,unsigned idle,bool any_down,bool active,bool dark,uint64_t loop_ms) {
#include "poll_under_test.inc"
    return wait_us;
}
#include "cpu_under_test.inc"
static uint32_t boost(unsigned d, unsigned g_cpu_profile, unsigned eff_mode, unsigned touch_stage,
                      uint64_t touch_since_ns,bool cam_live,bool panel_dark,uint32_t cap,uint32_t *armed) {
    const uint32_t boost_khz=2227200;
    uint64_t now=tick;
#include "boost_under_test.inc"
    *armed=MIN(s1_khz,cap);
    return MIN(eff_boost,cap);
}
static void check_hold(void) {
    /* One entire coordinate range, including both edges and the one-unit nudge. */
    for (uint32_t mode=0;mode<=1;mode++) {
        touch_hold_en=mode;
        for (uint32_t x=0; x<=65535; ++x) {
            unsigned h=hints, n=posts;
            uint64_t m=dada_motion_tick;
            contact(0,x,10000);
            assert(last_type==1 && last_x_post==x && hints==h+1);
            uint64_t t=tick;
            tick+=16*NSEC_PER_MSEC;
            contact(0,x,10000);
            assert(last_type==2 && last_finger==0 && last_y_post==10000 && posts==n+2);
            assert(last_x_post==(mode ? x==65535 ? x-1 : x+1 : x));
            assert(hints==h+1 && redwood_touch_last==t && redwood_touch_activity==t && dada_motion_tick==m);
            tick+=16*NSEC_PER_MSEC;
            contact(0,x,10001);
            assert(hints==h+2 && dada_motion_tick==tick && redwood_touch_last==tick);
            tick+=NSEC_PER_MSEC;
            redwood_touch_post(REDWOOD_TOUCH_UP,0,x,10001);
            assert(hints==h+2 && redwood_touch_last==tick && !rw_guard.active_mask);
            down[0]=false;
        }
    }
}
int main(void) {
    check_hold();
    assert(poll_delay(2000,80,false,false,false,0xffffffffu)==6000);
    assert(poll_delay(2000,80,false,false,true,0xffffffffu)==16000);
    assert(poll_delay(2000,80,false,false,false,dada_last_contact_ms+1999)==2000);
    assert(poll_delay(2000,80,false,false,false,dada_last_contact_ms+2000)==6000);
    assert(poll_delay(2000,0,true,true,false,dada_last_move_ms+39)==250);
    assert(poll_delay(2000,0,true,true,false,dada_last_move_ms+40)==2000);
    assert(poll_delay(4000,80,false,false,false,0xffffffffu)==4000);
    tick+=100*NSEC_PER_MSEC;
    unsigned n=posts,h=hints;
    redwood_touch_post_stationary(1,8000,9000);
    assert(posts==n && hints==h);
    contact(1,20000,20000); contact(2,30000,30000);
    assert(rw_guard.active_mask==6 && posts==n+2);
    redwood_touch_post(REDWOOD_BUTTON_DOWN,1,0,0);
    assert(!rw_guard.active_mask && posts==n+5);
    redwood_touch_post(REDWOOD_BUTTON_UP,1,0,0);
    assert(posts==n+6 && !touch_lock);
    uint64_t last=redwood_touch_last;
    tick+=1;
    contact(3,5000,8000);
    assert(posts==n+6 && redwood_touch_last==last);
    rw_touch_guard_on_panel_dark(&rw_guard,true,true,tick);
    contact(4,0,2000);
    assert(posts==n+6 && redwood_touch_last==last);
    rw_touch_guard_on_panel_dark(&rw_guard,true,false,tick);
    tick+=NSEC_PER_MSEC;
    touch_post(1,9,30000,32000,false,false,false);
    assert(!dada_bench_round && redwood_touch_last==last);
    touch_post(3,9,30000,32000,false,false,false);
    dada_flow_enabled=1;
    tick+=NSEC_PER_MSEC;
    touch_post(1,9,30000,32000,false,false,false);
    assert(dada_bench_seq==2 && dada_bench_round==1 && dada_bench_start==tick && !dada_bench_up);
    tick+=NSEC_PER_MSEC;
    touch_post(2,9,20000,32000,false,false,false);
    assert(dada_motion_tick==tick && redwood_touch_last==tick);
    uint32_t armed=0;
    assert(boost(0,1,1,1,0,false,false,3072000,&armed)==2400000 && armed==2400000);
    assert(boost(1,1,1,1,0,false,false,3513600,&armed)==2841600 && armed==2841600);
    assert(boost(1,1,1,1,0,true,false,3513600,&armed)==2246400);
    assert(boost(1,1,1,1,0,false,false,1958400,&armed)==1958400 && armed==1958400);
    for(unsigned d=0;d<2;d++) for(unsigned stage=0;stage<3;stage++)
      for(unsigned profile=0;profile<3;profile++) for(unsigned eff=0;eff<3;eff++)
        for(unsigned dark=0;dark<2;dark++) for(unsigned cam=0;cam<2;cam++)
          for(unsigned hz=384000;hz<4400000;hz+=19200) {
            uint32_t v=boost(d,profile,eff,stage,0,cam,dark,hz,&armed);
            assert(v<=hz && armed<=hz && v<=armed);
            if(!stage) assert(!v);
          }
    tick+=120*NSEC_PER_MSEC;
    assert(boost(0,1,1,1,0,false,false,3072000,&armed)==1785600);
    touch_post(3,9,20000,32000,false,false,false);
    assert(dada_bench_up==tick && dada_bench_round==1 && wakes);
    puts("PASS touch: hold=131072 cases; horizontal/vertical motion; lock+dark; multi-touch; replay; profile/cap sweep");
    puts("poll_us: active=250 still=2000 recent=2000 idle=6000 dark=16000");
    return 0;
}

