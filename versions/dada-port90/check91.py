from pathlib import Path as P
import subprocess as sp
s=P('redwood_ufs.c').read_text()
def block(s):
 i=s.index('struct loader_block_part {')
 j=s.index('\n};',s.index('struct loader_block {',i))+3
 return s[i:j]
def renamed(s,p):return block(s).replace('loader_block',p+'_block')
code='''#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define BLOCK_MAX_PARTS 160
'''+block(s)+'\n'+renamed(P('loader.c').read_text(),'rm')+'\n'+renamed(P('../dada-port85/p82/redwood_ufs.c').read_text(),'old')+'\n'
start=s.index('static volatile struct loader_block *ufs_page;')
end=s.index('\n}',s.index('if (last_err) *last_err = ufs_page->loader_native.core0_last_err;'))+3
code+=s[start:end].replace('__asm__ volatile ("dmb ishst" ::: "memory");','__atomic_thread_fence(__ATOMIC_RELEASE);')
for prefix in ['old','rm']:
 code+='\n_Static_assert(sizeof(struct loader_block)==sizeof(struct '+prefix+'_block),"size");\n'
 for k in ['ask','answer','part','native','loader_native.take_back','kernel_native.list_in','kernel_native.cnr_at_switch']+(['loader_native.core0_idle_mode','loader_native.core0_psci_state','loader_native.core0_last_err','kernel_native.cluster0_xnu_idle'] if prefix=='rm' else []):
  code+=f'_Static_assert(offsetof(struct loader_block,{k})==offsetof(struct {prefix}_block,{k}),"{k}");\n'
code+='''
int main(){
 struct loader_block page={0}, before;
 ufs_page=&page;
 page.loader_native.core0_psci_state=1;page.loader_native.core0_idle_mode=2;page.loader_native.core0_c4_ok=42;
 before=page;
 uint32_t mode=99;uint64_t c4=33;
 for(int cap=0;cap<3;cap++) {
  core0_idle_cap=cap;
  redwood_ufs_set_c0_xnu_idle(1);
  assert(page.kernel_native.cluster0_xnu_idle==(cap!=0));
  assert(redwood_ufs_core0_is_suspended()==(cap!=0));
  redwood_ufs_core0_stats(&mode,NULL,&c4,NULL,NULL,NULL,NULL,NULL,NULL);
  assert(mode==(cap?2:0)&&c4==(cap?42:0));
  redwood_ufs_set_c0_xnu_idle(0);
  assert(!memcmp(&before,&page,sizeof(page)));
 }
 ufs_page=NULL;redwood_ufs_set_c0_xnu_idle(1);assert(!redwood_ufs_core0_is_suspended());
 printf("PASS old/donor/candidate ABI %zu, capability absent/present, null, telemetry and idle vote\\n",sizeof(page));
}
'''
P('abi91.c').write_text(code)
for c in ['clang','gcc']:
 sp.run([c,'-no-pie','-fsanitize=address,undefined','-fno-sanitize-recover=all','abi91.c','-o','abi91'],check=True)
 sp.run(['./abi91'],check=True)

