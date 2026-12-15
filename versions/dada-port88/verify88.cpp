#include <stdint.h>
#include <cassert>
#include <cstdio>
#include "cadence.inc"
#include "swapwait.inc"
int main(){
 uint32_t seen=0xfffffffdu;
 fb_swap_id_advance_atomic(&seen,0xfffffffeu);
 fb_swap_id_advance_atomic(&seen,0xffffffffu);
 fb_swap_id_advance_atomic(&seen,0);
 assert(seen==0xffffffffu);
 assert(fb_swap_wait_is_pending(1,seen,1,3,1,false,false));
 fb_swap_id_advance_atomic(&seen,1);
 fb_swap_id_advance_atomic(&seen,0xffffffffu);
 assert(seen==1);
 for(unsigned i=1;i<=100000;i++){
  uint32_t id=i*2654435761u;
  assert(fb_swap_wait_is_pending(id,id-1,id,3,1,false,false));
  assert(!fb_swap_wait_is_pending(id,id,id,3,1,false,false));
  assert(!fb_swap_wait_is_pending(id,id-2,id-1,3,1,false,false));
  assert(!fb_swap_wait_is_pending(id,id-1,id,2,1,false,false));
  assert(!fb_swap_wait_is_pending(id,id-1,id,3,1,true,false));
  assert(!fb_swap_wait_is_pending(id,id-1,id,3,0,false,false));
  auto ns=fb_vsync_period_ns(false,(i%3==0)?120:60);
  assert(fb_vsync_idle_period_ns(ns,6000000000,100,30)==ns);
  assert(fb_vsync_idle_period_ns(ns,6000000000,6000000000,30)==1000000000/30);
  assert(fb_vsync_idle_period_ns(ns,3000000000,6000000000,30)==1000000000/60);
  assert(fb_vsync_use_critical_leeway(false,ns,ns));
  assert(!fb_vsync_use_critical_leeway(false,ns*2,ns));
  uint64_t now=1000000000+uint64_t(i)*1000;
  uint64_t prev=now-(id%(ns*3));
  auto wake=fb_vsync_wake_deadline_ticks(now,prev,ns,1000000);
  assert(wake>now && wake<=now+ns && wake>=prev+ns);
 }
 puts("PASS 100000 iterations of donor cadence, wake, stale, pending, wrap and panel-off tests");
}
