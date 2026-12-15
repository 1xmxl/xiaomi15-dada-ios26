sub('enabled == 0 || zc_slots < 3u || panel_off', 'enabled == 0 || zc_slots < 2u || (zc_slots == 2u && gScanZcPipe != 1u) || panel_off')
sub('int32_t en = __atomic_load_n(&gFBSwapWaitEnabled, __ATOMIC_RELAXED);','''int32_t en = __atomic_load_n(&gFBSwapWaitEnabled, __ATOMIC_RELAXED);
	if (zcSlots == 2u && (!fRetireStarted || fRetireLock == NULL)) en = 0;''')
# retain the original two-slot synchronous path when asynchronous retirement is not in use
Path('swapwait.inc').write_text('static unsigned gScanZcPipe=2;\n'+part(f,'static inline bool\nfb_swap_id_gt','#define FB_SWAPWAIT_NONBLOCK'))
wait=(root/'dada-port88/waittest88.py').read_text().replace("P('fb88.cpp')","P('MiniIOMobileFramebuffer.cpp')").replace(' slots=3;\n f.fRetireLock', ''' gScanZcPipe=1;
 assert(f.swapWait(23,FB_SWAPWAIT_NONBLOCK)==kIOReturnBusy);
 f.fRetireStarted=false;
 assert(f.swapWait(23,FB_SWAPWAIT_NONBLOCK)==kIOReturnSuccess);
 f.fRetireStarted=true;
 slots=1;assert(f.swapWait(23,FB_SWAPWAIT_NONBLOCK)==kIOReturnSuccess);
 slots=3;
 f.fRetireLock''')
Path('wait90.py').write_text(wait.replace('waittest88.cpp','wait90.cpp'))

