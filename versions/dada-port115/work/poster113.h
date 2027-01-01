#pragma once
#include "gate112.h"
enum { BUILD113, REPLY113, ERROR113, DONE113, INGEST113, FINAL113, STAGES113 };
struct phase113 { unsigned ok,fail,offered; };
struct snapshots113 {
    struct phase113 stage[STAGES113];
    uint64_t keys[64];
    unsigned n,descriptors,duplicates,unknown,overflow;
};
static inline bool factory113(const char *types,unsigned i) {
    return types && i<2 && !strcmp(types,i?"@24@0:8I16B20":"@16@0:8");
}
static inline bool signature113(unsigned i,const char *types) {
    static const char *const enc[STAGES113]={"@40@0:8@16@24o^@32","@24@0:8@16","v24@0:8@16",
        "v40@0:8@16@24@32","B32@0:8@16o^@24","@24@0:8@16"};
    return types && i<STAGES113 && !strcmp(types,enc[i]);
}
static inline void count113(struct snapshots113 *s,unsigned op,bool ok,bool known,uint64_t key) {
    if(op>=STAGES113)return;
    struct phase113 *p=s->stage+op;
    if(!ok)p->fail++;
    else if(op==REPLY113 || op==FINAL113)p->offered++; /* Future returned, still pending. */
    else p->ok++;
    if(op!=REPLY113 && op!=ERROR113)return;
    if(!known){s->unknown++;return;}
    s->descriptors++;
    for(unsigned i=0;i<s->n;i++)if(s->keys[i]==key){s->duplicates++;return;}
    if(s->n<64)s->keys[s->n++]=key;else s->overflow++;
}
