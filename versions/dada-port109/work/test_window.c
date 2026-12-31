#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#define KERNEL_VIRT_BASE 0xFFFFFFF004000000ULL
#define MAX_MEM_SIZE 0x1F0000000ULL
#define EFI_ERROR(s) ((s)>>63)
#define print(...) ((void)0)
typedef uint64_t efi_status;
enum { AllocateAddress=2, EfiLoaderData=2 };
static unsigned calls, failures;
static uint64_t sizes[2], expected_base;
static efi_status alloc(int t,int m,uint64_t pages,uint64_t *addr){
    assert(t==AllocateAddress && m==EfiLoaderData && *addr==expected_base && calls<2);
    sizes[calls++]=pages<<12;
    if(calls<=failures){*addr=0;return 1ull<<63;}
    return 0;
}
static struct {efi_status (*allocate_pages)(int,int,uint64_t,uint64_t*);} svc={alloc}, *BS=&svc;
#include "dada_window.h"
static void check_extra(void);
int main(void){
    for(unsigned moved=0;moved<2;++moved)for(unsigned forced=0;forced<2;++forced)
    for(unsigned mb=7680;mb<=9472;mb+=32)for(failures=0;failures<3;++failures){
        expected_base=0x8c0000000ULL+(moved<<25);
        uint64_t size=(uint64_t)mb<<20,orig=size>MAX_MEM_SIZE?MAX_MEM_SIZE:size;
        calls=0;
        int extended=(!moved&&!forced&&mb==9216);
        efi_status s=dada_claim(expected_base,&size,forced);
        assert(calls==1+(extended&&failures>0));
        assert(sizes[0]==(extended?DADA_TEST_WINDOW:orig));
        assert(size==(extended&&!failures?DADA_TEST_WINDOW:orig));
        assert(!!EFI_ERROR(s)==(failures>=calls));
        assert(sizes[calls-1]==size);
    }
    assert(dada_tables(0x8c0000000ULL,DADA_TEST_WINDOW)+dada_tables(KERNEL_VIRT_BASE,DADA_TEST_WINDOW)==21);
    assert(dada_tables(0x8c0000000ULL,9ull<<30)+dada_tables(KERNEL_VIRT_BASE,9ull<<30)==21);
    check_extra();
    puts("RAM OK: 684 combinations, changed map, forced base, refused claims, 32-page limit");
}
static unsigned reject;
static efi_status try_extra(int t,int m,uint64_t pages,uint64_t *addr) {
    int i=dada_slot((struct dada_range){*addr,pages<<12},2);
    assert(t==AllocateAddress && m==EfiLoaderData && i>=0);
    return (reject & (1U<<i)) ? (1ULL<<63) : 0;
}
static void check_extra(void) {
    BS->allocate_pages=try_extra;
    for(unsigned mode=0;mode<=3;mode++) for(reject=0;reject<16;reject++) {
        struct dada_range a[4];
        uint64_t low=DADA_MAIN, total=9215;
        unsigned n=dada_extra(mode,DADA_MAIN,DADA_LENGTH,0xb90c0000,128ULL<<20,a,&low);
        unsigned mask=mode==1?7:mode==2?15:0;
        assert(n==__builtin_popcount(mask&~reject));
        for(unsigned i=0;i<n;i++) {
            assert(a[i].pa>=low && ((a[i].pa|a[i].len)&(DADA_L2-1))==0);
            assert(a[i].pa+a[i].len<=DADA_MAIN);
            for(unsigned k=0;k<i;k++) assert(a[k].pa+a[k].len<=a[i].pa || a[i].pa+a[i].len<=a[k].pa);
            total+=a[i].len>>20;
        }
        if (!reject) assert(total==(mode==1?10119:mode==2?10519:9215));
        assert(!dada_extra(mode,DADA_MAIN,MAX_MEM_SIZE,0,0,a,&low));
    }
    struct dada_range a[4]; uint64_t base=DADA_MAIN;
    reject=0;
    assert(dada_extra(2,DADA_MAIN,DADA_LENGTH,0xf0000000,128ULL<<20,a,&base)==3);
    puts("XRAM OK 64 combinations, DMA collision, 10119/10519 MiB");
}
