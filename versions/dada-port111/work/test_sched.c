/* Compare the two idle decisions on a single processor set. The kernel
 * still handles bound/RT threads, recommended masks and non-idle fallback. */
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdio.h>
#include <assert.h>
#define os_atomic_load(p,m) (*(p))
#define os_atomic_inc(p,m) ((void)0)
static uint64_t mask;
static int hakios_prime_bias_mode, hakios_bg_prime_iso_en;
static unsigned hakios_sched_panel_dark, hakios_sched_quiet_light, env;
#define hakios_prime_cpu_mask() mask
#define hakios_touch_active_now() ((env & 2) != 0)
#define hakios_boot_boost_active_now_w29() ((env & 4) != 0)
#define hakios_gpu_burst_active_now_w32() ((env & 8) != 0)
#define hakios_compute_burst_active_now_w46() ((env & 16) != 0)
#ifdef RM_REF
#define hakios_pick_idle_cpu rm_pick
#define hakios_should_override_idle_hint rm_override
#define pick reference_pick
#include "reference.inc"
#else
#include "picker.inc"
#endif

int pick(unsigned flags,int mode,uint64_t pmask,uint64_t idle,int hint,int pri,int *cursor) {
    mask=pmask;
    env=flags;
    hakios_sched_panel_dark=flags&1;
    hakios_sched_quiet_light=(flags>>5)&1;
    hakios_bg_prime_iso_en=(flags>>6)&1;
    hakios_prime_bias_mode=mode;
    if (hint>=0 && (idle&(1ULL<<hint)) && !hakios_should_override_idle_hint(hint,idle,pri)) return hint;
    return hakios_pick_idle_cpu(idle,pri,cursor);
}

#ifndef RM_REF
#ifdef CHECK_RM
extern int reference_pick(unsigned,int,uint64_t,uint64_t,int,int,int*);
#endif
typedef struct {
    uint64_t cpu_state_map[2], recommended_bitmask, pending_AST_URGENT_cpu_mask;
} *processor_set_t;
typedef struct {processor_set_t processor_set; int cpu_id,current_pri;} *processor_t;
static processor_t processor_array[8];
#define BASEPRI_RTQUEUES 97
#define PROCESSOR_IDLE 0
#define PROCESSOR_RUNNING 1
#define PROCESSOR_NULL NULL
#define PROCESSOR_SET_NULL NULL
#define lsb_first hakios_lsb_first64
#define bit_test(n,x) ((n)&(1ULL<<(x)))
#define change_locked_pset(a,b) (b)
#define hakios_fast_cores() mask
static processor_t legacy(processor_set_t starting_pset, processor_t processor,
                          int pri, int enabled) {
    struct {int sched_pri;} th={pri}, *thread=&th;
    uint32_t hakios_fast_pri=enabled?37:0;
    uint64_t hakios_other_mask=starting_pset->recommended_bitmask & ~mask;
    processor_set_t pset=starting_pset;
#include "old_picker.inc"
    return NULL;
}

int main(void) {
    unsigned long long count=0;
    for (int cpus=7;cpus<=8;cpus++) {
        uint64_t all=(1ULL<<cpus)-1;
        uint64_t pmask=3ULL<<(cpus-2);
        int prime=cpus-2;
        __typeof__(* (processor_set_t)0) state={{all,0},all,0};
        __typeof__(* (processor_t)0) pool[8]={0};
        for (int i=0;i<cpus;i++) {
            pool[i].processor_set=&state;
            pool[i].cpu_id=i;
            processor_array[i]=&pool[i];
        }
        mask=pmask;
        int cursor=-1;
        assert(legacy(&state,NULL,85,1)->cpu_id==prime);
        assert(legacy(&state,NULL,47,1)->cpu_id==prime);
        assert(legacy(&state,NULL,85,0)==NULL && legacy(&state,NULL,47,0)==NULL);
        assert(pick(66,1,pmask,all,prime,85,&cursor)<prime);
        assert(pick(66,1,pmask,all,0,47,&cursor)==prime);
        assert(pick(66,1,pmask,all,-1,47,&cursor)==prime+1);
        assert(pick(65,1,pmask,all,prime,47,&cursor)<prime);
        assert(pick(64,1,pmask,all,-1,47,&cursor)<prime);
        assert(pick(66,1,pmask,pmask,prime,4,&cursor)==-1);
        for (unsigned flags=0;flags<128;flags++) for (int mode=0;mode<=2;mode++)
        for (int pri=0;pri<97;pri++) for (uint64_t idle=0;idle<=all;idle++)
        for (int hint=-1;hint<cpus;hint++) {
            if (hint>=0 && !(idle&(1ULL<<hint))) continue;
            int a=hint;
            int cpu=pick(flags,mode,pmask,idle,hint,pri,&a);
            assert(cpu>=-1 && cpu<cpus);
            assert(cpu<0 || (idle & (1ULL<<cpu)));
            if (mode && (flags&1) && (idle&~pmask) && cpu>=0) assert(cpu<prime);
            if (mode && (flags&64) && pri<=10 && cpu>=0) assert(cpu<prime);
#ifdef CHECK_RM
            int b=hint;
            int rm=reference_pick(flags,mode,pmask,idle,hint,pri,&b);
            assert(cpu==rm && a==b);
#endif
            count++;
        }
        printf("%d cores, all idle: old 85 and 47 -> %d, new 85 -> 0, new 47 -> %d/%d\n",
               cpus,prime,prime,prime+1);
    }
    for (int bit=0;bit<64;bit++) {
        int cursor=63;
        assert(pick(66,1,1ULL<<bit,1ULL<<bit,-1,47,&cursor)==bit);
        assert(!hakios_should_override_idle_hint(64,1,47));
    }
    printf("OK %llu idle cases\n",count);
    return 0;
}
#endif

