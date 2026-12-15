v88=root/'dada-port88'
for n in ['MiniFramebufferIsland.h','MiniFramebufferDCS.inc']:Path(n).write_bytes((v88/n).read_bytes())
fb='MiniIOMobileFramebuffer.cpp'
a=(v88/'donor-fb.cpp').read_text()
f0=f=(v88/fb).read_text()
def sub(x,y):
 global f
 assert f.count(x)==1,x
 f=f.replace(x,y)
def slice_block(s,x,y):
 i=s.index(x)
 return s[i:s.index(y,i)]
def transplant(x,y):
 sub(slice_block(f,x,y),slice_block(a,x,y).replace('redwood_touch_last','redwood_touch_activity'))
def lines(i,j):return ''.join(a.splitlines(True)[i-1:j])
sub('static TUNABLE(uint32_t, gFBTrace, "fbtrace", 3);',lines(116,117)+lines(156,156)+'static volatile uint32_t gFBOpenedCount, gFBUnimplCount;\n'+lines(313,370)+lines(1535,1539))
sub('fFramePauses, fFrameLongest;', 'fFramePauses, fFrameLongest;\n'+lines(644,647))
transplant('IOMobileFramebuffer::reportFrameTimes(void)','\n}\n')
transplant('if (fLastFrame != 0) {','\tfLastFrame = began;')
sub('report = fSwapsShown < 8;', 'report = fb_log_swap_detail_w29(fSwapsShown, gFBTrace);')
sub('if (fScanCopied++ < 4)', 'if (fb_log_cpu_copy_w29(fScanCopied++, gFBTrace))')
sub('if (layers != fLayersShown) {\n\t\tIOLog','if (layers != fLayersShown) {\n\t\tif (fb_log_layer_change_w29(fLayersShown, layers, gFBTrace)) {\n\t\tIOLog')
sub('\t\tfLayersShown = layers;', '\t\t}\n\t\tfLayersShown = layers;')
sub('\t\tif (surfaces[0] != NULL) {\n\t\t\tIOLog("MiniIOMobileFramebuffer: the last swap', '\t\tif (fb_log_verbose_5s_detail_w29(gFBTrace) && surfaces[0] != NULL) {\n\t\t\tIOLog("MiniIOMobileFramebuffer: the last swap')
sub('\t\t{\n\t\t\tchar words[400];','\t\tif (fb_log_verbose_5s_detail_w29(gFBTrace)) {\n\t\t\tchar words[400];')
sub('\tfTask = owningTask;\n\t{','\tfTask = owningTask;\n\tif (fb_log_client_open_w29(__atomic_fetch_add(&gFBOpenedCount, 1u, __ATOMIC_RELAXED), gFBTrace)) {')
sub('\tIOLog("MiniIOMobileFramebuffer: notification port for type %u\\n", (unsigned) type);','\tif (fb_log_notify_port_w29(gFBTrace)) {\n\t\tIOLog("MiniIOMobileFramebuffer: notification port for type %u\\n", (unsigned) type);\n\t}')
sub('if (selector < 128 && gFBCalls[selector] < gFBTrace)', 'if (fb_log_selector_call_w29(selector, selector < 128u ? gFBCalls[selector] : 255u, gFBTrace))')
sub(slice_block(f,'\tif (selector < 128 && !(gFBLogged','\t/* a request that only sets'),lines(3473,3483))
diff(fb,f0,f)
units.append(unit(fb,f))
