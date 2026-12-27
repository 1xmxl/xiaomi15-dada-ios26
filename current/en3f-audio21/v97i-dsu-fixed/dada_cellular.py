IPV4_OPERATIONS = '''static struct sockaddr_in
dada_cellular_address(uint32_t address)
{
	return (struct sockaddr_in){ .sin_len = sizeof(struct sockaddr_in), .sin_family = AF_INET,
		.sin_addr = { .s_addr = htonl(address) } };
}

static void
dada_cellular_remove_ipv4(struct mpss_m1_ctx *ctx)
{
	ifnet_t interface;
	if (ctx->dada_cellular_owned_ip == 0U || ifnet_find_by_name("pdp_ip0", &interface) != 0) {
		return;
	}
	struct ifreq request = { .ifr_name = "pdp_ip0" };
	struct sockaddr_in address = dada_cellular_address(ctx->dada_cellular_owned_ip);
	memcpy(&request.ifr_addr, &address, sizeof(address));
	int error = in_control(NULL, SIOCDIFADDR, (caddr_t)&request, interface, kernproc);
	ifnet_release(interface);
	if (error == 0 || error == EADDRNOTAVAIL) {
		ctx->dada_cellular_owned_ip = 0U;
	} else {
		say("Dada cellular: pdp_ip0 address removal failed (%d)\\n", error);
	}
}

static int
dada_cellular_assign_ipv4(struct mpss_m1_ctx *ctx)
{
	uint32_t address = ctx->smoke.v4_ip;
	uint32_t gateway = ctx->smoke.v4_gw;
	uint32_t mask = ctx->smoke.v4_mask;
	if (address < 0x01000000U || address >= 0xe0000000U || (address >> 24) == 127U ||
	    gateway < 0x01000000U || gateway >= 0xe0000000U || (gateway >> 24) == 127U || gateway == address) {
		return EADDRNOTAVAIL;
	}
	if (mask == 0U || ((~mask + 1U) & ~mask) != 0U) {
		mask = UINT32_MAX;
	}
	dada_cellular_remove_ipv4(ctx);
	if (ctx->dada_cellular_owned_ip != 0U) {
		return EBUSY;
	}
	ifnet_t interface;
	int error = ifnet_find_by_name("pdp_ip0", &interface);
	if (error != 0) {
		say("Dada cellular: pdp_ip0 lookup failed (%d)\\n", error);
		return error;
	}
	struct ifreq existing = { .ifr_name = "pdp_ip0" };
	error = in_control(NULL, SIOCGIFADDR, (caddr_t)&existing, interface, kernproc);
	if (error != EADDRNOTAVAIL) {
		ifnet_release(interface);
		return error == 0 ? EADDRINUSE : error;
	}
	struct in_aliasreq request = {
		.ifra_name = "pdp_ip0",
		.ifra_addr = dada_cellular_address(address),
		.ifra_dstaddr = dada_cellular_address(gateway),
		.ifra_mask = dada_cellular_address(mask),
	};
	ctx->dada_cellular_owned_ip = address;
	error = in_control(NULL, SIOCAIFADDR, (caddr_t)&request, interface, kernproc);
	ifnet_release(interface);
	if (error == 0) {
		say("Dada cellular: pdp_ip0 IPv4 address installed\\n");
	} else {
		dada_cellular_remove_ipv4(ctx);
	}
	return error;
}

'''


def qtee_preflight_source(source, replace_once):
    worker = 'static void\nmpss_l1_thread('
    source = replace_once(source, worker, r'''extern int redwood_ufs_read_named(const char *, uint64_t, void *, uint64_t);

static void
dada_qtee_preflight(void)
{
	const uint64_t info_call = SCM_CALL(0x06, 0x01);
	const uint64_t qsee_owner = 0x32ULL << 24;
	uint64_t shm_available = 0U, invoke_available = 0U;
	int32_t shm_rc = scm_raw(info_call, SCM_ONE_VALUE, SCM_SIP | SCM_CALL(0x0c, 0x1e),
	    0U, 0U, 0U, &shm_available);
	int32_t invoke_rc = scm_raw(info_call, SCM_ONE_VALUE, qsee_owner | SCM_CALL(0x06, 0x02),
	    0U, 0U, 0U, &invoke_available);
	say("Dada QTEE preflight: shared-memory bridge=%u (info_rc=%d), SMCInvoke=%u (info_rc=%d)\n",
	    shm_rc == 0 && shm_available == 1U, shm_rc, invoke_rc == 0 && invoke_available == 1U, invoke_rc);

	uint8_t superblock[1024];
	int persist_rc = redwood_ufs_read_named("persist", 1024U, superblock, sizeof(superblock));
	bool ext4 = persist_rc == 0 && superblock[56] == 0x53U && superblock[57] == 0xefU;
	say("Dada QTEE preflight: persist readable=%u ext4=%u (rc=%d)\n", persist_rc == 0, ext4, persist_rc);
}

''' + worker)
    return replace_once(source, '''	if (mode == 1U) {
		lck_mtx_lock(&modem_l1_lock);''', '''	if (mode == 1U) {
		if (dev != NULL && strcmp(dev, "dada") == 0) {
			dada_qtee_preflight();
		}
		lck_mtx_lock(&modem_l1_lock);''')


XO_BOOT_MARKER = b'Dada MPSS: XO boot clock %s'


def rpmh_source(source, replace_once):
    start = source.index('bool\nhakios_rpmh_arc_request(')
    end = source.index('\nbool\nhakios_rpmh_bcm_request(', start)
    arc = source[start:end]
    arc = replace_once(arc, '\tbool matched = false, ok = false;',
                       '\tbool matched = false, ok = false;\n'
                       '\tbool xo_selector = name != NULL && strcmp(name, "xo.lvl") == 0;')
    arc = replace_once(arc, 'if (client >= HAKIOS_RPMH_CLIENTS)',
                       'if (client >= HAKIOS_RPMH_CLIENTS || (xo_selector && min_level > 3U))')
    arc = replace_once(arc, 'if (addr == 0 || data == NULL || len < 2u)',
                       'if (addr == 0 || (!xo_selector && (data == NULL || len < 2u)))')
    arc = replace_once(arc, '\t\tif (level == 0) {\n\t\t\tmatched = true;\n\t\t}\n'
                       '\t\tfor (unsigned i = 0; level != 0 && i < len / 2u && i < 16u; i++) {',
                       '''		if (xo_selector) {
			selector = level;
			matched = true;
		} else if (level == 0) {
			matched = true;
		}
		for (unsigned i = 0; !matched && i < len / 2u && i < 16u; i++) {''')
    source = source[:start] + arc + source[end:]
    return replace_once(source, 'hakios_rpmh_write(const char *name, uint32_t value)\n{',
                        '''hakios_rpmh_write(const char *name, uint32_t value)
{
	if (name != NULL && strcmp(name, "xo.lvl") == 0) {
		return hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_LEGACY, name, value);
	}''')


def modem_source(source, replace_once):
    source = replace_once(source, '#include <sys/errno.h>', '''#include <net/kpi_interface.h>
#include <netinet/in_var.h>
#include <sys/errno.h>
#include <sys/proc.h>
#include <sys/sockio.h>''')
    source = replace_once(source, '#define MPSS_PROXY_ALL                  (MPSS_PROXY_ACV |',
                          '#define MPSS_PROXY_XO                   (1U << 6)\n'
                          '#define MPSS_PROXY_ALL                  (MPSS_PROXY_XO | MPSS_PROXY_ACV |')
    source = replace_once(source, 'mpss_m1_vote_proxy(bool dada_cold)\n{\n\tuint32_t held = 0U;',
                          '''mpss_m1_vote_proxy(bool dada_cold)
{
	uint32_t held = 0U;
	const char *board = hakios_soc_device();
	if (board != NULL && strcmp(board, "dada") == 0) {
		bool xo_held = hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_MODEM, "xo.lvl", 3U);
		if (xo_held) {
			held |= MPSS_PROXY_XO;
		}
		say("Dada MPSS: XO boot clock %s\\n", xo_held ? "held" : "unavailable");
	}''')
    source = replace_once(source, '\tmpss_proxy_apply_drop_result(held_mask, req, ok_bits, &dropped, &failed);',
                          '''	if ((req & MPSS_PROXY_XO) != 0U &&
	    hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_MODEM, "xo.lvl", 0U)) {
		ok_bits |= MPSS_PROXY_XO;
	}
	mpss_proxy_apply_drop_result(held_mask, req, ok_bits, &dropped, &failed);''')
    source = replace_once(source, 'static volatile uint32_t mpss_ipa_smoke_req = 0U;\n', '''enum {
	DADA_CELLULAR_CAPABLE = 1U,
	DADA_CELLULAR_RADIO = 2U,
	DADA_CELLULAR_SIM = 4U,
	DADA_CELLULAR_REGISTERED = 8U,
	DADA_CELLULAR_DATA = 16U,
};

static uint32_t dada_cellular_state;

static int
sysctl_dada_cellular_state(__unused struct sysctl_oid *oidp, __unused void *arg1, __unused int arg2,
    struct sysctl_req *req)
{
	int state = (int)__atomic_load_n(&dada_cellular_state, __ATOMIC_ACQUIRE);
	return sysctl_handle_int(oidp, &state, 0, req);
}

SYSCTL_PROC(_hw, OID_AUTO, dada_cellular_state, CTLTYPE_INT | CTLFLAG_RD | CTLFLAG_LOCKED,
    NULL, 0, sysctl_dada_cellular_state, "I", "Dada modem, SIM, registration and data session state");

static volatile uint32_t mpss_ipa_smoke_req = 0U;
''')
    source = replace_once(source, '	uint16_t                 smoke_txn;',
                          '''	bool                     dada_cellular;
	uint8_t                  dada_cellular_attempts;
	uint64_t                 dada_cellular_retry_ms;
	uint16_t                 dada_cellular_txn;
	uint32_t                 dada_cellular_owned_ip;
	bool                     dada_cellular_start_pending;
	uint16_t                 smoke_txn;''')
    source = replace_once(source, '	uint32_t bb_ipa_pm = 1U;',
                          '	uint32_t bb_ipa_pm = 1U, dada_cellular = 0U;')
    source = replace_once(source, '\n\t(void)PE_parse_boot_argn("bb_ipa_pm", &bb_ipa_pm, sizeof(bb_ipa_pm));', '''
	const char *board = hakios_soc_device();
	bool data_profile = board != NULL && strcmp(board, "dada") == 0 && m2_en &&
	    !bb_bridge && ipa_en && dms_online == 1U && uim_prov == 1U && !keep && !ssr_max &&
	    PE_parse_boot_argn("bdata", &dada_cellular, sizeof(dada_cellular)) &&
	    (dada_cellular == 1U || dada_cellular == 2U);
	if (data_profile && dada_cellular == 2U) {
		timeout_s = 240U;
	}
	(void)PE_parse_boot_argn("bb_ipa_pm", &bb_ipa_pm, sizeof(bb_ipa_pm));''')
    source = replace_once(source, '\tctx->bb_bridge_active = bb_bridge;',
                          '''	ctx->bb_bridge_active = bb_bridge;
	ctx->dada_cellular = data_profile;
	if (ctx->dada_cellular) {
		__atomic_store_n(&dada_cellular_state, DADA_CELLULAR_CAPABLE, __ATOMIC_RELEASE);
	}''')
    marker = 'static void\nmpss_m4_smoke_handle_wds_rx('
    source = replace_once(source, marker, '''static bool
dada_cellular_sim_ready(const struct mpss_m1_ctx *ctx)
{
	const struct mpss_m2_uim_card_status *card = &ctx->m2.uim.card;
	const struct mpss_m2_uim_app_info *app = card->gw_pri_app.present ? &card->gw_pri_app : &card->slot0_first_usim;
	return ctx->qmi.uim_found && card->valid && !card->pin_stop_flag && app->present &&
	    app->slot_idx == 0U && card->slot0_card_state == QMI_UIM_CARD_PRESENT && app->app_state == QMI_UIM_APP_ST_READY;
}

static bool
dada_cellular_registered(const struct mpss_m1_ctx *ctx)
{
	return ctx->gl.open && !ctx->gl.broken && ctx->qmi.dms_found && !ctx->dms_hw_restricted &&
	    ctx->qmi.dms_op_mode == (int32_t)QMI_DMS_OP_ONLINE && ctx->m2.nas.found &&
	    ctx->m2.nas.serving_ok && ctx->m2.nas.reg_state == 1U && ctx->m2.nas.ps_attach == 1U;
}

static bool
dada_cellular_ready(const struct mpss_m1_ctx *ctx)
{
	return ctx->efs_ready && dada_cellular_sim_ready(ctx) && dada_cellular_registered(ctx) &&
	    ctx->dpm_opened && ctx->wda_found && ctx->wds_found && mpss_m4_ipa_is_data_ready(ctx);
}

static void
dada_cellular_publish(const struct mpss_m1_ctx *ctx)
{
	uint32_t state = DADA_CELLULAR_CAPABLE;
	if (ctx->gl.open && !ctx->gl.broken && ctx->qmi.dms_found && !ctx->dms_hw_restricted &&
	    ctx->qmi.dms_op_mode == (int32_t)QMI_DMS_OP_ONLINE) {
		state |= DADA_CELLULAR_RADIO;
		if (dada_cellular_sim_ready(ctx)) {
			state |= DADA_CELLULAR_SIM;
			if (dada_cellular_registered(ctx)) {
				state |= DADA_CELLULAR_REGISTERED;
				if (ctx->smoke.state == MPSS_SMOKE_UP && dada_cellular_ready(ctx)) {
					state |= DADA_CELLULAR_DATA;
				}
			}
		}
	}
	__atomic_store_n(&dada_cellular_state, state, __ATOMIC_RELEASE);
}

static void
dada_cellular_retry(struct mpss_m1_ctx *ctx, uint64_t now, bool send_stop)
{
	mpss_m4_smoke_stop(ctx, send_stop, true);
	dada_cellular_publish(ctx);
	ctx->dada_cellular_retry_ms = now + 6000ULL;
}

''' + marker)
    marker = 'static void\nmpss_m4_smoke_stop('
    source = replace_once(source, marker, IPV4_OPERATIONS + marker)
    source = replace_once(source, '\tif (ctx->smoke_pdp_owned) {\n\t\tctx->smoke_pdp_owned = false;',
                          '''	if (ctx->dada_cellular) {
		dada_cellular_remove_ipv4(ctx);
	}
	if (ctx->smoke_pdp_owned) {
		ctx->smoke_pdp_owned = false;''')
    source = replace_once(source, '	if (flags == QMI_FLAG_IND && msg_id == QMI_WDS_PKT_STATUS_IND) {', '''	if (flags == QMI_FLAG_IND && msg_id == QMI_WDS_PKT_STATUS_IND) {
		if (ctx->dada_cellular) {
			const uint8_t *status;
			uint16_t status_len;
			if (ctx->smoke.state == MPSS_SMOKE_UP &&
			    m2_validate_tlv_stream(tlvs, tlv_len, false, NULL, NULL) &&
			    m1_tlv_find(tlvs, tlv_len, 0x01U, &status, &status_len) && status_len >= 1U && status[0] == 1U) {
				say("Dada cellular: network ended the IPv4 session\\n");
				dada_cellular_retry(ctx, now, false);
			}
			return;
		}''')
    source = replace_once(source, '		if (!mpss_m4_wds_encode_start_net(4U, pkt,',
                          '''		if (ctx->dada_cellular && !dada_cellular_ready(ctx)) {
			mpss_m4_smoke_fail(ctx, -ENETDOWN, "dada_cellular_lost_registration");
			return;
		}
		if (!mpss_m4_wds_encode_start_net(4U, pkt,''')
    source = replace_once(source, '\t\tctx->smoke.state = MPSS_SMOKE_START_SENT;', '''		if (ctx->dada_cellular) {
			ctx->dada_cellular_start_pending = true;
		}
		ctx->smoke.state = MPSS_SMOKE_START_SENT;''')
    source = replace_once(source, '\tif (msg_id == QMI_WDS_START_NETWORK && ctx->smoke.state == MPSS_SMOKE_START_SENT) {',
                          '''	bool late_start = ctx->dada_cellular && ctx->dada_cellular_start_pending &&
	    ctx->smoke.state != MPSS_SMOKE_START_SENT;
	if (msg_id == QMI_WDS_START_NETWORK && (ctx->smoke.state == MPSS_SMOKE_START_SENT || late_start)) {''')
    source = replace_once(source, '\t\tctx->smoke.pkt_handle = hdl;\n\t\tif (!mpss_m4_wds_encode_get_settings',
                          '''		ctx->smoke.pkt_handle = hdl;
		if (ctx->dada_cellular) {
			ctx->dada_cellular_start_pending = false;
			if (late_start || !dada_cellular_ready(ctx)) {
				dada_cellular_retry(ctx, now, true);
				return;
			}
		}
		if (!mpss_m4_wds_encode_get_settings''')
    source = replace_once(source, '\t\t\tmpss_m4_smoke_fail(ctx, (int32_t)(err != 0U ? err : res), "start_rsp");',
                          '''			if (ctx->dada_cellular) {
				uint16_t result = 0U, status = 0U;
				(void)m2_validate_tlv_stream(tlvs, tlv_len, true, &result, &status);
				if (result != 0U && status != 0U) {
					ctx->dada_cellular_start_pending = false;
				}
			}
			mpss_m4_smoke_fail(ctx, (int32_t)(err != 0U ? err : res), "start_rsp");''')
    source = replace_once(source, '\t\tctx->smoke.pkt_handle = hdl;\n\t\tif (ctx->dada_cellular)',
                          '''		if (ctx->dada_cellular && hdl == 0U) {
			mpss_m4_smoke_fail(ctx, -ENXIO, "dada_cellular_no_handle");
			return;
		}
		ctx->smoke.pkt_handle = hdl;
		if (ctx->dada_cellular)''')
    source = replace_once(source, '\t\tctx->smoke.mtu = mtu;\n\t\tctx->smoke.rc = 0;',
                          '''		if (ctx->dada_cellular) {
			int error = dada_cellular_assign_ipv4(ctx);
			if (error != 0) {
				mpss_m4_smoke_fail(ctx, -error, "dada_cellular_ipv4");
				return;
			}
		}
		ctx->smoke.mtu = mtu;
		ctx->smoke.rc = 0;''')
    source = replace_once(source, '''mpss_m4_smoke_step(struct mpss_m1_ctx *ctx, uint64_t now)
{
	uint32_t req''', '''mpss_m4_smoke_step(struct mpss_m1_ctx *ctx, uint64_t now)
{
	if (ctx->dada_cellular) {
		dada_cellular_publish(ctx);
		if (ctx->smoke.state == MPSS_SMOKE_ERR ||
		    (ctx->smoke.state != MPSS_SMOKE_IDLE && !dada_cellular_ready(ctx))) {
			dada_cellular_retry(ctx, now, true);
			return;
		}
		if (ctx->smoke.state == MPSS_SMOKE_IDLE) {
			if (!dada_cellular_ready(ctx) || ctx->dada_cellular_start_pending ||
			    ctx->dada_cellular_attempts >= 3U || now < ctx->dada_cellular_retry_ms) {
				return;
			}
			if (ctx->dada_cellular_attempts == 0U) {
				hakios_ipa_boot_init();
			}
			ctx->dada_cellular_attempts++;
			if (ctx->dada_cellular_attempts > 1U) {
				say("Dada cellular: retrying IPv4 session (%u/3)\\n", (unsigned)ctx->dada_cellular_attempts);
			}
			__atomic_store_n(&mpss_ipa_smoke_req, 1U, __ATOMIC_RELEASE);
			say("Dada cellular: registered and IPA ready; starting IPv4 data\\n");
		}
	}
	uint32_t req''')
    source = replace_once(source, '\n\t\tmpss_m4_smoke_stop(ctx, false, true);', '''
		mpss_m4_smoke_stop(ctx, false, true);
		if (ctx->dada_cellular) {
			__atomic_store_n(&dada_cellular_state, DADA_CELLULAR_CAPABLE, __ATOMIC_RELEASE);
		}''')
    source = replace_once(source, '\t\t__atomic_store_n(&d96f_starting, 1U, __ATOMIC_RELEASE);', '''		uint32_t cellular = 0U;
		if (mode == 6U && !hakios_bb_bridge_enabled() &&
		    PE_parse_boot_argn("bdata", &cellular, sizeof(cellular)) &&
		    (cellular == 1U || cellular == 2U)) {
			__atomic_store_n(&dada_cellular_state, DADA_CELLULAR_CAPABLE, __ATOMIC_RELEASE);
		}
		__atomic_store_n(&d96f_starting, 1U, __ATOMIC_RELEASE);''')
    source = replace_once(source, '		if (net_act == MPSS_NET_PROCEED_ATTACHED) {',
                        '''		if (ctx->dada_cellular) {
			if (dada_cellular_ready(ctx)) {
				mpss_m4_smoke_send_wda_get(ctx, now);
			} else if (elapsed >= 45000ULL) {
				mpss_m4_smoke_fail(ctx, -ETIMEDOUT, "dada_cellular_wait_registration");
			}
			return;
		}
		if (net_act == MPSS_NET_PROCEED_ATTACHED) {''')
    return match_session_replies(source, replace_once)


def match_session_replies(source, replace_once):
    source = replace_once(source, 'static void\nmpss_m4_smoke_send_wda_get(', '''static uint16_t
dada_cellular_next_txn(struct mpss_m1_ctx *ctx)
{
	ctx->dada_cellular_txn = mpss_m4_smoke_next_txn(ctx);
	return ctx->dada_cellular_txn;
}

static void
mpss_m4_smoke_send_wda_get(''')
    for message in ('QMI_WDA_GET_DATA_FORMAT', 'QMI_WDA_SET_DATA_FORMAT', 'QMI_WDS_BIND_MUX_DATA_PORT'):
        source = replace_once(source, f'uint16_t txn = mpss_m4_smoke_next_txn(ctx);\n\tint rc = m1_send_qmi(m1_cb_qmi_tx, ctx, '
                              f'{"QRTR_LOCAL_PORT_WDA, ctx->wda_node, ctx->wda_port" if message.startswith("QMI_WDA") else "QRTR_LOCAL_PORT_WDS, ctx->wds_node, ctx->wds_port"},'
                              f'\n\t    QMI_FLAG_REQ, txn, {message}',
                              f'uint16_t txn = dada_cellular_next_txn(ctx);\n\tint rc = m1_send_qmi(m1_cb_qmi_tx, ctx, '
                              f'{"QRTR_LOCAL_PORT_WDA, ctx->wda_node, ctx->wda_port" if message.startswith("QMI_WDA") else "QRTR_LOCAL_PORT_WDS, ctx->wds_node, ctx->wds_port"},'
                              f'\n\t    QMI_FLAG_REQ, txn, {message}')
    for message in ('QMI_WDS_SET_IP_FAMILY', 'QMI_WDS_START_NETWORK', 'QMI_WDS_GET_CUR_SETTINGS'):
        anchor = f'QMI_FLAG_REQ, mpss_m4_smoke_next_txn(ctx), {message}, pkt, plen);'
        source = replace_once(source, anchor, anchor.replace('mpss_m4_smoke_next_txn', 'dada_cellular_next_txn'))
    for service in ('wda', 'wds'):
        handler = f'mpss_m4_smoke_handle_{service}_rx(ctx, flags, msg_id, tlvs, tlv_len, now_ms());'
        source = replace_once(source, handler, f'''if (!ctx->dada_cellular ||
			    (ctx->{service}_found && h.src_node == ctx->{service}_node && h.src_port == ctx->{service}_port &&
			    h.dst_node == QRTR_NODE_APPS && tlv_len == h.size - 7U &&
			    (flags != QMI_FLAG_RESP || txn == ctx->dada_cellular_txn))) {{
				{handler}
			}}''')
    return source
