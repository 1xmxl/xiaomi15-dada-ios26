/* Preferences only. A blocked main queue must not have to execute the sampler. */
#include "pref115.h"
static struct pref115_plan pref115;
static uint64_t since115;
static void preferences_shot115(void *context){
    unsigned gen=(unsigned)(uintptr_t)context;
    if(!take115(&pref115,gen) || line112.bytes>=B112)return;
    thread_act_array_t a=NULL;
    mach_msg_type_number_t size=0;
    if(task_threads(mach_task_self(),&a,&size)!=KERN_SUCCESS)return;
    thread_t me=mach_thread_self();
    memset(&trc112,0,sizeof(trc112));
    unsigned limit=size<64?size:64;
    for(unsigned i=0;i<limit;i++){
        if(a[i]==me)continue;
        thread_identifier_info_data_t it={0};
        mach_msg_type_number_t ni=THREAD_IDENTIFIER_INFO_COUNT;
        if(thread_info(a[i],THREAD_IDENTIFIER_INFO,(thread_info_t)&it,&ni)!=KERN_SUCCESS ||
            ni!=THREAD_IDENTIFIER_INFO_COUNT || !it.thread_id)continue;
        pthread_t pt=pthread_from_mach_thread_np(a[i]);uintptr_t lo=0,hi=0;
        if(pt){hi=(uintptr_t)pthread_get_stackaddr_np(pt);size_t sz=pthread_get_stacksize_np(pt);if(hi>=sz)lo=hi-sz;}
        uintptr_t pc[FR112];unsigned count;
        if(!readframes112(a[i],lo,hi,pc,&count)){++trc112.failed;continue;}
        for(unsigned j=0;j<count;j++)pc[j]=STRIP112(pc[j]);
        record_stack112(&trc112,it.thread_id,pc,count);
    }
    for(unsigned i=0;i<size;i++)mach_port_deallocate(mach_task_self(),a[i]);
    vm_deallocate(mach_task_self(),(vm_address_t)a,size*sizeof(*a));
    mach_port_deallocate(mach_task_self(),me);
    /* Keep the main chain even if sleeping. Rank helpers by synchronous caller. */
    struct stack112 *main=NULL,*worker=NULL;unsigned best=0;
    for(unsigned i=0;i<trc112.used;i++){
        struct stack112 *s=trc112.row+i;
        if(s->tid==main112){main=s;continue;}
        unsigned score=s->n>3?1:0;
        for(unsigned j=0;j<s->n;j++){
            Dl_info d;
            if(!dladdr((void*)s->pc[j],&d))continue;
            if(d.dli_fname && (strstr(d.dli_fname,"CoreBluetooth")||strstr(d.dli_fname,"CoreData")))score+=10;
            if(d.dli_sname && (strstr(d.dli_sname,"semaphore_wait")||strstr(d.dli_sname,"reply_sync")||
                strstr(d.dli_sname,"mach_msg")||strstr(d.dli_sname,"sync_wait")))score+=3;
        }
        if(score>best){worker=s;best=score;}
    }
    int fd=open("/dev/console",O_WRONLY|O_NOCTTY|O_NONBLOCK);fd112=fd<0?2:fd;
    line112.round=pref115.shots;
    log112(main112,0,"proc=Preferences phase=%u dt_us=%llu threads=%u ok=%u fail=%u",pref115.phase,
        (unsigned long long)(now112()-since115),size,trc112.used,trc112.failed);
    for(unsigned w=0;w<2;w++){
        struct stack112 *s=w?worker:main;if(!s)continue;
        for(unsigned j=0;j<s->n && (!w||j<10);j+=2){
            char u[49],v[49]="";module112(s->pc[j],u,sizeof(u));if(j+1<s->n)module112(s->pc[j+1],v,sizeof(v));
            log112(s->tid,s->hash,"pref=%u f=%u %s %s",w,j,u,v);
        }
    }
    if(fd>=0)close(fd);
}
static void preferences_phase115(void *arg){
    unsigned phase=(unsigned)(uintptr_t)arg;
    unsigned gen=begin115(&pref115,phase);
    if(!gen)return;
    since115=now112();
    const unsigned ms[]={75,920,3250};
    for(unsigned i=0;i<3;i++)dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW,ms[i]*(uint64_t)NSEC_PER_MSEC),
        queue112,(void*)(uintptr_t)gen,preferences_shot115);
}
static void preferences_event115(CFNotificationCenterRef c,void *o,CFStringRef n,const void *obj,CFDictionaryRef info){
    (void)c;(void)o;(void)obj;(void)info;
    unsigned phase=CFEqual(n,CFSTR("UIApplicationWillResignActiveNotification"))?1:
        CFEqual(n,CFSTR("UIApplicationDidEnterBackgroundNotification"))?2:
        CFEqual(n,CFSTR("UIApplicationWillTerminateNotification"))?3:0;
    dispatch_async_f(queue112,(void*)(uintptr_t)phase,preferences_phase115);
}
static void preferences115(void){
    if(!pthread_main_np() || pthread_threadid_np(NULL,&main112))return;
    queue112=dispatch_queue_create("dada.preferences115",DISPATCH_QUEUE_SERIAL);
    if(!queue112)return;
    line112.pid=getpid();
    CFStringRef names[]={CFSTR("UIApplicationWillResignActiveNotification"),CFSTR("UIApplicationDidEnterBackgroundNotification"),
        CFSTR("UIApplicationWillTerminateNotification"),CFSTR("UIApplicationDidBecomeActiveNotification")};
    for(unsigned i=0;i<4;i++)CFNotificationCenterAddObserver(CFNotificationCenterGetLocalCenter(),&pref115,
        preferences_event115,names[i],NULL,CFNotificationSuspensionBehaviorDeliverImmediately);
}
