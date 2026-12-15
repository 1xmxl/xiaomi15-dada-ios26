#include <cstdio>
#include <cstdint>
#include <cassert>
#include <algorithm>
#define MIN(x,y) ((x)<(y)?(x):(y))
using event_t=void*;
enum { THREAD_UNINT, NSEC_PER_USEC, THREAD_AWAKENED, THREAD_CONTINUE_NULL };
static int dada_gpu_fence_event;
static unsigned delta,cap,reads,blocks,stage,marks;
static bool irq,pending,done;
static bool hakios_dada_gpu_fence_irq_active(){return irq;}
static int current_thread(){return 1;}
static bool dada_gpu_done(uint32_t n){assert(n);reads++;return done;}
static void assert_wait_timeout(event_t,int,unsigned slice,int){
 assert(slice<=2000 && slice<=cap);pending=true;++marks;
 if(stage==1)done=true;
}
static void clear_wait(int,int){assert(pending);pending=false;}
static void thread_block(int){assert(pending);++blocks;pending=false;if(stage==2)done=true;}
bool
before(uint32_t ticket, uint64_t timeout_us)
{
	if (ticket == 0 || dada_gpu_done(ticket)) {
		return true;
	}
	if (!hakios_dada_gpu_fence_irq_active() || timeout_us == 0) {
		return false;
	}
	uint64_t slice_us = MIN(timeout_us, 2000ULL);
	assert_wait_timeout((event_t)&dada_gpu_fence_event, THREAD_UNINT, (uint32_t)slice_us, NSEC_PER_USEC);
	if (dada_gpu_done(ticket)) {
		clear_wait(current_thread(), THREAD_AWAKENED);
		return true;
	}
	thread_block(THREAD_CONTINUE_NULL);
	return dada_gpu_done(ticket);
}
bool
hakios_dada_gpu_wait_fence_irq(uint32_t ticket, uint64_t timeout_us)
{
	/* gpuWaitLockFree already sampled the fence. Recheck after arming
	 * to cover an IRQ before registration. A wake alone never completes it. */
	if (ticket == 0) return true;
	if (!hakios_dada_gpu_fence_irq_active() || timeout_us == 0) {
		return false;
	}
	uint64_t slice_us = MIN(timeout_us, 2000ULL);
	assert_wait_timeout((event_t)&dada_gpu_fence_event, THREAD_UNINT, (uint32_t)slice_us, NSEC_PER_USEC);
	if (dada_gpu_done(ticket)) {
		clear_wait(current_thread(), THREAD_AWAKENED);
		return true;
	}
	thread_block(THREAD_CONTINUE_NULL);
	return dada_gpu_done(ticket);
}

int main(){
 unsigned a=0,b=0,n=0;
 for(unsigned ticket:{1u,42u,0x80000000u,0xffffffffu})
 for(unsigned us:{1u,9u,59u,500u,1999u,2000u,2001u,9999u})
 for(unsigned s:{0u,1u,2u,3u}){
   cap=us;stage=s;irq=true;
   for(bool newer:{false,true}){
    done=s==0;pending=false;blocks=reads=marks=0;
    bool ok=newer?hakios_dada_gpu_wait_fence_irq(ticket,us):before(ticket,us);
    assert(ok==(s!=3)&&!pending&&blocks==(s>=2)&&marks<=1);
    if(s>0){if(newer)b+=reads;else a+=reads;}
   }
   n++;
 }
 assert(a-b==96);
 irq=false;pending=done=false;assert(!hakios_dada_gpu_wait_fence_irq(1,5)&&!pending);
 irq=true;assert(!hakios_dada_gpu_wait_fence_irq(1,0)&&!pending);
 assert(hakios_dada_gpu_wait_fence_irq(0,50)&&!pending);
 printf("IRQ races: %u pairs, reads on 96 outstanding waits %u -> %u, inactive, zero deadline and spurious wake OK\n",n,a,b);
}
