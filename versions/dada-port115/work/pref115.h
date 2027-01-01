#pragma once
/* All state transitions run on the private diagnostics queue. */
struct pref115_plan {unsigned gen,phase,windows,shots;};
static inline unsigned begin115(struct pref115_plan *p,unsigned phase){
    if(!phase){p->phase=0;++p->gen;return 0;}
    if(phase>3 || phase<=p->phase || (!p->phase && p->windows>=4))return 0;
    if(!p->phase)++p->windows;
    p->phase=phase;
    return ++p->gen;
}
static inline int take115(struct pref115_plan *p,unsigned gen){
    if(!p->phase || gen!=p->gen || p->shots>=12)return 0;
    ++p->shots;return 1;
}
