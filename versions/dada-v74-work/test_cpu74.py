from pathlib import Path
import subprocess,re
w=Path(__file__).resolve().parent
new=(w/'hakios_cpu_idle.c').read_text()
old=(w.parent/'dada-v73/hakios_cpu_idle.c').read_text()
a='/* ---- Pure Oryon'
b='/* ---- End pure Oryon'
assert old[old.index(a):old.index(b)]==new[new.index(a):new.index(b)]
assert old[old.index('int hakios_prime_bias_get'):]==new[new.index('int hakios_prime_bias_get'):]
test=r'''#include <stdint.h>
#include <stdio.h>
#include <assert.h>
#include <stdbool.h>
#define os_atomic_load(p,m) __atomic_load_n(p,__ATOMIC_ACQUIRE)
#define os_atomic_store(p,v,m) __atomic_store_n(p,v,__ATOMIC_RELEASE)
typedef struct {unsigned num_cpus; struct {uint64_t phys_id;} cpus[72];}ml_topology_info_t;
static ml_topology_info_t topo;
static int valid,calls;
static const ml_topology_info_t *ml_get_topology_info(void){calls++;return valid?&topo:NULL;}
'''
for name,s in [('old',old),('new',new)]:
 a=s.index('uint64_t hakios_prime_cpu_mask(void);')
 b=s.index('int hakios_prime_bias_get(')
 h='static uint64_t hakios_prime_mask_cached = ~0ULL;\n' if name=='new' else 'static uint64_t hakios_prime_mask_cached;\nstatic uint32_t hakios_prime_mask_inited;\n'
 test+=(h+s[a:b]).replace('hakios_',name+'_')
test+=r'''
int main(void){
 unsigned count=0;
 for(int n=0;n<=72;n++){
  unsigned limit=n<=8?(1u<<n):4096;
  for(unsigned k=0;k<limit;k++){
   topo.num_cpus=n; valid=0; calls=0;
   new_prime_mask_cached=~0ULL;old_prime_mask_inited=0;old_prime_mask_cached=0;
   assert(!new_prime_cpu_mask()&&!old_prime_cpu_mask());
   valid=1;
   uint64_t pattern=n<=8?k:k==0?~0ULL:k==1?0:k==2?1ULL<<63:k*0x9e3779b97f4a7c15ULL;
   for(unsigned i=0;i<n;i++)topo.cpus[i].phys_id=((pattern>>(i&63))&1)<<16;
   uint64_t before=old_prime_cpu_mask(),after=new_prime_cpu_mask();
   assert(before==after && before!=~0ULL);
   int saved=calls;
   assert(new_prime_cpu_mask()==before && old_prime_cpu_mask()==before);
   if(n)assert(calls==saved);
   count++;
  }
 }
 printf("CPU topology: %u inputs passed including pre-init, 63/64 cores, all-Prime, mixed and cache hits. Selection logic unchanged.\n",count);
}'''
(w/'test_cpu74.c').write_text(test)
subprocess.run(['clang-21','-O2','-fsanitize=undefined','-fsanitize-trap=undefined','test_cpu74.c','-o','test_cpu74'],cwd=w,check=True)
subprocess.run([str(w/'test_cpu74')],cwd=w,check=True)
for root in [w.parent/'dada-v73',w]:
 dump=subprocess.check_output(['llvm-objdump','-d',root/'hakios_cpu_idle.o'],text=True)
 addrs={name:int(offset,16) for offset,name in re.findall(r'(?m)^([0-9a-f]+) <_hakios_(\w+)>:',dump)}
 print(root.name, '3 scheduler function bodies (bytes)',addrs['cpu_idle_mach']-addrs['should_promote_running_thread'])
(w/'cpu74.disasm').write_text(dump)
a=(w.parent/'dada-v73/link.filelist').read_text().splitlines()
b=(w/'link.filelist').read_text().splitlines()
assert len(a)==len(b)
changed={Path(y).name for x,y in zip(a,b) if x!=y}
assert changed=={'RedwoodGPU.cpo','MiniIOMobileFramebuffer.cpo','hakios_dada_dpu.o','hakios_cpu_idle.o'}
print('Objects in manifest:',len(a),'changed:',sorted(changed))
