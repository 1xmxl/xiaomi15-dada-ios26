from pathlib import Path as P
import difflib
def load(n):return (P('orig')/n).read_text(encoding='utf8')
def save(n,s):
 P(n).write_text(s,encoding='utf8',newline='\n')
 P(n+'.patch').write_text(''.join(difflib.unified_diff(load(n).splitlines(True),s.splitlines(True),'a/'+n,'b/'+n)),encoding='utf8',newline='\n')
n='hakios_nx789j_modem.c'
s=load(n)
k=s.index('static uint32_t mpss_probe_mode;')
s=s[:k]+r'''/* Dada uses one lowdma pool. The top of the Wi-Fi mapping is also the
 * lower bound of the modem's shared arena. No change for normal boots. */
uint64_t d96f_wifi_ceiling_mb(uint64_t mb);
bool d96f_wifi_waiting(void);
static uint32_t d96f_starting;

uint64_t
d96f_wifi_ceiling_mb(uint64_t mb)
{
	uint32_t mode = 0;
	(void)PE_parse_boot_argn("mpss_probe", &mode, sizeof(mode));
	if (mode < 4U || mode > 6U) return mb;
	if (mb > 1024U) return 0;
	if (mode == 4U) return mb >= 53U ? mb - 5U : 0;
	if (mb < 96U) return 0;
	return mb >= 120U ? 96U : 80U;
}

bool
d96f_wifi_waiting(void)
{
	return __atomic_load_n(&d96f_starting, __ATOMIC_ACQUIRE) != 0;
}

static void
d96f_wifi_release(void)
{
	__atomic_store_n(&d96f_starting, 0U, __ATOMIC_RELEASE);
}

'''+s[k:]
s=s.replace('''		/* Leave Wi-Fi ath12k 92 MiB ([+4..+96 MiB)) when lowdma >= 120 MiB, else [+4..+80 MiB). */''','''#ifndef HAKIOS_MODEM_M1_HOST_TEST
		uint64_t ceiling = d96f_wifi_ceiling_mb(lowdma_mb);
		if (ceiling == 0 || ceiling >= lowdma_mb) return false;
		safe_floor = lowdma + (ceiling << 20);
#else''',1)
s=s.replace('''	} else {
		safe_floor = lowdma + (4ULL << 20);''','''#endif
	} else {
		safe_floor = lowdma + (4ULL << 20);''',1)
k=s.index('\tstep1_check_memory_layout(soc);',s.index('\nmpss_m1_run('))
s=s[:k]+r'''	/* Check the actual slot again on this boot before PAS, SMEM or EFS data. */
	int check = hakios_bb_efs_check_layout();
	if (!check) check = hakios_dada_fw_check();
	if (check) {
		say("D96f stopped before hardware: metadata/firmware rc=%d\n", check);
		mpss_m1_sync_stats(NULL, "preflight_failed", keep, ssr_max, 0U, 0U,
		    t_m1_start, now_ms(), false, 0U, false, -1, false, "");
		return;
	}
	say("D96f live preflight passed\n");

'''+s[s.index('\tif (!PE_parse_boot_argn("lowdma"',k):]
s=s.replace('if (bb_bridge && (!efs_ready || hakios_bb_efs_verify() != 0 || !hakios_bb_efs_ready()))','if (!efs_ready || hakios_bb_efs_verify() != 0 || !hakios_bb_efs_ready())')
s=s.replace('say("mpss-m1:   boot #%u MPSS READY', 'd96f_wifi_release();\n\t\t\t\tsay("mpss-m1:   boot #%u MPSS READY',1)
s=s.replace('\t\tmpss_m1_run(soc, mode);','\t\tmpss_m1_run(soc, mode);\n\t\td96f_wifi_release();',1)
k=s.index('\tredwood_gps_init();',s.index('\nhakios_nx789j_modem_init('))
s=s[:k]+s[s.index('\tuint32_t mode = 0;',k):]
s=s.replace('\tmpss_probe_mode = mode;',r'''	if (mode >= 5U) {
		uint32_t slot=0, efs=0, fake=0, cc=0, dada=0, again=0, old=0;
		(void)PE_parse_boot_argn("dada_slot",&slot,sizeof(slot));
		(void)PE_parse_boot_argn("dada",&dada,sizeof(dada));
		(void)PE_parse_boot_argn("bb_efs",&efs,sizeof(efs));
		(void)PE_parse_boot_argn("bb_fake_boot",&fake,sizeof(fake));
		(void)PE_parse_boot_argn("dada_cc",&cc,sizeof(cc));
		(void)PE_parse_boot_argn("mpss_probe_again",&again,sizeof(again));
		(void)PE_parse_boot_argn("dadampss",&old,sizeof(old));
		if (dada != 1 || (slot != 1 && slot != 2) || efs != 1 || fake || again || old ||
		    (hakios_bb_bridge_enabled() && cc != 1)) {
			say("D96f rejected inconsistent modem configuration\n");
			return;
		}
		if (hakios_bb_bridge_enabled() && !hakios_bb_bridge_start()) {
			say("D96f bridge incomplete, MPSS not started\n");
			return;
		}
		__atomic_store_n(&d96f_starting, 1U, __ATOMIC_RELEASE);
	}
	/* GPS has an independent boot path. No GPS work on diagnostic boots. */
	if (mode >= 5U) redwood_gps_init();
	mpss_probe_mode = mode;''',1)
s=s.replace('say("mpss-l1: failed to start MPSS probe thread', 'd96f_wifi_release();\n\t\tsay("mpss-l1: failed to start MPSS probe thread',1)
save(n,s)
n='hakios_dada_wifi.c'
s=load(n)
k=s.index('#include "hakios_mhi_boot.h"')
s=s[:k]+'''extern uint64_t d96f_wifi_ceiling_mb(uint64_t mb);
extern bool d96f_wifi_waiting(void);
'''+s[k:]
for pat,minimum in [('\tdma.pa = low + (4u << 20);',16),('\thp.base_pa = (low + (4u << 20)',48)]:
 assert s.count(pat)==1
 s=s.replace(pat,'''	mb = d96f_wifi_ceiling_mb(mb);
	if (mb < %dU) {
		say("D96f Wi-Fi stopped: insufficient lowdma after modem reservation\\n");
		return;
	}
'''%minimum+pat)
k=s.index('\tlook("as the boot left it");')
s=s[:k]+r'''	/* Do not begin link setup in parallel with the initial MPSS power-up. */
	for (unsigned waited=0; d96f_wifi_waiting() && waited<150; waited++) ms(1000);
	if (d96f_wifi_waiting()) {
		say("D96f MPSS still starting, skipping Wi-Fi link setup\n");
		return;
	}
'''+s[k:]
save(n,s)
n='HakiosBaseband.cpp'
s=load(n)
s=s.replace('static void\nbb_publish_dt_node(void)','static bool\nbb_publish_dt_node(void)')
a=s.index('\nbb_publish_dt_node(void)')
b=s.index('\ntemplate <class Service>',a)
piece=s[a:b].replace('existing->release();\n\t\treturn;', 'existing->release();\n\t\treturn true;').replace('\t\treturn;', '\t\treturn false;').replace('if (node->init(props)) {','if (props->getCount() == 10U && node->init(props)) {')
piece=piece.replace('\troot->release();','''	root->release();
	IORegistryEntry *published = IORegistryEntry::fromPath("/baseband", gIODTPlane);
	if (published == nullptr) return false;
	published->release();
	return true;''')
s=s[:a]+piece+s[b:]
s=s.replace('if (g_bb != nullptr && g_bb->published) {\n\t\treturn true;', 'if (g_bb != nullptr) {\n\t\treturn g_bb->published;')
s=s.replace('\t/* 1. Publish /baseband DT node before PID 1 */\n\tbb_publish_dt_node();\n\n','')
s=s.replace('/* 2. Publish AppleBaseband','/* Publish AppleBaseband')
s=s.replace('\trt->published = true;',r'''	/* Only advertise a cellular device to launchd after all channels exist.
	 * The reset state is held separately until real QMI readiness. */
	rt->published = made == 5U + (uint32_t)HAKIOS_BB_CH_COUNT && bb_publish_dt_node();
	char progress[96];
	snprintf(progress,sizeof(progress),"D96f bridge services=%u/%u published=%u\n",
	    made,5U+(uint32_t)HAKIOS_BB_CH_COUNT,(unsigned)rt->published);
	loader_log_line(progress);''',1)
s=s.replace('extern "C" {\n#include <pexpert/pexpert.h>', 'extern "C" {\nextern void loader_log_line(const char *);\n#include <pexpert/pexpert.h>',1)
s=s.replace('    (nas_a1_pt != 0U) ? 1U : 0U, (unsigned)active_subs);\n\treturn true;','    (nas_a1_pt != 0U) ? 1U : 0U, (unsigned)active_subs);\n\treturn rt->published;')
assert 'return rt->published;' in s
save(n,s)

