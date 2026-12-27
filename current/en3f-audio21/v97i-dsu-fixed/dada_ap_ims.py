"""CommCenter-owned WDS and Skywalk PDP interfaces for the Dada 23G90 build."""

from dada_native_ims import replace_ims_preference

WDS_HEADERS = ('dada_ap_wds.h', 'dada_ap_bridge.h', 'dada_ap_format.h')
EN1_MUX = 4  # Last hardware endpoint, reserved only when building with --cell-en1.
MARKERS = (b'D101 pdp_ip', b'D101 WDS start', b'D101 QOS', b'D101 BSP', b'D104 NAS usage',
           b'D108 WDS sub', b'D108 WDS runtime', b'D108 DAD', b'D108 WDA verify',
           b'D108 QRTR resume queue full', b'D109 RA mux=', b'D111 NAS call state=',
           b'D111 NAS MMTEL sub=', b'D113 WDS voice req', b'D113 WDS voice rsp',
           b'D114 NAS depth=', b'D117 IMS media', b'D119 AP voice')
PREFERENCE_MARKER = b'D107 NAS pref'


def pass_ims_preference(source, replace):
    # The MPSS preference is per subscription and RAT. Preserve failed probes
    # and the original service bitmap, including SMS-only and voice withdrawal.
    source = replace_ims_preference(source, replace)
    anchor = '\t\t\tqmux_nas_cache_sys_mode(pool, sdu_flags, sdu_msg, sdu_tlvs, sdu_tlen);'
    return replace(source, anchor, r'''
#ifdef KERNEL
			bool query = sdu_msg == QMUX_NAS_MSG_GET_IMSP && sdu_flags == HAKIOS_BB_QMI_FLAG_RESP;
			bool update = sdu_msg == QMUX_NAS_MSG_IMSP_IND && sdu_flags == HAKIOS_BB_QMI_FLAG_IND;
			if (query || update) {
				uint16_t size = 0;
				const uint8_t *pref = qmi_tlv_find(sdu_tlvs, sdu_tlen, query ? 0x10U : 0x01U, &size);
				bool valid = pref != NULL && size == 9U;
				int error = 0;
				if (query) {
					const uint8_t *result = qmi_tlv_find(sdu_tlvs, sdu_tlen, 0x02U, &size);
					error = result && size == 4U ? bb_rd16(result + 2U) : -1;
					valid = valid && error == 0 && bb_rd16(result) == 0U;
				}
				char line[112];
				snprintf(line, sizeof(line), "D107 NAS pref sub=%u msg=%x err=%d valid=%u rat=%u voice_sms=%u\n",
				    nas_sub, sdu_msg, error, valid, valid ? pref[0] : 0U, valid ? pref[1] & 3U : 0U);
				loader_log_line(line);
			}
#endif''')


def apply_resume_queue(source, replace):
    # Like annibale_qrtr.c, defer flow-control replies on GLINK EAGAIN.
    # The MPSS worker is the only writer, including during SSR teardown.
    anchor = 'struct mpss_m1_ctx {\n'
    source = replace(source, anchor, '''struct dada_resume {
	uint32_t local_node, local_port, peer_node, peer_port;
};
#define DADA_RESUME_CAP 64U

''' + anchor + '''	struct dada_resume deferred[DADA_RESUME_CAP];
	uint32_t deferred_count;
''')
    anchor = 'static void\nmpss_m1_qrtr_handle('
    source = replace(source, anchor, r'''static bool
dada_send_resume(struct mpss_m1_ctx *ctx, const struct dada_resume *r)
{
	struct mpss_qrtr_ctrl res = { .cmd = QRTR_PKT_RESUME_TX, .w = { r->local_node, r->local_port, 0U, 0U } };
	int rc = qrtr_send_try(ctx, QRTR_PKT_RESUME_TX, r->local_port, r->peer_node, r->peer_port,
	    &res, (uint32_t)sizeof(res));
	return rc != EAGAIN && rc != -EAGAIN;
}

static void
dada_flush_resumes(struct mpss_m1_ctx *ctx)
{
	uint32_t sent = 0U;
	while (sent < ctx->deferred_count && dada_send_resume(ctx, &ctx->deferred[sent])) ++sent;
	if (sent) {
		ctx->deferred_count -= sent;
		memmove(ctx->deferred, &ctx->deferred[sent], ctx->deferred_count * sizeof(ctx->deferred[0]));
	}
}

static void
dada_ack_qrtr(struct mpss_m1_ctx *ctx, const struct mpss_qrtr_hdr *h)
{
	uint32_t node = h->dst_node == QRTR_NODE_BCAST ? QRTR_NODE_APPS : h->dst_node;
	struct dada_resume item = {node, h->dst_port, h->src_node, h->src_port};
	if (ctx->deferred_count == 0U && dada_send_resume(ctx, &item)) return;
	for (uint32_t i = 0U; i < ctx->deferred_count; ++i) {
		if (memcmp(&ctx->deferred[i], &item, sizeof(item)) == 0) return;
	}
	if (ctx->deferred_count == DADA_RESUME_CAP) dada_flush_resumes(ctx);
	if (ctx->deferred_count < DADA_RESUME_CAP) {
		ctx->deferred[ctx->deferred_count++] = item;
	} else {
		say("D108 QRTR resume queue full\n");
	}
}

''' + anchor)
    start = source.index('\tif (h.confirm != 0U)', source.index(anchor))
    end = source.index('\n\t}', start) + len('\n\t}')
    source = replace(source, source[start:end], '\tif (h.confirm != 0U) dada_ack_qrtr(ctx, &h);')
    anchor = '\t\t\t\t\thakios_bb_bridge_poll();'
    source = replace(source, anchor, '\t\t\t\t\tdada_flush_resumes(ctx);\n' + anchor)
    anchor = '\t\tuint32_t bnode = h.src_node;'
    source = replace(source, anchor, anchor + '''
		uint32_t kept = 0U;
		for (uint32_t i = 0; i < ctx->deferred_count; ++i) {
			if (ctx->deferred[i].peer_node != bnode) ctx->deferred[kept++] = ctx->deferred[i];
		}
		ctx->deferred_count = kept;''')
    anchor = '\t\tctx->usage_peer = 0;'
    return replace(source, anchor, '\t\tctx->deferred_count = 0U;\n' + anchor)


def apply_format(source, replace, *, reserve_en1):
    anchor = 'struct mpss_m1_ctx {\n'
    source = replace(source, anchor, '''#include "dada_ap_bridge.h"
struct dada_format {
	enum { DADA_FORMAT_GET, DADA_FORMAT_SET, DADA_FORMAT_VERIFY, DADA_FORMAT_READY } phase;
	bool pending;
	uint32_t node, port;
	uint64_t deadline;
};

''' + anchor + '''	struct dada_format        ap_format;
	uint16_t                 ap_wda_txn;
''')
    anchor = 'static void\nmpss_m4_dpm_step('
    source = replace(source, anchor, '#include "dada_ap_format.h"\n\n' + anchor)
    anchor = '\t\tif (h.dst_port == DADA_NAS_USAGE_PORT) {'
    source = replace(source, anchor, '''		if (h.dst_port == DADA_WDA_PORT) {
			if (h.dst_node == QRTR_NODE_APPS && flags == QMI_FLAG_RESP && tlv_len == h.size - 7U) {
				dada_wda_receive(ctx, h.src_node, h.src_port, txn, msg_id, tlvs, tlv_len, now_ms());
			}
			return;
		}
''' + anchor)
    anchor = '\t\t\t\tmpss_m4_dpm_step(ctx, now);'
    source = replace(source, anchor, anchor + '\n\t\t\t\tdada_wda_step(ctx, now);')
    anchor = '\t\tctx->usage_peer = 0;'
    source = replace(source, anchor, '\t\tdada_wda_reset(ctx);\n' + anchor)
    anchor = '\t\t\thakios_ipa_set_ipv6_dad_cb(NULL, NULL);'
    source = replace(source, anchor, '\t\t\tdada_wda_reset(ctx);\n' + anchor)
    if not reserve_en1:
        return source
    # The AP receives a head start on the default PDN. The fallback is on
    # its own mux, but two default profiles can still contend in the modem.
    source = replace(source, '\tuint16_t                 ap_wda_txn;',
                     '\tuint16_t                 ap_wda_txn;\n\tuint64_t                 en1_after;')
    anchor = '\t\tctx->usage_peer = 0;'
    source = replace(source, anchor, '\t\tctx->en1_after = 0;\n' + anchor)
    anchor = '\t\tif (mpss_cell_auto_enabled() && mpss_cell_auto_ready(ctx)) {'
    source = replace(source, anchor, r'''		if (ctx->bb_bridge_active) {
			uint32_t active = __atomic_load_n(&mpss_ipa_pdp_want_v4, __ATOMIC_ACQUIRE) |
			    __atomic_load_n(&mpss_ipa_pdp_want_v6, __ATOMIC_ACQUIRE);
			if (ctx->ap_format.phase != DADA_FORMAT_READY || !mpss_cell_auto_ready(ctx) || (active & 1U)) {
				ctx->en1_after = 0;
				return;
			}
			if (!ctx->en1_after) ctx->en1_after = now + 15000U;
			if (now < ctx->en1_after) return;
		}
''' + anchor)
    anchor = '\tif (ctx->smoke.state == MPSS_SMOKE_WAIT_NET) {'
    source = replace(source, anchor, anchor + r'''
		if (ctx->bb_bridge_active && ctx->ap_format.phase == DADA_FORMAT_READY &&
		    ctx->last_wda_qmap_ver && mpss_cell_auto_ready(ctx)) {
			mpss_m4_smoke_proceed_wds_bind(ctx, ctx->last_wda_qmap_ver, now);
			return;
		}''')
    # Validate source and transaction for the fallback too.
    for service in ('wda', 'wds'):
        anchor = f'if (!ctx->dada_cellular ||\n\t\t\t    (ctx->{service}_found'
        source = replace(source, anchor, f'if ((ctx->{service}_found')
    return source


def apply_modem(source, replace, *, reserve_en1=False):
    # A distinct NAS port keeps the private transaction out of the pooled
    # CommCenter clients. The resident MPSS worker owns the request state.
    anchor = '\tbool                     ims_quiesce_en;'
    source = replace(source, anchor, r'''	uint32_t                 usage_peer;
	uint16_t                 usage_txn;
	bool                     usage_sent;
	bool                     usage_pending;
	uint64_t                 usage_deadline;
''' + anchor)
    anchor = 'static void\nmpss_m1_qrtr_handle('
    source = replace(source, anchor, r'''#define DADA_NAS_USAGE_PORT 0x4032U
extern bool hakios_bb_qmux_radio_ready_read(uint32_t *, uint32_t *, int32_t *);

static void
dada_usage_step(struct mpss_m1_ctx *ctx, uint64_t now)
{
	if (!ctx->bb_bridge_active || !ctx->gl.open || ctx->gl.broken) return;
	uint32_t reg = 0, srv = 0;
	int32_t op = -1;
	hakios_bb_qmux_radio_ready_read(&reg, &srv, &op);
	uint32_t peer = ctx->m2.nas.found && ctx->m2.nas.node == 0 ? ctx->m2.nas.port : 0;
	if (ctx->usage_peer != peer || reg != 1U || srv != 2U || op != 0) {
		ctx->usage_peer = peer;
		ctx->usage_sent = false;
		ctx->usage_pending = false;
		ctx->usage_deadline = 0;
	}
	if (!peer || reg != 1U || srv != 2U || op != 0 || now < ctx->usage_deadline) return;
	if (ctx->usage_pending) {
		say("D104 NAS usage timeout txn=%u\n", ctx->usage_txn);
		ctx->usage_pending = false;
	}
	if (ctx->usage_sent) return;
	/* 0x17 duration=power cycle, 0x21 usage=data centric. No RAT mask. */
	uint8_t packet[18] = { [7] = 0x17, 1, 0, 0, 0x21, 4, 0, 2, 0, 0, 0 };
	if (++ctx->usage_txn == 0) ++ctx->usage_txn;
	int rc = m1_send_qmi(m1_cb_qmi_tx, ctx, DADA_NAS_USAGE_PORT, 0, peer, QMI_FLAG_REQ,
	    ctx->usage_txn, 0x33U, packet, sizeof(packet));
	ctx->usage_sent = rc != EAGAIN;
	ctx->usage_pending = rc == 0;
	ctx->usage_deadline = now + 5000U;
	say("D104 NAS usage tx txn=%u rc=%d\n", ctx->usage_txn, rc);
}

''' + anchor)
    anchor = '\t\tif (h.dst_port >= D96I_BASE && h.dst_port < D96I_BASE + 3U)'
    source = replace(source, anchor, r'''		if (h.dst_port == DADA_NAS_USAGE_PORT) {
			if (ctx->usage_pending && h.dst_node == QRTR_NODE_APPS && h.src_node == 0U &&
			    h.src_port == ctx->usage_peer && flags == QMI_FLAG_RESP && msg_id == 0x33U &&
			    txn == ctx->usage_txn && tlv_len == h.size - 7U) {
				uint16_t result = 1, error = 0;
				bool ok = m2_validate_tlv_stream(tlvs, tlv_len, true, &result, &error);
				ctx->usage_pending = false;
				say("D104 NAS usage rx txn=%u ok=%u err=%u\n", txn, ok, error);
			}
			return;
		}
''' + anchor)
    anchor = '\t\tmpss_ims_quiesce_reset(&ctx->ims);'
    source = replace(source, anchor, '\t\tctx->usage_peer = 0;\n' + anchor)
    anchor = '\t\t\t\t/* M3 virtual baseband readiness handshake:'
    source = replace(source, anchor, '\t\t\t\tdada_usage_step(ctx, now);\n' + anchor)
    source = apply_resume_queue(source, replace)
    return apply_format(source, replace, reserve_en1=reserve_en1)


def apply_ipa(source, replace):
    # PKR110 reserves eight TX slots for the entire call, even during silence.
    # Keep Dada's existing watermark and fast RX path for other IMS traffic.
    anchor = 'static inline bool\nipa_volte_pdp1_active_now(uint64_t now)\n{'
    source = replace(source, anchor, r'''extern void loader_log_line(const char *line);
static bool dada_voice_active;
static uint32_t dada_rtp_tx, dada_rtp_rx, dada_sig_tx, dada_sig_rx;
static uint64_t dada_rtp_last_ms;
static uint64_t dada_voice_last_rx_ms;

void dada_ipa_voice_active(bool active);
void
dada_ipa_voice_active(bool active)
{
	if (active == __atomic_load_n(&dada_voice_active, __ATOMIC_ACQUIRE)) return;
	if (active) {
		__atomic_store_n(&dada_rtp_rx, 0, __ATOMIC_RELAXED);
		__atomic_store_n(&dada_rtp_tx, 0, __ATOMIC_RELAXED);
		__atomic_store_n(&dada_sig_rx, 0, __ATOMIC_RELAXED);
		__atomic_store_n(&dada_voice_last_rx_ms, 0ULL, __ATOMIC_RELAXED);
		__atomic_store_n(&dada_sig_tx, 0, __ATOMIC_RELAXED);
		__atomic_store_n(&g_ipa.gsi_irq_coalesce_until_ms, 0ULL, __ATOMIC_RELEASE);
	}
	__atomic_store_n(&dada_voice_active, active, __ATOMIC_RELEASE);
	uint64_t now = ipa_now_ms();
	uint64_t last_rx = __atomic_load_n(&dada_voice_last_rx_ms, __ATOMIC_ACQUIRE);
	char line[176];
	snprintf(line, sizeof(line), "D117 IMS media active=%u rtp_tx=%u rtp_rx=%u sig_tx=%u sig_rx=%u rx_idle_ms=%lld\n",
	    (unsigned)active, __atomic_load_n(&dada_rtp_tx, __ATOMIC_RELAXED),
	    __atomic_load_n(&dada_rtp_rx, __ATOMIC_RELAXED), __atomic_load_n(&dada_sig_tx, __ATOMIC_RELAXED),
	    __atomic_load_n(&dada_sig_rx, __ATOMIC_RELAXED),
	    last_rx && now >= last_rx ? (long long)(now - last_rx) : -1LL);
	loader_log_line(line);
}

static void dada_ipa_voice_packet(bool tx, bool rtp);
static bool dada_ipa_is_rtp(const uint8_t *pkt, size_t len);

''' + anchor + r'''
	if (__atomic_load_n(&dada_voice_active, __ATOMIC_ACQUIRE)) return true;
	uint64_t media = __atomic_load_n(&dada_rtp_last_ms, __ATOMIC_ACQUIRE);
	if (media && now >= media && now - media < 3000ULL) return true;''')
    # Only count complete version-2 RTP/SRTP headers. Never record addresses,
    # ports or media. Keep the existing IPv6 extension and fragment handling.
    source = replace(source, 'if (udp_pay_len >= 12u) {',
                     '''if (udp_pay_len >= 12u && (pkt[udp_pay_off] & 0xc0u) == 0x80u &&
		    12u + 4u * (pkt[udp_pay_off] & 15u) <= udp_pay_len &&
		    rd_be16(pkt + l4_off + 4u) == udp_pay_len + 8u &&
		    (pkt[udp_pay_off + 1u] < 192u || pkt[udp_pay_off + 1u] > 223u)) {''')
    anchor = 'static inline __attribute__((unused)) bool\nipa_pdp1_is_ims_signaling('
    source = replace(source, anchor, '''static bool
dada_ipa_is_rtp(const uint8_t *pkt, size_t len)
{
	return ipa_pdp1_classify_pkt(pkt, len) == IPA_PDP1_PKT_RTP_MEDIA;
}

static void
dada_ipa_voice_packet(bool tx, bool rtp)
{
	uint64_t now = rtp ? ipa_now_ms() : 0ULL;
	if (rtp) __atomic_store_n(&dada_rtp_last_ms, now, __ATOMIC_RELEASE);
	if (!__atomic_load_n(&dada_voice_active, __ATOMIC_ACQUIRE)) return;
	if (rtp && !tx) __atomic_store_n(&dada_voice_last_rx_ms, now, __ATOMIC_RELEASE);
	uint32_t *count = tx ? &dada_sig_tx : &dada_sig_rx;
	if (rtp) count = tx ? &dada_rtp_tx : &dada_rtp_rx;
	__atomic_fetch_add(count, 1u, __ATOMIC_RELAXED);
}

''' + anchor)
    anchor = '\t\tenum ipa_pdp1_pkt_kind kind = ipa_pdp1_classify_pkt(pkt, len);'
    source = replace(source, anchor, anchor + '\n\t\tdada_ipa_voice_packet(false, kind == IPA_PDP1_PKT_RTP_MEDIA);')
    for size, packet in [('length', 'dst + hdr_len'), ('len', 'pkt')]:
        anchor = f'\tg_ipa.stats.pdp_tx_bytes[mux_id - 1u] += (uint32_t){size};'
        source = replace(source, anchor, anchor +
                         f'\n\tif (mux_id == 2u) dada_ipa_voice_packet(true, dada_ipa_is_rtp({packet}, {size}));')
    anchor = '\tif (mux_id == 2u && !any_up) {'
    source = replace(source, anchor, anchor + '''
		dada_ipa_voice_active(false);
		__atomic_store_n(&dada_rtp_last_ms, 0ULL, __ATOMIC_RELEASE);''')
    source = replace(source, '#include <net/if_private.h>',
                     '#include <net/if_private.h>\n#include <net/if_var_private.h>')
    # Skywalk compat RX drops an mbuf with a null pkt_hdr. A cellular
    # frame has zero L2 bytes, so the frame and IP headers start together.
    anchor = '\tmbuf_pkthdr_setrcvif(m, ifp);'
    source = replace(source, anchor, anchor + '\n\tmbuf_pkthdr_setheader(m, mbuf_data(m));')
    # Observe router advertisements before handing off the batch. ifnet_input
    # takes ownership even on failure, so only use the count after the call.
    anchor = '\t\tfor (mbuf_t m = head; m != NULL; m = mbuf_nextpkt(m)) {\n\t\t\tbpf_tap_in(ifp, DLT_RAW, m, NULL, 0);'
    source = replace(source, anchor, '\t\tuint32_t ra_count = 0;\n' + anchor + r'''
			if (mbuf_len(m) >= 56U) {
				const uint8_t *ip = (const uint8_t *)mbuf_data(m);
				if ((ip[0] >> 4) == 6U && ip[6] == 58U && ip[7] == 255U &&
				    ip[40] == 134U && ip[41] == 0U) ++ra_count;
			}''')
    anchor = '\t\t(void)ifnet_input_extended(ifp, head, tail, &st);'
    source = replace(source, anchor, r'''		errno_t rx_error = ifnet_input_extended(ifp, head, tail, &st);
		if (ra_count != 0U) {
			static uint32_t reports[HAKIOS_IPA_PDP_MAX];
			uint32_t seq = __atomic_add_fetch(&reports[i], 1U, __ATOMIC_RELAXED);
			if (seq <= 8U || (seq & 31U) == 0U) {
				char line[96];
				snprintf(line, sizeof(line), "D109 RA mux=%u n=%u batch=%u ifnet_err=%d\n",
				    i + 1U, seq, ra_count, rx_error);
				loader_log_line(line);
			}
		}''')
    # DAD must follow successful TX. Keep the mbuf until the lock has been
    # released, so neither a copied target nor the callback can outlive it.
    begin = source.index('\t\t\tif (length >= 64u && __atomic_load_n(&g_ipa_ipv6_dad_cb')
    end = source.index('\t\t\tif (!log_pdp1_tx', begin)
    source = replace(source, source[begin:end], '')
    anchor = '\t\tsize_t blens[IPA_UL_BATCH_MAX_PKTS];'
    source = replace(source, anchor, anchor + '\n\t\tbool sent[IPA_UL_BATCH_MAX_PKTS];')
    anchor = '\t\t\tint rc = ipa_pdp_send_mbuf_locked(pdp->mux_id, batch[i], blens[i], has_more);'
    source = replace(source, anchor, anchor + '\n\t\t\tsent[i] = rc == 0;')
    anchor = '\t\t\tmbuf_freem(batch[i]);'
    source = replace(source, anchor, '''			if (sent[i] && blens[i] >= 64u && __atomic_load_n(&pdp->v6_up, __ATOMIC_ACQUIRE)) {
				uint8_t header[64];
				if (mbuf_copydata(batch[i], 0, sizeof(header), header) == 0) {
					(void)ipa_notify_ipv6_dad_sent(pdp->mux_id, header, blens[i]);
				}
			}
''' + anchor)
    source = replace(source, 'ipa_try_intercept_ipv6_dad(uint8_t mux_id,',
                     'ipa_notify_ipv6_dad_sent(uint8_t mux_id,')
    source = replace(source, '''	if (ipa_try_intercept_ipv6_dad(mux_id, pkt, len)) {
		return 0;
	}
''', '')
    anchor = '\t\tif (mux_id == 2u && !ipa_pdp1_pkt_is_icmpv6(pkt, len)) {'
    source = replace(source, anchor, '\t\t(void)ipa_notify_ipv6_dad_sent(mux_id, pkt, len);\n' + anchor)
    # Darwin puts the link scope in the second word of link-local multicast
    # addresses in kernel buffers. Compare ff02::1:ffXX:XXXX without that word.
    source = replace(source, 'memcmp(pkt + 24u, k_sol_mcast_prefix, sizeof(k_sol_mcast_prefix)) != 0 ||',
                     '''memcmp(pkt + 24u, k_sol_mcast_prefix, 2u) != 0 ||
	    memcmp(pkt + 28u, k_sol_mcast_prefix + 4u, sizeof(k_sol_mcast_prefix) - 4u) != 0 ||''')
    attach = 'static void\nipa_pdp_attach_all_ifnets(void)'
    source = replace(source, attach, r'''/* A compat netif requires TXSTART. Keep the existing QMAP batch ownership,
 * DAD completion and backpressure handling in ipa_pdp_output. */
static void
ipa_pdp_start(ifnet_t ifp)
{
	mbuf_t packets = NULL;
	while (ifnet_dequeue_multi(ifp, IPA_UL_BATCH_MAX_PKTS, &packets, NULL, NULL, NULL) == 0 &&
	    packets != NULL) {
		(void)ipa_pdp_output(ifp, packets);
		packets = NULL;
	}
}

extern void loader_log_line(const char *line);

''' + attach)
    source = replace(source, 'init.flags = IFNET_INIT_LEGACY | IFNET_INIT_NX_NOAUTO;',
                     'init.flags = 0;')
    source = replace(source, 'init.output = ipa_pdp_output;',
                     'init.start = ipa_pdp_start;\n'
                     '\t\tinit.output_sched_model = IFNET_SCHED_MODEL_NORMAL;\n'
                     '\t\tinit.sndq_maxlen = 256;')
    source = replace(source, 'IFF_POINTOPOINT | IFF_MULTICAST | IFF_NOARP',
                     'IFF_POINTOPOINT | IFF_MULTICAST | IFF_SIMPLEX')
    return replace(source, '\t\tg_ipa.pdp[i].ifp = ifp;', r'''		g_ipa.pdp[i].ifp = ifp;
		char line[96];
		snprintf(line, sizeof(line), "D101 pdp_ip%u txstart=%u skywalk=%u\n", i,
		    !!(ifnet_eflags(ifp) & IFEF_TXSTART), ifp->if_na != NULL);
		loader_log_line(line);''')


def apply_call_status(source, replace):
    # SM8750 acknowledges CallStateNotification before its native MMTEL
    # indication. An OK response is not a reason to manufacture a second
    # indication. Keep the existing fallback for a locally emulated reply.
    source = replace(source,
                     'if (ent.a1_is_start != 0U && pool->native_00e4_seen == 0U &&',
                     'if (synth_ok && ent.a1_is_start != 0U && pool->native_00e4_seen == 0U &&')
    anchor = '/* ---- Main host -> modem QMUX ingress ---- */'
    source = replace(source, anchor, r'''#ifdef KERNEL
/* Only report short numeric call status fields. */
static int
dada_nas_call_value(const uint8_t *tlvs, uint16_t len, uint8_t tag)
{
	uint16_t size = 0;
	const uint8_t *p = qmi_tlv_find(tlvs, len, tag, &size);
	if (!p) return -1;
	if (size == 1U) return p[0];
	if (size == 2U) return bb_rd16(p);
	if (size == 4U && bb_rd32(p) <= 0xffffU) return (int)bb_rd32(p);
	return -1;
}
#endif

''' + anchor)
    # 23G90 NAS A1 on Dada: 0 -> 2 (200 INVITE) -> 1 (BYE), or 0 -> 1
    # when ringing ends before answer. Keep the IMS reservation across
    # repeated connected events, counting each NAS client only once.
    anchor = 'struct qmux_nas_client_track {'
    source = replace(source, anchor, '''#ifdef KERNEL
extern void dada_ipa_voice_active(bool active);
#endif
''' + anchor + '\n\tbool call_active;')
    anchor = '\t\t\tmemset(&st->nas_cli[slot], 0, sizeof(st->nas_cli[slot]));'
    source = replace(source, anchor, '''			if (st->nas_cli[slot].call_active && q->active_call_depth) {
				--q->active_call_depth;
#ifdef KERNEL
				dada_ipa_voice_active(q->active_call_depth != 0);
#endif
			}
''' + anchor)
    anchor = '\t\t\tuint32_t cst = bb_rd32(v1);'
    begin = source.index(anchor)
    end = source.index('\n\t\t}\n\t\tnas_a1_is_start =', begin)
    source = replace(source, source[begin:end], anchor + r'''
			struct qmux_wds_state *calls = qmux_wds_state_of(q, true, false);
			if (calls && v10 && v10l == 8U) {
				struct qmux_nas_client_track *client = &calls->nas_cli[slot];
				if ((cst == 0U || cst == 2U) && !client->call_active && q->active_call_depth < 0xffU) {
					client->call_active = true;
					++q->active_call_depth;
				} else if ((cst == 1U || cst == 4U) && client->call_active) {
					client->call_active = false;
					if (q->active_call_depth) --q->active_call_depth;
				}
			}
#ifdef KERNEL
			dada_ipa_voice_active(q->active_call_depth != 0);
			char line[128];
			snprintf(line, sizeof(line), "D114 NAS depth=%u state=%u cid=%u\n", q->active_call_depth, cst, cid);
			loader_log_line(line);
			snprintf(line, sizeof(line), "D111 NAS call state=%u rat=%d end=%d termination=%d cid=%u\n",
			    cst, v11 && v11l == 1U ? v11[0] : -1,
			    dada_nas_call_value(tlvs, tlv_len, 0x0a), dada_nas_call_value(tlvs, tlv_len, 0x14), cid);
			loader_log_line(line);
#endif''')
    # PKR110 handles AP call-state notifications in its QMUX bridge. The
    # existing local NAS path returns the paired MMTEL event on start only.
    anchor = '\t\t\tr.evt_ms_a = (r.host_count == 2U) ? 2U : 1U;'
    start = source.index('if (host_buf1 != NULL && nas_a1_is_start)')
    pos = source.index(anchor, start)
    source = source[:pos] + r'''#ifdef KERNEL
			char summary[96];
			snprintf(summary, sizeof(summary), "D119 AP voice NAS local start=%u paired=%u cid=%u\n",
			    (unsigned)nas_a1_is_start, (unsigned)(r.host_count == 2U), cid);
			loader_log_line(summary);
#endif
''' + source[pos:]
    anchor = '\t\t\t\tq->nas_00e4_native++;'
    return replace(source, anchor, anchor + r'''
#ifdef KERNEL
				if (tlvs_ok) {
					char line[96];
					snprintf(line, sizeof(line), "D111 NAS MMTEL sub=%u result=%d native=%u synth=%u\n",
					    nas_sub, dada_nas_call_value(sdu_tlvs, sdu_tlen, 1), q->nas_00e4_native, q->nas_00e4_synth);
					loader_log_line(line);
				}
#endif''')


def apply_qmux(source, replace, *, reserve_en1=False):
    source = apply_call_status(source, replace)
    source = replace(source, '\tuint16_t                     nas_next_txn;',
                     '\tuint16_t                     nas_next_txn;\n'
                     '\tuint16_t                     wds_next_txn;')
    source = replace(source, '#include <sys/hakios_bb_bridge.h>',
                     '#include <sys/hakios_bb_bridge.h>\n#include "dada_ap_bridge.h"')
    # 23G90 expects a separate result field once the physical SIM is ready.
    # Reflect the bridge's existing activation state after both EF reads.
    slot_flags = '\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x53U, &yes, 1U);'
    source = replace(source, slot_flags, r'''	uint32_t ready = __atomic_load_n(&g_bb_radio_obs.uim_ready_mask, __ATOMIC_ACQUIRE);
	if ((ready & q->iccid_valid_mask & q->imsi_valid_mask & 1U) != 0U) {
		w += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x52U, &activated, 1U);
#ifdef KERNEL
		extern void loader_log_line(const char *line);
		loader_log_line("D101 BSP primary SIM ready, result TLV present\n");
#endif
	}
''' + slot_flags)
    if reserve_en1:
        # Use Annibale's single-card indication layout on a primary-only
        # phone. Keep the second-slot fields when the second card is present.
        start = source.index(slot_flags)
        accepted_start = source.index('\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x56U,', start)
        accepted_end = source.index('\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x58U,', accepted_start)
        end = source.index('\tif ((q->iccid_valid_mask & 0x01U)', accepted_end)
        accepted = source[accepted_start:accepted_end]
        additional = source[start:accepted_start] + source[accepted_end:end]
        source = replace(source, source[start:end], accepted + r'''	uint32_t present = __atomic_load_n(&g_bb_radio_obs.uim_pres_mask, __ATOMIC_ACQUIRE);
	if (present != 1U || ((q->iccid_valid_mask | q->imsi_valid_mask) & 2U)) {
''' + ''.join('\t' + line for line in additional.splitlines(True)) + r'''	} else if (ready & q->iccid_valid_mask & q->imsi_valid_mask & 1U) {
#ifdef KERNEL
		extern void loader_log_line(const char *line);
		loader_log_line("D106 BSP primary card only, AP IMS with en1 on separate mux\n");
#endif
	}
''')
    # Forward profile edits only. Keep the base bridge's local AttachAPN
    # reply because Dada MPSS rejects Apple's 0x00c8 payload with error 0x30.
    source = replace(source, '''		if (msg_id == 0x00C7U) { /* ResetAndModifyProfileSettings -> hook to 0x0028 */
			return APPLE_MSG_WDS_00C7;
		}''', '''		if (msg_id == 0x00C7U) return APPLE_MSG_PASSTHROUGH;''')
    anchor = '\tif (tlv_type < 0x80U) {'
    source = replace(source, anchor,
                     '\tif (service == HAKIOS_BB_SVC_WDS && msg_id == 0x00C7U) return false;\n' + anchor)
    # Match Annibale's endpoint range. A successful out-of-range bind would
    # give CommCenter a client that cannot be published to any PDP interface.
    anchor = '\tif (pol == APPLE_MSG_REPLY_OK || pol == APPLE_MSG_REPLY_UNSUPP ||'
    source = replace(source, anchor, r'''	bool invalid_mux = false;
	if (service == HAKIOS_BB_SVC_WDS && msg_id == QMUX_WDS_MSG_BIND_MUX) {
		uint16_t size = 0;
		const uint8_t *id = qmi_tlv_find(tlvs, tlv_len, 0x11U, &size);
		uint32_t mux = 0;
		if (id != NULL && size == 1U) mux = id[0];
		if (id != NULL && size == 4U) mux = bb_rd32(id);
		invalid_mux = mux == 0U || mux > QMUX_WDS_PDP_MAX;
#ifdef KERNEL
		extern void loader_log_line(const char *line);
		char line[84];
		snprintf(line, sizeof(line), "D103 WDS bind cid=%u mux=%u valid=%u\n",
		    cid, mux, !invalid_mux);
		loader_log_line(line);
#endif
	}
	if (invalid_mux || pol == APPLE_MSG_REPLY_OK || pol == APPLE_MSG_REPLY_UNSUPP ||''')
    if reserve_en1:
        # Refuse a competing data/QoS bind before updating client state.
        source = replace(source, 'if (service == HAKIOS_BB_SVC_WDS && msg_id == QMUX_WDS_MSG_BIND_MUX) {',
                         '''if ((service == HAKIOS_BB_SVC_WDS && msg_id == QMUX_WDS_MSG_BIND_MUX) ||
	    (service == HAKIOS_BB_SVC_QOS && msg_id == 0x002bU)) {''')
        source = replace(source, 'invalid_mux = mux == 0U || mux > QMUX_WDS_PDP_MAX;',
                         f'''invalid_mux = mux == {EN1_MUX}U ||
		    (service == HAKIOS_BB_SVC_WDS && (mux == 0U || mux > QMUX_WDS_PDP_MAX));''')
        source = replace(source, '"D103 WDS bind cid=%u mux=%u valid=%u\\n",\n\t\t    cid,',
                         '"D106 bind svc=%u cid=%u mux=%u valid=%u\\n",\n\t\t    service, cid,')
    anchor = '\t\tuint16_t err = (pol == APPLE_MSG_REPLY_UNSUPP) ?\n\t\t    HAKIOS_BB_QMI_ERR_NOT_SUPPORTED : HAKIOS_BB_QMI_ERR_NONE;'
    source = replace(source, anchor, anchor + '\n\t\tif (invalid_mux) err = 0x0046U; /* INVALID_OPERATION */')
    source = replace(source, '\tuint8_t  start_pending;', '''	uint8_t  start_pending;
	uint8_t  start_disconnected;
	uint8_t  runtime_pending;
	uint16_t runtime_txn;
	uint32_t packet_handle;
	uint16_t host_af_txn;
	bool     host_af_pending;
	struct dada_wds_subscription sub;''')
    source = replace(source, '\t\tw->start_pending = 1U;',
                     '\t\tw->start_pending = 1U;\n\t\tw->start_disconnected = 0U;')
    # Commit a new mux only on the matching successful response.
    source = replace(source, '''			if (w->mux_id == 0U) {
				w->mux_id = v[0];
			}''', '''			memset(&w->sub, 0, sizeof(w->sub));''')
    stop = '\t} else if (msg_id == QMUX_WDS_MSG_STOP_NET) {\n\t\tw->stop_txn = txn;'
    source = replace(source, stop, '''	} else if (msg_id == QMUX_WDS_MSG_GET_CUR_SET) {
		w->runtime_pending = 1U;
		w->runtime_txn = txn;
	} else if (msg_id == DADA_WDS_BIND_SUBSCRIPTION) {
		w->host_af_pending = true;
		w->host_af_txn = txn;
''' + stop)
    source = replace(source, '\t\t\tw->up = 0U;\n\t\t\tw->mtu = 0U;\n\t\t\tqmux_wds_reconcile(q, st);\n\t\t}\n\t\treturn;',
                     '''			w->up = 0U;
			w->packet_handle = 0U;
			w->runtime_pending = 0U;
			w->mtu = 0U;
			qmux_wds_reconcile(q, st);
		}
		return;''')
    disconnected = '\t\t} else if (conn_st == 1U) { /* QMI_WDS_CONNECTION_STATUS_DISCONNECTED */'
    source = replace(source, disconnected, disconnected + r'''
			if (w->start_pending && (fv == NULL || (vl == 1U && fv[0] == w->start_ip_ver))) {
				w->start_disconnected = 1U;
			}''')
    begin = source.index('\t} else if (msg_id == QMUX_WDS_MSG_START_NET)',
                         source.index('qmux_wds_handle_modem_sdu('))
    end = source.index('\n}\n', begin)
    source = replace(source, source[begin:end], '''	} else {
		dada_wds_session_response(q, st, w, msg_id, txn, res, err, tlvs, tlv_len);
	}''')
    anchor = 'static void\nqmux_wds_handle_modem_sdu('
    source = replace(source, anchor, '#include "dada_ap_wds.h"\n\n' + anchor)
    anchor = '\tenum apple_msg_policy pol = classify_std_msg(service, msg_id);'
    source = replace(source, anchor, anchor + r'''
	if (service == HAKIOS_BB_SVC_WDS && dada_wds_voice_control(msg_id)) {
		/* The AP-only profile uses PKR110's unsupported response for
		 * modem-managed ANBR and VoLTE call-type requests. */
		if (q->nas_callstate_pt && dada_wds_forward_voice(q, (uint32_t)slot, msg_id, tlvs, tlv_len)) {
			pol = APPLE_MSG_PASSTHROUGH;
		}
#ifdef KERNEL
		if (!q->nas_callstate_pt) {
			char line[88];
			snprintf(line, sizeof(line), "D119 AP voice WDS local msg=%x cid=%u txn=%u\n", msg_id, cid, txn);
			loader_log_line(line);
		}
#endif
	}''')
    anchor = '\t\tqmux_wds_note_host_req(q, (uint32_t)slot, txn, msg_id, tlvs, tlv_len);'
    source = replace(source, anchor, anchor + r'''
#ifdef KERNEL
		if (dada_wds_voice_control(msg_id)) {
			char line[96];
			snprintf(line, sizeof(line), "D113 WDS voice req cid=%u msg=%x txn=%u\n", cid, msg_id, txn);
			loader_log_line(line);
		}
#endif''')
    anchor = '\tif (w - HAKIOS_BB_QMI_SDU_HDR_LEN > 0xFFFFU) {'
    source = replace(source, anchor, '''	if (service == HAKIOS_BB_SVC_WDS && msg_id == QMUX_WDS_MSG_START_NET &&
	    !dada_wds_named_apn(out, out_room, &w)) {
		return 0U;
	}
''' + anchor)
    anchor = '\t\t\t\t\tr.evt_ms_b = wds_ip_snap;'
    source = replace(source, anchor, anchor + r'''
					struct qmux_wds_state *tracked = qmux_wds_state_of(q, false, false);
					if (tracked != NULL && !c->release_pending && rvl == 4U) {
						dada_wds_start_response(&r, &tracked->wds[slot], sdu, host_buf1, host_room);
					}''')
    anchor = '\t\tqmux_wds_handle_modem_sdu(q, slot, sdu, sdu_len);'
    source = replace(source, anchor, anchor + r'''
#ifdef KERNEL
	} else if (c->service == HAKIOS_BB_SVC_QOS &&
	    ((sdu_flags == HAKIOS_BB_QMI_FLAG_RESP && sdu_msg == 0x002bU) ||
	     (sdu_flags == HAKIOS_BB_QMI_FLAG_IND && sdu_msg == 0x0031U))) {
		char line[96];
		snprintf(line, sizeof(line), "D101 QOS cid=%u msg=%x err=%u\n", c->cid, sdu_msg, r.evt_qmi_err);
		loader_log_line(line);
#endif''')
    source = replace(source, 'hakios_bb_qmux_from_modem(struct hakios_bb_qmux *q,',
                     'hakios_bb_qmux_from_modem_ex(struct hakios_bb_qmux *q,')
    source = replace(source, 'uint32_t local_port, uint32_t src_node, const uint8_t *sdu,',
                     'uint32_t local_port, uint32_t src_node, uint32_t src_port, const uint8_t *sdu,')
    for server in ('srv', 'nsrv'):
        anchor = f'if ({server} == NULL || {server}->node != src_node) {{'
        source = replace(source, anchor, anchor[:-3] +
                         f' || (src_port != 0U && {server}->port != src_port)) {{')
    # An internal response completes the original bind through the ordinary
    # receive path, including counters, client state and the original host txn.
    before = '\tqmux_write_hdr(host_buf0, sdu_len, c->service, c->cid);'
    source = replace(source, before, '''	uint8_t bind_response[14];
	if (c->service == HAKIOS_BB_SVC_WDS && sdu[0] == HAKIOS_BB_QMI_FLAG_RESP &&
	    !dada_wds_bind_response(q, slot, srv, &sdu, &sdu_len, bind_response)) {
		return r;
	}
''' + before)
    anchor = '\tbool invalid_mux = false;'
    source = replace(source, anchor, '''	bool bind_busy = service == HAKIOS_BB_SVC_WDS &&
	    dada_wds_bind_busy(q, (uint32_t)slot, msg_id, txn);
''' + anchor)
    source = replace(source, 'if (invalid_mux || pol ==', 'if (bind_busy || invalid_mux || pol ==')
    source = replace(source, 'if (invalid_mux) err =', 'if (bind_busy || invalid_mux) err =')
    return source + r'''

struct hakios_bb_qmux_result
hakios_bb_qmux_from_modem(struct hakios_bb_qmux *q,
    uint32_t local_port, uint32_t src_node, const uint8_t *sdu, uint32_t sdu_len,
    uint8_t *host_buf0, uint8_t *host_buf1, uint32_t host_room)
{
	return hakios_bb_qmux_from_modem_ex(q, local_port, src_node, 0U, sdu, sdu_len,
	    host_buf0, host_buf1, host_room);
}
'''


def apply_bridge(source, replace):
    # Follow PKR110 for AP IMS. The explicit bb_nas_callstate_pt override
    # remains available for modem-managed profiles.
    source = replace(source, 'uint32_t nas_a1_pt = 1U;', 'uint32_t nas_a1_pt = 0U;')
    anchor = 'extern "C" int\nhakios_bb_bridge_qrtr_rx('
    source = replace(source, anchor, '#include "dada_ap_bridge.h"\n\n' + anchor)
    source = replace(source,
                     'hakios_bb_bridge_qrtr_rx(uint32_t dst_port, uint32_t src_node, uint32_t /*src_port*/,',
                     'hakios_bb_bridge_qrtr_rx(uint32_t dst_port, uint32_t src_node, uint32_t src_port,')
    source = replace(source, 'hakios_bb_qmux_from_modem(&g_bb->qmux,',
                     'hakios_bb_qmux_from_modem_ex(&g_bb->qmux,')
    source = replace(source, 'dst_port, src_node, static_cast<const uint8_t *>(sdu), len,',
                     'dst_port, src_node, src_port, static_cast<const uint8_t *>(sdu), len,')
    anchor = '\tuint32_t n = hakios_bb_qmux_on_ipv6_dad(&g_bb->qmux, mux_id, target_ipv6,'
    start = source.index(anchor)
    end = source.index('\tIOLockUnlock(g_bb->lock);', start) + len('\tIOLockUnlock(g_bb->lock);')
    body = source[start:end]
    source = replace(source, body, body + r'''
	char line[80];
	snprintf(line, sizeof(line), "D108 DAD post-tx mux=%u ind5561=%u\n", mux_id, n);
	loader_log_line(line);''')
    anchor = '\t/* Optional boot-idle NAS 0x004B SetDualStandbyPref'
    return replace(source, anchor, r'''	/* Run on the modem worker. No GLINK calls or allocations under the QMUX lock. */
	if (tx_fn != nullptr) {
		struct dada_wds_tx tx = {};
		IOLockLock(g_bb->lock);
		bool send = tx_fn == g_bb->tx_fn && tctx == g_bb->transport_ctx &&
		    dada_wds_poll(&g_bb->qmux, bb_now_ms(), &tx);
		IOLockUnlock(g_bb->lock);
		if (send) {
			int rc = tx_fn(tctx, HAKIOS_BB_QRTR_PORT_BASE + tx.slot,
			    tx.node, tx.port, tx.request, sizeof(tx.request));
			if (rc != 0) {
				bool retry = rc == EAGAIN || rc == -EAGAIN;
				IOLockLock(g_bb->lock);
				if (dada_wds_tx_failed(&g_bb->qmux, &tx, retry)) {
					g_bb->tx_eagain_requeues++;
				}
				IOLockUnlock(g_bb->lock);
			}
		}
		if (tx.reply_len != 0U && tx.channel < HAKIOS_BB_QMUX_CHANNELS) {
			bb_ch_push_unlocked(bb_qmux_to_ch(tx.channel), tx.reply, tx.reply_len);
		}
	}

''' + anchor)
