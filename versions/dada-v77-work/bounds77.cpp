#include <cstdio>
#include <cstdint>
#include <cassert>
#include <random>
#include <cstddef>
#define __improbable(x) (x)
#define os_atomic_load_wide(p,o) read_stamp()
#define os_atomic_load(p,o) read_idle()
#define PROCESSOR_NULL nullptr
struct recount_processor {uint64_t rpr_idle_time_mach,rpr_state_last_abs_time;};
struct processor {recount_processor pr_recount;};processor a;
using processor_t=processor *;
processor_t cpu_to_processor(int n){return n>=0?&a:nullptr;}
uint64_t stamps[2],acc[2],idx,jdx;
uint64_t read_stamp(){return stamps[idx++];}
uint64_t read_idle(){return acc[jdx++];}
uint64_t
hakios_cpu_idle_at(int cpu, uint64_t now)
{
	processor_t p = cpu_to_processor(cpu);
	if (p == PROCESSOR_NULL) {
		return 0;
	}

	/* Match recount_processor_usage's idle calculation without summing active tracks. */
	const uint64_t idling = 1ULL << 63; /* RCT_PR_IDLING in recount.c */
	struct recount_processor *recount = &p->pr_recount;
	/* A sibling can switch out of idle during sampling. Retry a changed
	 * timestamp once. A new idle period can start after this window. */
	uint64_t stamp = os_atomic_load_wide(&recount->rpr_state_last_abs_time, acquire);
	uint64_t idle = os_atomic_load(&recount->rpr_idle_time_mach, relaxed);
	uint64_t check = os_atomic_load_wide(&recount->rpr_state_last_abs_time, acquire);
	if (__improbable(check != stamp)) {
		stamp = check;
		idle = os_atomic_load(&recount->rpr_idle_time_mach, relaxed);
	}
	const uint64_t start = stamp & ~idling;
	if ((stamp & idling) && start < now) idle += now - start;
	return idle;
}


uint64_t run(uint64_t t0,uint64_t t1,uint64_t i0,uint64_t i1,uint64_t now){
 stamps[0]=t0;stamps[1]=t1;acc[0]=i0;acc[1]=i1;idx=jdx=0;return hakios_cpu_idle_at(0,now);
}
uint32_t window_sample(uint64_t prev,uint64_t now,uint64_t elapsed){
 uint64_t idle_was[1]={prev};int c=0;idx=jdx=0;
uint64_t idle = hakios_cpu_idle_at((int)c, now);
				/* Do not turn a regressed cumulative value into an unsigned
				 * full-window idle sample, nor charge the same idle time twice. */
				if (__improbable(idle < idle_was[c])) idle = idle_was[c];
				uint64_t spent = idle - idle_was[c];
				uint32_t b = spent >= elapsed ? 0 : (uint32_t)((elapsed - spent) * 1000 / elapsed);

				idle_was[c] = idle;
				
 assert(idle_was[0]>=prev);return b;
}
struct gpu_buffer {int memory;};gpu_buffer fBuffers[8192];
struct bo {uint32_t handle;};struct cmd {unsigned submit_idx;};struct request_t{unsigned nr_bos;};
gpu_buffer *buffer(unsigned h){return !h||h>8192||!fBuffers[h-1].memory?nullptr:fBuffers+h-1;}
int main(){
 const uint64_t mask=1ULL<<63;
 assert(run(mask+100,mask+100,150,0,135)==185);
 assert(run(mask+100,100,150,178,135)==178);
 assert(run(100,mask+141,150,178,135)==178);
 assert(window_sample(200,135,30)==1000);
 assert(run(mask+135,mask+135,0,0,135)==0);
 assert(hakios_cpu_idle_at(-1,123)==0);
 std::mt19937 gen(77);uint64_t cases=0;
 for(int n=0;n<1000000;n++){
  unsigned t=gen()%800+100,now=gen()%1100,b=gen()%1000;
  assert(run(mask+t,mask+t,b,0,now)==b+(now>t?now-t:0));
  assert(window_sample(gen()%1100,now,100)<=1000);
 }
 for(auto &b:fBuffers)b.memory=(gen()%4);
 for(int rep=0;rep<5000;rep++){
  unsigned n=gen()%512+1;request_t row{n};request_t *request=&row;
  bo bos[512];gpu_buffer *orig[512];cmd cmds[512];
  for(unsigned i=0;i<n;++i){
   bos[i].handle=(i%12==0?0:i%12==1?UINT32_MAX:i%12==2?8192:gen()%9000);
   orig[i]=buffer(bos[i].handle);cmds[i].submit_idx=gen()%(n+3);
  }
  for(unsigned i=0;i<n;++i){
struct gpu_buffer * b = buffer(bos[i].handle);

		if (b == NULL) {
			bos[i].handle = 0;
			continue;
		}
		
   assert(b==orig[i]);
  }
  for(unsigned i=0;i<n;++i){
   {struct gpu_buffer * b = NULL;
		if (cmds[i].submit_idx < request->nr_bos) {
			uint32_t handle = bos[cmds[i].submit_idx].handle;
			if (handle) b = &fBuffers[handle - 1];
		}

		assert(b==(cmds[i].submit_idx<n?orig[cmds[i].submit_idx]:nullptr));}
   {struct gpu_buffer * b = (bos[i].handle ? &fBuffers[bos[i].handle - 1] : NULL);

			assert(b==orig[i]);}
   ++cases;
  }
 }
 printf("1000000 idle windows and transitions, %lu submit handle comparisons passed\n",cases);
}
