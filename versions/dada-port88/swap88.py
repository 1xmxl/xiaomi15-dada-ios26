exec(open('display88.py').read())
vcode=s
helpers=extract('static inline bool\nfb_swap_id_gt(', '\n}\n\n',) if False else d[d.index('static inline bool\nfb_swap_id_gt('):d.index('\n}',d.index('fb_swap_wait_is_pending('))+3]
P('swapwait.inc').write_text(helpers)
before('class IOMobileFramebuffer : public IOService',helpers+'''
#define FB_SWAPWAIT_NONBLOCK 0x80000000u
#define FB_SWAPWAIT_SYNC_MAX_MS 12u
static volatile int32_t gFBSwapWaitEnabled = 1;
''')
before('\tuint32_t        fSwapID;', '''	uint32_t fLastPresentedSwapID, fLastLatchedSwapID, fRetiringID;
	uint32_t fStatSwapWaitBusy, fStatSwapWaitSync, fStatSwapWaitSyncTimeout;
	void markSwapLatched(uint32_t swapID);
	void advanceSwapLatchedToCurrent(void);
	IOReturn swapWait(uint32_t swapID, uint32_t flags);
''')
methods=extract('void\nIOMobileFramebuffer::markSwapLatched(', 'void\nIOMobileFramebuffer::drainScanRetire(')
methods=methods.replace('hakios_dada_panel_is_shutting_down()', 'false')
before('void\nIOMobileFramebuffer::present(const uint8_t * swap)',methods)
before('\tfSwapsWaiting++;','\tfb_swap_id_advance_atomic(&fLastPresentedSwapID, swapWord(swap, SWAP_ID));\n')
replace('\t\tshow(swap, surfaces);','''		bool pending = false;
		show(swap, surfaces, &pending);
		if (!pending) markSwapLatched(swapWord(swap, SWAP_ID));''')
assert s.count('show(const uint8_t * swap, MiniIOSurface ** surfaces)')==2
s=s.replace('show(const uint8_t * swap, MiniIOSurface ** surfaces)','show(const uint8_t * swap, MiniIOSurface ** surfaces, bool *pending)')
assert s.count('scanout(MiniIOSurface * s, const int32_t * src, const int32_t * dst)')==2
s=s.replace('scanout(MiniIOSurface * s, const int32_t * src, const int32_t * dst)','scanout(MiniIOSurface * s, const int32_t * src, const int32_t * dst, uint32_t swapID, bool *pending)')
replace('fRetained[singleIdx].src, fRetained[singleIdx].dst);','fRetained[singleIdx].src, fRetained[singleIdx].dst, swapWord(swap, SWAP_ID), pending);')
before('\t\t\tfRetireGen++;','\t\t\tfRetiringID = swapID;\n\t\t\t*pending = true;\n')
before('\t\tuint64_t targetGen = fRetireGen;', '\t\tuint32_t targetSwapID = fRetiringID;\n')
before('\t\tfRetireDoneGen = targetGen;','''		/* Bound waiting on missed flips as in the donor. The deferred buffer
		 * is still held until scanout_wait_latch confirms safe reuse. */
		fb_swap_id_advance_atomic(&fLastLatchedSwapID, targetSwapID);
		IOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);
''')
a=s.index('\tcase kFBMethodSwapWait:')
b=s.index('\tcase kFBMethodSwapSignal:',a)
s=s[:a]+extract('\tcase kFBMethodSwapWait:', '\tcase kFBMethodRequestPowerChange:')+s[b:]
replace('\tcase kFBMethodSwapCancelAll:\n\tcase kFBMethodRequestPowerChange:', '''		return kIOReturnSuccess;
	case kFBMethodSwapCancelAll:
		fOwner->advanceSwapLatchedToCurrent();
		return kIOReturnSuccess;
	case kFBMethodRequestPowerChange:''')
P('fb88.cpp').write_text(s)
P('swap88.patch').write_text(''.join(difflib.unified_diff(vcode.splitlines(True),s.splitlines(True),'vsync','vsync+swapwait')))

