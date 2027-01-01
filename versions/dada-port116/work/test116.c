#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include "cb_barrier116.h"

static char args[2048];
static unsigned mode,reads;
static int query(char *p,size_t *n) {
    ++reads;
    size_t len=strlen(args)+1;
    if (!p) {
        *n=mode==1?0:mode==2?1025:len;
        return mode==3?-1:0;
    }
    assert(*n==len);
    memcpy(p,args,len);
    switch(mode) {
    case 4: return -1;
    case 5: --*n; break;
    case 6: ++*n; break;
    case 7: p[len-1]='!';break;
    case 8: p[3]=0;break;
    }
    return 0;
}
static size_t load(const char *name,void *target,size_t cap) {
    FILE *f=fopen(name,"rb"); assert(f);
    size_t n=fread(target,1,cap,f);
    assert(n && n<cap && feof(f) && !ferror(f));
    fclose(f);
    return n;
}
static bool prefs(void) { return cb116_policy("Preferences",NULL,query); }
static void config(void) {
    size_t n=load("usb.args",args,sizeof(args));
    assert(n==strlen(args)+1 && prefs());
    printf("PASS real USB command %zu B\n",n-1);
    reads=0;
    const char *other[]={NULL,"SpringBoard","Spotlight","Preferences2","preferences",""};
    for (unsigned i=0;i<sizeof(other)/sizeof(*other);i++) assert(!cb116_policy(other[i],NULL,query));
    assert(!cb116_policy("Preferences","0",query) && !reads);
    assert(cb116_policy("Preferences","1",query) && reads==2);
    for (mode=1;mode<=8;++mode) assert(!prefs());
    mode=0;
    const char *positive[]={"exec_deny=bluetoothd"," \rexec_deny=bluetoothd,foo  \n",
        "\texec_deny=a,bluetoothd,z\tother=1","cb_barrier_fix=1 exec_deny=a,bluetoothd",
        "foo=exec_deny=bad exec_deny=bluetoothd cb_barrier_fix=01"};
    const char *negative[]={"","exec_deny","exec_deny=","exec_deny=bluetoothd,","exec_deny=,bluetoothd",
        "exec_deny=bt,,bluetoothd","exec_deny=mybluetoothd","exec_deny=bluetoothd2",
        "exec_deny=notbluetoothd,bluetoothd0","exec_deny=abc bluetoothd",
        "exec_deny=foo exec_deny=bluetoothd","exec_deny=bluetoothd exec_deny=bluetoothd",
        "exec_deny=bluetoothd exec_deny=bt","exec_deny=/usr/sbin/bluetoothd","myexec_deny=bluetoothd",
        "cb_barrier_fix=0 exec_deny=bluetoothd","exec_deny=bluetoothd cb_barrier_fix=0",
        "exec_deny=bluetoothd cb_barrier_fix=0 cb_barrier_fix=1"};
    for(size_t i=0;i<sizeof(positive)/sizeof(*positive);++i) { strcpy(args,positive[i]); assert(prefs()); }
    for(size_t i=0;i<sizeof(negative)/sizeof(*negative);++i) { strcpy(args,negative[i]); assert(!prefs()); }
    strcpy(args,"exec_deny=bluetoothd,");
    memset(args+21,'z',117); args[138]=0;
    assert(!prefs());args[137]=0;assert(prefs());
    memset(args+137,' ',887);args[1024]=0;assert(!prefs());args[1023]=0;assert(prefs());
    puts("PASS sysctl length, 8 read faults, 5 positives, 18 negatives, process, opt-outs, 127/128 and 1024/1025");
}

/* Compile the actual installer as C with runtime, queue and PAC test doubles.
 * No fake pointer is invoked. The sentinel PC stands for the in-cache method. */
typedef void *id;
typedef const char *Class;
typedef const char *SEL;
typedef int *Method;
typedef void (*IMP)(id,SEL);
struct mach_header;
static unsigned char image[8192];
static int key,other;
static bool available,ownMethod=true;
static unsigned argc116=2;
static const char *encoding="v16@0:8";
static IMP live;
static atomic_uint sets,installed,skips,queued,lookups,forwarded;
static _Thread_local int offmain;
static void cb116_try(void *);
static int pthread_main_np(void) {return !offmain;}
static Class objc_lookUpClass(const char *s) { ++lookups;return available?s:NULL; }
static SEL sel_registerName(const char *s) {assert(!strcmp(s,"_sendBarrier"));return s;}
static Method class_getInstanceMethod(Class c,SEL s) {assert(c && s);return &key;}
static Method *class_copyMethodList(Class c,unsigned *n) {
    assert(c);Method *list=malloc(sizeof(*list));assert(list);*n=1;
    list[0]=ownMethod?&key:&other;return list;
}
static IMP method_getImplementation(Method m) {assert(m==&key);return live;}
static Class class_getName(Class c) {return c;}
static SEL sel_getName(SEL s) {return s;}
static SEL method_getName(Method m) {assert(m==&key);return "_sendBarrier";}
static const char *method_getTypeEncoding(Method m) {assert(m==&key);return encoding;}
static unsigned method_getNumberOfArguments(Method m) {assert(m==&key);return argc116;}
static IMP method_setImplementation(Method m,IMP next) {
    assert(m==&key);IMP prev=live;live=next;++sets; cb116_try(NULL);return prev;
}
#define __builtin_ptrauth_strip(x,y) (x)
static struct cb116_state cb116;
static void cb116_log(const char *s) {
    if (!strcmp(s,"installed 23G90")) ++installed;
    else {assert(!strcmp(s,"skip _sendBarrier"));++skips;}
}
static int dispatch_get_main_queue(void) {return 1;}
static void dispatch_async_f(int q,void *ctx,void (*f)(void *)) {
    assert(q==1 && !ctx && f==cb116_try);++queued;
}
#include "shim116.inc"

static void invoke(void) {
    if ((uintptr_t)live==(uintptr_t)image+CB116_OFFSET) ++forwarded;
    else live(NULL,NULL);
}
static void *race(void *v) {
    for(unsigned i=0;i<2000;++i) {
        if(v==&key) cb116_added((const void *)image,0);
        else if(v==&other) cb116_try(NULL);
        else invoke();
    }
    return NULL;
}
static void drive(void *v) {
    pthread_t ids[16];
    for (unsigned i=0;i<16;++i) assert(!pthread_create(ids+i,NULL,race,v));
    for (unsigned i=0;i<16;++i) assert(!pthread_join(ids[i],NULL));
}
int main(void) {
    config();
    size_t n=load("cb116.mh",image,sizeof(image));
    uint64_t size=0;
    uintptr_t base=(uintptr_t)image,pc=base+CB116_OFFSET;
    assert(n==4776 && cb116_image(image,n,&size) && size==0x101740);
    for (size_t i=0;i<n;i++) assert(!cb116_image(image,i,&size));
    size_t off=32;
    while (off<n && cb116_u32(image+off)!=0x1b) off+=cb116_u32(image+off+4);
    assert(off+24<=n);
    for (int i=0;i<16;i++) {
        image[off+8+i]^=1;
        cb116_added((const void *)image,0);
        assert(!cb116_image(image,n,&size) && !atomic_load(&cb116.image));
        image[off+8+i]^=1;
    }
    image[36]^=1;assert(!cb116_image(image,n,&size));image[36]^=1;
    image[32+60]^=4;assert(!cb116_image(image,n,&size));image[32+60]^=4;
    assert(cb116_image(image,n,&size));
    assert(!cb116_abi("Other","_sendBarrier",encoding,2,base,size,pc));
    assert(!cb116_abi("CBXpcConnection","other",encoding,2,base,size,pc));
    assert(!cb116_abi("CBXpcConnection","_sendBarrier",NULL,2,base,size,pc));
    assert(!cb116_abi("CBXpcConnection","_sendBarrier",encoding,2,base,CB116_OFFSET+3,pc));
    assert(!cb116_abi("CBXpcConnection","_sendBarrier",encoding,2,base,UINT64_MAX,pc));
    puts("PASS real MH, 4776 truncations, 16 UUID mutations, executable segment and ABI");
    live=(IMP)pc;
    strcpy(args,"exec_deny=unrelated");
    if(prefs())cb116_added((const void *)image,0);
    cb116_try(NULL);invoke();
    assert(forwarded==1 && !queued && !sets && !lookups && !skips);
    strcpy(args,"exec_deny=bluetoothd");assert(prefs());
    drive(&key);assert(queued==1 && !lookups);
    offmain=1;cb116_try(NULL);offmain=0;assert(!lookups);
    cb116_try(NULL);assert(lookups==1 && !sets);
    available=true;ownMethod=false;cb116_try(NULL);ownMethod=true;
    encoding="v16#0:8";cb116_try(NULL);encoding="v16@0:8";
    argc116=3;cb116_try(NULL);argc116=2;
    uintptr_t bad[]={base-1,base+size,pc+4,0};
    for(unsigned i=0;i<4;i++) { live=(IMP)bad[i];cb116_try(NULL); }
    assert(!sets && !skips && !installed);
    live=(IMP)pc;
    drive(&other);
    assert(sets==1 && installed==1 && live==cb116_skip);
    drive(NULL);
    assert(skips==1 && forwarded==1 && installed==1 && sets==1);
    puts("PASS original passthrough, deferred load, main guard, reentry, 16x2000 concurrent adds/installs/skips, 1+1 logs");
    return 0;
}
