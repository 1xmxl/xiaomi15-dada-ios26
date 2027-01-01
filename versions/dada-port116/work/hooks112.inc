/* Private selectors are observed only on an exact 23G90 signature match.
 * Keep the original implementation and arguments, including aggregate ABI. */
typedef struct { double a,b,c,d,tx,ty; } Aff112;
typedef struct { double a[16]; } Tr112;
_Static_assert(sizeof(Aff112)==48 && sizeof(Tr112)==128,"arm64 transform ABI");
static void (*start_imp112)(id,SEL);
static void (*stop_imp112)(id,SEL,bool);
static void (*aff_imp112)(id,SEL,Aff112);
static void (*tr_imp112)(id,SEL,Tr112);
static __thread unsigned depth112;
static unsigned hook_mask112,finished112,aborted112,lock112,loss112;
static struct hist112 hist112;
static struct repeat113 repeat113;
static void note_full113(id obj,unsigned op,bool done,uintptr_t pc,const void *matrix,size_t size){
    unsigned nesting=depth112++;
    if(__atomic_exchange_n(&lock112,1,__ATOMIC_ACQUIRE)){
        __atomic_add_fetch(&loss112,1,__ATOMIC_RELAXED);return;
    }
    if(op==1){if(done)finished112++;else aborted112++;}
    uint64_t tid=0;
    if(op>=2)pthread_threadid_np(NULL,&tid);
    if(matrix)transform113(&repeat113,(uintptr_t)obj,pc,op,matrix,size);
    add_hit112(&hist112,op,nesting,op>=2?(uintptr_t)object_getClass(obj):0,pc,tid);
    __atomic_store_n(&lock112,0,__ATOMIC_RELEASE);
}
static inline void note112(id obj,unsigned op,bool done,uintptr_t pc){
    note_full113(obj,op,done,pc,NULL,0);
}
static void start112(id o,SEL s){
    note112(o,0,false,0);start_imp112(o,s);depth112--;
}
static void stop112(id o,SEL s,bool done){
    note112(o,1,done,0);stop_imp112(o,s,done);depth112--;
}
static void aff112(id o,SEL s,Aff112 t){
    note_full113(o,2,false,CALLER112(),&t,sizeof(t));aff_imp112(o,s,t);depth112--;
}
static void tr112(id o,SEL s,Tr112 t){
    note_full113(o,3,false,CALLER112(),&t,sizeof(t));tr_imp112(o,s,t);depth112--;
}
static void install112(void){
    static const char *const names[]={"_animationDidStartWithNilAnimation",
        "_animationDidStopWithNilAnimationFinished:","setTransform:","setTransform3D:"};
    IMP fn[]={ (IMP)start112,(IMP)stop112,(IMP)aff112,(IMP)tr112 };
    for(unsigned i=0;i<4;i++){
        Class cls=objc_getClass(i<2?"UIViewAnimationState":"UIView");
        if(!cls || (hook_mask112 & (1u<<i)))continue;
        SEL sel=sel_registerName(names[i]);
        Method m=class_getInstanceMethod(cls,sel);
        if(!m || !abi112(method_getTypeEncoding(m),i) || method_getNumberOfArguments(m)!=(i?3:2))continue;
        Class parent=class_getSuperclass(cls);
        if(parent && class_getInstanceMethod(parent,sel)==m)continue;
        IMP old=method_getImplementation(m);
        if(!old || old==fn[i])continue;
        if(!i)start_imp112=(__typeof__(start_imp112))old;
        if(i==1)stop_imp112=(__typeof__(stop_imp112))old;
        if(i==2)aff_imp112=(__typeof__(aff_imp112))old;
        if(i==3)tr_imp112=(__typeof__(tr_imp112))old;
        method_setImplementation(m,fn[i]);
        hook_mask112|=1u<<i;
    }
}
