"""Primary-SIM modem IMS support for the resident Dada MPSS worker."""
from pathlib import Path

HEADERS = ('dada_ims_state.h', 'dada_ims_native.h', 'dada_ims_nd.h', 'dada_ims_nas.h',
           'dada_ims_selection.h')
MARKERS = (b'D98 IMS native', b'D98 IMSA reg=', b'D98 IMS PDN', b'dada_ims_nd_begin',
           b'dada_ims_publish', b'dada_ims_publish_lte', b'D99 NAS', b'D105 IMS handover')


def prepare(work):
    for name in HEADERS:
        (work / name).write_bytes(Path(__file__).with_name(name).read_bytes())


def apply_modem(source, replace):
    def before(anchor, addition):
        nonlocal source
        source = replace(source, anchor, addition + anchor)

    before('struct mpss_m1_ctx {\n', '#include "dada_ims_state.h"\n\n')
    before('\tbool                     ims_quiesce_en;', '\tstruct dada_ims_state    native_ims;\n')
    source = replace(source, 'uint32_t bb_ims_quiesce = 1U;', 'uint32_t bb_ims_quiesce = 0U;')
    before('static void\nmpss_m1_announce_servers(', r'''static void
native_ims_announce(struct mpss_m1_ctx *ctx, uint32_t node, uint32_t service)
{
	if (!ctx->native_ims.enabled) return;
	uint32_t port = service == DADA_IMS_DCM ? DADA_IMS_DCM_PORT : DADA_IMS_RTP_PORT;
	struct mpss_qrtr_ctrl ns = {
		.cmd = QRTR_PKT_NEW_SERVER,
		.w = { service, 1U, QRTR_NODE_APPS, port },
	};
	int rc = qrtr_send(&ctx->gl, QRTR_PKT_NEW_SERVER, QRTR_PORT_CTRL, node,
	    QRTR_PORT_CTRL, &ns, (uint32_t)sizeof(ns));
	say("D98 IMS native svc=0x%x announce rc=%d\n", service, rc);
}

''')
    before('\t/* Stock NX789J qrtr_lookup.txt publishes TFTP', '''\tnative_ims_announce(ctx, dst_node, DADA_IMS_DCM);
\tnative_ims_announce(ctx, dst_node, DADA_IMS_RTP);
''')
    before('\t\tif (q->lookups <= 24U || svc == QMI_SVC_RMTFS || svc == QMI_SVC_PD_MAPPER ||', '''\t\tif (svc == DADA_IMS_DCM || svc == DADA_IMS_RTP) {
\t\t\tnative_ims_announce(ctx, h.src_node, svc);
\t\t}
''')
    before('static void\nmpss_m1_qrtr_handle(', '#include "dada_ims_native.h"\n\n')
    before('\t\tif (h.dst_port >= D96I_BASE && h.dst_port < D96I_BASE + 3U)', '''\t\tif (ctx->native_ims.enabled && h.dst_node == QRTR_NODE_APPS &&
\t\t    h.src_node == 0U && h.src_port != 0U && tlv_len == h.size - 7U &&
\t\t    native_ims_receive(ctx, h.dst_port, h.src_port, flags, txn, msg_id, tlvs, tlv_len)) {
\t\t\treturn;
\t\t}
''')
    before('\t\tmpss_ims_quiesce_reset(&ctx->ims);', '''\t\tnative_ims_reset(ctx, bb_bridge && ipa_en && !ctx->ims_quiesce_en &&
\t\t    board != NULL && strcmp(board, "dada") == 0);
''')
    before('\t\t\t/* Cleanly stop active standalone IPA smoke PDN', '''\t\t\tif (ctx->native_ims.enabled) {
\t\t\t\tnative_ims_close(ctx, ready_ms >= 0 && !fatal && !crashed, false);
\t\t\t\tctx->native_ims.enabled = false;
\t\t\t}
''')
    before('\t\t\t\t/* M3 virtual baseband readiness handshake:', '''\t\t\t\tif (ctx->native_ims.enabled) native_ims_step(ctx, now);

''')
    # Merge mux 2 demand only while this client's IPv6 handle is live.
    before('\t\tbool cur_v4 = (ctx->ipa_applied_v4 & bit) != 0U;', '''\t\tif (mux_id == 2U && ctx->native_ims.nd_active) {
\t\t\teff_v6 = true;
\t\t\twant_mtu = ctx->native_ims.mtu;
\t\t}
''')
    return source


def apply_ipa(source, replace):
    anchor = 'static void\nipa_dispatch_rx_packet('
    source = replace(source, anchor, '#include "dada_ims_nd.h"\n\n' + anchor)
    anchor = '\tg_ipa.stats.pdp_rx_bytes[mux_id - 1u] += (uint32_t)len;\n'
    return replace(source, anchor, anchor + '''\tif (mux_id == 2u && ip_ver == 6u && dada_ims_nd_receive_locked(pkt, len)) {
\t\treturn;
\t}
''')


def replace_ims_preference(source, replace, response='', indication=''):
    """Remove the legacy voice-bit override without disturbing NAS routing or fanout."""
    start = source.index('/*\n * Fix-B (#532)')
    end = source.index('\n}\n', start) + 3
    source = source[:start] + source[end:]
    for condition, indent, replacement in [
        ('sdu_msg == QMUX_NAS_MSG_GET_IMSP', 5, response),
        ('tlvs_ok && sdu_msg == QMUX_NAS_MSG_IMSP_IND', 3, indication),
    ]:
        start = source.index(' else if (' + condition + ') {')
        end = source.index('\n' + '\t' * indent + '}', start) + indent + 2
        source = replace(source, source[start:end], replacement)
    return source


def apply_qmux(source, replace):
    anchor = 'uint32_t\nhakios_bb_qmux_nas_ind_targets('
    include = '#include "dada_ims_nas.h"\n\n'
    if 'qmux_nas_patch_ps_domain_tlvs(' in source:
        include = '#define DADA_IMS_HOST_DOMAIN 1\n' + include
    source = replace(source, anchor, include + anchor)
    anchor = '\t\tclean_len = translated;\n'
    source = replace(source, anchor, anchor + '''		if (nas_sub == 0U && qmi_tlv_find(modem_sdu + 7U, clean_len - 7U, 0x11U, NULL)) {
			__atomic_fetch_add(&g_dada_host_epoch, 1U, __ATOMIC_RELEASE);
		}
''')
    fallback = ''' else if (sdu_msg == QMUX_NAS_MSG_GET_IMSP && nas_sub == 0U &&
					    res != 0U && (err == 3U || err == 0x4aU)) {
						uint32_t len = dada_ims_pref_response(ent.cid, ent.host_txn, host_buf0, host_room);
						if (len) {
							r.host_len[0] = len;
							synth_ok = true;
							q->nas_ims_voice_patched++;
						}
					}'''
    return replace_ims_preference(source, replace, response=fallback)


def apply_bridge(source, replace):
    anchor = 'extern "C" void\nhakios_bb_bridge_notify_ipv6_dad('
    return replace(source, anchor, r'''extern "C" uint32_t dada_ims_pref_frame(uint8_t, uint8_t, uint8_t, uint8_t *, uint32_t);
extern "C" uint32_t dada_ims_lte_frame(const uint8_t *, uint16_t, uint8_t, uint8_t *, uint32_t);
static uint32_t
dada_ims_fanout(uint8_t *frame, uint32_t length)
{
	if (g_bb == nullptr || g_bb->lock == nullptr || length < HAKIOS_BB_QMUX_HDR_LEN) return 0;
	struct hakios_bb_nas_target targets[HAKIOS_BB_NAS_FANOUT_MAX];
	IOLockLock(g_bb->lock);
	uint32_t count = hakios_bb_qmux_nas_ind_targets(&g_bb->qmux, 0U, 0xffU, 0xffU,
	    targets, HAKIOS_BB_NAS_FANOUT_MAX);
	IOLockUnlock(g_bb->lock);
	for (uint32_t i = 0; i < count; i++) {
		frame[5] = targets[i].cid;
		bb_ch_push_unlocked(bb_qmux_to_ch(targets[i].channel), frame, length);
	}
	return count;
}

extern "C" uint32_t dada_ims_publish(uint8_t rat, uint8_t mask);
extern "C" uint32_t
dada_ims_publish(uint8_t rat, uint8_t mask)
{
	uint8_t frame[32];
	uint32_t length = dada_ims_pref_frame(0, rat, mask, frame, sizeof(frame));
	return dada_ims_fanout(frame, length);
}

extern "C" uint32_t dada_ims_publish_lte(const uint8_t *tlvs, uint16_t len, uint8_t mask);
extern "C" uint32_t
dada_ims_publish_lte(const uint8_t *tlvs, uint16_t len, uint8_t mask)
{
	uint8_t *frame = static_cast<uint8_t *>(IOMallocData(HAKIOS_BB_FRAME_MAX));
	if (frame == nullptr) return 0;
	uint32_t length = dada_ims_lte_frame(tlvs, len, mask, frame, HAKIOS_BB_FRAME_MAX);
	uint32_t count = dada_ims_fanout(frame, length);
	IOFreeData(frame, HAKIOS_BB_FRAME_MAX);
	return count;
}

''' + anchor)


def extend(path, transform, replace):
    extra = {'hakios_nx789j_modem.c': apply_modem, 'hakios_ipa_v55.c': apply_ipa,
             'hakios_bb_qmux.c': apply_qmux, 'HakiosBaseband.cpp': apply_bridge}.get(path.name)
    if extra is None:
        return transform
    return lambda source: extra(transform(source), replace)
