#pragma once
/* Eligibility only. The existing, permissive decoder still dispatches reports. */
static inline unsigned le113(const uint8_t *p) { return p[0] | ((unsigned)p[1]<<8); }
static inline bool envelope113(const uint8_t *p,size_t len,bool current) {
    if(!current || len<7 || p[0]!=4 || le113(p+5)!=len-7)return false;
    unsigned id=le113(p+3),seen=0,limit=id==0x21?1000u:10240u;
    if(id!=0x21 && id!=0x22)return false;
    size_t i=7;
    while(i<len){
        if(len-i<3)return false;
        unsigned t=p[i],n=le113(p+i+1);
        i+=3;
        if(n>len-i || (t!=1 && t!=2) || (seen&t))return false;
        if(t==1){if(n!=8)return false;}
        else if(n<=2 || n-2>limit || le113(p+i)!=n-2)return false;
        seen|=t;
        i+=n;
    }
    return seen==3;
}
