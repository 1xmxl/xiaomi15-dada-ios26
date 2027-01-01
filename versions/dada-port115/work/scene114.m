/* 23G90 only. Main queue owns registrations, retry tickets and telemetry.
 * ARC keeps the delegate and scene alive ONLY while inspecting / invoking them. */
#include <objc/runtime.h>
#include <objc/message.h>
#include <dispatch/dispatch.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <sys/sysctl.h>
#include <sys/resource.h>
#include <pthread.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdatomic.h>
#include "scene114.h"
#include "gate112.h"
#define STRIP112(p) ((uintptr_t)__builtin_ptrauth_strip((void *)(p),0))
typedef void (*One)(id,SEL,id);
typedef void (*Two)(id,SEL,id,id);
typedef void (*Keep)(id,SEL,id,BOOL,id (^)(void));
enum { KEEP, ADD, REMOVE, DEACT, ACT, OK };
static IMP orig[6];
static SEL selectors[6];
static uintptr_t expected_ret_pc;
static _Atomic bool ready;
static bool diag,disabled;
static struct state114 slots[S114_CAP];
static __weak id owners[S114_CAP],subjects[S114_CAP];
static unsigned serial,emitted;
static struct counts {
    unsigned deact,fast,defer,merge,fire,external,unseen,overflow,stale,ok,drop,nilerr;
} cnt;
struct frame {
    __unsafe_unretained id owner,scene,context;
    bool taken;
};
static __thread struct frame *tls;
static inline bool main114(void){return pthread_main_np() && atomic_load(&ready);}
static uint64_t ms114(void){return clock_gettime_nsec_np(CLOCK_MONOTONIC)/1000000u;}
static id get(id obj,const char *s){
    SEL op=sel_registerName(s);
    return obj && class_respondsToSelector(object_getClass(obj),op)?
        ((id(*)(id,SEL))objc_msgSend)(obj,op):nil;
}
static bool flag(id obj,const char *s){
    return ((BOOL(*)(id,SEL))objc_msgSend)(obj,sel_registerName(s));
}
static bool testable(id obj,const char *s){
    Method m=class_getInstanceMethod(object_getClass(obj),sel_registerName(s));
    return m && !strcmp(method_getTypeEncoding(m),"B16@0:8");
}
static void text114(char *dst,size_t cap,id string){
    SEL op=sel_registerName("UTF8String");
    const char *s=string && class_respondsToSelector(object_getClass(string),op)?
        ((const char *(*)(id,SEL))objc_msgSend)(string,op):NULL;
    size_t k=0;
    if(s)while(k+1<cap && *s){
        unsigned char c=*s++;
        dst[k++]=(c>32 && c<127)?c:'_';
    }
    if(!k)dst[k++]='-';
    dst[k]=0;
}
static void report(char type,const char *fmt,...) __attribute__((format(printf,2,3)));
static void report(char type,const char *fmt,...){
    if(emitted>= (diag?240u:24u))return;
    char line[193];
    int prefix=snprintf(line,sizeof(line),"D114 %c p=%d n=%u ",type,getpid(),++serial);
    if(prefix<0 || prefix>=191)return;
    va_list a; va_start(a,fmt);
    int n=vsnprintf(line+prefix,192-prefix,fmt,a);
    va_end(a);
    if(n<0)return;
    size_t len=(size_t)(prefix+n);
    if(len>191)len=191;
    line[len++]='\n';emitted++;
    int fd=open("/dev/console",O_WRONLY|O_NONBLOCK|O_CLOEXEC);
    if(fd<0 || write(fd,line,len)<0)(void)write(STDERR_FILENO,line,len);
    if(fd>=0)close(fd);
}
static void event114(id scene,id ctx,unsigned delay,unsigned i){
    char name[56],domain[34];
    text114(name,sizeof(name),get(scene,"identifier"));
    if(!delay){report('R',"slot=%u recovered id=%s",i,name);return;}
    id err=get(ctx,"error");
    text114(domain,sizeof(domain),get(err,"domain"));
    long code=err?((long(*)(id,SEL))objc_msgSend)(err,sel_registerName("code")):0;
    report('B',"slot=%u delay=%u fail=3 id=%s err=%s/%ld",i,delay,name,domain,code);
    if(diag){
        for(unsigned j=0;j<2 && err;j++){
            id following=get(err,"underlyingError");
            if(!following || following==err)break;
            err=following;
            text114(domain,sizeof(domain),get(err,"domain"));
            code=((long(*)(id,SEL))objc_msgSend)(err,sel_registerName("code"));
            report('E',"slot=%u depth=%u err=%s/%ld",i,j+1,domain,code);
        }
    }
}
static void forget(unsigned i){
    clear114(&slots[i]); owners[i]=nil;subjects[i]=nil;
}
static unsigned find114(id owner,id scene,bool create){
    if(!scene || !owner)return S114_CAP;
    unsigned occupied=0;
    for(unsigned i=0;i<S114_CAP;i++){
        id d=owners[i],s=subjects[i];
        if(d==owner && s==scene)return i;
        if(d && s)occupied|=1u<<i;
    }
    if(!create)return S114_CAP;
    unsigned i=free114(occupied);
    if(i==S114_CAP){cnt.overflow++;return i;}
    forget(i);
    owners[i]=owner; subjects[i]=scene;
    return i;
}
static void keep114(id d,SEL op,id scene,BOOL keep,id (^generator)(void)){
    Keep original=(Keep)orig[KEEP];
    if(!main114()){original(d,op,scene,keep,generator);return;}
    unsigned i=find114(d,scene,keep && generator);
    if(i==S114_CAP){original(d,op,scene,keep,generator);return;}
    if(!keep || !generator){forget(i);original(d,op,scene,keep,generator);return;}
    uint64_t gen=slots[i].gen;
    original(d,op,scene,keep,generator);
    if(slots[i].gen==gen && owners[i]==d && subjects[i]==scene)
        register114(&slots[i],true,true);
}
static void add114(id d,SEL op,id workspace,id scene){
    if(main114()){
        unsigned i=find114(d,scene,false);
        if(i<S114_CAP)cancel114(&slots[i]);
    }
    ((Two)orig[ADD])(d,op,workspace,scene);
}
static void remove114(id d,SEL op,id workspace,id scene){
    if(main114()){
        unsigned i=find114(d,scene,false);
        if(i<S114_CAP)forget(i);
    }
    ((Two)orig[REMOVE])(d,op,workspace,scene);
}
static void deactivate114(id d,SEL op,id scene,id context){
    Two original=(Two)orig[DEACT];
    if(!main114()){original(d,op,scene,context);return;}
    cnt.deact++;
    unsigned i=find114(d,scene,false);
    if(i<S114_CAP && slots[i].recovering)cancel114(&slots[i]);
    __attribute__((objc_precise_lifetime)) id held=context;
    struct frame frame={d,scene,held,false},*previous=tls;
    tls=&frame;
    @try { original(d,op,scene,context); }
    @finally { tls=previous; }
}
/* Capture scalars only. A stale block never owns, messages or reuses a new scene. */
static void timer114(struct token114 t,bool recovery){
    if(t.slot>=S114_CAP || !main114())return;
    unsigned i=t.slot;
    struct state114 *s=&slots[i];
    if(!same114(s,t)){cnt.stale++;return;}
    id d=owners[i],scene=subjects[i];
    if(!d || !scene){forget(i);cnt.drop++;return;}
    id settings=get(scene,"settings");
    bool safe=testable(scene,"isValid") && testable(scene,"isActive")
          && settings && testable(settings,"isForeground");
    bool valid=safe && flag(scene,"isValid");
    bool fg=valid && flag(settings,"isForeground");
    bool active=valid && flag(scene,"isActive");
    bool delegate=valid && get(scene,"delegate")==d;
    if(!same114(s,t)){cnt.stale++;return;}
    uint64_t deadline=recovery?s->stable+S114_STABLE:s->due,now=ms114();
    if(now<deadline){
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW,(int64_t)(deadline-now)*NSEC_PER_MSEC),
            dispatch_get_main_queue(),^{timer114(t,recovery);});
        return;
    }
    if(recovery){
        if(stable114(s,ms114(),delegate && active && fg))event114(scene,nil,0,i);
        return;
    }
    if(!fire114(s,t,ms114(),true,valid,active,fg,delegate)){cnt.drop++;return;}
    cnt.fire++;
    ((One)orig[ACT])(d,selectors[ACT],scene);
}
static void schedule114(unsigned i,unsigned delay,bool recovery){
    struct token114 t=token114(&slots[i],i);
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,(int64_t)delay*NSEC_PER_MSEC),
        dispatch_get_main_queue(),^{timer114(t,recovery);});
}
static void ok114(id d,SEL op,id scene){
    if(main114()){
        unsigned i=find114(d,scene,false);
        if(i<S114_CAP && slots[i].registered && !slots[i].recovering){
            cnt.ok++;
            if(slots[i].fast || slots[i].level){
                activated114(&slots[i],ms114());
                schedule114(i,S114_STABLE,true);
            }
        }
    }
    ((One)orig[OK])(d,op,scene);
}
__attribute__((noinline))
static void activate114(id d,SEL op,id scene){
    uintptr_t pc=STRIP112(__builtin_return_address(0));
    One original=(One)orig[ACT];
    if(!main114() || disabled){original(d,op,scene);return;}
    struct frame *f=tls;
    unsigned i=find114(d,scene,false);
    if(!target114(pc,expected_ret_pc,true,f && f->owner==d && f->scene==scene,f && f->taken)){
        cnt.external++;
        if(i<S114_CAP)cancel114(&slots[i]);
        original(d,op,scene);return;
    }
    f->taken=true;
    if(i==S114_CAP || !slots[i].registered){cnt.unseen++;original(d,op,scene);return;}
    int delay=retry114(&slots[i],ms114());
    if(delay==S114_PASS){cnt.fast++;original(d,op,scene);return;}
    if(delay==S114_MERGE){cnt.merge++;return;}
    cnt.defer++;
    schedule114(i,(unsigned)delay,false);
    if(diag && !get(f->context,"error"))cnt.nilerr++;
    if(slots[i].level==1)event114(scene,f->context,(unsigned)delay,i);
}

static uint64_t cpu114(void){
    struct rusage r;
    if(getrusage(RUSAGE_SELF,&r))return 0;
    return ((uint64_t)r.ru_utime.tv_sec+r.ru_stime.tv_sec)*1000000+
           r.ru_utime.tv_usec+r.ru_stime.tv_usec;
}
static uint64_t lastCPU,lastMS;
static void summary(void *arg){
    (void)arg;
    int still=-1;
    size_t n=sizeof(still);
    if(sysctlbyname("kern.hakios.untouched",&still,&n,NULL,0) || n!=sizeof(still))still=-1;
    uint64_t now=ms114(),cpu=cpu114();
    unsigned tracked=0,pending=0;
    for(unsigned i=0;i<S114_CAP;i++)if(slots[i].registered && owners[i] && subjects[i]){
        tracked++;
        if(slots[i].pending)pending++;
    }
    report('S',"on=%d off=%d ms=%llu cpu_us=%llu still=%d reg=%u pend=%u deact=%u fast=%u defer=%u merge=%u fire=%u",
           (int)atomic_load(&ready),disabled,now-lastMS,cpu>=lastCPU?cpu-lastCPU:0,still,tracked,pending,
           cnt.deact,cnt.fast,cnt.defer,cnt.merge,cnt.fire);
    if(cnt.external || cnt.unseen || cnt.overflow || cnt.stale || cnt.ok || cnt.drop || cnt.nilerr)
        report('C',"external=%u unseen=%u full=%u stale=%u ok=%u drop=%u nilerr=%u",
               cnt.external,cnt.unseen,cnt.overflow,cnt.stale,cnt.ok,cnt.drop,cnt.nilerr);
    lastCPU=cpu;lastMS=now;
    cnt=(struct counts){0};
    if(emitted<240)dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW,5*NSEC_PER_SEC),dispatch_get_main_queue(),NULL,summary);
}
static const uint8_t *imageUUID(const struct mach_header *header){
    if(!header || header->magic!=MH_MAGIC_64)return NULL;
    const uint8_t *p=(const uint8_t *)(header+1)+4,*end=p+header->sizeofcmds;
    for(unsigned i=0;i<header->ncmds && end-p>=8;i++){
        const struct load_command *lc=(const void *)p;
        if(lc->cmdsize<8 || lc->cmdsize>end-p)return NULL;
        if(lc->cmd==LC_UUID && lc->cmdsize==sizeof(struct uuid_command))
            return ((const struct uuid_command *)lc)->uuid;
        p+=lc->cmdsize;
    }
    return NULL;
}
static void install114(void *ptr){
    if(!pthread_main_np() || disabled || atomic_load(&ready))return;
    uintptr_t base=(uintptr_t)ptr;
    const uint8_t *uuid=imageUUID(ptr);
    if(!uuid || memcmp(uuid,uuid114,16))return;
    Class cls=objc_lookUpClass("SBFSceneWorkspaceDefaultDelegate");
    if(!cls)return;
    Method methods[6];
    const char *types[6];
    const uintptr_t imps[6]={0x51a08,0x51e04,0x51f28,0x52130,0x51d3c,0x5204c};
    IMP replacements[6]={(IMP)keep114,(IMP)add114,(IMP)remove114,(IMP)deactivate114,
                         (IMP)activate114,(IMP)ok114};
    for(unsigned i=0;i<6;i++){
        selectors[i]=sel_registerName(sel114[i]);
        methods[i]=class_getInstanceMethod(cls,selectors[i]);
        if(!methods[i])return;
        types[i]=method_getTypeEncoding(methods[i]);
        orig[i]=method_getImplementation(methods[i]);
        if(STRIP112(orig[i])!=base+imps[i])return;
    }
    if(!installable114(uuid,*(const uint32_t *)(base+0x5231c),types))return;
    expected_ret_pc=base+0x52320;
    for(unsigned i=0;i<6;i++){
        IMP old=method_setImplementation(methods[i],replacements[i]);
        if(old!=orig[i]){
            method_setImplementation(methods[i],old);
            while(i){--i;method_setImplementation(methods[i],orig[i]);}
            return;
        }
    }
    atomic_store(&ready,true);
}
static void image114(const struct mach_header *mh,intptr_t slide){
    (void)slide;
    if(atomic_load(&ready))return;
    const uint8_t *uuid=imageUUID(mh);
    if(uuid && !memcmp(uuid,uuid114,16))
        dispatch_async_f(dispatch_get_main_queue(),(void *)mh,install114);
}
__attribute__((visibility("hidden"))) void begin114(void){
    if(!pthread_main_np())return;
    char args[1024];
    size_t n=sizeof(args)-1;
    if(sysctlbyname("kern.bootargs",args,&n,NULL,0) || n>=sizeof(args))return;
    args[n]=0;
    disabled=off114(args);
    diag=gate112(args);
    if(diag){
        lastCPU=cpu114();lastMS=ms114();
        dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW,5*NSEC_PER_SEC),dispatch_get_main_queue(),NULL,summary);
    }
    if(disabled)return;
    for(uint32_t i=0,nimg=_dyld_image_count();i<nimg;i++){
        const char *p=_dyld_get_image_name(i);
        const char *leaf=p?strrchr(p,'/'):NULL;
        if(leaf && !strcmp(leaf+1,"SpringBoardFoundation")){
            install114((void *)_dyld_get_image_header(i));break;
        }
    }
    if(!atomic_load(&ready))_dyld_register_func_for_add_image(image114);
}
