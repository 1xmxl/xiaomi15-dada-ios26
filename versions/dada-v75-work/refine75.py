from pathlib import Path
f=Path('kernel75.py')
s=f.read_text()
s=s.replace("a=s.index('\t\t/* On an early CTL acknowledgement')",r"""change('static TUNABLE(uint32_t, scan_latch_stride,', 'static TUNABLE(uint32_t, scan_ack_probe_ms, "dadascan_ack_probe_ms", 0);\nstatic TUNABLE(uint32_t, scan_latch_stride,')
a=s.index('		/* On an early CTL acknowledgement')""")
s=s.replace('		sc.guards++;\n	}', '''		sc.guards++;
		/* For matched comparisons, 3 restores the v74 delay. */
		for (uint32_t n = 0; n < scan_ack_probe_ms && n < 3; n++) {
			IOSleep(1);
			if (dpu(INTF(sc.intf) + INTF_FRAME_COUNT) != sc.frame_before) break;
		}
	}''')
s=s.replace('if (!newest || redwood_gpu_done(newest)) { ok = true; break; }','if (!newest || redwood_gpu_done(newest)) { ok = true; break; }')
# Bound diagnostics on failures and tie them to the swap. Never retain an extra surface or block the presenter.
idx=s.index("s=orig=(base.parent/'dada-v73'")
s=s[:idx]+r"""s=orig=(base/'MiniIOMobileFramebuffer.cpp').read_text()
change('uint32_t        fScanDeferredCount;',r'''uint32_t        fScanDeferredCount;
	uint32_t        fScanPreempted, fScanRetried;''')
change('	uint32_t set = swapWord(swap, SWAP_LAYERS_SET);',r'''	uint32_t set = swapWord(swap, SWAP_LAYERS_SET);
	uint32_t observed[SWAP_LAYERS] = {};''')
change('		if (surfaces[layer] != NULL && !MiniIOSurfaceDrawn(surfaces[layer], SWAP_GPU_MS)) {',r'''		if (surfaces[layer] == NULL) continue;
		observed[layer] = __atomic_load_n(&surfaces[layer]->drawn, __ATOMIC_ACQUIRE);
		if (!MiniIOSurfaceDrawn(surfaces[layer], SWAP_GPU_MS)) {''')
change('		if (fullDst) {\n			scanned = scanout(',r'''		if (fullDst) {
			/* A newer draw may arrive between the layer waits and presentation.
			 * Recheck only input surfaces. A delayed frame cannot spend a second
			 * wait budget under fLock or fall through to the CPU copy path. */
			MiniIOSurface *candidate = fRetained[singleIdx].surface;
			if (candidate == surfaces[singleIdx] && candidate->splashSlot >= 0) {
				const uint32_t latest = __atomic_load_n(&candidate->drawn, __ATOMIC_ACQUIRE);
				if (latest != observed[singleIdx]) {
					++fScanRetried;
					if (!MiniIOSurfaceDrawn(candidate, 0)) {
						++fScanPreempted;
						if (fScanPreempted <= 4 || (fScanPreempted & 63u) == 0)
							redwood_tl("v75 hold swap=%u sid=%u slot=%d before=%u after=%u checks=%u held=%u\n",
							    swapWord(swap, SWAP_ID), candidate->sid, (int)candidate->splashSlot,
							    observed[singleIdx], latest, fScanRetried, fScanPreempted);
						IOLockUnlock(fLock);
						return;
					}
				}
			}
			scanned = scanout(''')
build('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo','iokit/Kernel/MiniIOMobileFramebuffer.cpp')
"""+s[idx:]
s=s.replace("b'v75 dispatch us=')","b'v75 dispatch us=',b'v75 hold swap=',b'dadascan_ack_probe_ms')")
f.write_text(s)
f=Path('test75.py')
s=f.read_text().replace("shutil.copy2(base/'MiniIOMobileFramebuffer.cpp',w)","assert 'v75 hold swap=' in (w/'MiniIOMobileFramebuffer.cpp').read_text()")
s=s.replace("old=old.replace('bounded edge wait'", """old=old.replace('static unsigned scan_zc_cfg=1,','static unsigned scan_ack_probe_ms=0,scan_zc_cfg=1,')
old=old.replace('assert(claim()==1);assert(claim()==2);', 'scan_ack_probe_ms=3;sc.pending=true;sc.track_frame=true;sc.frame_before=frame=0xffffffff;edge=2;assert(await_scanout_flush(1)&&frame==0&&sleeps==2);scan_ack_probe_ms=0;assert(claim()==1);assert(claim()==2);')
old=old.replace('bounded edge wait'""")
s=s.replace('uint64_t generation;','uint64_t generation;bool closed;').replace('return h && h<=128?', 'return h && h<=128 && !fBuffers[h-1].closed?').replace('post=[&](){bo[0].handle=0;};','post=[&](){b[0].closed=true;};').replace('post={};bo[0].handle=1;', 'post={};b[0].closed=false;')
s=s.replace('static bool redwood_gpu_done(uint32_t n){','static bool perRing=false; static unsigned completeByRing[2];\nstatic bool redwood_gpu_done(uint32_t n){\n if(perRing){auto a=completeByRing[n&1];return !n||(a&&int32_t(a-n)>=0);}').replace('  finished=n;','  finished=n;if(perRing)completeByRing[n&1]=n;')
s=s.replace(' assert(displayRechecks==2);',r''' assert(displayRechecks==2);
 perRing=true;screen={{42,7},42};events.clear();
 completeByRing[0]=42;completeByRing[1]=5;finishUs=clockUs+400;
 assert(!MiniIOSurfaceDrawn(&screen,0)&&events.empty());
 assert(MiniIOSurfaceDrawn(&screen,2)&&events.size()==1&&events.back()==7);
 screen={{44,7},44};finishUs=clockUs+500;
 assert(!MiniIOSurfaceDrawn(&screen,0));assert(MiniIOSurfaceDrawn(&screen,3)&&events.back()==44);
 perRing=false;
 puts("display: independent rings and pending recheck at zero deadline passed");''')
s+=r"""
block=f[f.index('			MiniIOSurface *candidate = fRetained'):f.index('			scanned = scanout(')]
src=r'''#include <cassert>
#include <cstdint>
#define redwood_tl(...) ((void)0)
struct MiniIOSurface{uint32_t drawn; int splashSlot;};
static unsigned unlocked, flips, checks, fScanRetried, fScanPreempted;
static bool completed;
static bool MiniIOSurfaceDrawn(MiniIOSurface*,unsigned ms){assert(!ms);++checks;return completed;}
static void IOLockUnlock(int){++unlocked;}
static void show(MiniIOSurface *held, MiniIOSurface* in,uint32_t seen) {
 struct {MiniIOSurface* surface;} fRetained[1]={{held}};
 MiniIOSurface *surfaces[1]={in};uint32_t observed[1]={seen};
 int singleIdx=0,fLock=1;
'''+block+r'''
 ++flips;
}
int main(){
 MiniIOSurface s{4,2};show(&s,&s,4);assert(flips==1&&!checks);
 s.drawn=6;show(&s,&s,4);assert(flips==1&&checks==1&&unlocked==1);
 completed=true;show(&s,&s,4);assert(flips==2&&checks==2&&unlocked==1);
 show(&s,nullptr,0);assert(flips==3&&checks==2);
 s.splashSlot=-1;show(&s,&s,0);assert(flips==4&&checks==2);
 assert(fScanPreempted==1&&fScanRetried==2);
}
'''
(w/'hold75.cpp').write_text(src)
subprocess.run(['g++','-std=c++17','-O2','hold75.cpp','-o','hold75'],check=True)
subprocess.run(['./hold75'],check=True)
print('pre-present check: pending single-layer update skips both flip and CPU fallback, completed and retained input paths passed')
"""
f.write_text(s)
f=Path('parse75.py')
f.write_text(f.read_text().replace('v75 (?:DAG |producer blocked ', 'v75 (?:DAG |hold swap=|producer blocked '))
