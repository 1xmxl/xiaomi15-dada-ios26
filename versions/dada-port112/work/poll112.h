#pragma once
enum packet112 {P_OTHER,P_SSC,P_MOTION,P_PMIC,P_RPC,P_APR,P_PLAY,P_COUNT};
struct link112 {
    uint64_t last,hold;
    unsigned streak,p[P_COUNT],db,kicks,two,eligible,revoke;
    uint64_t worst;
};
static inline unsigned class112(unsigned indications,unsigned events,unsigned motion,bool bad) {
    if(!indications)return P_OTHER;
    return !bad && events && motion==events ? P_MOTION:P_SSC;
}
static inline void qualify112(struct link112 *l,uint64_t now,bool motion,bool veto) {
    if(veto){
        if(l->streak>=4)l->revoke++;
        l->streak=0;l->hold=now+100000;l->last=0;
    }else if(motion && now>=l->hold){
        if(now<l->last || now-l->last>25000)l->streak=0;
        if(l->streak<4)l->streak++;
        l->last=now;
    }
}
static inline unsigned interval112(struct link112 *l,uint64_t now,unsigned original,
    unsigned mode,bool dark,unsigned sync,bool play,bool kicked,unsigned idle) {
    if(dark || sync || play || kicked){qualify112(l,now,false,true);return original;}
    if(original!=1000 || !idle || l->streak<4 || now<l->last || now-l->last>25000)return original;
    l->eligible++;
    if(mode!=2)return original;
    l->two++;
    return 2000;
}
static inline bool playkick112(bool play,unsigned mode,unsigned idle,unsigned sync){
    return !play || mode==2 || idle>=50 || sync;
}
