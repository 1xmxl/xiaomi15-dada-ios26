from pathlib import Path as P
import json,shutil,re
i=P('../dada-port96i')
P('orig').mkdir(exist_ok=True)
for x in ['test.py','board.py','test_rx.py','test_guard.c','probe.inc','poll.inc','probe_test.py','hakios_dada_wifi.c']:shutil.copyfile(i/x,x)
for x in ['HakiosBaseband.cpp','hakios_nx789j_modem.c']:shutil.copyfile(i/x,P('orig')/x)
def one(s,a,b):
 assert s.count(a)==1,a
 return s.replace(a,b)
b=(i/'HakiosBaseband.cpp').read_text()
b=one(b,'uint32_t                      log_bb_uc;', 'uint32_t                      client_opens;\n\tuint32_t                      log_bb_uc;')
a='IOReturn rc = bb_open_client<AppleBasebandUserClient>(this, task, security, type, props, out);'
b=one(b,a,a+'''
	if (g_bb && rc == kIOReturnSuccess)
		(void)__atomic_fetch_add(&g_bb->client_opens, 1U, __ATOMIC_RELAXED);''')
a='extern "C" void\nhakios_bb_bridge_set_modem_ready(bool ready)'
b=one(b,a,r'''extern "C" void
d96j_bridge_snapshot(unsigned phase)
{
	if (g_bb == nullptr || g_bb->lock == nullptr) return;
	char stats[280], line[360];
	(void)bb_format_stats(stats, sizeof(stats));
	IOLockLock(g_bb->lock);
	unsigned image = g_bb->pbl_image_sent ? 1U : 0U;
	unsigned sahara = (unsigned)g_bb->sahara.phase;
	IOLockUnlock(g_bb->lock);
	snprintf(line, sizeof(line), "D96j local phase=%u %s\n", phase, stats);
	loader_log_line(line);
	snprintf(line, sizeof(line), "D96j opens phase=%u bb=%u fail=%u ctrl=%u open=%u ifaces=%x channels=%x resets=%u image=%u sahara=%u\n",
	    phase, __atomic_load_n(&g_bb->client_opens, __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->log_bb_uc, __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->log_ctrl_uc, __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->log_ctrl_open, __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->log_iface_uc_mask, __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->log_iface_open_mask, __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->log_bb_reset, __ATOMIC_RELAXED), image, sahara);
	loader_log_line(line);
}

'''+a)
P('HakiosBaseband.cpp').write_text(b,newline='\n')
s=(i/'hakios_nx789j_modem.c').read_text()
s=one(s,'#include <sys/systm.h>','#include <sys/systm.h>\n#include <sys/vnode.h>\nextern void d96j_bridge_snapshot(unsigned phase);')
a='static void\nd96i_poll('
s=one(s,a,r'''/* Fixed V92 loader hash, verified by the host before temporary boot. */
static int
d96j_path(const char *name)
{
	vnode_t vp = NULL;
	int rc = vnode_lookup(name, 0, &vp, vfs_context_kernel());
	if (rc == 0) {
		if (!vnode_isdir(vp)) rc = ENOTDIR;
		vnode_put(vp);
	}
	return rc;
}

static void
d96j_lookup(void)
{
	static const char dir[] = "/private/preboot/'''+(b'redwood'+bytes(41)).hex().upper()+r'''/usr/local/standalone/firmware/Baseband/Mav25";
	int pre = d96j_path("/private/preboot");
	int fw = pre == 0 ? d96j_path(dir) : -1;
	say("D96j paths preboot=%d firmware=%d\n", pre, fw);
}

'''+a)
s=one(s,'\t\tmpss_m1_run(soc, mode);','''		if (mode == 5U && hakios_bb_bridge_enabled()) {
			d96j_lookup();
			d96j_bridge_snapshot(0U);
		}
		mpss_m1_run(soc, mode);''')
s=one(s,'\t\t\t\t\td96i_poll(ctx, now - t_sess);','''				{
					unsigned last = ctx->d96i.round;
					d96i_poll(ctx, now - t_sess);
					if (last != ctx->d96i.round) d96j_bridge_snapshot(ctx->d96i.round);
				}''')
s=one(s,'\t\t\t\t\tsay("D96i end','\t\t\t\t\tif (ctx->bb_bridge_active) d96j_bridge_snapshot(4U);\n\t\t\t\t\tsay("D96i end')
P('hakios_nx789j_modem.c').write_text(s,newline='\n')
b=(i/'build96i.py').read_text().replace('96i','96j').replace('96h','96i').replace('41a405aa4b7d97abd076571d28c841a221d502123da9da6c894c9dbbc344cc56',json.loads((i/'verified96i.json').read_bytes())['kernel']).replace('==1\n','==2\n').replace('1145','1144')
P('build96j.py').write_text(b,newline='\n')
s=(i/'pack96i.py').read_text().replace('96i','96j').replace("b'D96j path',b'D96j sim',b'D96j net',b'D96j mode',b'D96j end']) in k","b'D96i path',b'D96i sim',b'D96i net',b'D96i mode',b'D96i end',b'D96j paths',b'D96j local',b'D96j opens'])")
P('pack96j.py').write_text(s)
s=(i/'check96i.py').read_text().replace('96i','96j').replace('96h','96i').replace('current-session-i','current-session-j').replace('current-session-h','current-session-i').replace("cmd=before.replace('bb_ipa=0','bb_ipa=1')","cmd=before").replace("['hakios_nx789j_modem.o']","['HakiosBaseband.cpo','hakios_nx789j_modem.o']").replace('1145','1144')
P('check96j.py').write_text(s)
s=(i/'collect96i.py').read_text().replace('96i','96j').replace('session-i','session-j')
P('collect96j.py').write_text(s)
s=(i/'audit_i.py').read_text().replace("ver=='i'","ver=='j'").replace("P.cwd(),'i'","P.cwd(),'j'").replace("audit_i.json","audit_j.json").replace("in 'fgh'","in 'fghi'").replace("observations=re.findall",r"bridge_stats=re.findall(r'D96j (?:paths|local|opens) [a-zA-Z0-9_= -]+',s),observations=re.findall")
P('audit_j.py').write_text(s)
