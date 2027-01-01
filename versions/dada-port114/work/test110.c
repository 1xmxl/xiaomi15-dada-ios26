#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <pthread.h>
#include "w58_110.h"
#include "wifi110.h"
#include "cpu.inc"
#define say(...) ((void)0)
#include "diag110.inc"
unsigned dada_diag110;
uint64_t dada_main110=DADA_MAIN,dada_size110=DADA_LENGTH;
bool redwood_input_panel_is_dark(void) { return false; }
static void *sample(void *arg) {
    for (int i=0;i<5000;i++) {
        dada_sample110(0);
        dada_pa110(0,dada_whitelist[i%4].pa,4096,~0ull);
    }
    return arg;
}
static void diag_test(void) {
    pthread_t a,b;
    assert(!pthread_create(&a,NULL,sample,NULL));
    assert(!pthread_create(&b,NULL,sample,NULL));
    assert(!pthread_join(a,NULL)); assert(!pthread_join(b,NULL));
    for(unsigned i=1;i<5;i++) assert(phys110[0][i]==2500);
    assert(motion110[0][0]==10000);
    dada_pa110(2,0,4096,~0ull); dada_pa110(1,DADA_MAIN,4096,0xffffffffu);
    dada_pa110(3,0xfc800000,4096,~0ull);
    assert(phys110[3][5] && phys110[2][6] && phys110[1][7]);
    report110();
    puts("PASS atomic IMU/PA 10000 increments, ranges, hole, failure and mask");
}
typedef int Class;
typedef const char *Method;
typedef int (*IMP)(void);
static int ret_no(void){return 0;} static int ret_yes(void){return 1;}
static unsigned methods,ready,calls;
static const char *selectors[]={"allowsImageLayer","shouldDisplayImageLayer","prefersFlatImageLayers","shouldForceBitmapImages"};
static int objc_getClass(const char *s){assert(!strcmp(s,"SBIconImageView"));return ready?1:0;}
static int object_getClass(int cls){assert(cls==1);return 2;}
#define sel_registerName(x) (x)
static Method class_getInstanceMethod(Class c,const char *s){(void)c;return s;}
static unsigned method_getNumberOfArguments(Method m){return !strcmp(m,selectors[1]) && ready==1 ? 3 : 2;}
static const char *method_getTypeEncoding(Method m){return !strcmp(m,selectors[2]) && ready==1 ? "i@:" : "B@:";}
static int swz(Class c,const char *s,IMP imp,void *p) {
    assert(!p);
    for (int i=0;i<4;i++) if (!strcmp(s,selectors[i])) {
        assert(c==(i?1:2) && imp()==(i>=2) && !(methods&(1u<<i)));
        methods|=1u<<i;calls++;return 1;
    }
    assert(0);return 0;
}
#include "icon.inc"
static void icon_test(void) {
    assert(!spotlight_enabled("0") && spotlight_enabled(NULL) && spotlight_enabled("1"));
    assert(!spotlight_flat(0));ready=1;unsigned mask=spotlight_flat(0);assert(mask==9);
    ready=2;assert(spotlight_flat(mask)==15 && spotlight_flat(15)==15 && calls==4);
    puts("PASS Spotlight scope, disable, absent class, bad ABI, retry, four exact IMPs");
}
static uint32_t any[2],all[2],reg[2],off[2],on[2],maps,reads,writes,miss,stall,bad,hw,gpu_llcc_mode;
static uint64_t ticks,ll_or[2],ll_and[2],ll_limit;
typedef uint64_t vm_offset_t;
static uint64_t ml_io_map(uint64_t addr,uint64_t size) {
    assert(size==4096 && (addr==0x26864000 || addr==0x26809000 || addr==0x26c09000 ||
          (gpu_llcc_mode==2 && (addr==0x2680b000 || addr==0x26c0b000))));
    return ++maps==miss ? 0 : addr;
}
static uint32_t rd(uint64_t v){assert(v==0x26864000);reads++;return hw;}
static void nanoseconds_to_absolutetime(uint64_t t,uint64_t *x){assert(t==50000);*x=50;}
static uint64_t ll_now(void){return ++ticks;}
static uint64_t ll_budget(void){return ll_limit;}
static void ll_pause(void){}
static uint32_t ll_status(unsigned i,bool and){reads++;return and?all[i]:any[i];}
static void ll_write(unsigned i,unsigned offset,uint32_t v){
    writes++;
    if (offset==8){assert(v==1);any[i]&=~16u;all[i]&=~16u;return;}
    assert(!offset && (v>=2 && v<=5)); if (v&1)return;
    if(v==2)on[i]++;else off[i]++;
    all[i]=any[i]=(v==2?1:2) | (stall==i+1?0:16);
}
static uint32_t ll_gread(unsigned i){reads++;return reg[i];}
static void ll_gwrite(unsigned i,uint32_t v){
    writes++;reg[i]=v;
    if ((bad==1 && v==0x02492500) || (bad==2 && v==0x09249249) ||
        (bad==3 && v==7)) reg[i]^=1;
}
#include "llcc110.h"
static struct ll110 gpu_cache;
#include "boot.inc"
static void reset(unsigned mode) {
    gpu_cache=(struct ll110){0}; maps=ticks=reads=writes=miss=stall=bad=0;
    gpu_llcc_mode=mode;hw=0x06000000u;
    for (int i=0;i<2;i++){reg[i]=7+i;any[i]=all[i]=2;off[i]=on[i]=0;}
}
static void ll_test(void) {
    reset(0);gpu_llcc_boot();ll110_on(&gpu_cache,true);ll110_off(&gpu_cache);
    assert(!maps && !reads && !writes);
    reset(1);gpu_llcc_boot();assert(maps==3 && on[0] && !on[1] && gpu_cache.routed);
    ll110_off(&gpu_cache);assert(off[0] && reg[0]==7 && reg[1]==8);
    unsigned count=reads;ll110_on(&gpu_cache,false);assert(gpu_cache.failed && count==reads);
    for(int i=1;i<=5;i++){reset(2);miss=i;gpu_llcc_boot();assert(gpu_cache.failed && !writes);}
    reset(1);hw=0x07000000;gpu_llcc_boot();assert(maps==1 && !writes && gpu_cache.failed);
    for(unsigned x=0;x<4;x++)for(unsigned y=0;y<4;y++){
        reset(2);any[0]=x;all[0]=y;gpu_llcc_boot();
        if (x==y && (x==1 || x==2)) {
            assert(gpu_cache.routed && reg[0]==0x02492500 && reg[1]==0x09249249);
            ll110_off(&gpu_cache);assert(off[0]==(x==2) && off[1]==1 && reg[0]==7 && reg[1]==8);
            ll110_on(&gpu_cache,true);assert(gpu_cache.routed);
            ll110_off(&gpu_cache);assert(off[0]==2*(x==2));
        } else assert(gpu_cache.failed && !writes);
    }
    reset(2);any[1]=3;all[1]=0;gpu_llcc_boot();assert(gpu_cache.failed && off[0]==1 && !off[1]);
    for (unsigned i=1;i<=2;i++){
        reset(2);bad=i;gpu_llcc_boot();
        assert(gpu_cache.failed && !gpu_cache.owned && reg[0]==7 && reg[1]==8 && off[0] && off[1]);
        count=reads;ll110_on(&gpu_cache,true);assert(reads==count);
        reset(2);stall=i;gpu_llcc_boot();assert(gpu_cache.failed && ticks<=105 && off[i-1]);
    }
    reset(1);gpu_llcc_boot();bad=3;ll110_off(&gpu_cache);assert(gpu_cache.failed && !off[0] && gpu_cache.owned);
    reset(2);gpu_cache.stopping=true;gpu_llcc_boot();assert(!writes);
    puts("PASS LLCC off=0 MMIO, 3/5 maps, four states, borrowed, grant, 2 register faults, timeout, disable, restore failure");
}
static void wifi_test(void) {
    for(unsigned state=0;state<9;state++) for(unsigned flags=0;flags<128;flags++){
        uint64_t q=0;struct nw_wifi_status s={.state=state,.ssid_len=(flags>>6)};
        for (unsigned t=1;t<=101;t++) {
            unsigned wait=wifi110_ms(&q,t,8,flags&1,!(flags&2),!(flags&4),flags&8,flags&16?NULL:&s,flags&32);
            assert(wait==(!flags && state==1 && t==101 ? 8 : 0));
        }
    }
    uint64_t q=1;struct nw_wifi_status s={.state=1};
    assert(wifi110_ms(&q,101,99,0,1,1,0,&s,0)==20);
    assert(!wifi110_ms(&q,102,0,0,1,1,0,&s,0) && !q);
    s.result=1;assert(!wifi110_ms(&q,200,8,0,1,1,0,&s,0) && !q);
    puts("PASS Wi-Fi 116352 STA decisions, idle 99/100ms, absent status, pending, custom, 0/8/20 ms");
}
static void w58_test(void){
    struct w58_history h={0};
    for(unsigned r=0;r<2;r++){
        memset(&h,0,sizeof(h));
        assert(w58_filter(&h,r,1,0,50000,1,0)==1);
        assert(!w58_filter(&h,r,640001,0,50000,1,0));
        assert(w58_filter(&h,r,1280001,0,50000,1,1)==1);
        assert(w58_filter(&h,r,1920001,0,r?201600:115200,2,0)==2);
        assert(w58_filter(&h,r,2560001,0,10000,3,0)==3);
        assert(w58_filter(&h,r,3200001,1,50000,1,0)==1);
        for(uint64_t dt=160000;dt<=320000;dt+=1000)
            assert(w58_filter(&h,r,h.start[r]+dt,1,50000,1,0)==1);
        assert(w58_filter(&h,r,h.start[r]+1,1,50000,1,0)==1);
        assert(w58_filter(&h,r,1,1,50000,1,0)==1);
    }
    memset(&h,0,sizeof(h));
    assert(w58_filter(&h,1,1,1,40000,1,0));
    assert(w58_filter(&h,1,500001,1,150000,1,0));
    assert(!w58_filter(&h,1,1000001,1,149999,1,0));
    assert(!w58_filter(&h,1,1640001,1,1,0,0));
    assert(w58_filter(&h,1,1641001,1,50000,1,0));
    for(int i=0;i<1000;i++)assert(w58_filter(&h,i%2,2000000ull+i*320000ull,2,50000,1,0));
    puts("PASS W58 dual-ring batch, light interleave, touch/preempt, 60..120 Hz, compute, 30 percent, epoch");
}
static void cpu_test(void){
    struct d96_sample s={0}; struct d96_heat h={0}; int32_t temp;
    assert(d96_measure(&s,100,(1u<<21)|780,&temp,&h));
    assert(!d96_measure(&s,300,0,&temp,&h) && temp==780);
    assert(!d96_measure(&s,301,0,&temp,&h) && temp==INT32_MIN);
    assert(h.missing==2 && h.reused==1 && h.expired==1);
    uint32_t why[14]={0}, k[16]={0}; k[13]=4089600;k[14]=4204800;k[15]=4320000;
    for(unsigned i=0;i<131072;i++){
#define ARGS !(i&1),(i&2)?0:1+(i>>2&1),i&8,!(i&16),11+((i>>5)&1),12,13,(i&64)?0:16,k,i&128,(i&256)?1501:1500,(i&512)?1251:1250,700+(int)(i>>10&7)*60,(i&8192)?480:350,i>>14&1,(i&32768)?50:0
        unsigned r=reference109(ARGS);
        assert(r==dada_cpu_prime_sc_turbo_cap_w52(ARGS,why));
        assert(r==dada_cpu_prime_sc_turbo_cap_w52(ARGS,NULL));
    }
    unsigned sum=0;for(unsigned i=0;i<14;i++)sum+=why[i];assert(sum==131072);
    puts("PASS D96 200/201 ms, W52 V109 vs V110 diag off/on 131072 cases");
}
int main(void){cpu_test();icon_test();w58_test();ll_test();wifi_test();diag_test();return 0;}
