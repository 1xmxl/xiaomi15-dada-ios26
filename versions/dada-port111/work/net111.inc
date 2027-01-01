#include <kern/thread.h>
#include <kern/recount.h>
#include <machine/machine_routines.h>
#include "net111.h"
static struct net111 step111;
static thread_t owner111;
static inline bool active111(void){
    return __atomic_load_n(&owner111,__ATOMIC_RELAXED)==current_thread();
}
static uint64_t ticks111(void){
    boolean_t old=ml_set_interrupts_enabled(FALSE);
    struct recount_times_mach t=recount_current_thread_times();
    ml_set_interrupts_enabled(old);
    return t.rtm_user+t.rtm_system;
}
static uint64_t us111(uint64_t ticks){
    uint64_t ns;
    absolutetime_to_nanoseconds(ticks,&ns);
    return ns/1000;
}
