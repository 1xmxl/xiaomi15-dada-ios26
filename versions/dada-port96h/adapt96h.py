from pathlib import Path as P
import re,json,shutil
g=P('../dada-port96g')
P('orig').mkdir(exist_ok=True)
name='hakios_nx789j_modem.c'
shutil.copyfile(g/name,P('orig')/name)
for f in ['test.py','test_rx.py','test_guard.c','HakiosBaseband.cpp','hakios_dada_wifi.c']:shutil.copyfile(g/f,f)
s=(g/name).read_text()
def one(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
one('MPSS_L1_BB_DEFAULT_DELAY_S     8U','MPSS_L1_BB_DEFAULT_DELAY_S     50U')
one('mpss_m1_vote_proxy(void)','mpss_m1_vote_proxy(bool dada_cold)')
one('\tif (hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_MODEM, "cx.lvl", HAKIOS_RPMPD_LEVEL_TURBO)) {','''	/* Initial dada boot only. Match the known board MC0/SH0 requests
	 * through the MODEM slot so handover and error teardown can drop them. */
	if (dada_cold) {
		mc_bw = MPSS_PROXY_BW_FALLBACK_VOTE;
		sh_bw = MPSS_PROXY_BW_FALLBACK_VOTE;
	}
	if (hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_MODEM, "cx.lvl", HAKIOS_RPMPD_LEVEL_TURBO)) {''')
a=s.index('\t/* Vote shared RF/clock rails once')
b=s.index('\t/* ---- Bounded SSR boot',a)
rails=s[a:b]
s=s[:a]+s[b:]
a=s.index('\t\t/* Vote MPSS\'s own per-client RPMh')
b=s.index('\t\t/* Stock qcom_q6v5_pas.ko',a)
c=s.index('\t\t/* Prepare SMP2P out(428)',b)
votes=s[a:b].split('\t\taop_on =')[0].replace('mpss_m1_vote_proxy();','mpss_m1_vote_proxy(attempt == 0U && !ipa_en);')
rails=rails.replace('''			{
				say("mpss-m1:   shared''','''			say("mpss-m1:   shared''').replace('''			}
		}
		rails_voted = true;''','''			if (ok_rails != sizeof(rf_rails) / sizeof(rf_rails[0])) goto attempt_teardown;
		}
		rails_voted = true;''')
assert 'goto attempt_teardown;' in rails
s=s[:a]+s[b:c]+votes+''.join('\t'+l if l.strip() else l for l in rails.splitlines(True))+s[s.index('\t\taop_on =',a):b]+s[c:]
one('static void\nmpss_smp2p_handle_ack(',r'''/* Metadata only. Never consume IPCC_RECEIVED or log SMEM payloads. */
static void
d96h_directory(const volatile uint8_t *base, uint32_t bytes, const char *phase)
{
	uint32_t cl = 0, size = 0, free_b = 0;
	uint32_t p = smem_find_partition_ro(base, bytes, SMEM_HOST_APPS, SMEM_HOST_MPSS, &cl, &size);
	unsigned count = smem_scan_items_ro(base, bytes, p, cl, NULL, 0U, &free_b);
	static const uint32_t ids[] = { ITEM_SMP2P_MPSS_OUT, ITEM_SMP2P_MPSS_IN, ITEM_MPSS_CRASH,
	    ITEM_GLINK_DESC, ITEM_GLINK_TX, ITEM_GLINK_RX };
	uint32_t mask = 0U;
	for (unsigned i = 0U; i < sizeof(ids) / sizeof(ids[0]); i++) {
		if (mpss_smem_find_item(base, bytes, ids[i], NULL)) mask |= 1U << i;
	}
	say("D96h directory %s size=%u count=%u free=%u mask=0x%x\n", phase, size, count, free_b, mask);
}

static void
mpss_smp2p_handle_ack(''')
one('\t\t/* Wait for SMP2P READY (ignoring stale bits', '''		d96h_directory((const volatile uint8_t *)smem_va, smem_sz, "post-auth");
		/* Wait for SMP2P READY (ignoring stale bits''')
one('\t\t/* IPA BEFORE_POWERUP (strictly gated on bb_ipa=1):' if False else '\t\t * IPA BEFORE_POWERUP (strictly gated on bb_ipa=1):','\t\t * IPA BEFORE_POWERUP (strictly gated on bb_ipa=1):')
one('\t\t/*\n\t\t * IPA BEFORE_POWERUP','\t\td96h_directory((const volatile uint8_t *)smem_va, smem_sz, "pre-auth");\n\t\t/*\n\t\t * IPA BEFORE_POWERUP')
one('\t\tif (ready_ms < 0) {\n\t\t\tmpss_read_crash_reason', '''		d96h_directory((const volatile uint8_t *)smem_va, smem_sz, ready_ms < 0 ? "timeout" : "ready");
		if (ready_ms < 0) {
			mpss_read_crash_reason''')
P(name).write_text(s,newline='\n')
build=(g/'build96g.py').read_text().replace('96g','96h').replace('radio96f','radio96g').replace('../dada-port96f/radio','../dada-port96g/radio').replace('306526989bc3586f011a2305b1cb03e8f362b71cd55cae856ab49d171b880843',json.loads((g/'verified96g.json').read_bytes())['kernel'])
P('build96h.py').write_text(build,newline='\n')
s=(g/'pack96g.py').read_text().replace('96g','96h').replace('D96h','D96g').replace("assert b\"D96g handshake\"","assert b'D96h directory' in k and b\"D96g handshake\"")
P('pack96h.py').write_text(s)
s=(g/'check96g.py').read_text().replace('96g','96h').replace('96f','96g').replace("current-session-g","current-session-h").replace('current-session-f','current-session-g').replace("cmd=before.replace('bb_ipa=1','bb_ipa=0')","cmd=before").replace('assert meta[\'radio_enabled\']','assert "PASS board" in P("board.log").read_text()\n assert meta[\'radio_enabled\']')
P('check96h.py').write_text('\n'.join(l for l in s.splitlines() if not l.startswith(' s=s.replace(" call(adb'))+'\n')
s=(g/'collect96g.py').read_text().replace('96g','96h').replace('session-g','session-h').replace('monotonic()+165','monotonic()+225')
P('collect96h.py').write_text(s)

