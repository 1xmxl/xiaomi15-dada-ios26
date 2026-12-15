exec(open('swap88.py').read())
vcode=s
def block(a):
 i=d.index(a)
 return d[i:d.index('\n}',i)+3]
def splice(a,b,repl):
 global s
 i=s.index(a);j=s.index(b,i)
 s=s[:i]+repl+s[j:]
layers=extract('enum fb_layer_action {','static inline int\nfb_find_single_active_layer_w33')+block('static inline bool\nfb_should_wait_stale_w33(')
handoff=extract('struct fb_client_handoff_plan {','class IOMobileFramebufferUserClient :')
P('layers.inc').write_text(layers+handoff)
before('class IOMobileFramebuffer : public IOService',layers+handoff+block('static inline void\nwriteSwapWord(')+block('static inline MiniIOSurface *\nfbAcquireSurfaceUse(')+block('static inline void\nfbReleaseSurfaceUse('))
splice('\t/* RedMagic fb(wave33): persistent','\tstruct fb_island_mask fIsland;',extract('\tuint32_t        fSwapUpdatedMask','\tunsigned        fSwapFirst, fSwapsWaiting;')+'\n')
before('\tuint32_t        fSwapID;','\tuint32_t fSwapClientGen;\n\tvoid clearCommittedLayers(void);\n')
present=extract('void\nIOMobileFramebuffer::clearCommittedLayers(void)','void\nIOMobileFramebuffer::presenterMain')
present=present.replace('hakios_dada_panel_is_shutting_down()', 'fScan && hakios_dada_panel_is_off()')
splice('void\nIOMobileFramebuffer::present(const uint8_t * swap)','void\nIOMobileFramebuffer::presenterMain',present)
replace('\t\tmemcpy(surfaces, fSwapSurfaces[fSwapFirst], sizeof(surfaces));','\t\tmemcpy(surfaces, fSwapSurfaces[fSwapFirst], sizeof(surfaces));\n\t\tuint32_t updatedMask = fSwapUpdatedMask[fSwapFirst];')
replace('show(swap, surfaces, &pending);','show(swap, surfaces, updatedMask, &pending);')
s=s.replace('MiniIOSurface ** surfaces, bool *pending)','MiniIOSurface ** surfaces, uint32_t updatedMask, bool *pending)')
replace('if (s == NULL) {\n\t\t\tcontinue;\n\t\t}\n\t\tfor (slot = 0; slot < SHOWN_SLOTS','if (s == NULL || !fb_should_wait_stale_w33(updatedMask,layer)) {\n\t\t\tcontinue;\n\t\t}\n\t\tfor (slot = 0; slot < SHOWN_SLOTS')
splice('\t/*\n\t * RedMagic fb(wave33) (966a00af)', '\tbool scanned = false;', '''	int singleIdx = -1;
	unsigned activeCount = 0;
	struct fb_layer_geom resolved[SWAP_LAYERS];
	for (unsigned l=0; l<SWAP_LAYERS; ++l) {
		resolved[l].sid = swapWord(swap, SWAP_SURFACE(l));
		memcpy(resolved[l].src, swap + SWAP_SOURCE(l), sizeof(resolved[l].src));
		memcpy(resolved[l].dst, swap + SWAP_DEST(l), sizeof(resolved[l].dst));
		if (resolved[l].sid != 0u) {
			activeCount++;
			singleIdx = (int)l;
		}
	}
''')
s=s.replace('fRetained[singleIdx].surface','surfaces[singleIdx]').replace('fRetained[layer].surface','surfaces[layer]').replace('fRetained[','resolved[')
before('\tuint64_t                fVSyncLastSent;', '\tuint32_t fMySwapGen;\n\tbool fUsedSwapOrVSync;\n\tvoid claimSwapClient(void);\n')
before('\tvoid wakeVSyncOnPanelOn(void);',extract('\tIOMobileFramebuffer * owner(void) const','\tvoid wakeVSyncOnPanelOn(void);'))
a='static void\nfbUnregisterClient('
b='void\nIOMobileFramebufferUserClient::wakeVSyncOnPanelOn('
splice(a,b,extract(a,b))
before('\t\tout[0] = OSIncrementAtomic(&fOwner->fSwapID)', '\t\tclaimSwapClient();\n')
replace('\tcase kFBMethodSwapEnd:\n','\tcase kFBMethodSwapEnd:\n\t\tclaimSwapClient();\n')
before('\t\tIOLockLock(fLock);\n\t\tfCallbacks[in[2]] = in[0];','\t\tif (in[2] == kFBNotifyVSync && in[0] != 0) claimSwapClient();\n')
replace('case kFBMethodSwapCancelAll:\n\t\tfOwner->advanceSwapLatchedToCurrent();','case kFBMethodSwapCancelAll:\n\t\tfOwner->clearCommittedLayers();\n\t\tfOwner->advanceSwapLatchedToCurrent();')
P('fb88.cpp').write_text(s)
P('layers88.patch').write_text(''.join(difflib.unified_diff(vcode.splitlines(True),s.splitlines(True),'swapwait','layers')))

