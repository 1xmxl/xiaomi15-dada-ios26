#include "surface111.h"
static surface111 counters111;
static unsigned busy111,drop111;
static void record111(unsigned op,IOReturn ret,unsigned sid=0,unsigned seed=0,bool all=false,
    uint64_t bytes=0,uint64_t ticks=0)
{
    int pid=proc_selfpid();
    if(pid<=0)return;
    if(__atomic_exchange_n(&busy111,1u,__ATOMIC_ACQUIRE)){
        __atomic_add_fetch(&drop111,1u,__ATOMIC_RELAXED);return;
    }
    unsigned err=ret==kIOReturnSuccess?0:ret==kIOReturnNoSpace?1:ret==kIOReturnNotFound?2:ret==kIOReturnBadArgument?3:4;
    surf111_add(&counters111,pid,op,err,sid,seed,all,bytes,ticks);
    __atomic_store_n(&busy111,0u,__ATOMIC_RELEASE);
}
extern "C" void dada_surface111_dump(void);
extern "C" void dada_surface111_dump(void)
{
    static surface111 snap;
    if(__atomic_exchange_n(&busy111,1u,__ATOMIC_ACQUIRE))return;
    snap=counters111;
    bzero(&counters111,sizeof(counters111));
    __atomic_store_n(&busy111,0u,__ATOMIC_RELEASE);
    unsigned drop=__atomic_exchange_n(&drop111,0u,__ATOMIC_RELAXED);
    redwood_tl("D111 surface overflow=%u contention=%u\n",snap.overflow,drop);
    for(unsigned i=0;i<64;i++){
        const row111 &r=snap.rows[i];
        if(!r.pid)break;
        uint64_t ns;
        absolutetime_to_nanoseconds(r.ticks,&ns);
        redwood_tl("D111 surf pid=%d 9/10/11/set/rm=%u/%u/%u/%u/%u all=%u same=%u err=%u/%u/%u/%u\n",
            r.pid,r.op[0],r.op[1],r.op[2],r.op[3],r.op[4],r.all,r.same,r.errors[0],r.errors[1],r.errors[2],r.errors[3]);
        if(r.big)redwood_tl("D111 big pid=%d n=%u bytes=%llu us=%llu\n",r.pid,r.big,r.bytes,ns/1000);
    }
}
