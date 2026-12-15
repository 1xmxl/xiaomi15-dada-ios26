from pathlib import Path
f=Path('kernel75.py')
s=f.read_text()
idx=s.index('# The private copy')
s=s[:idx]+r"""# A submission on either ring can arrive while the other fence is awaited.
# Publish the per-ring update first. A reader observes a changed ticket and
# retries with the remaining budget only, including in single-ring mode.
change('				b->surface->drawn = request->fence;\n','')
change('					b->surface->drawnOn[request->fence & 1] = request->fence;\n				}',r'''					b->surface->drawnOn[request->fence & 1] = request->fence;
				}
				__atomic_store_n(&b->surface->drawn, request->fence, __ATOMIC_RELEASE);''')
a=s.index('bool\nMiniIOSurfaceDrawn(')
b=s.index('\n}',a)+2
s=s[:a]+r'''static uint32_t displayRechecks, displayRejected;
bool
MiniIOSurfaceDrawn(MiniIOSurface * surface, uint64_t milliseconds)
{
	if (__atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE) == 0) return true;
	if (gGPULock == NULL || !redwood_gpu_ready()) return false;
	const uint64_t start = mach_absolute_time();
	const uint64_t budget = MIN(milliseconds, (uint64_t)GPU_PATIENCE_MS) * 1000ULL;
	uint64_t used = 0;
	for (;;) {
		uint32_t raw[2], dedup[2];
		IOLockLock(gGPULock);
		const uint32_t stamp = __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);
		if (dada_gpu_rings()) {
			raw[0] = surface->drawnOn[0];
			raw[1] = surface->drawnOn[1];
		} else {
			raw[0] = stamp;
			raw[1] = 0;
		}
		IOLockUnlock(gGPULock);
		const uint32_t n = redwood_dedup_fences(raw, 2, dedup);
		if (!n || !gpuWaitListLockFree(dedup, n, budget - used)) break;
		if (stamp == __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE)) return true;
		__atomic_fetch_add(&displayRechecks, 1u, __ATOMIC_RELAXED);
		uint64_t ns;
		absolutetime_to_nanoseconds(mach_absolute_time() - start, &ns);
		used = ns / NSEC_PER_USEC;
		if (used >= budget) break;
	}
	__atomic_fetch_add(&displayRejected, 1u, __ATOMIC_RELAXED);
	return false;
}'''+s[b:]
"""+s[idx:]
s=s.replace('probe_expired=%u short_expired=%u retry_expired=%u', 'probe_expired=%u short_expired=%u retry_expired=%u redisplay=%u dropped=%u').replace('__atomic_exchange_n(&retryExpired, 0u, __ATOMIC_RELAXED));', '''__atomic_exchange_n(&retryExpired, 0u, __ATOMIC_RELAXED),
		    __atomic_exchange_n(&displayRechecks, 0u, __ATOMIC_RELAXED),
		    __atomic_exchange_n(&displayRejected, 0u, __ATOMIC_RELAXED));''')
s=s.replace('redisplay=%u dropped=%u','recheck=%u reject=%u')
f.write_text(s)
f=Path('test75.py')
s=f.read_text().replace('uint32_t drawnOn[2];','uint32_t drawnOn[2],drawn;')
idx=s.index("p=r'''#include <cstdint>")
s=s[:idx]+r"""present=fn(g,'bool\nMiniIOSurfaceDrawn(')
oldpresent=fn(oldgpu,'bool\nMiniIOSurfaceDrawn(').replace('MiniIOSurfaceDrawn(', 'oldPresent(')
dedup=fn(g,'static inline uint32_t\nredwood_dedup_fences(')
waitList=fn(g,'static bool\ngpuWaitListLockFree(')
"""+s[idx:]
s=s.replace('static int gGPULock=1;', 'static int gGPULock=1;\n#define GPU_PATIENCE_MS 5000\nstatic unsigned displayRechecks,displayRejected;')
s=s.replace("''' +interval+", "''' +interval+").replace("+poll+'\\n'+producer+", "+poll+'\\n'+dedup+'\\n'+waitList+'\\n'+oldpresent+'\\n'+present+'\\n'+producer+")
s=s.replace(' IOLockUnlock(gGPULock);\n finished=0;finishUs=clockUs+10000;',r''' IOLockUnlock(gGPULock);
 MiniIOSurface screen{};
 assert(MiniIOSurfaceDrawn(&screen,0));
 for (bool dual:{false,true}){
  rings=dual;
  for(bool current:{false,true}){
   screen={{2,0},2};finished=0;finishUs=clockUs+500;
   post=[&](){if (finished==2){screen.drawnOn[1]=3;screen.drawn=3;finishUs=clockUs+1000;}};
   assert(current?MiniIOSurfaceDrawn(&screen,5):oldPresent(&screen,5));
   assert(finished==(current?3u:2u)&&!gGPULock);post={};
  }
 }
 assert(displayRechecks==2);
 screen={{12,0},12};finished=0;finishUs=clockUs+1500;
 post=[&](){screen.drawn+=2;screen.drawnOn[0]=screen.drawn;finishUs=clockUs+1500;};
 t=clockUs;assert(!MiniIOSurfaceDrawn(&screen,5)&&!gGPULock&&clockUs-t<5020&&displayRejected==1);
 post={};assert(!MiniIOSurfaceDrawn(&screen,0));
 finished=screen.drawn;assert(MiniIOSurfaceDrawn(&screen,0));
 ready=false;assert(!MiniIOSurfaceDrawn(&screen,500));ready=true;
 puts("display: v74 accepts superseded fence, v75 waits latest on 1 and 2 rings, bounded churn, zero timeout and GPU unavailable passed");
 finished=0;finishUs=clockUs+10000;''')
s=s.replace('static int gGPULock=1;','static int gGPULock=1;').replace('IOLockLock(int)','IOLockLock(int)').replace('''present=fn(g,'bool\\nMiniIOSurfaceDrawn(')''', '''present=fn(g,'bool\\nMiniIOSurfaceDrawn(').replace("gGPULock == NULL","false")''').replace('''oldpresent=fn(oldgpu,'bool\\nMiniIOSurfaceDrawn(').replace''','''oldpresent=fn(oldgpu,'bool\\nMiniIOSurfaceDrawn(').replace("gGPULock == NULL","false").replace''')
f.write_text(s)
