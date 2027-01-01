#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>

enum { S114_CAP=16, S114_STABLE=2000, S114_MERGE=-1, S114_PASS=0 };
#define S114_INSN UINT32_C(0x9402ad31)
static const uint8_t uuid114[16]={
    0x96,0x76,0x1f,0x21,0x2e,0xb3,0x3e,0x83,0xb4,0xa1,0x20,0x25,0x60,0x3c,0xb5,0xec
};
static const char *const sel114[]={
    "setScene:shouldBeKeptActiveWhileForeground:withContextGenerator:",
    "workspace:didAddScene:", "workspace:willRemoveScene:",
    "sceneDidDeactivate:withContext:", "_activateScene:", "sceneDidActivate:"
};
static const char *const abi114[]={
    "v36@0:8@16B24@?28","v32@0:8@16@24","v32@0:8@16@24",
    "v32@0:8@16@24","v24@0:8@16","v24@0:8@16"
};
static inline bool installable114(const uint8_t *uuid,uint32_t call,const char *const *types){
    if(!uuid || !types || memcmp(uuid,uuid114,16) || call!=S114_INSN)return false;
    for(unsigned i=0;i<6;i++)if(!types[i] || strcmp(types[i],abi114[i]))return false;
    return true;
}
static inline bool off114(const char *args){
    while(*args){
        while(*args==' ')args++;
        const char *start=args;
        while(*args && *args!=' ')args++;
        if(args-start==5 && !memcmp(start,"sbo=1",5))return true;
    }
    return false;
}
struct state114 {
    uint64_t gen,ticket,first,last,stable,due;
    unsigned fast,level;
    bool registered,pending,recovering;
};
struct token114 { uint64_t gen,ticket; unsigned slot; };
static inline bool target114(uintptr_t pc,uintptr_t expected,bool main,bool pair,bool taken){
    return main && expected && pc==expected && pair && !taken;
}
static inline void clear114(struct state114 *s){
    uint64_t gen=s->gen+1;
    *s=(struct state114){.gen=gen?gen:1};
}
static inline void cancel114(struct state114 *s){
    s->ticket++;
    s->pending=s->recovering=false;
}
static inline void register114(struct state114 *s,bool keep,bool generator){
    if(!keep || !generator)clear114(s);
    else s->registered=true; /* A duplicate YES never renews the retry budget. */
}
static inline struct token114 token114(const struct state114 *s,unsigned i){
    return (struct token114){s->gen,s->ticket,i};
}
static inline bool same114(const struct state114 *s,struct token114 t){
    return t.slot<S114_CAP && s->registered && s->gen==t.gen && s->ticket==t.ticket;
}
static inline void activated114(struct state114 *s,uint64_t now){
    if(!s->registered || s->recovering)return;
    cancel114(s);
    s->recovering=true;
    s->stable=now;
}
static inline bool stable114(struct state114 *s,uint64_t now,bool active){
    if(!s->recovering || now<s->stable || now-s->stable<S114_STABLE)return false;
    cancel114(s);
    if(!active)return false;
    bool was=s->level!=0;
    s->fast=s->level=0;
    return was;
}
static inline int retry114(struct state114 *s,uint64_t now){
    if(!s->registered)return S114_PASS;
    if(s->pending)return S114_MERGE;
    cancel114(s);
    if(!s->level){
        if(!s->fast || now<s->last || now-s->last>=S114_STABLE){
            s->first=s->last=now;
            s->fast=1;
            return S114_PASS;
        }
        if(s->fast==1 || now-s->first>=S114_STABLE){
            s->first=s->last;
            s->last=now;
            s->fast=2;
            return S114_PASS;
        }
    }
    static const unsigned delay[]={250,500,1000,2000,5000};
    if(s->level<5)s->level++;
    s->pending=true;
    s->due=now+delay[s->level-1];
    return (int)delay[s->level-1];
}
static inline bool fire114(struct state114 *s,struct token114 t,uint64_t now,bool alive,bool valid,
                           bool active,bool foreground,bool delegate){
    if(!same114(s,t) || !s->pending || now<s->due)return false;
    cancel114(s); /* The IMP can synchronously remove or reactivate this scene. */
    if(!alive || !valid || !delegate){clear114(s);return false;}
    return foreground && !active;
}
static inline unsigned free114(unsigned occupied){
    for(unsigned i=0;i<S114_CAP;i++)if(!(occupied&(1u<<i)))return i;
    return S114_CAP;
}
