from pathlib import Path as P
import difflib,shutil
base=P('../dada-port97')
prev=P('../dada-port97a')
P('orig').mkdir(exist_ok=True)
def start(name,r=base):
 global f,s,o
 f=name
 shutil.copyfile(r/f,P('orig')/f)
 s=o=(r/f).read_text()
def sub(a,b):
 global s
 assert s.count(a)==1,(a,s.count(a))
 s=s.replace(a,b)
def end():
 P(f).write_text(s)
 P(f+'.patch').write_text(''.join(difflib.unified_diff(o.splitlines(True),s.splitlines(True),'a/'+f,'b/'+f)))
start('hakios_dada_touch.c')
sub('''			gpio_set(PIN_MOSI, out >> bit & 1);''','''			/* A read clocks out all ones. TLMM retains the level between
			 * edges. Keep every ordering read and both half-cycle waits. */
			if (tx || (i == 0 && bit == 7)) {
				gpio_set(PIN_MOSI, out >> bit & 1);
			}''')
end()
start('redwood_adsp.c')
sub('''		for (unsigned c = 0; c < HAKIOS_RPMH_CLIENTS; c++) {
			x += r->x[c];''','''		/* ACV is a set of flags, not an additive throughput request.
		 * Two independent ON votes must not turn bit 0 into bit 1. */
		bool flags_only = strcmp(name, "ACV") == 0;
		for (unsigned c = 0; c < HAKIOS_RPMH_CLIENTS; c++) {
			if (flags_only) {
				x |= r->x[c];
				y |= r->y[c];
				continue;
			}
			x += r->x[c];''')
end()
start('hakios_nx789j_modem.c',prev)
sub('#define MPSS_PROXY_ALL                  (MPSS_PROXY_CX','#define MPSS_PROXY_ACV                  (1U << 5)\n#define MPSS_PROXY_ALL                  (MPSS_PROXY_ACV | MPSS_PROXY_CX')
sub('''	uint32_t acv_on = (1U << 30) | (1U << 29) | (1U << 14) | 1U;
	/* Re-assert ACV on every boot (dgpu bus level 0 can overwrite shared ACV OFF) */
	bool acv_ok = hakios_rpmh_write("ACV", acv_on);''','''	/* Keep the APPS path independent of panel idle and release it with MPSS. */
	bool acv_ok = hakios_rpmh_bcm_request(HAKIOS_RPMH_CLIENT_MODEM, "ACV", 1U, 1U, false);
	if (acv_ok) held |= MPSS_PROXY_ACV;''')
sub('''			uint32_t acv_on = (1U << 30) | (1U << 29) | (1U << 14) | 1U;
			(void)hakios_rpmh_write("ACV", acv_on);''','''			if (!(ctx->proxy_tr.held_mask & MPSS_PROXY_ACV)) {
				say("D97b ACV unavailable before authentication\\n");
				goto attempt_teardown;
			}''')
sub('	mpss_proxy_apply_drop_result(held_mask, req, ok_bits, &dropped, &failed);','''	if ((req & MPSS_PROXY_ACV) != 0U &&
	    hakios_rpmh_bcm_request(HAKIOS_RPMH_CLIENT_MODEM, "ACV", 0U, 0U, false)) {
		ok_bits |= MPSS_PROXY_ACV;
	}
	mpss_proxy_apply_drop_result(held_mask, req, ok_bits, &dropped, &failed);''')
sub('bool                     dpm_open_sent;', '''bool                     dpm_open_sent;
	uint16_t                 dpm_open_txn;''')
sub('ctx->dpm_open_sent = true;', '''ctx->dpm_open_txn = rc == 0 ? txn : 0;
	ctx->dpm_open_sent = true;''')
sub('static void\nmpss_m4_dpm_handle_rx(','''static bool
d97b_dpm_match(const struct mpss_m1_ctx *ctx, uint32_t src, uint32_t port,
    uint32_t dst, uint16_t txn, uint8_t flags, uint16_t msg, uint32_t len, uint32_t size)
{
	return dst == QRTR_NODE_APPS && src == 0U && port != 0U &&
	    ctx->dpm_found && ctx->dpm_open_sent && !ctx->dpm_opened &&
	    src == ctx->dpm_node && port == ctx->dpm_port &&
	    flags == QMI_FLAG_RESP && msg == QMI_DPM_OPEN_PORT &&
	    txn != 0U && txn == ctx->dpm_open_txn && size >= 7U && len == size - 7U;
}

static void
mpss_m4_dpm_handle_rx(''')
sub('''			mpss_m4_dpm_handle_rx(ctx, flags, msg_id, tlvs, tlv_len);''','''			if (d97b_dpm_match(ctx, h.src_node, h.src_port, h.dst_node, txn, flags, msg_id, tlv_len, h.size)) {
				mpss_m4_dpm_handle_rx(ctx, flags, msg_id, tlvs, tlv_len);
			}''')
i=s.index('\nmpss_m4_dpm_parse_open_rsp(')
j=s.index('\n}',i)
old=s[i:j]
sub(old,old.replace('if (t == 0x02U && l == 4U) {','if (t == 0x02U) {\n\t\t\tif (saw_res || l != 4U) return false;').replace('res == 0U ||','(res == 0U && err == 0U) ||'))
sub('''			ctx->dpm_found = true;
			ctx->dpm_node = node;''','''			ctx->dpm_found = true;
			ctx->dpm_open_sent = false;
			ctx->dpm_open_txn = 0U;
			ctx->dpm_node = node;''')
sub('''			ctx->dpm_found = false;
			ctx->dpm_open_sent = false;''','''			ctx->dpm_found = false;
			ctx->dpm_open_txn = 0U;
			ctx->dpm_open_sent = false;''')
sub('''			q->hello_sent = false;
			ctx->d96i.pending = 0;''','''			q->hello_sent = false;
			ctx->dpm_open_txn = 0U;
			ctx->dpm_open_sent = false;
			ctx->d96i.pending = 0;''')
sub('/* Late responses during teardown cannot start a new session. */','''/* Late responses during teardown cannot start a new session. */
			ctx->dpm_open_txn = 0U;
			ctx->dpm_open_sent = false;''')
sub('''			ctx->dpm_opened = true;
			ctx->dpm_open_sent = false;''','''			ctx->dpm_opened = true;
			ctx->dpm_open_sent = false;
			ctx->dpm_open_txn = 0U;
			say("D97b DPM matched open response\\n");''')
sub('''		uint32_t diag_last = ~0U, diag_count = 0U;''','''		uint32_t diag_last = ~0U, diag_count = 0U;
		uint32_t polls97 = 0U, first97 = ~0U;''')
sub('''			int slave = snap ? -1 : smp2p_find_entry(&in_w, "slave-kernel");''','''			++polls97;
			if (smp2p_in_off && first97 == ~0U) first97 = (uint32_t)elapsed;
			int slave = snap ? -1 : smp2p_find_entry(&in_w, "slave-kernel");''')
sub('''		d96h_directory((const volatile uint8_t *)smem_va, smem_sz, ready_ms < 0 ? "timeout" : "ready");''','''		say("D97b handshake polls=%u first_item_ms=%d ready_ms=%d mask=0x%x\\n",
		    polls97, (int32_t)first97, ready_ms, ctx->proxy_tr.held_mask);
		d96h_directory((const volatile uint8_t *)smem_va, smem_sz, ready_ms < 0 ? "timeout" : "ready");''')
end()
b=(prev/'build97a.py').read_text().replace('dada-port97a','dada-port97b').replace('radio97a','radio97b').replace('dada-port97/','dada-port97a/').replace('radio97.', 'radio97a.').replace("relinked/radio97'","relinked/radio97a'").replace('f02d7ec8b1e2c289437f8a9997c11d03c24135f49df0f2877be7370804e48172','104d70aa857e4943d287f7e19108652aee6222b6676248fc7e5ce20d7a7d30cc').replace('==2\nassert link','==3\nassert link').replace('1144 unchanged','1143 unchanged')
P('build97b.py').write_text(b)

