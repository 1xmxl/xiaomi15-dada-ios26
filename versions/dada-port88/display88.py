from pathlib import Path as P
import difflib,shutil
v=P('../dada-port85')
f='MiniIOMobileFramebuffer.cpp'
for name in ['MiniFramebufferDCS.inc','MiniFramebufferIsland.h']:shutil.copy2(v/name,name)
s=orig=(v/f).read_text()
d=P('donor-fb.cpp').read_text()
def extract(a,b):
 pos=d.index(a)
 return d[pos:d.index(b,pos+len(a))]
def replace(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
def before(a,b):
 replace(a,b+a)
defs=extract('static TUNABLE(uint32_t, gVsyncIdleHz','static void fbVsyncKickAsync(void);')+'static void fbVsyncKickAsync(void);\n'
before('extern "C" uint64_t redwood_touch_activity;',defs+'extern "C" uint64_t redwood_touch_last;\nextern "C" bool hakios_dada_panel_is_off(void);\n')
before('\t/* (a frame that is late on the panel',extract('\t/* v54: something moves again:', '\n}')+'\n')
defs=extract('/* ---- Pure VSync period helper','/* ---- Pure v58-w35 overlapping')
P('cadence.inc').write_text(defs)
before('OSDefineMetaClassAndStructors(IOMobileFramebufferUserClient, IOUserClient);',defs)
before('\tbool                    fVSyncRunning;', '\tuint64_t                fVSyncLastSent;\n')
replace('\tvoid armVSync(void);\n\npublic:', '\tvoid armVSync(void);\n\npublic:\n\tvoid wakeVSyncOnPanelOn(void);')
reg=extract('/* Active VSync client registry','\t/* v58-w35: run handoff cleanup')+'}\n'
reg=reg.replace('\tbool removed = false;\n\tunsigned remaining = 0;\n','').replace('\t\t\tremoved = true;\n\t\t} else if (gFBClients[i] != NULL) {\n\t\t\tremaining++;\n','')
wake=extract('void\nIOMobileFramebufferUserClient::wakeVSyncOnPanelOn(void)','bool\nIOMobileFramebufferUserClient::initWithTask')
before('bool\nIOMobileFramebufferUserClient::initWithTask',reg+wake)
replace('return fLock != NULL && fVSyncCall != NULL;', 'if (fLock == NULL || fVSyncCall == NULL) return false;\n\tfbRegisterClient(this);\n\treturn true;')
replace('fClosed = true;\n\t\tIOLockUnlock(fLock);\n\t}', 'fClosed = true;\n\t\tIOLockUnlock(fLock);\n\t}\n\tfbUnregisterClient(this);')
replace('IOMobileFramebufferUserClient::free(void)\n{','IOMobileFramebufferUserClient::free(void)\n{\n\tfbUnregisterClient(this);')
anchor='void\nIOMobileFramebufferUserClient::armVSync(void)'
end='\n/*\n * One refresh: tell the client'
s=s[:s.index(anchor)]+extract(anchor,end)+s[s.index(end,s.index(anchor)):]
s=s.replace(' && !hakios_dada_panel_is_shutting_down()', '')
s=s.replace('\tif (hakios_dada_panel_is_shutting_down()) {\n\t\tfVSyncRunning = false;\n\t\treturn;\n\t}\n','')
# Retain the local cadence in panel-off mode until the Xiaomi wake callback is available.
s=s.replace('fb_vsync_period_ns(hakios_dada_panel_is_off(), refreshHz())','fb_vsync_period_ns(false, refreshHz())')
s=s.replace('if (!panelOff) {\n\t\t/* v54:', 'if (!panelOff && gFBClientsLock != NULL && gFBKickCall != NULL && !hakios_dada_panel_is_off()) {\n\t\t/* v54:')
replace('fVSyncCount++;','fVSyncCount++;\n\t\tfVSyncLastSent = now;')
start='MiniIOMobileFramebufferStart(IOService * provider)\n{\n'
replace(start,extract(start,'\tIOMobileFramebuffer * fb = OSTypeAlloc'))
assert 'fbRegisterClient(this);' in s and s.count('fbUnregisterClient(this);')==2
assert 'fScanDeferred' in s and 'keeping previous frame' in s
P('fb88.cpp').write_text(s)
P('vsync88.patch').write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+f,'b/'+f)))

