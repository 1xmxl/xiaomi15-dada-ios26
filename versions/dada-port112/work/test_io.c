/* Mock only filesystem, allocators and input posting. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <sys/types.h>
#include <errno.h>
#define __unused __attribute__((unused))
#define MIN(a,b) ((a)<(b)?(a):(b))
#define NULLVP 0
#define Z_WAITOK 0
#define KERN_SUCCESS 0
#define kernel_map 0
#define KMA_ZERO 0
#define VM_KERN_MEMORY_IOKIT 0
#define UIO_READ 0
#define UIO_SYSSPACE 0
#define round_page(x) (((x)+16383)&~16383ull)
#define VATTR_INIT(a) memset((a),0,sizeof(*(a)))
#define VATTR_WANTED(a,b) ((void)0)
#define say(...) ((void)0)
typedef size_t vm_size_t;
typedef uintptr_t vm_offset_t;
typedef int vnode_t;
typedef int vfs_context_t;
struct vnode_attr {uint64_t va_data_size;};
static int rootvnode=1,heap,kmem,readFail,opened;
static bool fallback,embedded;
static uint8_t reserve[8u<<20],*wifi_fw_scratch;
static size_t length;
static void *kalloc_data(vm_size_t size,int how){if(fallback)return NULL;heap++;return malloc(size);}
static void kfree_data(uint8_t *p,size_t n){assert(heap==1&&n==length&&p!=reserve);heap--;free(p);}
static int kmem_alloc(int map,vm_offset_t *out,size_t size,int flags,int tag){
    assert(size==round_page(length));*out=(uintptr_t)calloc(1,size);kmem++;return 0;
}
static void kmem_free(int map,vm_offset_t value,size_t size){
    assert(kmem==1&&size==round_page(length)&&value!=(uintptr_t)reserve);kmem--;free((void*)value);
}
static const uint8_t *redwood_image_file(const char *dir,const char *name,uint64_t *n,int *disk){
    *n=length;return embedded?reserve:NULL;
}
static int vfs_context_kernel(void){return 1;}
static int vfs_context_ucred(int ctx){return 1;}
static int vfs_context_proc(int ctx){return 1;}
static int vnode_lookup(const char *path,int n,int *v,int ctx){opened++;*v=1;return 0;}
static void vnode_put(int v){assert(opened==1);opened--;}
static int vnode_getattr(int v,struct vnode_attr *a,int ctx){a->va_data_size=length;return 0;}
static int vn_rdwr(int op,int vnode,caddr_t dest,int piece,off_t at,int mode,int flags,int cred,int *left,int proc){
    assert((size_t)at+piece<=length);
    *left=readFail==2?-1:readFail==3?piece:piece>1?piece/2:0;
    if(readFail==1)return EIO;
    if(!readFail)memset(dest,42,piece-*left);
    return 0;
}
struct redwood_touch {uint64_t ticks;uint32_t type,finger,x,y;};
typedef ssize_t user_ssize_t;
struct uio {char *data;ssize_t left;};
static ssize_t uio_resid(struct uio *u){return u->left;}
static int uiomove(caddr_t data,int n,struct uio *u){memcpy(data,u->data,n);u->data+=n;u->left-=n;return 0;}
enum {REDWOOD_TOUCH_DOWN=1,REDWOOD_BUTTON_UP=5,touch_boost_injected=0};
static unsigned posted;
static void touch_post(unsigned t,unsigned f,unsigned x,unsigned y,bool a,bool b,bool c){++posted;}
#include "driver.inc"
int main(void){
    unsigned cases=0;
    for(unsigned i=0;i<32;i++)for(readFail=0;readFail<4;readFail++){
        length=i&1?123:((1u<<20)+321);
        rootvnode=!!(i&2);fallback=i&4;embedded=i&8;
        wifi_fw_scratch=i&16?reserve:NULL;
        uint32_t bytes=99;enum dada_fw_storage storage;
        uint8_t *data=fw_file("fixture",&bytes,&storage);
        bool packed=embedded&&!fallback;
        bool ok=packed||(rootvnode&&!readFail);
        assert(!opened&&!!data==ok&&bytes==(ok?length:0));
        if(data){
            bool reserved=!packed&&wifi_fw_scratch&&length>(1u<<20);
            assert(storage==(reserved?FW_RESERVED:fallback?FW_KMEM:FW_HEAP));
            assert((data==reserve)==reserved);
            if(!packed)assert(data[bytes-1]==42);
            fw_file_put(data,bytes,storage);
        }
        assert(!heap&&!kmem);
        ++cases;
    }
    struct redwood_touch records[3]={{.type=1},{.type=2},{.type=3}};
    for(size_t n=0;n<=sizeof records;n++){
        struct uio io={(char*)records,n};posted=0;
        bool partial=!!(n%sizeof records[0]);
        assert(touch_write(0,&io,0)==(partial?EINVAL:0));
        assert(posted==(partial?0:n/sizeof records[0]));
    }
    printf("PASS %u allocator/read cases, fixed-size input records\n",cases);
}
