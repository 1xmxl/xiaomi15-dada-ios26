#pragma once
struct peak112 { uint64_t when; unsigned sa,sb,ca,cb; };
static inline struct peak112 capture112(uint64_t ticks,const struct net111 *p,unsigned stage,unsigned scans){
    return (struct peak112){ticks,p->sa,stage,p->ca,scans};
}
