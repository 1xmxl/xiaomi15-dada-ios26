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
#define T111_MAX 8192u
struct top115_counts { unsigned used,invalid,probe,full; };
static inline unsigned slot115(uint64_t id)
{
    id = (id ^ (id >> 30)) * 0xbf58476d1ce4e5b9ULL;
    id = (id ^ (id >> 27)) * 0x94d049bb133111ebULL;
    return (unsigned)(id ^ (id >> 31)) & (T111_MAX-1);
}
static inline struct t111 *lookup111(struct t111 *table,uint64_t tid)
{
    unsigned first=slot115(tid);
    for(unsigned n=0;n<32;n++){
        struct t111 *v=&table[(first+n)%T111_MAX];
        if(!v->tid || v->tid==tid) return v;
    }
    return NULL;
}

static inline struct t111 *insert115(struct t111 *map,uint64_t id,struct top115_counts *c)
{
    if(!id){++c->invalid;return NULL;}
    struct t111 *row=lookup111(map,id);
    if(!row){if(c->used==T111_MAX)++c->full;else ++c->probe;return NULL;}
    if(!row->tid)++c->used;
    return row;
}
