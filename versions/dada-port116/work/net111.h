#pragma once
struct net111 {
    uint64_t wall,cpu,settle,plat;
    uint32_t ns,np,sa,sb,ca,cb;
};
static inline void net111_wait(struct net111 *n,bool settle,uint64_t dt){
    if(settle){n->settle+=dt;n->ns++;}
    else{n->plat+=dt;n->np++;}
}
static inline void net111_end(struct net111 *n,uint64_t dt,uint64_t before,uint64_t after,unsigned stage,unsigned scans){
    n->wall=dt;n->cpu=after>=before?after-before:0;n->sb=stage;n->cb=scans;
}
