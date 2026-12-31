// Include the exact tu_setup_pvtmem function from the patched tu_shader.cc.
#include <cassert>
#include <initializer_list>
#include <cstring>
#include <cstdint>
#include <cstdio>
using VkResult=int;
constexpr int VK_SUCCESS=0, TU_BO_ALLOC_INTERNAL_RESOURCE=8;
struct tu_bo { unsigned refs; uint64_t iova; };
struct tu_shader { tu_bo *pvtmem_bo; };
struct tu_pvtmem_config { bool per_wave; uint32_t per_fiber_size, per_sp_size; uint64_t iova; };
struct tu_pvtmem_bo { bool mtx; tu_bo *bo; uint32_t per_fiber_size, per_sp_size; };
struct info_t { unsigned fibers_per_sp=4096, num_sp_cores=6; };
struct physical { info_t *info; };
struct tu_device { physical *physical_device; tu_pvtmem_bo wave_pvtmem_bo, fiber_pvtmem_bo; };
#define FD_QUIRK(info, name) false
static void mtx_lock(bool *p){assert(!*p);*p=true;}
static void mtx_unlock(bool *p){assert(*p);*p=false;}
static uint32_t align(uint32_t n,uint32_t m){return (n+m-1)&~(m-1);}
static uint32_t util_next_power_of_two(uint32_t n){uint32_t k=1;while(k<n)k*=2;return k;}
static void tu_bo_finish(tu_device*,tu_bo *p){assert(p&&p->refs);if(!--p->refs)delete p;}
static tu_bo *tu_bo_get_ref(tu_bo *p){assert(p&&p->refs);++p->refs;return p;}
static bool fail;
static unsigned allocations;
static int tu_bo_init_new(tu_device*,void*,tu_bo **out,uint32_t bytes,int,const char*){
    ++allocations;
    if(fail)return -1; // Allocator may leave the output untouched.
    *out=new tu_bo{1,bytes};
    return 0;
}
#include "setup.inc"
int main(){
    info_t info;physical gpu{&info};tu_device dev{&gpu,{},{}};
    for(int wave=0;wave<2;++wave){
        auto &cache=wave?dev.wave_pvtmem_bo:dev.fiber_pvtmem_bo;
        tu_shader first{},second{},third{};tu_pvtmem_config cfg{};
        fail=true;
        assert(tu_setup_pvtmem(&dev,&first,&cfg,4096,wave)==-1);
        assert(!cache.mtx&&!cache.bo&&!cache.per_fiber_size&&!cache.per_sp_size);
        fail=false;
        assert(!tu_setup_pvtmem(&dev,&first,&cfg,4096,wave)&&cfg.iova==(96u<<20));
        fail=true;
        assert(tu_setup_pvtmem(&dev,&second,&cfg,16384,wave)==-1);
        assert(!cache.mtx&&!cache.bo&&!cache.per_fiber_size&&!cache.per_sp_size);
        assert(first.pvtmem_bo->refs==1&&first.pvtmem_bo->iova==(96u<<20));
        fail=false;
        assert(!tu_setup_pvtmem(&dev,&second,&cfg,8192,wave)&&cfg.iova==(192u<<20));
        unsigned n=allocations;
        assert(!tu_setup_pvtmem(&dev,&third,&cfg,4096,wave)&&allocations==n);
        assert(third.pvtmem_bo==second.pvtmem_bo);
        for(auto *p:{first.pvtmem_bo,second.pvtmem_bo,third.pvtmem_bo,cache.bo})tu_bo_finish(&dev,p);
    }
    puts("OK: first failure, failed growth, existing shader, smaller retry, reuse in both layouts");
}
