#pragma once
/* No object references or transform buffers escape the measurement window. */
struct repeat113 {
    struct transform113 {uintptr_t obj,caller;uint64_t hash;unsigned op;} x[256];
    unsigned compared,same,drop;
};
static inline void transform113(struct repeat113 *r,uintptr_t obj,uintptr_t caller,unsigned op,const void *matrix,size_t n){
    uint64_t h=1469598103934665603ull;
    for(size_t j=0;j<n;j+=8){
        uint64_t v;memcpy(&v,(const char*)matrix+j,8);
        h=(h^v)*1099511628211ull;
    }
    unsigned pos=(unsigned)(((obj>>4)*2654435761u)^(caller>>2)^op);
    for(unsigned i=0;i<8;i++){
        struct transform113 *p=&r->x[(pos+i)&255u];
        if(!p->op){*p=(struct transform113){obj,caller,h,op};return;}
        if(p->op==op && p->obj==obj && p->caller==caller){
            r->compared++;r->same+=h==p->hash;p->hash=h;return;
        }
    }
    r->drop++;
}
static inline bool fire113(unsigned rounds,unsigned hot,uint64_t now,uint64_t cool,int still){
    if(rounds>1 || now<cool)return false;
    if(!rounds)return hot>=2;
    /* Give a quiet high-CPU period priority, then take a labelled fallback. */
    return (still==1 && hot>=2) || now-cool>=25000000u;
}
static inline unsigned trim113(const uintptr_t *p,unsigned n){
    while(n && !p[n-1])n--;
    return n>1 && p[0] && p[1]?n:0;
}
struct group113 {unsigned idx,hits,tids;};
struct summary113 {struct group113 chain[N112],leaf[N112];unsigned nc,nl;};
static inline void group113(struct summary113 *g,const struct trace112 *a,uint64_t main){
    for(unsigned i=0;i<a->used;i++){
        const struct stack112 *s=a->row+i;
        struct group113 *v=NULL;
        for(unsigned j=0;j<g->nl;j++)if(a->row[g->leaf[j].idx].pc[0]==s->pc[0]){v=g->leaf+j;break;}
        if(!v){v=&g->leaf[g->nl++];v->idx=i;}
        v->hits+=s->hits;
        if(s->tid==main)continue;
        v=NULL;
        for(unsigned j=0;j<g->nc;j++){
            const struct stack112 *o=a->row+g->chain[j].idx;
            if(o->hash==s->hash && o->n==s->n && !memcmp(o->pc,s->pc,s->n*sizeof(*s->pc))){v=g->chain+j;break;}
        }
        if(!v){v=&g->chain[g->nc++];v->idx=i;}
        v->hits+=s->hits;
        v->tids++; /* record_stack112 already folds equal stacks per TID. */
    }
}
