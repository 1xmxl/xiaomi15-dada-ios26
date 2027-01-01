/* Exercise the ported GPU accounting, time bounds and downstream caps. */
#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <stdio.h>
#define GPU_SPEEDS 14u
#define MAX(a,b) ((a)>(b)?(a):(b))
#define MIN(a,b) ((a)<(b)?(a):(b))
#define redwood_tl(...) ((void)0)
static bool gpu_slumbering,gpu_idle_bw,preempt_on,gpu_log,dark;
static uint32_t gpu_active_floor_cfg=7,gpu_active_hot_dc=810,gpu_active_hold_ms=400,gpu_boot_cap_idx=12;
static uint64_t gpu_last_submit_ns,gpu_last_mid_ns,gpu_last_heavy_ns,gpu_last_burst_ns;
static uint64_t timed_ticks,busy_ticks,gpu_ease_longest_ticks,gpu_r0_ticks,gpu_spike_filtered,timed_count,timed_by[7];
static uint64_t clock_ns;
uint64_t dada_motion_tick;
static bool gpu_panel_is_dark(void){return dark;}
static void pid_add(int32_t pid,uint64_t ticks){(void)pid;(void)ticks;}
static uint64_t mach_absolute_time(void){return clock_ns;}
static void absolutetime_to_nanoseconds(uint64_t t,uint64_t *v){*v=t;}
static int temp;
static int hakios_dada_cpu_soc_temp_dc(void){return temp;}
struct w58_history;
static struct w58_history gpu_history;
static uint64_t redwood_touch_last,gpu_slumber_entries;
static unsigned gpu_w58=1;
#include "account.inc"
static uint32_t gpu_therm_cap_idx,gpu_min_idx,gpu_max_idx,gpu_lock_idx,gpu_cur_speed,gpu_cur_bus;
static uint32_t floor_now,cap_on_lock,votes,gpu_hfi_inflight;
static uint64_t gpu_smooth_steps;
static bool core_powered=true,gmu_runs=true,hfi_quiet,held;
static int gpu_speed_grp;
static int *gpu_speed_lock=&gpu_speed_grp;
#define lck_grp_alloc_init(...) 1
#define lck_mtx_alloc_init(...) (&gpu_speed_grp)
#define HFI_MSG_GX_BW_PERF_VOTE 1
static void lck_mtx_lock(int *p){
    assert(!held && p==gpu_speed_lock);held=true;
    if(cap_on_lock)gpu_therm_cap_idx=cap_on_lock;
}
static void lck_mtx_unlock(int *p){assert(held&&p==gpu_speed_lock);held=false;}
static uint32_t gpu_current_active_floor(void){return floor_now;}
static uint32_t gpu_bus_index(uint32_t i){return i+1;}
static bool hfi_send(const char *s,int type,uint32_t *vote,int n){
    assert(s && type==1 && n==4 && held && gpu_hfi_inflight==1 && hfi_quiet);
    assert(vote[2]>=1 && vote[2]<GPU_SPEEDS && vote[3]==gpu_bus_index(vote[2]));
    ++votes;return true;
}
#include "vote.inc"
static void test_cap(void){
    unsigned cases=0;
    for(unsigned t=0;t<GPU_SPEEDS;++t)
    for(unsigned limit=0;limit<GPU_SPEEDS;++limit)
    for(unsigned now=1;now<GPU_SPEEDS;++now)
    for(unsigned req=1;req<GPU_SPEEDS;++req)
    for(unsigned floor=0;floor<GPU_SPEEDS;++floor){
        gpu_cur_speed=now;gpu_cur_bus=now+1;gpu_max_idx=limit;
        preempt_on=floor!=0;floor_now=floor;
        unsigned cap=MIN(t?t:13,MIN(limit?limit:13,12));
        bool changed=t!=gpu_therm_cap_idx;
        assert(hakios_dada_gpu_set_thermal_cap(t)==(changed||now>cap));
        assert(gpu_auto_cap_idx()==cap);
        assert(gpu_apply_effective_speed_ex(req,false));
        unsigned want=MIN(MAX(req,floor),cap);
        if(now<=cap && now>want+2)want=now-2;
        assert(gpu_cur_speed==want && gpu_cur_bus==want+1 && !held && !gpu_hfi_inflight);
        ++cases;
    }
    gpu_max_idx=0;gpu_min_idx=12;gpu_lock_idx=13;gpu_cur_speed=13;
    cap_on_lock=4;
    assert(gpu_apply_effective_speed_ex(12,false) && gpu_cur_speed==4);
    cap_on_lock=gpu_min_idx=gpu_lock_idx=0;
    unsigned before=votes;gpu_slumbering=true;
    assert(!gpu_apply_effective_speed_ex(10,true) && votes==before);
    gpu_slumbering=false;gpu_idle_bw=true;
    assert(!gpu_apply_effective_speed_ex(10,false) && votes==before && !held);
    gpu_idle_bw=preempt_on=false;
    hakios_dada_gpu_set_thermal_cap(0);
    printf("PASS %u GPU votes, limit changed under lock, dark and idle paths\n",cases);
}
static unsigned apply(unsigned flags,unsigned eff_gpu_cap,uint64_t touch_since_ns){
    unsigned want=2,eff_mode=(flags&1)?2:1,g_cpu_profile=(flags&2)?0:1;
    bool panel_dark=flags&4,cam_live=flags&8;
    unsigned eff_blvl_gpu=!!(flags&16),gpu_speeds=GPU_SPEEDS;
    uint64_t now=clock_ns;
#include "gov.inc"
    return want;
}
#define NSEC_PER_MSEC 1000000ull
#define NSEC_PER_USEC 1000ull
#include "pace.inc"
#ifdef CHECK_RM_THERMAL
#include "rm_thermal.inc"
static void test_thermal(void){
    unsigned count=0;
    for(unsigned prior=0;prior<=6;prior++){
        for(unsigned u=44;u<=45;u++)for(int t=-2001;t<=1001;t++){
            struct dada_therm_smooth_state_w66 x={0},y={0};
            unsigned a=prior,b=prior;
            for(int i=0;i<2;i++){
                a=dada_batt_therm_tier_w66(&x,true,true,1,0,t,u,a);
                b=dada_batt_therm_tier_w73(&y,true,true,1,0,t,u,b);
                assert(a==b && x.pending_tier==y.pending_tier && x.up_streak==y.up_streak);
                if(t>=455 && t<=1000)assert(a==6);
                struct dada_batt_therm_caps m,n;
                dada_batt_therm_caps_w66(a,true,1,0,false,&m);
                dada_batt_therm_caps_w73(b,true,1,0,false,&n);
                assert(m.perf_max_khz==n.perf_max_khz && m.prime_max_khz==n.prime_max_khz);
                assert(m.gpu_max_idx==n.gpu_max_idx && m.touch_cap==n.touch_cap);
                count++;
            }
        }
    }
    for(int t=-2001;t<=1501;t++)for(int prev=0;prev<=1;prev++)for(unsigned u=44;u<=45;u++)
        assert(dada_boot_hot(prev,u,t)==rm_boot_hot(prev,u,t));
    assert(dada_boot_hot(false,44,860) && dada_boot_hot(true,44,820));
    assert(!dada_boot_hot(true,44,819) && !dada_boot_hot(true,45,860));
    unsigned state=0;
    bool stepped=false;
    assert(dada_therm_cap_slew_w66(&state,true,5,true,2,13,&stepped)==5);
    for(unsigned i=6;i<=13;i++)assert(dada_therm_cap_slew_w66(&state,false,0,false,2,13,&stepped)==i);
    assert(state==0);
    printf("PASS %u passive thermal transitions vs v78, startup and cooldown\n",count);
}
#endif
static uint64_t frames,wait_ticks,slow_count;
static uint64_t presented(uint64_t *wait,uint64_t *slow){
    *wait=wait_ticks;*slow=slow_count;return frames;
}
static struct dada_game_pace_state_w73 gp_w73_st;
static uint64_t gp_frame_start,gp_frames_start,gp_wait_start,gp_slow_start,g_stat_gp_releases_w73;
static uint32_t g_stat_gp_cap_idx_w73,g_stat_gp_cap_mhz_w73,g_stat_gp_band_w73;
static unsigned paced_tick(unsigned flags,unsigned eff_gpu_cap,unsigned busy,unsigned *cpu_cap){
    const uint32_t gpu_low=2,gpu_speeds=(flags&32)?11:GPU_SPEEDS;
    uint32_t gpu_mhz[GPU_SPEEDS]={[10]=832,[11]=(flags&64)?899:900};
    unsigned g_cpu_profile=(flags&8)?2:1,eff_mode=(flags&16)?2:1;
    bool nx789j=!(flags&128),g_game_pace_w73=!(flags&256),g_gpu_therm_v78=!(flags&512);
    bool cam_live=flags&1,panel_dark=flags&2,gpu_sustained=!(flags&4);
    bool gburst_active=flags&1024,short_sample=flags&2048;
    uint64_t (*hakios_fb_presented)(uint64_t *,uint64_t *)=(flags&4096)?NULL:presented;
    uint64_t now=clock_ns;
    unsigned gpu_busy=busy,gpu_ema=450;
    unsigned before=gpu_therm_cap_idx;
#include "frame.inc"
    *cpu_cap=gp_cap_cpu;
    assert(gpu_therm_cap_idx==eff_gpu_cap && gpu_auto_cap_idx()==eff_gpu_cap);
    assert(gpu_relimit==(before!=eff_gpu_cap || gpu_cur_speed>eff_gpu_cap));
    assert(g_stat_gp_cap_idx_w73==gp_w73_st.cap_idx && g_stat_gp_band_w73==gp_w73_st.fps_band);
    assert(gpu_apply_effective_speed_ex(13,false) && gpu_cur_speed==eff_gpu_cap);
    return eff_gpu_cap;
}
static void test_pacing(void){
    unsigned cpu;
    preempt_on=true;floor_now=gpu_boot_cap_idx=13;
    gpu_min_idx=gpu_max_idx=gpu_lock_idx=gpu_therm_cap_idx=0;
    gpu_idle_bw=gpu_slumbering=dark=false;
    clock_ns=1;
    for(unsigned flags=0;flags<8192;flags++){
        gp_w73_st=(struct dada_game_pace_state_w73){0};
        gp_frame_start=0;
        assert(paced_tick(0,13,300,&cpu)==13 && cpu==0);
        clock_ns+=500*NSEC_PER_MSEC;frames+=60;wait_ticks+=60*NSEC_PER_MSEC;
        assert(paced_tick(0,13,300,&cpu)==11 && g_stat_gp_cap_mhz_w73==900);
        clock_ns+=20*NSEC_PER_MSEC;
        unsigned limit=paced_tick(flags,13,300,&cpu);
        bool eligible=!(flags&~(1024u|2048u));
        assert(cpu==(eligible?11u:0u));
        bool active=eligible && !(flags&1024);
        assert(limit==(active?11u:13u));
        assert((gp_frame_start!=0)==active && (g_stat_gp_band_w73!=0)==active);
        assert(paced_tick(0,7,300,&cpu)==7);
        assert(paced_tick(2048,13,880,&cpu)==13);
    }
    for(unsigned i=0;i<4;i++){
        const unsigned fps[]={30,60,90,120},cap[]={9,10,11,11};
        gp_frame_start=0;
        assert(paced_tick(0,13,300,&cpu)==13);
        clock_ns+=500*NSEC_PER_MSEC;frames+=fps[i]/2;
        assert(paced_tick(0,13,300,&cpu)==cap[i] && g_stat_gp_band_w73==fps[i]);
        clock_ns+=500*NSEC_PER_MSEC;frames+=60;slow_count++;
        assert(paced_tick(0,13,300,&cpu)==13 && !gp_w73_st.cap_idx);
    }
    for(unsigned ms=0;ms<=1500;ms++){
        uint64_t ns=ms*NSEC_PER_MSEC;
        assert(dada_touch_boost_stage_v28(1,1,ns,1000)==(ms<240?1:ms<700?2:0));
        assert(dada_touch_boost_stage_v28(1,2,ns,1000)==(ms<350?1:ms<1000?2:0));
        assert(dada_touch_boost_stage_v28(2,1,ns,1000)==(ms<180?1:ms<450?2:0));
    }
    printf("PASS 8192 pacing transitions, 30/60/90/120 fps, 4503 touch stages, CPU and GPU ceilings\n");
}
int main(void){
    test_cap();
    test_pacing();
#ifdef CHECK_RM_THERMAL
    test_thermal();
#endif
    unsigned tested=0;
    const unsigned durations[]={0,28799,28800,57599,57600,287999,288000,9600000,9600001};
    clock_ns=5000000000ull;
    for(unsigned i=0;i<sizeof durations/sizeof durations[0];i++){
        unsigned ticks=durations[i];
        for(unsigned age=0;age<3;age++){
            for(unsigned flags=0;flags<512;flags++){
                preempt_on=flags&32;gpu_slumbering=flags&64;gpu_idle_bw=flags&128;
                temp=flags&256?810:600;
                dark=flags&4;
                dada_motion_tick=clock_ns-1000000;
                gpu_last_submit_ns=clock_ns-(age==0?1000000ull:age==1?399999999ull:400000000ull);
                gpu_last_mid_ns=gpu_last_heavy_ns=gpu_last_burst_ns=gpu_ease_longest_ticks=0;
                time_taken(ticks,1,1,0,false,0,0);
                assert(gpu_ease_longest_ticks==(ticks<=9600000?ticks:0));
                for(unsigned cap=2;cap<GPU_SPEEDS;cap++){
                    unsigned target=flags||age==2||ticks>9600000?2:ticks>=57600?9:ticks>=28800?7:2;
                    assert(apply(flags,cap,1)==MIN(cap,target));
                    assert(apply(flags,cap,400000000)==2);
                    tested++;
                }
            }
        }
    }
    preempt_on=dark=gpu_slumbering=gpu_idle_bw=false;
    gpu_last_submit_ns=clock_ns;
    temp=500;
    time_taken(70000,1,2,0,false,0,0);
    dada_motion_tick=clock_ns-400000000;
    assert(apply(0,11,0)==2);
    dada_motion_tick=clock_ns;
    assert(apply(0,11,0)==9);
    gpu_active_floor_cfg=0;
    assert(apply(0,11,0)==2);
    printf("PASS %u cases: 1.5/3 ms, motion and submit expiry, thermal and camera limits\n",tested);
}
