from pathlib import Path
d=Path('mesa/src/freedreno/vulkan')
def read(name):
 global path,s
 path=d/name
 original=path.with_suffix(path.suffix+'.offline-base')
 if not original.exists():original.write_bytes(path.read_bytes())
 s=original.read_text()
def edit(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
def save():
 if s!=path.read_text():path.write_text(s)
def body(name,new):
 global s
 i=s.index('\n{',s.index('\n'+name+'('))+2
 j=s.index('\n}',i)
 s=s[:i]+'\n'+new+s[j:]
read('tu_autotune.h')
edit('rp_histories_t rp_histories;', 'rp_histories_t &rp_histories;')
save()
read('tu_autotune.cc')
edit('active_config(get_env_config())','active_config(get_env_config()), rp_histories(*new rp_histories_t)')
i=s.index('\n}',s.index('tu_autotune::~tu_autotune()'))
s=s[:i]+'\n   delete &rp_histories;'+s[i:]
save()
read('tu_knl.cc')
edit('static const char path[] = "/dev/kgsl-3d0";','static const char path[] = "/dev/null";')
save()
read('tu_knl_kgsl.cc')
body('kgsl_submitqueue_new','   queue->msm_queue_id = 1; return 0;')
body('kgsl_submitqueue_close','   return;')
body('kgsl_queue_submit','   abort(); /* Offline compiler, never queue commands. */')
body('kgsl_device_check_status','   return VK_SUCCESS;')
body('kgsl_bo_init', '''   static uint32_t seq;
   uint32_t h = __atomic_add_fetch(&seq,1,__ATOMIC_RELAXED);
   struct tu_bo *bo = tu_device_lookup_bo(dev,h);
   *bo=(struct tu_bo) {
      .gem_handle=h, .size=size, .iova=0x100000000ull+h*0x10000000ull,
      .name=tu_debug_bos_add(dev,size,name), .refcnt=1, .shared_fd=-1,.base=base
   };
   tu_dump_bo_init(dev,bo);
   *out_bo=bo;
   return VK_SUCCESS;''')
body('kgsl_bo_map','''   if (bo->map) return VK_SUCCESS;
   void *map=mmap(NULL,bo->size,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
   if (map==MAP_FAILED) return VK_ERROR_MEMORY_MAP_FAILED;
   bo->map=map;
   return VK_SUCCESS;''')
edit('   safe_ioctl(dev->physical_device->local_fd, IOCTL_KGSL_GPUMEM_FREE_ID, &req);','   (void)req;')
a=s.index('   static const char dma_heap_path[]',s.index('\ntu_knl_kgsl_load('))
b=s.index('   device->instance = instance;',a)
s=s[:a]+'''   int dma_fd=-1;
   VkResult result=VK_ERROR_INITIALIZATION_FAILED;
   struct kgsl_devinfo info = {};
   info.chip_id=0x44050001;
   info.gmem_sizebytes=3*1024*1024;
   uint64_t gmem_iova=0x100000;
   uint32_t highest_bank_bit=16,ubwc_version=KGSL_UBWC_6_0;
'''+s[b:]
edit('device->has_raytracing = tu_kgsl_get_raytracing(fd);','device->has_raytracing = false;')
a=s.index('   device->has_set_iova = kgsl_is_memory_type_supported(')
b=s.index('   device->va_start = ',a)
s=s[:a]+'''   device->has_set_iova=false;
   device->has_cached_coherent_memory=true;
   device->va_size=1ull<<40;
'''+s[b:]
save()
