#include <sys/resource.h>
#include <time.h>
#include "sample112.h"
#define STRIP112(p) ((uintptr_t)__builtin_ptrauth_strip((void *)(p),0))
#define CALLER112() STRIP112(__builtin_return_address(0))
#include "hooks112.inc"
#include "capture112.inc"
static struct trace112 trc112;
static struct line112 line112;
static uint64_t main112;
static int fd112;
static const char *tag112;
static dispatch_queue_t queue112;
static unsigned kind112,round112,ticks112,hot112,watch112;
static int still112;
static uint64_t window113;
static int untouched113(void){
    int r=-1;size_t n=sizeof(r);
    return !sysctlbyname("kern.hakios.untouched",&r,&n,NULL,0) && n==sizeof(r)?r:-1;
}
static uint64_t last112,cpu112,cool112;
static bool second112(void){
    char args[1024];size_t len=sizeof(args)-1;
    if(sysctlbyname("kern.bootargs",args,&len,NULL,0) || len>=sizeof(args))return false;
    args[len]=0;return gate112(args);
}
static uint64_t now112(void) {
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t))return 0;
    return (uint64_t)t.tv_sec*1000000+t.tv_nsec/1000;
}
static void log112(uint64_t tid,uint64_t hash,const char *fmt,...){
    char body[192],line[192];va_list ap;
    va_start(ap,fmt);int n=vsnprintf(body,sizeof(body),fmt,ap);va_end(ap);
    if(n<0)return;
    size_t z=line112_make(&line112,line,tid,hash,body);
    if(z && write(fd112,line,z)<0 && fd112!=2)(void)write(2,line,z);
}
static void module112(uintptr_t pc,char *text,size_t n){
    Dl_info d;
    if(dladdr((void *)pc,&d)&&d.dli_fname&&d.dli_fbase){
        const char *p=strrchr(d.dli_fname,'/');
        snprintf(text,n,"%.32s+%lx",p?p+1:d.dli_fname,(unsigned long)(pc-(uintptr_t)d.dli_fbase));
    }else snprintf(text,n,"?+%lx",(unsigned long)pc);
}
static void groups113(void){
    struct summary113 g={0};
    group113(&g,&trc112,main112);
    for(unsigned t=0;t<6;t++){
        struct group113 *best=NULL;
        for(unsigned j=0;j<g.nl;j++)if(g.leaf[j].hits && (!best||g.leaf[j].hits>best->hits))best=g.leaf+j;
        if(!best)break;
        const struct stack112 *s=trc112.row+best->idx;
        char a[49];module112(s->pc[0],a,sizeof(a));
        log112(s->tid,s->hash,"leaf=%s total=%u",a,best->hits);
        best->hits=0;
    }
    for(unsigned t=0;t<3;t++){
        struct group113 *best=NULL;
        for(unsigned j=0;j<g.nc;j++)if(g.chain[j].tids>=2 && g.chain[j].hits &&
            (!best||g.chain[j].hits>best->hits))best=g.chain+j;
        if(!best)break;
        struct stack112 *s=trc112.row+best->idx;
        log112(s->tid,s->hash,"worker_hits=%u tids=%u",best->hits,best->tids);
        for(unsigned i=0;i<s->n && i<8;i+=2){
            char a[49],b[49]="";module112(s->pc[i],a,sizeof(a));
            if(i+1<s->n)module112(s->pc[i+1],b,sizeof(b));
            log112(s->tid,s->hash,"common=%u %s %s",i,a,b);
        }
        best->hits=0;
    }
}
static void reset_window113(void){
    window113=0;
    if(!__atomic_exchange_n(&lock112,1,__ATOMIC_ACQUIRE)){
        memset(&hist112,0,sizeof(hist112));memset(&repeat113,0,sizeof(repeat113));
        finished112=aborted112=0;
        (void)__atomic_exchange_n(&loss112,0,__ATOMIC_RELAXED);
        __atomic_store_n(&lock112,0,__ATOMIC_RELEASE);
        window113=now112();
    }
}
static void emit112(void) {
    int fd=open("/dev/console",O_WRONLY|O_NOCTTY|O_NONBLOCK);
    fd112=fd<0?2:fd;
    line112=(struct line112){0,0,round112,getpid()};
    log112(main112,0,"proc=%s still=%d us=%llu stacks=%u wait=%u fail=%u overflow=%u",tag112,still112,
        (unsigned long long)now112(),trc112.used,trc112.skip,trc112.failed,trc112.overflow);
    if(kind112==1){
        struct hist112 h={0};unsigned f=0,a=0,same=0,compared=0,drop=0;
        if(!__atomic_exchange_n(&lock112,1,__ATOMIC_ACQUIRE)){
            h=hist112;memset(&hist112,0,sizeof(hist112));
            same=repeat113.same;compared=repeat113.compared;drop=repeat113.drop;
            memset(&repeat113,0,sizeof(repeat113));
            f=finished112;a=aborted112;finished112=aborted112=0;
            __atomic_store_n(&lock112,0,__ATOMIC_RELEASE);
        }else h.drop++;
        log112(main112,0,"hook=%x start=%u true=%u false=%u aff=%u tr3=%u re=%u lost=%u",hook_mask112,
            h.count[0],f,a,h.count[2],h.count[3],h.depth,h.drop+__atomic_exchange_n(&loss112,0,__ATOMIC_RELAXED));
        log112(main112,0,"win_us=%llu still=%d same=%u compared=%u evict=%u reset=%u",
            (unsigned long long)(window113?now112()-window113:0),still112,same,compared,drop,window113!=0);
        groups113();
        for(unsigned t=0;t<8;t++){
            struct hit112 *best=NULL;
            for(unsigned j=0;j<128;j++)if(h.item[j].count && (!best||h.item[j].count>best->count))best=&h.item[j];
            if(!best)break;
            char name[56];module112(best->from,name,sizeof(name));
            log112(best->tid,best->from^best->cls,"op=%u count=%u class=%.40s at=%s",
                best->op,best->count,class_getName((Class)best->cls),name);
            best->count=0;
        }
    }
    /* Reserve the first result for the main thread. Unknown frames are kept as offsets. */
    for(unsigned t=0;t<9;t++){
        struct stack112 *s=NULL;
        for(unsigned j=0;j<trc112.used;j++){
            struct stack112 *c=&trc112.row[j];
            if(c->hits && (t||c->tid==main112) && (!s||c->hits>s->hits))s=c;
        }
        if(!s)continue;
        for(unsigned i=0;i<s->n;i+=2){
            char a[49],b[49]="";
            module112(s->pc[i],a,sizeof(a));if(i+1<s->n)module112(s->pc[i+1],b,sizeof(b));
            log112(s->tid,s->hash,"hits=%u f=%u %s %s",s->hits,i,a,b);
        }
        s->hits=0;
    }
    if(fd>=0)close(fd);
}
static struct delta112 {uint64_t tid,us;} prev112[160];
static unsigned prevN112;
static void collect112(bool baseline) {
    thread_act_array_t threads=NULL;mach_msg_type_number_t n=0;
    if(task_threads(mach_task_self(),&threads,&n)!=KERN_SUCCESS){trc112.failed++;return;}
    thread_t self=mach_thread_self();
    struct delta112 next[160];unsigned num=0,idx[3]={n,n,n};uint64_t score[3]={0};
    uint64_t ids[160]={0};
    for(unsigned i=0;i<n && i<160;i++){
        thread_t th=threads[i];if(th==self)continue;
        thread_identifier_info_data_t idf={0};thread_basic_info_data_t ti={0};
        mach_msg_type_number_t sz=THREAD_IDENTIFIER_INFO_COUNT;
        if(thread_info(th,THREAD_IDENTIFIER_INFO,(thread_info_t)&idf,&sz)!=KERN_SUCCESS ||
            sz!=THREAD_IDENTIFIER_INFO_COUNT || !idf.thread_id)continue;
        uint64_t tid=ids[i]=idf.thread_id;
        if(tid==main112){idx[0]=i;continue;}
        sz=THREAD_BASIC_INFO_COUNT;
        if(thread_info(th,THREAD_BASIC_INFO,(thread_info_t)&ti,&sz)!=KERN_SUCCESS || sz!=THREAD_BASIC_INFO_COUNT)continue;
        uint64_t us=(uint64_t)(ti.user_time.seconds+ti.system_time.seconds)*1000000+
            ti.user_time.microseconds+ti.system_time.microseconds;
        next[num++]=(struct delta112){tid,us};
        for(unsigned j=0;j<prevN112;j++)if(tid==prev112[j].tid && us>prev112[j].us){
            top112(us-prev112[j].us,i,idx,score);break;
        }
    }
    if(n>160)trc112.overflow++;
    memcpy(prev112,next,num*sizeof(*next));prevN112=num;
    if(!baseline)for(unsigned j=0;j<3;j++)if(idx[j]<n && idx[j]<160){
        thread_t th=threads[idx[j]];uint64_t tid=ids[idx[j]];
        pthread_t pt=pthread_from_mach_thread_np(th);uintptr_t lo=0,hi=0;
        if(pt){hi=(uintptr_t)pthread_get_stackaddr_np(pt);size_t size=pthread_get_stacksize_np(pt);if(hi>=size)lo=hi-size;}
        uintptr_t pc[FR112];unsigned count;
        if(!readframes112(th,lo,hi,pc,&count)){trc112.failed++;continue;}
        for(unsigned f=0;f<count;f++)pc[f]=STRIP112(pc[f]);
        count=trim113(pc,count);
        if(!count){trc112.skip++;continue;}
        Dl_info d;
        if(dladdr((void*)pc[0],&d)&&d.dli_sname &&
            (strstr(d.dli_sname,"wait")||strstr(d.dli_sname,"mach_msg")||
             strstr(d.dli_sname,"workq_kernreturn")||strstr(d.dli_sname,"__psynch_cv"))){trc112.skip++;continue;}
        record_stack112(&trc112,tid,pc,count);
    }
    for(unsigned i=0;i<n;i++)mach_port_deallocate(mach_task_self(),threads[i]);
    vm_deallocate(mach_task_self(),(vm_address_t)threads,n*sizeof(*threads));
    mach_port_deallocate(mach_task_self(),self);
}
static void run112(void *ctx){
    (void)ctx;
    if(round112>=2 && !ticks112)return;
    uint64_t now=now112();unsigned delay=2000;
    if(ticks112){
        if(kind112==1 && still112==1)still112=untouched113();
        collect112(false);
        if(!--ticks112){
            emit112();if(round112>=2)return;
            cool112=now+(kind112==1?5000000:30000000);hot112=0;last112=0;
        }else delay=80+arc4random_uniform(81);
    }else{
        struct rusage u;uint64_t used=0;
        if(!getrusage(RUSAGE_SELF,&u))used=(uint64_t)(u.ru_utime.tv_sec+u.ru_stime.tv_sec)*1000000+
            u.ru_utime.tv_usec+u.ru_stime.tv_usec;
        unsigned pct=kind112==1?50:kind112==2?9:12;
        if(last112 && now>last112 && used>=cpu112 && busy112(now-last112,used-cpu112,pct))hot112++;
        else hot112=0;
        last112=now;cpu112=used;
        if(++watch112>450)return;
        still112=-1;
        if(kind112==2){
            size_t len=sizeof(still112);
            if(sysctlbyname("kern.hakios.untouched",&still112,&len,NULL,0)!=0 || len!=sizeof(still112))still112=-1;
            if(round112 && still112!=1 && watch112<445)hot112=0;
        }
        bool forced=kind112==2 ? (watch112>=35 && (still112==1 || watch112>=445)) :
            (kind112>=3 && watch112>=55 && !round112);
        if(kind112==1)still112=untouched113();
        if(kind112==1?fire113(round112,hot112,now,cool112,still112):(now>=cool112 && (hot112>=2 || forced))){
            if(kind112==1)reset_window113();
            ++round112;memset(&trc112,0,sizeof(trc112));prevN112=0;
            collect112(true);ticks112=48;delay=80+arc4random_uniform(81);
        }
    }
    dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW,delay*NSEC_PER_MSEC),queue112,NULL,run112);
}
static void main_start112(void *ctx) {
    (void)ctx;
    pthread_threadid_np(NULL,&main112);
    if(kind112==1)install112();
    dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW,2*NSEC_PER_SEC),queue112,NULL,run112);
}
static void arm112(unsigned kind,const char *name){
    tag112=name;kind112=kind;
    queue112=dispatch_queue_create("dada.trace112",DISPATCH_QUEUE_SERIAL);
    if(queue112)dispatch_async_f(dispatch_get_main_queue(),NULL,main_start112);
}
