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
    assert(dada_tables(0x8c0000000ULL,DADA_TEST_WINDOW)+dada_tables(KERNEL_VIRT_BASE,DADA_TEST_WINDOW)==20);
#ifdef DADA_RAM_MAX
    assert(DADA_TEST_WINDOW == (9152ULL << 20));
    uint64_t next = DADA_TEST_WINDOW + (32ULL << 20);
    assert(dada_tables(0x8c0000000ULL,next)+dada_tables(KERNEL_VIRT_BASE,next)==21);
#endif
    assert(dada_tables(0x8c0000000ULL,9ull<<30)+dada_tables(KERNEL_VIRT_BASE,9ull<<30)==21);
    puts("RAM OK: 684 combinations, changed map, forced base, refused claims, 20-page limit");
}
