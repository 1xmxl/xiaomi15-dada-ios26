#include <assert.h>
#include <stdio.h>
#include <pthread.h>
#include "scene114.h"
#include "gate112.h"

static struct state114 pending(void){
    struct state114 s={0};
    clear114(&s);
    assert(retry114(&s,0)==0 && !s.pending);
    register114(&s,true,false);
    assert(!s.registered);
    register114(&s,true,true);
    assert(!retry114(&s,0));
    assert(!retry114(&s,100));
    assert(retry114(&s,1999)==250);
    return s;
}
static bool invoke(struct state114 *s,struct token114 t,uint64_t now){
    return fire114(s,t,now,true,true,false,true,true);
}
static void lifecycle(void){
    struct state114 s=pending();
    struct token114 t=token114(&s,0);
    register114(&s,true,true);
    for(int j=0;j<200;j++)assert(retry114(&s,2000)==S114_MERGE);
    assert(!invoke(&s,t,2248));
    assert(invoke(&s,t,2249));
    assert(!invoke(&s,t,2250));
    int steps[]={500,1000,2000,5000,5000};
    uint64_t now=2249;
    for(unsigned j=0;j<5;j++){
        assert(retry114(&s,now)==steps[j]); /* synchronous re-entry */
        t=token114(&s,0);
        now+=steps[j];
        assert(!invoke(&s,t,now-1));
        assert(invoke(&s,t,now));
    }
    assert(retry114(&s,now)==5000);
    t=token114(&s,0);
    activated114(&s,now);
    assert(!invoke(&s,t,now+5000));
    activated114(&s,now+100);
    assert(!stable114(&s,now+1999,true));
    assert(s.level==5);
    assert(retry114(&s,now+1999)==5000);
    activated114(&s,now+2000);
    assert(!stable114(&s,now+4000,false));
    assert(s.level==5);
    activated114(&s,now+4001);
    assert(stable114(&s,now+6001,true));
    assert(!s.level && !s.fast);
    assert(!retry114(&s,now+6002));
    assert(!retry114(&s,now+7002));
    assert(!retry114(&s,now+8002)); /* half-open rolling window */
    assert(retry114(&s,now+9001)==250);
    assert(invoke(&s,token114(&s,0),now+9252)); /* 251 ms */
    for(unsigned mask=0;mask<32;mask++){
        s=pending();t=token114(&s,0);
        bool ok=fire114(&s,t,2249,mask&1,mask&2,mask&4,mask&8,mask&16);
        assert(ok==(mask==27) && !s.pending);
        assert(!invoke(&s,t,3000));
    }
    for(int op=0;op<5;op++){
        s=pending();t=token114(&s,0);
        switch(op){
            case 0:register114(&s,false,true);break;
            case 1:clear114(&s);break;
            case 2:cancel114(&s);break; /* external / handshake */
            case 3:activated114(&s,2200);break;
            default:register114(&s,true,false);
        }
        assert(!invoke(&s,t,2400));
        clear114(&s);register114(&s,true,true);
        retry114(&s,2500);retry114(&s,2600);retry114(&s,2700);
        assert(!invoke(&s,t,3000) && s.pending);
        assert(invoke(&s,token114(&s,0),3000));
    }
}
static void gates(void){
    uint8_t uuid[16];
    memcpy(uuid,uuid114,16);
    assert(installable114(uuid,S114_INSN,abi114));
    assert(!installable114(uuid,S114_INSN^1,abi114));
    assert(!installable114(NULL,S114_INSN,abi114));
    for(int i=0;i<16;i++){
        uuid[i]^=1;
        assert(!installable114(uuid,S114_INSN,abi114));
        uuid[i]^=1;
    }
    const char *types[6];
    for(unsigned i=0;i<6;i++){
        assert(sel114[i] && sel114[i][0]);
        memcpy(types,abi114,sizeof(types));
        types[i]=NULL;assert(!installable114(uuid,S114_INSN,types));
        types[i]="v36@0:8@16B24@28";assert(!installable114(uuid,S114_INSN,types));
    }
    for(int m=0;m<16;m++)
        assert(target114(m&1?0x52320:0x8570,0x52320,m&2,m&4,m&8)==(m==7));
    assert(!target114(0,0,true,true,false));
    assert(off114("  sbo=1 ") && off114("s2=1 cputop=15 sbo=1"));
    assert(!off114("xsbo=1 sbo=10 sbo=0") && !off114(""));
    assert(!gate112("sbo=1 sample=0 cputop=15") && gate112("sbo=1 s2=1 cputop=15"));
    for(unsigned i=0;i<=S114_CAP;i++)assert(free114((1u<<i)-1)==i);
    for(unsigned i=0;i<S114_CAP;i++)assert(free114(~(1u<<i))==i);
}
static __thread unsigned nested;
static void inner(unsigned n){
    unsigned old=nested;
    nested=n;
    if(n)inner(n-1);
    assert(nested==n);
    nested=old;
}
static void *worker(void *arg){
    (void)arg;
    for(unsigned i=0;i<2500;i++){
        inner(4);assert(nested==0);
        struct state114 s=pending();
        struct token114 old=token114(&s,0);
        cancel114(&s);
        assert(!invoke(&s,old,2400));
    }
    return NULL;
}
int main(void){
    gates();lifecycle();
    pthread_t jobs[4];
    for(int j=0;j<4;j++)assert(!pthread_create(&jobs[j],NULL,worker,NULL));
    for(int j=0;j<4;j++)assert(!pthread_join(jobs[j],NULL));
    puts("PASS 23G90 UUID/BL/6 ABI, source/handshake gates, rolling 2s, 249/250/251, 500/1000/2000/5000, merge, reentry, recovery, 32 predicates, stale tickets/reuse, 16 slots, TLS 4x2500");
}
