#include <assert.h>
#include <setjmp.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "dada_ranges.h"
#include "dada_perf.h"
#include <pthread.h>
static pthread_mutex_t battmgr_lock = PTHREAD_MUTEX_INITIALIZER;
#define lck_mtx_lock(m) assert(pthread_mutex_lock(m) == 0)
#define lck_mtx_unlock(m) assert(pthread_mutex_unlock(m) == 0)
static uint64_t fake_stamp;
static uint64_t mach_absolute_time(void) { return fake_stamp; }
#include "d108_snapshot.inc"

static void publish_round(uint64_t i) {
    bool good = i % 3 != 0;
    struct dada_sample p = begin_sample(390 + i%30, good);
    if (good) { p.bq = 370 + i%20; p.bq_ok = true; }
    fake_stamp = i;
    finish_sample(p, good, i & 1);
}
static void *writer(void *unused) {
    for (uint64_t i = 2; i <= 20001; ++i) publish_round(i);
    return NULL;
}
static void snapshots(void) {
    struct dada_sample s, p = begin_sample(420, true);
    unsigned why;
    p.bq = 390; p.bq_ok = true;
    fake_stamp = 1;
    finish_sample(p, true, true);
    fake_stamp = 5001;
    p = begin_sample(420, true);
    dada_perf_snapshot(&s);
    assert(s.stamp == 1 && s.mca_ok && s.bq_ok && s.usb && s.mca == 420 && s.bq == 390);
    assert(dada_cpu_temp(s, 6001, 420, 1, &why) == 400 && why == SRC_USB);
    assert(dada_cpu_temp(s, 12000, 420, 1, &why) == 400 && why == SRC_USB);
    assert(dada_cpu_temp(s, 12001, 420, 1, &why) == 420 && why == SRC_STALE);
    assert(dada_cpu_temp(s, 12000, 420, 2, &why) == 390 && why == SRC_AB);
    assert(dada_cpu_temp(s, 12001, 420, 2, &why) == 420 && why == SRC_STALE);
    assert(dada_cpu_temp(s, 10, 430, 1, &why) == 430 && why == SRC_NO_PAIR);
    s.bq = 430;
    assert(dada_cpu_temp(s, 12001, 420, 1, &why) == 430 && why == SRC_STALE);
    s.stamp = 0;
    assert(dada_cpu_temp(s, 0, 420, 1, &why) == 430 && why == SRC_STALE);
    p.bq = 395; p.bq_ok = true;
    dada_perf_snapshot(&s);
    assert(s.stamp == 1 && s.usb && s.bq_ok && s.bq == 390);
    fake_stamp = 5215;
    finish_sample(p, true, false);
    dada_perf_snapshot(&s);
    assert(s.stamp == 5215 && !s.usb && s.bq_ok && s.bq == 395);
    assert(dada_cpu_temp(s, 0, 420, 1, &why) == 420 && why == SRC_BATTERY);
    fake_stamp = 10215;
    finish_sample(begin_sample(425, true), true, true);
    dada_perf_snapshot(&s);
    assert(s.stamp == 10215 && s.usb && s.mca_ok && !s.bq_ok);
    assert(dada_cpu_temp(s, 0, 425, 1, &why) == 425 && why == SRC_NO_PAIR);
    fake_stamp = 15215;
    finish_sample(begin_sample(425, false), false, true);
    dada_perf_snapshot(&s);
    assert(s.stamp == 15215 && !s.usb && !s.mca_ok && !s.bq_ok);
    assert(dada_cpu_temp(s, 0, 425, 1, &why) == 425 && why == SRC_NO_PAIR);
    pthread_t tid;
    publish_round(1);
    assert(pthread_create(&tid, NULL, writer, NULL) == 0);
    for (unsigned n = 0; n < 20000; ++n) {
        dada_perf_snapshot(&s);
        uint64_t i = s.stamp;
        bool good = i % 3 != 0;
        assert(i && i <= 20001 && s.mca == 390 + i%30 && s.bq == (good ? 370 + i%20 : 0));
        assert(s.mca_ok == good && s.bq_ok == good && s.usb == (good && (i & 1)));
    }
    assert(pthread_join(tid, NULL) == 0);
    dada_perf_snapshot(&s);
    assert(s.stamp == 20001);
    puts("PASS snapshot mid-round, unplug, BQ/round failure, 12000/12001 ms, 20000 writes + 20000 reads");
}

#ifndef SHIFT
#define SHIFT 14
#endif
#define PAGE_SIZE (1ULL<<SHIFT)
#define PAGE_MASK (PAGE_SIZE-1)
#define atop(x) ((x)>>SHIFT)
#define ptoa(x) ((uint64_t)(x)<<SHIFT)
#define __improbable(x) (x)
#define PTOV_TABLE_SIZE 24
#define SECURITY_READ_ONLY_LATE(x) x
#define ARM_TT_TWIG_SIZE DADA_L2
#define ARM_TTE_BLOCK_L2_MASK 0x0000ffffffe00000ULL
#define ARM_TTE_TYPE_BLOCK 0
#define ARM_TTE_VALID 1
#define ARM_TTE_BLOCK_AF (1ULL<<10)
#define ARM_TTE_BLOCK_NX (1ULL<<54)
#define ARM_TTE_BLOCK_PNX (1ULL<<53)
#define ARM_TTE_BLOCK_AP(x) 0
#define ARM_TTE_BLOCK_SH(x) (2<<8)
#define ARM_TTE_BLOCK_ATTRINDX(x) 0
#define kSuccess 0
typedef uint64_t vm_offset_t,vm_address_t,vm_map_address_t,pmap_paddr_t,vm_size_t,tt_entry_t;
typedef uint32_t ppnum_t;
typedef void *DTEntry;
typedef struct { uint64_t va,pa,len; } ptov_table_entry;
static unsigned ptov_index,mode,size,released;
static struct dada_range dt[5];
static ptov_table_entry ptov_table[24];
static const uint64_t gVirtBase=0xffff000000000000ull;
unsigned long gPhysBase=DADA_MAIN,gPhysSize=DADA_LENGTH-(1<<20);
static uint64_t mem_size,real_phys_size,physmap_end;
static uint64_t entries[1024];
static ppnum_t vm_pages_first_pnum;
ppnum_t pmap_first_pnum;
static jmp_buf escape;
static bool expect_panic;
#define panic(...) do{if(expect_panic)longjmp(escape,1);fprintf(stderr,__VA_ARGS__);abort();}while(0)
static int PE_parse_boot_argn(const char *name,unsigned *p,size_t n) {
    if (!strcmp(name,"cputop")) { *p=0;return 0; }
    assert(!strcmp(name,"xram") && n==sizeof(mode)); *p=mode; return 1;
}
static int SecureDTLookupEntry(void *a,const char *s,DTEntry *p) { *p=dt; return strcmp(s,"/chosen"); }
static int SecureDTGetProperty(DTEntry ent,const char *k,const void **data,unsigned *n) {
    *data=ent; *n=size; return strcmp(k,"extra-ram-ranges");
}
static uint64_t *arm_kva_to_tte(uint64_t va) {
    uint64_t i=(va-gVirtBase-DADA_LENGTH)/DADA_L2;
    assert(i<1024); return entries+i;
}
#include <unistd.h>
#include <sys/wait.h>
#define atop_64(n) atop(n)
static unsigned vm_page_wire_count,vm_page_wire_count_initial,vm_page_wire_count_on_boot,vm_page_stolen_count;
static unsigned locked115;
static void vm_page_lockspin_queues(void){assert(!locked115);locked115=1;}
static void vm_page_unlock_queues(void){assert(locked115);locked115=0;}
static void vm_page_create_canonical(ppnum_t pn){assert(!locked115&&pn<vm_pages_first_pnum);++released;}
#include "v108_extract.inc"
#define kvtophys ml_static_vtop
#include "dada_vm.inc"
static void reset(void){
    memset(entries,0,sizeof(entries)); memset(ptov_table,0,sizeof(ptov_table));
    ptov_index=1; pmap_extra_count=0; pmap_extra_ram_bytes=0; released=0;
    pmap_first_pnum=atop(0xe3800000); vm_pages_first_pnum=atop(gPhysBase)+200;
    mem_size=real_phys_size=gPhysSize; physmap_end=gVirtBase+DADA_LENGTH+2048ull*1024*1024;
    ptov_table[0]=(ptov_table_entry){gVirtBase,gPhysBase,gPhysSize};
}
static void layout(unsigned mask){
    reset();
    unsigned n=0;uint64_t total=0;
    for(int i=3;i>=0;--i)if(mask&(1<<i)){dt[n++]=dada_whitelist[i];total+=dada_whitelist[i].len;}
    size=n*sizeof(*dt);
    arm_vm_parse_extra_ram();arm_vm_map_extra_physmap_range(ptov_table);
    assert(pmap_extra_count==n && pmap_extra_ram_bytes==total);
    uint64_t last=gPhysBase+gPhysSize;
    uint64_t seen=0,blocks=0;
    for(unsigned j=0;j<=n;++j){
        ptov_table_entry e=ptov_table[j];
        for(uint64_t off=0;off<e.len;off+=PAGE_SIZE){
            uint64_t pa=e.pa+off,va=e.va+off,len=UINT64_MAX;
            assert(arm_is_physmem(pa));
            unsigned idx=dada_index(pa,gPhysBase,last);
            assert(idx==seen++ && dada_inverse(idx,gPhysBase,last)==pa);
            uint64_t object_off=ptoa(dada_index(ptoa(atop(pa)),gPhysBase,last));
            assert(object_off<mem_size+total && object_off==ptoa(idx));
            assert(object_off==ptoa(dada_index(pa,gPhysBase,last)));
            assert(phystokv(pa)==va && ml_static_vtop(va)==pa);
            assert(phystokv_range(pa,&len)==va && len==e.len-off);
            if(j && !(off&(DADA_L2-1))){
                uint64_t t=*arm_kva_to_tte(va);
                assert((t&3)==1 && (t&ARM_TTE_BLOCK_L2_MASK)==pa);
                assert((t&ARM_TTE_BLOCK_PNX)&&(t&ARM_TTE_BLOCK_NX));++blocks;
            }
        }
    }
    uint64_t holes[]={0xe37fffff,0xfc800000,0x100000000,0x8af800000,0x8af8fe000,0x8b7500000,0x8b7700000,0x8b9400000,0x8b9500000,DADA_MAIN-1,last,0xb00000000};
    for(unsigned i=0;i<sizeof(holes)/sizeof(*holes);++i)assert(!arm_is_physmem(holes[i]));
    assert(blocks==total/DADA_L2);
    if(mask==7 || mask==15){
        /* Each child models one kernel lifetime, including its one-shot guard. */
        pid_t child=fork();assert(child>=0);
        if(child==0){
            vm_page_wire_count=111+atop(total);vm_page_wire_count_initial=99+atop(total);
            dada_release_extra_pages();assert(released==atop(total));
            assert(vm_page_wire_count==111 && vm_page_wire_count_initial==99 && !locked115);
            _exit(0);
        }
        int status;assert(waitpid(child,&status,0)==child && WIFEXITED(status) && !WEXITSTATUS(status));

        printf("PASS shift=%u xram=%u total=%llu MiB pages=%llu L2=%llu released=%u\n",SHIFT,mode,(unsigned long long)((total+mem_size)>>20),(unsigned long long)seen,(unsigned long long)blocks,(unsigned)atop(total));
    }
}
static void reject(unsigned which){
    reset();mode=1;size=sizeof(*dt);dt[0]=dada_whitelist[0];
    switch(which){
    case 0:dt[0].pa+=4096;break;
    case 1:dt[0]=dada_whitelist[3];break;
    case 2:dt[1]=dt[0];size*=2;break;
    case 3:size--;break;
    case 4:size*=5;break;
    case 5:entries[0]=1;break;
    case 6:physmap_end=gVirtBase;break;
    case 7:pmap_first_pnum=atop(gPhysBase);break;
    case 8:dt[0].len-=4096;break;
    case 9:mode=3;break;
    case 10:ptov_index=24;break;
    }
    expect_panic=true;
    if(!setjmp(escape)){arm_vm_parse_extra_ram();arm_vm_map_extra_physmap_range(ptov_table);abort();}
    expect_panic=false;
}
static void policies(void){
    struct gov_burst_f21 state={0};
    for(unsigned i=0;i<1500;i++){
        bool short_sample=(i%10!=9);
        bool held=short_sample?state.held:govern_held_f21(&state,3200000,2400000,900,20,3000);
        assert(held==(i==1499) && state.spent==((i+1)/10)*20);
    }
    for(unsigned i=0;i<75;i++)govern_held_f21(&state,0,2400000,0,20,3000);
    assert(!state.spent&&!state.held&&!govern_held_f21(&state,3200000,2400000,900,20,0));
    unsigned checks=0;
    for(int m=350;m<=460;m++)for(int b=300;b<=490;b++)for(unsigned flags=0;flags<16;flags++)for(unsigned opt=0;opt<=2;opt++){
        struct dada_sample s={1,m,b,flags&1,flags&2,flags&4};
        unsigned why;int x=dada_cpu_temp(s,(flags&8)?12001:12000,m,opt,&why);
        int expected=opt&&s.bq_ok&&b>m?b:m;
        if(opt&&flags==7 && m<(opt==2?440:430) && m>b && m-b<=50)expected=opt==2?b:(m-20>b?m-20:b);
        assert(x==expected);checks++;
    }
    for(unsigned us=0;us<=3000;us++)for(unsigned turns=1;turns<=64;turns++)
        assert(dada_wifi_budget(us,turns,1500)==(turns>=32||us>=1500));
    printf("PASS F21 150 full + 1350 short, drain + disabled, %u thermal cases, 192064 WiFi cases\n",checks);
}
int main(void){
    mode=0;layout(0);
    for(mode=1;mode<=2;++mode)for(unsigned mask=0;mask<(mode==1?8:16);++mask)layout(mask);
    for(unsigned i=0;i<11;i++)reject(i);
    puts("PASS 25 layouts PA/PAI PA/KVA pmap_object offsets, reserved holes, 11 rejection paths");
    policies();
    snapshots();
}
