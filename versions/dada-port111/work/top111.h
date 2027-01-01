#pragma once
struct t111 { uint64_t tid,usr,sys; };
static inline void rank111(struct t111 best[3],struct t111 cur,const struct t111 *prev)
{
    if (!prev || prev->tid!=cur.tid || prev->usr>cur.usr || prev->sys>cur.sys) return;
    cur.usr-=prev->usr; cur.sys-=prev->sys;
    for (unsigned i=0;i<3;i++) if (cur.usr+cur.sys>best[i].usr+best[i].sys) {
        struct t111 tmp=best[i]; best[i]=cur; cur=tmp;
    }
}
#define T111_MAX 4096u
static inline struct t111 *lookup111(struct t111 *table,uint64_t tid)
{
    for(unsigned n=0;n<32;n++){
        struct t111 *v=&table[(tid+n)%T111_MAX];
        if(!v->tid || v->tid==tid) return v;
    }
    return NULL;
}
