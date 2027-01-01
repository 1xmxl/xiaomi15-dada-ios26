#pragma once
#include "gate112.h"
#define L112 192
#define B112 12288
#define FR112 18
#define N112 144
struct stack112 {uint64_t tid,hash; unsigned n,hits; uintptr_t pc[FR112];};
struct hit112 {uintptr_t cls,from;uint64_t tid;unsigned op,count;};
struct hist112 {struct hit112 item[128];unsigned count[4],depth,drop;};
struct trace112 {unsigned used,failed,skip,dropped,overflow;struct stack112 row[N112];};
#include "stats113.h"
struct line112 {unsigned bytes,seq,round;int pid;};
static inline size_t line112_make(struct line112 *m,char *buf,uint64_t tid,uint64_t hash,const char *body){
    int n=snprintf(buf,L112,"D112 S p=%d t=%llu r=%u n=%u h=%llx %s",m->pid,
        (unsigned long long)tid,m->round,m->seq+1,(unsigned long long)hash,body);
    if(n<=0 || m->bytes>B112)return 0;
    unsigned len=(unsigned)n<L112?(unsigned)n:L112-1;
    if(len+1>B112-m->bytes)return 0;
    for(unsigned i=0;i<len;i++)if(buf[i]=='\n'||buf[i]=='\r')buf[i]=' ';
    buf[len++]='\n';m->bytes+=len;m->seq++;return len;
}
static inline bool frame112(uintptr_t fp,uintptr_t lo,uintptr_t hi){
    return fp && lo && hi>lo && fp>=lo && fp<=hi && hi-fp>=16 && !(fp&7);
}
static inline void record_stack112(struct trace112 *a,uint64_t tid,const uintptr_t *pc,unsigned n) {
    if(!tid || !n || n>FR112 || !pc[0]){a->failed++;return;}
    uint64_t h=1469598103934665603ull;
    for(unsigned i=0;i<n;i++)h=(h^pc[i])*1099511628211ull;
    for(unsigned i=0;i<a->used;i++){
        struct stack112 *s=&a->row[i];
        if(tid==s->tid && h==s->hash && n==s->n && !memcmp(pc,s->pc,n*sizeof(*pc))){s->hits++;return;}
    }
    if(a->used==N112){a->overflow++;return;}
    struct stack112 *s=&a->row[a->used++];
    s->tid=tid;s->hash=h;s->n=n;s->hits=1;memcpy(s->pc,pc,n*sizeof(*pc));
}
static inline void add_hit112(struct hist112 *a,unsigned op,unsigned depth,uintptr_t cls,
                              uintptr_t from,uint64_t tid){
    a->count[op]++;
    if(depth)a->depth++;
    if(op<2)return;
    unsigned slot=(unsigned)((cls>>4)^(from>>2)^tid^op)&127;
    for(unsigned i=0;i<8;i++){
        struct hit112 *h=&a->item[(slot+i)&127];
        if(!h->count)*h=(struct hit112){cls,from,tid,op,0};
        if(h->cls==cls && h->from==from && h->tid==tid && h->op==op){h->count++;return;}
    }
    a->drop++;
}
static inline unsigned top112(uint64_t delta,unsigned i,unsigned idx[3],uint64_t score[3]){
    for(unsigned j=1;j<3;j++)if(delta>score[j]){
        if(j==1){score[2]=score[1];idx[2]=idx[1];}
        idx[j]=i;score[j]=delta;return j;
    }
    return 0;
}
static inline bool busy112(uint64_t elapsed,uint64_t spent,unsigned pct){
    return elapsed && (spent>=elapsed || spent>=((elapsed*pct+99)/100));
}
static inline bool abi112(const char *s,unsigned i) {
    static const char *const abi[]={"v16@0:8","v20@0:8B16","v64@0:8{CGAffineTransform=dddddd}16",
        "v144@0:8{CATransform3D=dddddddddddddddd}16"};
    return s && i<4 && !strcmp(s,abi[i]);
}
