before('static TUNABLE(uint32_t, gScanZcPipe,',lines(210,210))
sub('if (!moreWaiting) {','if (gClearOnPresent != 0 && !moreWaiting) {')
sub('bool scanout(MiniIOSurface * s,','int scanout(MiniIOSurface * s,')
sub('bool\nIOMobileFramebuffer::scanout','int\nIOMobileFramebuffer::scanout')
sc=part(f,'int\nIOMobileFramebuffer::scanout','static void\nsurfaceMemoryWriteBack')
new=sc.replace('if (!drainScanRetire()) return false;', 'if (!drainScanRetire()) return -1;')
new=new.replace('if ((buffer = hakios_dada_scanout_buffer(bytes)) == NULL) return false;', 'if ((buffer = hakios_dada_scanout_buffer(bytes)) == NULL) return hakios_dada_scanout_pending() ? -1 : 0;')
new=new.replace('\t\t\treturn false;\n\t\t}\n\t\tfScanCopying', '\t\t\treturn -1;\n\t\t}\n\t\tfScanCopying')
new=new.replace('\t\treturn false;\n\t}\n\tif (fScanLiveSurface', '\t\treturn -1;\n\t}\n\tif (fScanLiveSurface')
new=new.replace('if (held != NULL) MiniIOSurfaceDrop(held);\n\t\t\t\treturn false;', 'if (held != NULL) MiniIOSurfaceDrop(held);\n\t\t\t\treturn -1;')
assert new.count('return -1;')==5
sub(sc,new)
before('\tuint32_t ids[SWAP_LAYERS];','''	if (fScan && hakios_dada_panel_is_off()) {
		fStatLost++;
		IOLockUnlock(fLock);
		return;
	}
''')
sub('scanned = scanout(s, src, dst, swapWord(swap, SWAP_ID), pending);','''int status = scanout(s, src, dst, swapWord(swap, SWAP_ID), pending);
			if (status < 0 && !hakios_dada_panel_is_off()) {
				IOLockUnlock(fLock);
				IOLockLock(fSwapLock);
				bool superseded = fSwapsWaiting > 1;
				IOLockUnlock(fSwapLock);
				IOLockLock(fLock);
				if (!superseded && fScan && !hakios_dada_panel_is_off()) {
					status = scanout(s, src, dst, swapWord(swap, SWAP_ID), pending);
				}
			}
			if (status < 0) {
				fStatLost++;
				IOLockUnlock(fLock);
				return;
			}
			scanned = status > 0;''')
# An empty incremental swap during client handoff is not a request to display the boot buffer.
sub('set | cleared, report,','set | (cleared & 1u), report,')
su0=su=(src/'iokit/Kernel/MiniIOSurface.cpp').read_text()
def dl(i,j):return ''.join(surface.splitlines(True)[i-1:j])
su=re.sub(r'^#define SURFACE_CLEAR_MS .+$',dl(204,205)+dl(221,221),su,flags=re.M)
su=su.replace('void\nMiniIOSurfaceClearKept(void)\n{',dl(310,324)+dl(400,424)+'\nvoid\nMiniIOSurfaceClearKept(void)\n{')
su=su.replace('bzero(memory->getBytesNoCopy(), memory->getCapacity());\n\t\tsurfaceMemoryWriteBack(memory->getBytesNoCopy(), memory->getCapacity());',dl(343,343).strip())
su=su.replace('bzero(memory->getBytesNoCopy(), gSurfaceClear ? bytes : PAGE_SIZE);\n\t\t\tsurfaceMemoryWriteBack(memory->getBytesNoCopy(), gSurfaceClear ? bytes : PAGE_SIZE);',dl(380,380).strip())
su=su.replace('clock_interval_to_deadline(SURFACE_CLEAR_MS, kMillisecondScale, &deadline);\n\t\t\t\tthread_call_enter_delayed(gSurfaceClearing, deadline);', 'bool panelDark = hakios_dada_panel_is_off != NULL && hakios_dada_panel_is_off();\n'+dl(498,510))
assert su.count('surfaceMemoryZeroAndWriteBack(')==3 and su.count('minisurf_clear_schedule_w22(')==2
diff('MiniIOSurface.cpp',su0,su)
surf=Path(cc(('iokit/DEVELOPMENT/MiniIOSurface.cpo','iokit/Kernel/MiniIOSurface.cpp',su,[]))[1])


