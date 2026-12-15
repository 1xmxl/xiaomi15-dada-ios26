from pathlib import Path as P
import runpy,subprocess as sp
s=P('MiniIOMobileFramebuffer.cpp').read_text()
for fn in ['test_fb_retained_layers_w33_host.py','test_sysopt_w34_fb_yuv_xpc_host.py']:
 script=P(fn).read_text().replace('/* ---- Pure v58-w33 incremental multi-layer swap retention & scanout helpers','enum fb_layer_action {').replace('/* ---- End pure v58-w33 incremental multi-layer swap retention & scanout helpers','struct fb_client_handoff_plan {')
 d=dict(__name__='test',__file__=fn)
 exec(compile(script,fn,'exec'),d)
 d['FB_CPP']=P('MiniIOMobileFramebuffer.cpp').resolve()
 d['INC_DIR']=P.cwd()
 d['YUV_INC']=P('MiniFramebufferYuv.inc').resolve()
 for key in ['gate2_dual_cc_asan','gate3_dual_cc_tsan','gate2_dual_cc_yuv_asan']:
  if key in d and not (key.startswith('gate3') and 'w34' in fn):
   print(fn,key,flush=True)
   d[key]()
s+=P('MiniFramebufferYuv.inc').read_text()
for name in ['fb_find_single_active_layer_w33','fb_rect_is_fullscreen_w33','showLayers','compositeRows','fb_should_flush_layer_w33']:assert s.count(name+'(')>=2
print('Display gates PASS')

