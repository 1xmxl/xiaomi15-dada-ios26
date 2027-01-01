#pragma once
struct row111 {
    int pid;
    unsigned op[5],all,same,errors[4],sid,seed,big;
    uint64_t bytes,ticks;
};
struct surface111 {
    struct row111 rows[64];
    unsigned overflow;
};
static inline void surf111_add(struct surface111 *s,int pid,unsigned op,unsigned err,
    unsigned sid,unsigned seed,bool all,uint64_t bytes,uint64_t ticks)
{
    for(unsigned i=0;i<64;i++){
        struct row111 *r=&s->rows[i];
        if(r->pid && r->pid!=pid) continue;
        r->pid=pid;
        if(op<5) r->op[op]++;
        if(err && err<=4)r->errors[err-1]++;
        if(op==6 && !err && all){
            r->all++;
            if(sid && sid==r->sid && seed==r->seed)r->same++;
            r->sid=sid; r->seed=seed;
        }
        if(bytes){r->big++;r->bytes+=bytes;r->ticks+=ticks;}
        return;
    }
    s->overflow++;
}
