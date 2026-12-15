from mod82 import *
import difflib
for name in ['redwood_image','hakios_soc','redwood_adsp','redwood_ufs','redwood_gps']:
 s=orig=(rm/'bsd/dev'/(name+'.c')).read_text()
 if name=='hakios_soc':
  s=s.replace('else if (PE_parse_boot_argn("fbwidth", &fbw, sizeof(fbw)) &&','else if (PE_parse_boot_argn("fbwidth", &fbw, sizeof(fbw)) && fbw != 0 &&').replace('PE_parse_boot_argn("fbheight", &fbh, sizeof(fbh))) {','PE_parse_boot_argn("fbheight", &fbh, sizeof(fbh)) && fbh != 0) {')
 if name=='redwood_ufs':
  orig=(v['XNU_SRC']/'bsd/dev/redwood_ufs.c').read_text()
  s=orig+s[s.index('\nint\nredwood_ufs_read_named('):]
 if name=='redwood_adsp':
  s,n=re.subn(r'(?m)^\s*b\.(usb_(?:volt_max_uv|curr_max_ua|icl_ua|adap_type|real_type|temp_deci_c|typec_compliant|scope)|typec_cc_orient) = [^;]+;','',s);assert n==13
  s,n=re.subn(r'(?m)^\t+if \([^\n]*redwood_sensors_\w+ != NULL\) \{\n\t+redwood_sensors_\w+\([^\n]+\n\t+\}\n','',s);assert n==6,n
 if s!=orig:(w/(name+'.patch')).write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+name+'.c','b/'+name+'.c')))
 build(name,s)

name='redwood_input'
orig=(v['XNU_SRC']/'bsd/dev/redwood_input.c').read_text()
s=orig.replace('redwood_rpmh_init();','extern const char *hakios_soc_device(void); (void) hakios_soc_device();')
s=s.replace('redwood_adsp_init();','''redwood_adsp_init();
	/* NX789J dependency port, no modem activation in the normal image. */
	extern void hakios_nx789j_modem_init(void);
	uint32_t mpss = 0;
	if (PE_parse_boot_argn("mpss_probe", &mpss, sizeof(mpss)) && mpss != 0)
		hakios_nx789j_modem_init();''')
(w/(name+'.patch')).write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+name+'.c','b/'+name+'.c')))
build(name,s)
