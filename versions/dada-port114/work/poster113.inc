/* Read-only 23G90 probes. No replacement future, new completion or retained object. */
#include <sys/sysctl.h>
#include "poster113.h"
static unsigned factories113,installed113;
static IMP originals113[STAGES113];
static os_unfair_lock stats_lock113=OS_UNFAIR_LOCK_INIT;
struct error113 { char domain[56]; long code; unsigned op,n; };
struct window113 {
    struct snapshots113 s;
    struct error113 err[4];
    unsigned lost;
};
static struct window113 window113;
static bool enabled113(void){
    char args[1024];size_t n=sizeof(args)-1;
    if(sysctlbyname("kern.bootargs",args,&n,NULL,0)||n>=sizeof(args))return false;
    args[n]=0;
    return gate112(args);
}
static bool desc113(id action,uint64_t *key){
    SEL s=sel_registerName("snapshotDescriptor");
    Method m=class_getInstanceMethod(object_getClass(action),s);
    if(!m || !factory113(method_getTypeEncoding(m),0))return false;
    id d=((id(*)(id,SEL))objc_msgSend)(action,s);
    if(!d)return false;
    SEL h=sel_registerName("hash");
    Method hm=class_getInstanceMethod(object_getClass(d),h);
    const char *types=hm?method_getTypeEncoding(hm):NULL;
    if(!types || strcmp(types,"Q16@0:8"))return false;
    *key=((uint64_t(*)(id,SEL))objc_msgSend)(d,h);
    return true;
}
static void observe113(unsigned op,bool ok,id error,id action){
    struct error113 e={.op=op};uint64_t key=0;
    bool known=action && desc113(action,&key);
    if(error){
        id domain=((id(*)(id,SEL))objc_msgSend)(error,sel_registerName("domain"));
        const char *p=domain?((const char*(*)(id,SEL))objc_msgSend)(domain,sel_registerName("UTF8String")):NULL;
        e.code=((long(*)(id,SEL))objc_msgSend)(error,sel_registerName("code"));
        if(p)strlcpy(e.domain,p,sizeof(e.domain));
    }
    os_unfair_lock_lock(&stats_lock113);
    count113(&window113.s,op,ok,known,key);
    if(error){
        unsigned j=0;
        for(;j<4;j++){
            struct error113 *v=window113.err+j;
            if(!v->n)*v=e;
            if(v->op==op && v->code==e.code && !strcmp(v->domain,e.domain)){v->n++;break;}
        }
        if(j==4)window113.lost++;
    }
    os_unfair_lock_unlock(&stats_lock113);
}
#define ORIG113(i,t) ((t)__atomic_load_n(&originals113[i],__ATOMIC_ACQUIRE))
static id build113(id o,SEL s,id url,id fmt,id *err){
    id r=ORIG113(BUILD113,id(*)(id,SEL,id,id,id*))(o,s,url,fmt,err);
    observe113(BUILD113,r!=nil,!r&&err?*err:nil,nil);return r;
}
static id reply113(id o,SEL s,id bundle){
    id r=ORIG113(REPLY113,id(*)(id,SEL,id))(o,s,bundle);
    observe113(REPLY113,r!=nil,nil,o);return r;
}
static void error113(id o,SEL s,id e){
    observe113(ERROR113,false,e,o);
    ORIG113(ERROR113,void(*)(id,SEL,id))(o,s,e);
}
static void done113(id o,SEL s,id a,id r,id e){
    observe113(DONE113,r && !e,e,nil);
    ORIG113(DONE113,void(*)(id,SEL,id,id,id))(o,s,a,r,e);
}
static BOOL ingest113(id o,SEL s,id bundle,id *err){
    BOOL r=ORIG113(INGEST113,BOOL(*)(id,SEL,id,id*))(o,s,bundle,err);
    observe113(INGEST113,r,!r&&err?*err:nil,nil);return r;
}
static id final113(id o,SEL s,id bundle){
    id r=ORIG113(FINAL113,id(*)(id,SEL,id))(o,s,bundle);
    observe113(FINAL113,r!=nil,nil,nil);return r;
}
static void install_snap113(void){
    static const char *const classes[]={"PUIPosterSnapshotBundleBuilder","PUISceneSnapshotAction",
        "PUISceneSnapshotAction","PUIPosterSnapshotter","PBFPosterSnapshotCoordinator","PUIPosterSnapshotDestinationFinalizer"};
    static const char *const names[]={"buildWithOutputURL:diskFormat:error:","respondWithSnapshotBundle:",
        "respondWithError:","sceneSnapshotterDidFinish:result:error:","ingestSnapshotBundle:error:","finalizeSnapshotBundle:"};
    IMP f[]={(IMP)build113,(IMP)reply113,(IMP)error113,(IMP)done113,(IMP)ingest113,(IMP)final113};
    for(unsigned i=0;i<STAGES113;i++){
        if(installed113&(1u<<i))continue;
        Class c=objc_getClass(classes[i]);if(!c)continue;
        SEL sel=sel_registerName(names[i]);
        Method m=class_getInstanceMethod(c,sel);
        if(!m || m==class_getInstanceMethod(class_getSuperclass(c),sel) ||
           !signature113(i,method_getTypeEncoding(m)))continue;
        IMP old=method_getImplementation(m);if(!old || old==f[i])continue;
        __atomic_store_n(&originals113[i],old,__ATOMIC_RELEASE);
        method_setImplementation(m,f[i]);installed113|=1u<<i;
    }
}
static unsigned tick113;
static void postlog113(int fd,unsigned seq,const char *fmt,...) __attribute__((format(printf,3,4)));
static void postlog113(int fd,unsigned seq,const char *fmt,...){
    char a[192];int off=snprintf(a,sizeof(a),"D113 P p=%d w=%u n=%u ",getpid(),tick113,seq);
    if(off<=0||(size_t)off>=sizeof(a))return;
    va_list ap;va_start(ap,fmt);int n=vsnprintf(a+off,sizeof(a)-(size_t)off,fmt,ap);va_end(ap);
    if(n<0)return;
    size_t size=(size_t)n+off;if(size>=sizeof(a))size=sizeof(a)-1;
    for(size_t i=0;i<size;i++)if(a[i]=='\r'||a[i]=='\n')a[i]=' ';
    a[size++]='\n';if(write(fd,a,size)<0 && fd!=2)(void)write(2,a,size);
}
static void report113(void *arg){
    (void)arg;
    install_snap113(); /* retry late-loaded images only on the serial diagnostic chain */
    os_unfair_lock_lock(&stats_lock113);
    struct window113 w=window113;memset(&window113,0,sizeof(window113));
    os_unfair_lock_unlock(&stats_lock113);
    tick113++;
    unsigned calls=0;
    for(unsigned i=0;i<STAGES113;i++){
        struct phase113 p=w.s.stage[i];calls+=p.ok+p.fail+p.offered;
    }
    if(calls || tick113==1){
        int fd=open("/dev/console",O_WRONLY|O_NOCTTY|O_NONBLOCK);if(fd<0)fd=2;
        postlog113(fd,1,"proc=%.32s png=%x mask=%x repeats=%u/%u unknown=%u overflow=%u errors_lost=%u",
           getprogname(),__atomic_load_n(&factories113,__ATOMIC_ACQUIRE),installed113,w.s.duplicates,
           w.s.descriptors,w.s.unknown,w.s.overflow,w.lost);
        for(unsigned i=0;i<STAGES113;i++){
            struct phase113 p=w.s.stage[i];
            if(p.ok||p.fail||p.offered)postlog113(fd,2+i,"stage=%u calls=%u ok=%u fail=%u future=%u",i,p.ok+p.fail+p.offered,p.ok,p.fail,p.offered);
        }
        for(unsigned i=0;i<4;i++)if(w.err[i].n)postlog113(fd,8+i,"stage=%u domain=%s code=%ld hits=%u",w.err[i].op,w.err[i].domain,w.err[i].code,w.err[i].n);
        if(fd!=2)close(fd);
    }
    if(tick113<90)dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW,10*NSEC_PER_SEC),
        dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW,0),NULL,report113);
}
