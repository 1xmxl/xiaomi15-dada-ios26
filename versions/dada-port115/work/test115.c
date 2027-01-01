#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <setjmp.h>
#include <pthread.h>
#include "sample112.h"
#include "pref115.h"
#include "top111.h"
#include "crc115.inc"
#define BLOCK_PART_UNIT 1
#include "disk115.h"
typedef uint64_t efi_status;
#define EFI_ERROR(x) ((x)!=0)
#define KERNEL_VIRT_BASE 0xFFFFFFF004000000ULL
#define MAX_MEM_SIZE 0x1F0000000ULL
#define AllocateAddress 2
#define EfiLoaderData 2
#define print(...) ((void)0)
static unsigned refuse;
static uint64_t alloc(int a,int b,uint64_t c,uint64_t *p){
 assert(a==2 && b==2 && c && *p);
 return refuse && (c<<12)==0x240000000ULL;
}
static unsigned stall_count;
static void stall(unsigned n){assert(n==5000);++stall_count;}
static struct {uint64_t(*allocate_pages)(int,int,uint64_t,uint64_t*);void(*stall)(unsigned);} svc={alloc,stall},*BS=&svc;
#include "dada_window.h"
#define PAGE_SIZE 16384u
#define PAGE_MASK 16383u
#define atop_64(x) ((x)>>14)
#define atop(x) atop_64(x)
typedef unsigned ppnum_t;
struct dada_managed {uint64_t pa,len;unsigned base_pai;};
static struct dada_managed pmap_extra_ram[4];
static unsigned pmap_extra_count,dada_diag110,pmap_first_pnum=1,vm_pages_first_pnum=0x8c0000000ull>>14;
static unsigned vm_page_wire_count,vm_page_wire_count_initial,vm_page_wire_count_on_boot,vm_page_stolen_count;
static uint64_t pmap_extra_ram_bytes;
static unsigned calls,held;
static uint64_t kvtophys(uint64_t x){return x-0x100000000000ULL;}
static uint64_t phystokv(uint64_t x){return x+0x100000000000ULL;}
static void vm_page_create_canonical(unsigned pn){assert(pn && !held);calls++;}
static void vm_page_lockspin_queues(void){assert(!held);held++;}
static void vm_page_unlock_queues(void){assert(held);held--;}
static jmp_buf trap;
#define panic(...) longjmp(trap,1)
#include "wired115.inc"
static void wiring(volatile unsigned mask,unsigned fault){
    pmap_extra_count=calls=0;pmap_extra_ram_bytes=0;
    for(unsigned i=0;i<4;i++)if(mask&(1u<<i)){
        struct dada_range r=dada_whitelist[i];
        pmap_extra_ram[pmap_extra_count++]=(struct dada_managed){r.pa,r.len,0};
        pmap_extra_ram_bytes+=r.len;
    }
    unsigned n=atop(pmap_extra_ram_bytes);
    vm_page_wire_count=n+1555;vm_page_wire_count_initial=n+1000;
    vm_page_stolen_count=500;vm_page_wire_count_on_boot=0;
    if(fault==1)vm_page_wire_count=n-1;
    if(fault==2)vm_page_wire_count_initial=n-1;
    if(fault==3)vm_page_stolen_count=1001;
    if(fault==4)vm_page_wire_count_on_boot=1;
    if(fault==5)pmap_extra_ram_bytes+=PAGE_SIZE;
    unsigned ix=fault?15+fault:mask;
    if(!setjmp(trap)){
        release115[ix]();assert(!fault && calls==n && !held);
        assert(vm_page_wire_count==1555 && vm_page_wire_count_initial==1000 && !vm_page_wire_count_on_boot);
        vm_page_wire_count_on_boot=vm_page_wire_count;
        release115[ix]();abort();
    }
    assert(!held && calls==n);
    if(!fault)assert(vm_page_wire_count_on_boot==1555 && vm_page_wire_count==1555);
}
static unsigned memorystatus_get_idle_exit_page_shortage_threshold(void){return 32000;}
static unsigned memorystatus_get_critical_page_shortage_threshold(void){return 20032;}
#define MB(pages) ((unsigned int)(((uint64_t)(pages)*PAGE_SIZE)>>20))
#include "jetsam115.inc"
static void *counts(void *arg){
    struct t111 *map=calloc(T111_MAX,sizeof(*map));assert(map);
    struct top115_counts c={0};
    for(uint64_t i=1;i<=4096;i++){
        uint64_t id=i+(uintptr_t)arg;
        struct t111 *p=insert115(map,id,&c);assert(p);p->tid=id;
        assert(insert115(map,id,&c)==p);
    }
    assert(c.used==4096 && !c.probe && !c.full);
    assert(!insert115(map,0,&c) && c.invalid==1);
    memset(map,0,T111_MAX*sizeof(*map));c=(struct top115_counts){0};
    for(uint64_t i=1;c.used<32;i++)if(slot115(i)==8191)insert115(map,i,&c)->tid=i;
    uint64_t id=0x100000000ULL;while(slot115(id)!=8191)id++;
    assert(!insert115(map,id,&c)&&c.probe==1);
    c.used=T111_MAX;assert(!insert115(map,id,&c)&&c.full==1);
    free(map);return NULL;
}
static uint64_t psci_by_hvc,other_cpu_probe_key0,other_cpu_probe_key1,other_cpu_probe_autia,
 other_cpu_stage,other_cpu_done,secondary_probe[8],g_probe_keys_pa,loader_ctx[50];
static struct {uint64_t probe_keys_pa;} other_cpu_start;
static struct {int psci_hvc;} plat,*PLAT=&plat;
static int other_cpu_entry,secondary_cpu_entry;
static unsigned cleaned;
static void clean_dcache(uint64_t lo,uint64_t hi){
    if(lo==(uintptr_t)&secondary_cpu_entry && hi-lo>=512)cleaned|=1;
    if(lo==(uintptr_t)&other_cpu_start)cleaned|=2;
    if(lo==(uintptr_t)&psci_by_hvc)cleaned|=4;
    if(lo==(uintptr_t)&g_probe_keys_pa)cleaned|=8;
}
#include "prepare115.inc"
#define PAYLOAD_MAX_SIZE 0x10000000u
#define BLOCK_BUFFER_SIZE 4096u
static uint8_t disk[20480],block_buffer[4096],ram[16384];
#define PAYLOAD_BASE ((uintptr_t)ram)
static int read_fault;
static int read_io(void *dev,unsigned id,uint64_t lba,unsigned bytes,uint8_t *to){
    assert(dev && id==7 && lba>=FIRST_LBA115 && lba<FIRST_LBA115+5 && bytes==4096);
    if(read_fault && lba>FIRST_LBA115)return 1;
    memcpy(to,disk+4096*(lba-FIRST_LBA115),bytes);return 0;
}
struct media {unsigned media_id,last_block;};
typedef struct {struct media *media;int(*read_blocks)(void*,unsigned,uint64_t,unsigned,uint8_t*);} efi_block_io;
static struct media med={7,DARWIN_BLOCKS115-1};
static efi_block_io drive={&med,read_io};
static efi_block_io *rom_partition115(void){return &drive;}
static unsigned ready,usb_connected,usb_rx_queued,usb_started115,host,ran,rescued,wdt_armed=1;
static void wdt_pet(void){}
#define READ_SYSREG(r) 0u
enum {UsbDeviceEventNoEvent,UsbDeviceEventDeviceStateChange,UsbDeviceStateConnected};
typedef struct {unsigned device_state;} usb_device_event_data;
static void event(uint32_t *m,uint64_t *sz,usb_device_event_data *ev){
    (void)sz;if(host){*m=UsbDeviceEventDeviceStateChange;ev->device_state=UsbDeviceStateConnected;}
}
static int stop(void){return 0;}
static struct {int(*stop)(void);void(*handle_event)(uint32_t*,uint64_t*,usb_device_event_data*);} usb={stop,event},*USB;
static int usb_start(void){USB=ready?&usb:NULL;usb_started115=ready;return ready;}
static void flush_log(void){}
static void usb_command_loop(void){rescued++;}
static int run_kernel(int a,int b){assert(!a && !b && !USB);ran++;return 1;}
#include "auto115.inc"
static void put(uint8_t *d,unsigned n){memcpy(d,&n,4);}
static unsigned field(uint8_t *d,const char *name,const void *bytes,unsigned len){
    strcpy((char*)d,name);put(d+16,len);memcpy(d+24,bytes,len);return 24+((len+15)&~15u);
}
static void boot_test(void){
    uint8_t page[4096]={0},*p=disk+4096;
    memcpy(disk,"DADABOOT",8);memcpy(p,"XNUP",4);put(page,0xfeedfacf);
    unsigned off=8;off+=field(p+off,"kernel",page,4096);
    memcpy(page+32,"NXSB",4);off+=field(p+off,"ramdisk",page,4096);
    const char args[]="cpus=8 ufs=2 ufs_native=1 ufs_native_only=1 rd=md0 var_fs=hfs dada_system=darwin xram=2";
    off+=field(p+off,"cmdline",args,sizeof(args));off+=24;
    put(p+4,off-8);put(disk+8,off);put(disk+12,ufs_crc32(p,off));
    assert(read_rom115());read_fault=1;assert(!read_rom115());read_fault=0;
    med.last_block--;assert(!read_rom115());med.last_block++;
    const unsigned loc[]={0,8,12,16,4095,4096,4110,4120,8190,4096+off};
    for(unsigned i=0;i<sizeof(loc)/sizeof(*loc);i++){disk[loc[i]]^=1;assert(!read_rom115());disk[loc[i]]^=1;}
    put(p+24,0xfffffffeu);assert(!xnup115(p,off,ufs_crc32(p,off)));put(p+24,4096);
    put(disk+8,READ_LIMIT115+1);assert(!read_rom115());put(disk+8,off);
    assert(!args115((const uint8_t*)"cpus=8",7));
    uint8_t f=0;uint32_t x=0;memcpy(page,"EFI PART",8);
    assert(!stamp115(&f,&x,page,4096));f=1;assert(!stamp115(&f,&x,page,512));
    assert(stamp115(&f,&x,page,4096)&&f==3&&x==ufs_crc32(page,4096));
    page[4095]^=1;assert(x!=ufs_crc32(page,4096));
    f=1;page[0]=0;assert(!stamp115(&f,&x,page,4096));
    for(unsigned u=0;u<2;u++)for(unsigned h=0;h<2;h++)for(unsigned bad=0;bad<2;bad++){
        ready=u;host=h;usb_connected=ran=rescued=stall_count=0;
        disk[12]^=bad;autoboot115();disk[12]^=bad;
        assert(ran==(!(u&&h)&&!bad) && rescued==(u&&(h||bad)));
        assert(stall_count==((u&&!h)?600u:0u));
    }
    for(unsigned i=0;i<2;i++){
        cleaned=0;g_probe_keys_pa=100+i;plat.psci_hvc=i;
        prepare_secondary_cpu_entry();
        assert(cleaned==15 && psci_by_hvc==i && other_cpu_start.probe_keys_pa==100+i);
    }
    assert(mode115("")==0 && mode115("xram=0")==0 && mode115("axram=1")==0);
    assert(mode115("xram=1 xram=2")<0 && mode115("xram=21")<0 && mode115("xram=")<0);
    char buf[923];memset(buf,'x',921);buf[921]=0;assert(mode115(buf)<0);buf[920]=0;assert(mode115(buf)==0);
    for(unsigned mode=0;mode<=2;mode++)for(refuse=0;refuse<2;refuse++){
        uint64_t base=DADA_MAIN,len=DADA_LENGTH,lowest=base;
        assert(!dada_claim(base,&len,!mode));
        struct dada_range out[4];
        unsigned n=dada_extra(mode,base,len,0xc7c55000,128u<<20,out,&lowest);
        unsigned mb=(unsigned)(len>>20)-1;
        for(unsigned j=0;j<n;j++)mb+=out[j].len>>20;
        assert(mb==(!mode||refuse?7935u:mode==1?10119u:10519u));
    }
    puts("PASS DADABOOT bad header/CRC/read/size/padding, GPT 4K, USB rescue/failure 8 routes, secondary clean, 7935/10119/10519 + fallback");
}
int main(void){
    for(unsigned i=0;i<16;i++)wiring(i,0);
    for(unsigned i=1;i<=5;i++)wiring(15,i);
    char jets[80];jetsam115(jets,sizeof(jets));assert(!strcmp(jets,"500 313"));
    puts("PASS wired 16 masks, repeat, wire/initial/stolen, snapshot, size mismatch, real threshold output");
    pthread_t t;assert(!pthread_create(&t,NULL,counts,NULL));counts((void*)1000000);assert(!pthread_join(t,NULL));
    puts("PASS TID 2x4096 sequential, duplicates, 32 same slot + wrap, probe/full/invalid");
    struct pref115_plan p={0};
    assert(!gate112("sample=0 cputop=15")&&!gate112("s2=1")&&gate112("s2=1 cputop=15"));
    for(unsigned i=0;i<4;i++){
        unsigned g=begin115(&p,1);assert(g&&!begin115(&p,1));
        unsigned bg=begin115(&p,2);assert(!take115(&p,g)&&take115(&p,bg));
        unsigned term=begin115(&p,3);assert(!take115(&p,bg));
        assert(take115(&p,term)&&take115(&p,term));begin115(&p,0);assert(!take115(&p,term));
    }
    assert(!begin115(&p,1)&&p.shots==12);
    struct line112 m={0};char dst[192],body[260];memset(body,'x',259);body[259]=0;
    for(int i=0;i<200;i++){size_t n=line112_make(&m,dst,88,1,body);assert(!n||(n<=192&&dst[n-1]=='\n'));}
    assert(m.bytes==12288);puts("PASS Preferences gate, transitions, stale cancellation, 12 shots, 192B/12288B");
    boot_test();
}
