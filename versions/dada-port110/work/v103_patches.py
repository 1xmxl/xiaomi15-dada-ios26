"""Modular, single-responsibility kernel source patches for V103-Dual32 (Xiaomi 15 / SM8750).

Every transform uses exact anchor assertions (r1) and preserves 100% struct / vtable ABI
compatibility with prebuilt XNU objects and ios26-ath12k-wifi7.o.
"""
from pathlib import Path
import sys

OLD_ROOT = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-27\codex-threads-01a2b65e-40bf-7a72-affa')
HANDOFF_V97I = Path(r'E:\qq\dada_ios_handoff_20261228.zip\dada_ios_handoff_20261228\handoff-20261228\scripts\v97i-dsu-fixed')
K90_APFS = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-29\read-thread-01a2b75e-5ecc-73f1-80ce\work\v103\repos\k90-kern-port\xnu\files\bsd\miscfs\apfs')

sys.path.insert(0, str(HANDOFF_V97I))
import patch_usb_log_reliable as p_usb  # noqa: E402


def r1(s: str, old: str, new: str, label: str) -> str:
    n = s.count(old)
    assert n == 1, f'Anchor mismatch [{label}]: expected 1, got {n}'
    return s.replace(old, new, 1)


# ---------------------------------------------------------------------------
# 1. Dual-SIM Phone Calls & SMS Root-Cause Fixes (pdp_ip3 mux=4 + WDS sub + VoLTE)
# ---------------------------------------------------------------------------

def patch_dada_wds_h_v103(s: str) -> str:
    """Allow VoLTE 0x00B1/0x00E5 on ALL active IMS PDPs (mux 1..4), preserve Dual-SIM WDS 0x00AF, and handle idempotent STOP_NET."""
    s = r1(
        s,
        '\tif (w->mux_id != 2U || !w->up || w->bind_pending || w->stop_pending) return false;',
        '\t/* V103 DSDS: allow VoLTE 0x00B1/0x00E5 on both SIM 1 IMS (mux=2) and SIM 0 IMS (mux=4). */\n'
        '\tif (w->mux_id < 1U || w->mux_id > QMUX_WDS_PDP_MAX || !w->up || w->bind_pending || w->stop_pending) return false;',
        'dada_wds:dsds_voice_mux',
    )
    s = r1(
        s,
        '\t\tbb_wr32(sdu + 10U, 1U);',
        '\t\t/* V103 DSDS: preserve host WDS 0x00AF subscription (1=PRIMARY, 2=SECONDARY) instead of forcing 1. */\n'
        '\t\tbb_wr32(sdu + 10U, (w->host_sub_id == 2U) ? 2U : 1U);',
        'dada_wds:dsds_preserve_sub',
    )
    s = r1(
        s,
        '\t} else if (!sub->inflight || sub->txn != txn || sub->generation != q->generation[slot] ||\n'
        '\t    sub->node != srv->node || sub->port != srv->port) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '#ifdef KERNEL\n'
        '\tchar line[96];\n'
        '\tsnprintf(line, sizeof(line), "D108 WDS sub cid=%u mux=%u err=%u\\n",\n'
        '\t    q->clients[slot].cid, w->pending_mux_id, error);',
        '\t} else if (!sub->inflight || sub->txn != txn || sub->generation != q->generation[slot] ||\n'
        '\t    sub->node != srv->node || sub->port != srv->port) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\t/* V103 DSDS: treat QMI_ERR_NO_EFFECT (0x001A) on synthetic 0x00AF as idempotent success. */\n'
        '\tif (msg == DADA_WDS_BIND_SUBSCRIPTION && error == 0x001AU) error = 0U;\n'
        '#ifdef KERNEL\n'
        '\tchar line[96];\n'
        '\tsnprintf(line, sizeof(line), "D108 WDS sub cid=%u mux=%u sub=%u err=%u\\n",\n'
        '\t    q->clients[slot].cid, w->pending_mux_id, (w->host_sub_id == 2U) ? 2U : 1U, error);',
        'dada_wds:dsds_sub_noeffect_and_log',
    )
    # Wave-56 (nx789j 9c53b95): treat QMI_ERR_NO_EFFECT (0x001A) / INVALID_HANDLE (0x0009) as stopped
    s = r1(
        s,
        '\t} else if (msg == QMUX_WDS_MSG_STOP_NET && w->stop_pending && txn == w->stop_txn) {\n'
        '\t\tw->stop_pending = 0U;\n'
        '\t\tif (res) return;',
        '\t} else if (msg == QMUX_WDS_MSG_STOP_NET && w->stop_pending && txn == w->stop_txn) {\n'
        '\t\tw->stop_pending = 0U;\n'
        '\t\t/* V103 Wave-56: treat NO_EFFECT (0x1A) / INVALID_HANDLE (0x09) as cleanly stopped. */\n'
        '\t\tif (res && !(res == 1U && (err == 0x001AU || err == 0x0009U))) return;',
        'dada_wds:wds_stop_idempotent',
    )
    # V103 DSDS: synthesize PKT_STATUS(DISCONNECTED) on IPv4/IPv6 IMS rejection for BOTH mux=2 (SIM 1) & mux=4 (SIM 0)
    s = r1(
        s,
        '\tbool ims_rejected = client->mux_id == 2U && (family == 4U || family == 6U) &&',
        '\tbool ims_rejected = (client->mux_id == 2U || client->mux_id == 4U) && (family == 4U || family == 6U) &&',
        'dada_wds:dsds_ims_rejected_mux4',
    )
    return s


def patch_qmux_v103(s: str) -> str:
    """Unblock Dual-SIM pdp_ip3 (mux=4), track host WDS 0x00AF sub ID, and include mux=4 in WMS IMS telemetry."""
    # 1. Track host WDS_BIND_SUBSCRIPTION (0x00AF) value (1=PRIMARY, 2=SECONDARY) on internal client struct
    s = r1(
        s,
        '\tuint16_t host_af_txn;\n\tbool     host_af_pending;',
        '\tuint16_t host_af_txn;\n\tbool     host_af_pending;\n\tuint8_t  host_sub_id;',
        'qmux:add_host_sub_id',
    )
    s = r1(
        s,
        '\t} else if (msg_id == DADA_WDS_BIND_SUBSCRIPTION) {\n'
        '\t\tw->host_af_pending = true;\n'
        '\t\tw->host_af_txn = txn;',
        '\t} else if (msg_id == DADA_WDS_BIND_SUBSCRIPTION) {\n'
        '\t\tw->host_af_pending = true;\n'
        '\t\tw->host_af_txn = txn;\n'
        '\t\tv = qmi_tlv_find(tlvs, tlv_len, 0x01U, &vl);\n'
        '\t\tif (v != NULL && vl >= 4U) {\n'
        '\t\t\tuint32_t subv = bb_rd32(v);\n'
        '\t\t\tif (subv == 1U || subv == 2U) w->host_sub_id = (uint8_t)subv;\n'
        '\t\t}',
        'qmux:record_host_sub_id',
    )
    # 2. CRITICAL DUAL-SIM FIX: remove hardcoded mux == 4U ban so pdp_ip3 (SIM 0 IMS) binds cleanly
    #    while preserving original QOS 0x002b passthrough when TLV 0x11 is omitted (mux == 0).
    s = r1(
        s,
        '\t\tinvalid_mux = mux == 4U ||\n'
        '\t\t    (service == HAKIOS_BB_SVC_WDS && (mux == 0U || mux > QMUX_WDS_PDP_MAX));',
        '\t\t/* V103 DSDS: allow mux 1..4 for WDS & QOS (en1 auto-smoke disabled under dada_cc=1). */\n'
        '\t\tinvalid_mux = (service == HAKIOS_BB_SVC_WDS && (mux == 0U || mux > QMUX_WDS_PDP_MAX));',
        'qmux:unblock_mux4_dsds',
    )
    # 3. WMS IMS telemetry: recognize BOTH SIM 1 IMS (mux=2, bit 1) and SIM 0 IMS (mux=4, bit 3)
    s = r1(
        s,
        '\t\tif ((((uint32_t)st->notified_v4 | (uint32_t)st->notified_v6) & (1U << 1)) != 0U) {\n'
        '\t\t\tpdp1_up = 1U;\n'
        '\t\t} else {\n'
        '\t\t\tfor (uint32_t i = 0U; i < HAKIOS_BB_MAX_CLIENTS; i++) {\n'
        '\t\t\t\tif (st->wds[i].up != 0U && st->wds[i].mux_id == 2U) {',
        '\t\tif ((((uint32_t)st->notified_v4 | (uint32_t)st->notified_v6) & ((1U << 1) | (1U << 3))) != 0U) {\n'
        '\t\t\tpdp1_up = 1U;\n'
        '\t\t} else {\n'
        '\t\t\tfor (uint32_t i = 0U; i < HAKIOS_BB_MAX_CLIENTS; i++) {\n'
        '\t\t\t\tif (st->wds[i].up != 0U && (st->wds[i].mux_id == 2U || st->wds[i].mux_id == 4U)) {',
        'qmux:wms_dsds_ims_mux4',
    )
    return s


def patch_modem_v103(s: str) -> str:
    """Disable en1 auto-smoke under dada_cc=1 (frees mux=4 for SIM 0 IMS) and reserve [80..96 MiB) lowdma for FastRPC."""
    # The status publisher copies the full arrays, including the tail after NUL.
    for var, field in (('sbuf','uim_slots'),('cbuf','uim_cards')):
        decl = f'char {var}[sizeof(obs->{field})]'
        s = r1(s, decl + ';', decl + ' = {0};', 'modem:clear_' + field)
    # 1. Disable en1 auto-smoke stealing mux=4 when CommCenter bridge is active
    s = r1(
        s,
        '\t\tif (ctx->bb_bridge_active) {\n'
        '\t\t\tuint32_t active = __atomic_load_n(&mpss_ipa_pdp_want_v4, __ATOMIC_ACQUIRE) |\n'
        '\t\t\t    __atomic_load_n(&mpss_ipa_pdp_want_v6, __ATOMIC_ACQUIRE);\n'
        '\t\t\tif (ctx->ap_format.phase != DADA_FORMAT_READY || !mpss_cell_auto_ready(ctx) || (active & 1U)) {\n'
        '\t\t\t\tctx->en1_after = 0;\n'
        '\t\t\t\treturn;\n'
        '\t\t\t}\n'
        '\t\t\tif (!ctx->en1_after) ctx->en1_after = now + 15000U;\n'
        '\t\t\tif (now < ctx->en1_after) return;\n'
        '\t\t}',
        '\t\tif (ctx->bb_bridge_active) {\n'
        '\t\t\t/* V103 DSDS: CommCenter owns pdp_ip0..3 (mux 1..4); never auto-trigger en1 smoke on mux=4. */\n'
        '\t\t\tctx->en1_after = 0;\n'
        '\t\t\treturn;\n'
        '\t\t}',
        'modem:disable_en1_autosmoke_under_cc',
    )
    # 2. Disjoint 128 MiB lowdma map: [0..4M) Audio, [4..80M) Wi-Fi7, [80..96M) FastRPC, [96..128M) MPSS
    s = r1(
        s,
        '\treturn mb >= 120U ? 96U : 80U;',
        '\t/* V103: reserve [80..96 MiB) for ADSP FastRPC heap+staging so Wi-Fi7, FastRPC, and MPSS never overlap. */\n'
        '\treturn mb >= 120U ? 80U : 64U;',
        'modem:wifi_ceiling_80mb',
    )
    s = r1(
        s,
        '#ifndef HAKIOS_MODEM_M1_HOST_TEST\n'
        '\t\tuint64_t ceiling = d96f_wifi_ceiling_mb(lowdma_mb);\n'
        '\t\tif (ceiling == 0 || ceiling >= lowdma_mb) return false;\n'
        '\t\tsafe_floor = lowdma + (ceiling << 20);\n'
        '#else',
        '#ifndef HAKIOS_MODEM_M1_HOST_TEST\n'
        '\t\tuint64_t ceiling = d96f_wifi_ceiling_mb(lowdma_mb);\n'
        '\t\tif (ceiling == 0 || ceiling >= lowdma_mb) return false;\n'
        '\t\t/* V103: keep MPSS memshare floor at 96 MiB (>= ceiling + 16 MiB FastRPC window) on 128 MiB lowdma. */\n'
        '\t\tuint64_t mpss_floor_mb = (lowdma_mb >= 120U) ? 96ULL : ceiling;\n'
        '\t\tsafe_floor = lowdma + (mpss_floor_mb << 20);\n'
        '#else',
        'modem:mpss_floor_96mb',
    )
    return s


def patch_ipa_v103(s: str) -> str:
    """Apply fix42 UL batch flush + full Dual-SIM IMS mux 2/4 parity + Wave-56 congestion lock/reset."""
    # 1. Dual-SIM IMS wake/IRQ-coalesce disengage for BOTH mux=2 (pdp_ip1) and mux=4 (pdp_ip3) on single & batch TX
    old_volte_tx = '\tif (mux_id == 2u) {\n\t\t__atomic_fetch_add(&g_ipa.tx_ul_volte_imm, 1u, __ATOMIC_RELAXED);'
    new_volte_tx = '\tif (mux_id == 2u || mux_id == 4u) {\n\t\t__atomic_fetch_add(&g_ipa.tx_ul_volte_imm, 1u, __ATOMIC_RELAXED);'
    assert s.count(old_volte_tx) == 2, f'Expected 2 VoLTE TX mux==2 sites, got {s.count(old_volte_tx)}'
    s = s.replace(old_volte_tx, new_volte_tx)
    # 1b. Dual-SIM IMS: exempt mux=4 from bulk TX throttling, enable RTP voice tracking on UL & DL, and prioritize RX queue
    s = r1(
        s,
        '\tif (mux_id != 2u && g_ipa.tx_slots_in_use >= IPA_TX_BULK_HI_WM &&\n'
        '\t    ipa_volte_pdp1_active_now(now)) {',
        '\tif (mux_id != 2u && mux_id != 4u && g_ipa.tx_slots_in_use >= IPA_TX_BULK_HI_WM &&\n'
        '\t    ipa_volte_pdp1_active_now(now)) {',
        'ipa:dsds_exempt_mux4_bulk_throttle',
    )
    s = r1(
        s,
        '\tif (mux_id == 2u) dada_ipa_voice_packet(true, dada_ipa_is_rtp(dst + hdr_len, length));',
        '\tif (mux_id == 2u || mux_id == 4u) dada_ipa_voice_packet(true, dada_ipa_is_rtp(dst + hdr_len, length));',
        'ipa:dsds_ul_voice_pkt_mbuf',
    )
    s = r1(
        s,
        '\tif (mux_id == 2u) dada_ipa_voice_packet(true, dada_ipa_is_rtp(pkt, len));',
        '\tif (mux_id == 2u || mux_id == 4u) dada_ipa_voice_packet(true, dada_ipa_is_rtp(pkt, len));',
        'ipa:dsds_ul_voice_pkt_raw',
    )
    s = r1(
        s,
        '\tif (mux_id == 2u) {\n'
        '\t\tif (batch->pdp1_tail != NULL) {',
        '\tif (mux_id == 2u || mux_id == 4u) {\n'
        '\t\tif (batch->pdp1_tail != NULL) {',
        'ipa:dsds_rx_priority_queue_mux4',
    )
    s = r1(
        s,
        '\tif (mux_id == 2u) {\n'
        '\t\tenum ipa_pdp1_pkt_kind kind = ipa_pdp1_classify_pkt(pkt, len);',
        '\tif (mux_id == 2u || mux_id == 4u) {\n'
        '\t\tenum ipa_pdp1_pkt_kind kind = ipa_pdp1_classify_pkt(pkt, len);',
        'ipa:dsds_rx_voice_classify_mux4',
    )
    # 2. Wave-56 (nx789j 9c53b95): lock SIOCSIFCONGESTEDLINK/SIOCGIFCONGESTEDLINK & reset stale congestion latch
    s = r1(
        s,
        '#ifdef SIOCSIFCONGESTEDLINK\n'
        '\tcase SIOCSIFCONGESTEDLINK:\n'
        '\t\tif (ifr != NULL) {\n'
        '\t\t\tpdp->congested = (ifr->ifr_intval != 0);\n'
        '\t\t}\n'
        '\t\treturn 0;\n'
        '#endif\n'
        '#ifdef SIOCGIFCONGESTEDLINK\n'
        '\tcase SIOCGIFCONGESTEDLINK:\n'
        '\t\tif (ifr != NULL) {\n'
        '\t\t\tifr->ifr_intval = pdp->congested ? 1 : 0;\n'
        '\t\t}\n'
        '\t\treturn 0;\n'
        '#endif',
        '#ifdef SIOCSIFCONGESTEDLINK\n'
        '\tcase SIOCSIFCONGESTEDLINK:\n'
        '\t\tif (ifr != NULL) {\n'
        '\t\t\tbool cong = (ifr->ifr_intval != 0);\n'
        '\t\t\tipa_tx_lock();\n'
        '\t\t\tpdp->congested = cong;\n'
        '\t\t\tpdp->congested_since_ms = cong ? ipa_now_ms() : 0ULL;\n'
        '\t\t\tipa_tx_unlock();\n'
        '\t\t}\n'
        '\t\treturn 0;\n'
        '#endif\n'
        '#ifdef SIOCGIFCONGESTEDLINK\n'
        '\tcase SIOCGIFCONGESTEDLINK:\n'
        '\t\tif (ifr != NULL) {\n'
        '\t\t\tipa_tx_lock();\n'
        '\t\t\tifr->ifr_intval = pdp->congested ? 1 : 0;\n'
        '\t\t\tipa_tx_unlock();\n'
        '\t\t}\n'
        '\t\treturn 0;\n'
        '#endif',
        'ipa:wave56_congested_lock',
    )
    s = r1(
        s,
        '\tstruct ipa_pdp_ctx *pdp = &g_ipa.pdp[mux_id - 1u];\n'
        '\tuint32_t eff_mtu = 0u;\n'
        '\tipa_tx_lock();\n'
        '\tif (ip_ver == 4u) {',
        '\tstruct ipa_pdp_ctx *pdp = &g_ipa.pdp[mux_id - 1u];\n'
        '\tuint32_t eff_mtu = 0u;\n'
        '\tipa_tx_lock();\n'
        '\tbool was_any_up = pdp->v4_up || __atomic_load_n(&pdp->v6_up, __ATOMIC_ACQUIRE);\n'
        '\tif (ip_ver == 4u) {',
        'ipa:wave56_was_any_up',
    )
    # 3. Only clear voice-active state when BOTH IMS PDPs (mux=2 and mux=4) are down!
    s = r1(
        s,
        '\tif (mux_id == 2u && !any_up) {',
        '\tif (!any_up || (up && !was_any_up)) {\n'
        '\t\tpdp->congested = false;\n'
        '\t\tpdp->congested_since_ms = 0ULL;\n'
        '\t}\n'
        '\tbool other_ims_up = (mux_id == 2u)\n'
        '\t    ? (g_ipa.pdp[3].v4_up || __atomic_load_n(&g_ipa.pdp[3].v6_up, __ATOMIC_ACQUIRE))\n'
        '\t    : ((mux_id == 4u) ? (g_ipa.pdp[1].v4_up || __atomic_load_n(&g_ipa.pdp[1].v6_up, __ATOMIC_ACQUIRE)) : false);\n'
        '\tif ((mux_id == 2u || mux_id == 4u) && !any_up && !other_ims_up) {',
        'ipa:wave56_clear_cong_and_mux4',
    )
    return s


# ---------------------------------------------------------------------------
# 2. Wi-Fi 30s SCAN_TYPE_CACHED Deadlock & Settings Stall Fix (0 struct ABI change)
# ---------------------------------------------------------------------------

def patch_apple80211_v103(s: str) -> str:
    """Fix iOS 26.6.2 (23G90) SCAN_TYPE_CACHED async scan deadlock that stalled wifid & Preferences for 30s."""
    s = r1(
        s,
        '#define STALE_BSS_MS            60000u          /* omit held scan entries older than 60 s */',
        '#define STALE_BSS_MS            60000u          /* omit unjoined held scan entries older than 60 s */\n'
        '#define STALE_BSS_JOINED_MS     120000u         /* V103 Wave-56: omit joined neighbors older than 120 s */',
        'apple80211:stale_joined_ms',
    )
    s = r1(
        s,
        '\t\tstale_limit = joined ? 3600000u : STALE_BSS_MS;',
        '\t\tstale_limit = joined ? STALE_BSS_JOINED_MS : STALE_BSS_MS;',
        'apple80211:get_stale_limit',
    )
    s = r1(
        s,
        '\t/* scan_type == 3 (kScanTypeCached): IO80211 reads held results immediately without waiting on EVENT_SCAN_DONE. */\n'
        '\tif (scan_type == SCAN_TYPE_CACHED && redwood_sta_heard_count() > 0) {\n'
        '\t\tlck_mtx_lock(&apple80211_lock);\n'
        '\t\t*result_cursor_locked(proc_selfpid()) = 0;\n'
        '\t\tlck_mtx_unlock(&apple80211_lock);\n'
        '\t\terror = 0;\n'
        '\t\tgoto out;\n'
        '\t}',
        '\t/* V103 Wave-56: 23G90 _Apple80211ScanAsync sets asyncScanPending=1 and blocks wifid for 30s until\n'
        '\t * EVENT_SCAN_DONE arrives. Never early-return without scheduling redwood_sta_ask_scan(): set\n'
        '\t * skip_air=true when fresh neighbors exist so EVENT_SCAN_DONE fires asynchronously without stalling. */\n'
        '\tif (scan_type == SCAN_TYPE_CACHED && !what->skip_air) {\n'
        '\t\tunsigned n = redwood_sta_heard_count();\n'
        '\t\tif (n > 0) {\n'
        '\t\t\tstruct redwood_sta_bss *probe = kalloc_data(sizeof(*probe), Z_WAITOK);\n'
        '\t\t\tstruct redwood_sta_state *cur = kalloc_data(sizeof(*cur), Z_WAITOK | Z_ZERO);\n'
        '\t\t\tbool has_fresh = false;\n'
        '\t\t\tif (probe != NULL && cur != NULL) {\n'
        '\t\t\t\tredwood_sta_state(cur);\n'
        '\t\t\t\tbool joined = cur->phase >= REDWOOD_STA_JOINING;\n'
        '\t\t\t\tuint32_t stale_limit = joined ? STALE_BSS_JOINED_MS : STALE_BSS_MS;\n'
        '\t\t\t\tfor (unsigned i = 0; i < n; i++) {\n'
        '\t\t\t\t\tif (!redwood_sta_heard(i, probe)) continue;\n'
        '\t\t\t\t\tif (joined && memcmp(probe->bssid, cur->bss.bssid, 6) == 0) continue;\n'
        '\t\t\t\t\tif (probe->age_ms <= stale_limit) { has_fresh = true; break; }\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tif (probe != NULL) kfree_data(probe, sizeof(*probe));\n'
        '\t\t\tif (cur != NULL) kfree_data(cur, sizeof(*cur));\n'
        '\t\t\tif (has_fresh) what->skip_air = true;\n'
        '\t\t}\n'
        '\t}',
        'apple80211:cached_scan_async_fix',
    )
    return s


def patch_sta_v103(s: str) -> str:
    """Apply full Wave-56 skip_air preservation, POWER=0/if_down ECANCELED, post-join sync, and heard_at_ms aging."""
    s = r1(
        s,
        '#include <kern/kalloc.h>',
        '#include <kern/clock.h>\n#include <kern/kalloc.h>',
        'sta:clock_h',
    )
    s = r1(
        s,
        'static unsigned heard_count;',
        'static unsigned heard_count;\nstatic uint64_t heard_at_ms;\n\n'
        'static uint64_t\nsta_now_ms(void)\n{\n\tuint64_t ns = 0;\n'
        '\tabsolutetime_to_nanoseconds(mach_continuous_time(), &ns);\n\treturn ns / NSEC_PER_MSEC;\n}',
        'sta:heard_at_ms',
    )
    s = r1(
        s,
        'static void\nheard_one(const struct redwood_sta_bss *bss, __unused void *context)\n'
        '{\n\tlck_mtx_lock(&sta_lock);\n\tif (heard != NULL && heard_count < HEARD_MOST) {\n'
        '\t\theard[heard_count++] = *bss;\n\t}\n\tlck_mtx_unlock(&sta_lock);\n}',
        'static void\nheard_one(const struct redwood_sta_bss *bss, __unused void *context)\n'
        '{\n\tlck_mtx_lock(&sta_lock);\n\tif (heard != NULL && heard_count < HEARD_MOST) {\n'
        '\t\theard[heard_count++] = *bss;\n\t}\n\tlck_mtx_unlock(&sta_lock);\n}\n\n'
        'static void\nsta_pull_heard(const struct redwood_sta_ops *ops)\n{\n'
        '\tuint64_t snap_ms = sta_now_ms();\n'
        '\tlck_mtx_lock(&sta_lock);\n\theard_count = 0;\n\theard_at_ms = snap_ms;\n'
        '\tlck_mtx_unlock(&sta_lock);\n\tops->heard(heard_one, NULL);\n}',
        'sta:pull_heard_helper',
    )
    s = r1(
        s,
        '\t\t\tif (!power_on) {\n\t\t\t\tlck_mtx_lock(&sta_lock);\n\t\t\t\tsta_joined = false;\n\t\t\t\tlck_mtx_unlock(&sta_lock);',
        '\t\t\tif (!power_on) {\n\t\t\t\tlck_mtx_lock(&sta_lock);\n\t\t\t\tsta_joined = false;\n'
        '\t\t\t\theard_count = 0;\n\t\t\t\theard_at_ms = 0;\n\t\t\t\tlck_mtx_unlock(&sta_lock);',
        'sta:clear_heard_power_off',
    )
    # Rejoin fresh scan + post-join heard[] refresh (Wave-56)
    s = r1(
        s,
        '\t\t\t\t\tbzero(&fresh, sizeof(fresh));\n'
        '\t\t\t\t\t(void)ops->scan(&fresh);\n'
        '\t\t\t\t\tlck_mtx_lock(&sta_lock);\n'
        '\t\t\t\t\theard_count = 0;\n'
        '\t\t\t\t\tlck_mtx_unlock(&sta_lock);\n'
        '\t\t\t\t\tops->heard(heard_one, NULL);\n'
        '\t\t\t\t\tredwood_apple80211_event(REDWOOD_STA_SCAN_DONE, 0);\n'
        '\t\t\t\t\terror = ops->join(&join);\n'
        '\t\t\t\t}\n'
        '\t\t\t}',
        '\t\t\t\t\tbzero(&fresh, sizeof(fresh));\n'
        '\t\t\t\t\t(void)ops->scan(&fresh);\n'
        '\t\t\t\t\tsta_pull_heard(ops);\n'
        '\t\t\t\t\tredwood_apple80211_event(REDWOOD_STA_SCAN_DONE, 0);\n'
        '\t\t\t\t\terror = ops->join(&join);\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tif (ops->heard != NULL) {\n'
        '\t\t\t\tsta_pull_heard(ops);\n'
        '\t\t\t}',
        'sta:post_join_sync',
    )
    # Preserve heard[] when skip_air=true and heard_count > 0 so cached async scans return instantly without wiping
    s = r1(
        s,
        '\t\t} else if (do_scan) {\n'
        '\t\t\terror = ops->scan(&scan);\n'
        '\t\t\tlck_mtx_lock(&sta_lock);\n'
        '\t\t\theard_count = 0;\n'
        '\t\t\tlck_mtx_unlock(&sta_lock);\n'
        '\t\t\tops->heard(heard_one, NULL);\n'
        '\t\t\tredwood_apple80211_event(REDWOOD_STA_SCAN_DONE, error);',
        '\t\t} else if (do_scan) {\n'
        '\t\t\tbool pull = true;\n'
        '\t\t\terror = ops->scan(&scan);\n'
        '\t\t\tif (scan.skip_air) {\n'
        '\t\t\t\tlck_mtx_lock(&sta_lock);\n'
        '\t\t\t\tpull = (heard_count == 0);\n'
        '\t\t\t\tlck_mtx_unlock(&sta_lock);\n'
        '\t\t\t}\n'
        '\t\t\tif (pull) {\n'
        '\t\t\t\tsta_pull_heard(ops);\n'
        '\t\t\t}\n'
        '\t\t\tredwood_apple80211_event(REDWOOD_STA_SCAN_DONE, error);',
        'sta:skip_air_preserve',
    )
    # Reset heard_at_ms on detach & update on refresh_heard
    s = r1(s, '\t\theard_count = channel_count = 0;\n', '\t\theard_count = channel_count = 0;\n\t\theard_at_ms = 0;\n', 'sta:detach_heard_at')
    s = r1(
        s,
        '\tsta_reads++;\n\theard_count = 0;\n\tlck_mtx_unlock(&sta_lock);',
        '\tsta_reads++;\n\theard_count = 0;\n\theard_at_ms = sta_now_ms();\n\tlck_mtx_unlock(&sta_lock);',
        'sta:refresh_heard_at',
    )
    # Wave-56: emit REDWOOD_STA_SCAN_DONE(ECANCELED) when ask_power(false) drops queued scans (fixes 30s toggle stall!)
    s = r1(
        s,
        'int\nredwood_sta_ask_power(bool on)\n{\n\tlck_mtx_lock(&sta_lock);',
        'int\nredwood_sta_ask_power(bool on)\n{\n\tunsigned dropped_scans = 0;\n\tlck_mtx_lock(&sta_lock);',
        'sta:ask_power_decl',
    )
    s = r1(
        s,
        '\t\tasked_join = asked_leave = false;\n'
        '\t\tasked_scans_head = asked_scans_count = 0;\n'
        '\t\tpower_report_pending = false;           /* the join never runs; "power off" is said on its own */\n'
        '\t} else {\n'
        '\t\tif_down_wifid_powered_off = false;\n'
        '\t}\n'
        '\tlck_mtx_unlock(&sta_lock);\n'
        '\tthread_wakeup((event_t)&sta_ops);',
        '\t\tasked_join = asked_leave = false;\n'
        '\t\tdropped_scans = asked_scans_count;\n'
        '\t\tasked_scans_head = asked_scans_count = 0;\n'
        '\t\theard_count = 0;\n'
        '\t\theard_at_ms = 0;\n'
        '\t\tpower_report_pending = false;           /* the join never runs; "power off" is said on its own */\n'
        '\t} else {\n'
        '\t\tif_down_wifid_powered_off = false;\n'
        '\t}\n'
        '\tlck_mtx_unlock(&sta_lock);\n'
        '\tif (dropped_scans > 0) {\n'
        '\t\tredwood_apple80211_event(REDWOOD_STA_SCAN_DONE, ECANCELED);\n'
        '\t}\n'
        '\tthread_wakeup((event_t)&sta_ops);',
        'sta:ask_power_ecanceled',
    )
    # Wave-56: emit REDWOOD_STA_SCAN_DONE(ECANCELED) when if_flags(false) drops queued scans
    s = r1(
        s,
        '\tbool wake = false;\n\tbool was_on, was_joined, susp, rejoin = false, pwr_restore = false;',
        '\tbool wake = false;\n\tbool was_on, was_joined, susp, rejoin = false, pwr_restore = false;\n\tunsigned dropped_scans = 0;',
        'sta:if_flags_decl',
    )
    s = r1(
        s,
        '\t\t\tbzero(&asked_join_what, sizeof(asked_join_what));\n'
        '\t\t\tasked_scans_head = asked_scans_count = 0;',
        '\t\t\tbzero(&asked_join_what, sizeof(asked_join_what));\n'
        '\t\t\tdropped_scans = asked_scans_count;\n'
        '\t\t\tasked_scans_head = asked_scans_count = 0;',
        'sta:if_flags_count',
    )
    s = r1(
        s,
        '\tlck_mtx_unlock(&sta_lock);\n'
        '\tprintf("sta: if_flags up=%d',
        '\tlck_mtx_unlock(&sta_lock);\n'
        '\tif (dropped_scans > 0) {\n'
        '\t\tredwood_apple80211_event(REDWOOD_STA_SCAN_DONE, ECANCELED);\n'
        '\t}\n'
        '\tprintf("sta: if_flags up=%d',
        'sta:if_flags_ecanceled',
    )
    # Wave-56: advance bss->age_ms by elapsed snapshot age in redwood_sta_heard() so cached BSS entries expire properly
    s = r1(
        s,
        'bool\nredwood_sta_heard(unsigned index, struct redwood_sta_bss *bss)\n'
        '{\n\tbool there;\n\n'
        '\tlck_mtx_lock(&sta_lock);\n'
        '\tif ((there = index < heard_count)) {\n'
        '\t\t*bss = heard[index];\n'
        '\t}\n'
        '\tlck_mtx_unlock(&sta_lock);\n'
        '\treturn there;\n}',
        'bool\nredwood_sta_heard(unsigned index, struct redwood_sta_bss *bss)\n'
        '{\n\tbool there;\n\tuint64_t snap_ms = 0;\n\n'
        '\tlck_mtx_lock(&sta_lock);\n'
        '\tif ((there = index < heard_count)) {\n'
        '\t\t*bss = heard[index];\n'
        '\t\tsnap_ms = heard_at_ms;\n'
        '\t}\n'
        '\tlck_mtx_unlock(&sta_lock);\n'
        '\tif (there && snap_ms != 0ULL) {\n'
        '\t\tuint64_t now = sta_now_ms();\n'
        '\t\tif (now > snap_ms) {\n'
        '\t\t\tuint64_t age = (uint64_t)bss->age_ms + (now - snap_ms);\n'
        '\t\t\tbss->age_ms = age > 0xffffffffULL ? 0xffffffffu : (uint32_t)age;\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn there;\n}',
        'sta:heard_age_advance',
    )
    return s


# ---------------------------------------------------------------------------
# 3. Display Fast-Swipe Hold2 (fix32) + Signed Clip Guard (K90 9f09817)
# ---------------------------------------------------------------------------

def camera_swipe(s: str) -> str:
    s = r1(s, 'static bool down[MAX_OBJECTS];',
           'static uint32_t dada_manual_touch;\nstatic bool down[MAX_OBJECTS];', 'cam:touch')
    s = r1(s, '\t\t\tdown[i] = true;',
           '\t\t\t__atomic_store_n(&dada_manual_touch, 1, __ATOMIC_RELAXED);\n\t\t\tdown[i] = true;', 'cam:manual')
    # Red Magic's bright idle interval is 6 ms, with 2 s of fast polling after contact.
    # Dada's Synaptics controller cannot use the Goodix interrupt latch.
    s = r1(s, 'return *idle < 80u ? base : (dark ? 16000u : 12000u);',
           'return *idle < 80u ? base : (dark ? 16000u : 6000u);', 'touch:bright_idle')
    s = r1(s, '\t\t{\n\t\t\tuint64_t loop_ms = touch_now_ms();',
           '\t\tuint64_t loop_ms = touch_now_ms();\n\t\t{', 'touch:one_poll_clock')
    s = r1(s, 'uint32_t wait_us = any_down ? 250u : d97_touch_wait(&idle, poll_us, active, dark);',
           r'''uint64_t age_ms = dada_last_contact_ms ? loop_ms - dada_last_contact_ms : UINT64_MAX;
		bool recent = !dark && age_ms < 2000u;
		uint32_t wait_us = d97_touch_wait(&idle, poll_us, active, dark);
		if (any_down) {
			/* A long press still needs keepalives but not 4000 empty polls per second. */
			wait_us = poll_us == 2000u && loop_ms - dada_last_move_ms >= 40u ? poll_us : 250u;
		} else if (recent && wait_us > poll_us) {
			wait_us = poll_us;
		}''', 'touch:contact_cadence')
    s = r1(s, 'uint32_t post_x = touch_hold_en ? touch_hold_report(',
           r'''bool stationary = down[i] && x == (touch_hold_en ? hold_state[i].x : last_x[i]) &&
			    y == (touch_hold_en ? hold_state[i].y : last_y[i]);
			dada_last_contact_ms = now_ms;
			if (!stationary) dada_last_move_ms = now_ms;
			uint32_t post_x = touch_hold_en ? touch_hold_report(''', 'touch:raw_before_nudge')
    s = r1(s, 'redwood_touch_post(REDWOOD_TOUCH_MOVE, i, hx, hold_state[i].y);',
           'redwood_touch_post_stationary(i, hx, hold_state[i].y);', 'touch:quiet_hold')
    # Test-only arm on a pair of opposite manual swipes. A new touch cancels replay.
    s = r1(s, 'static uint32_t dada_manual_touch;', r'''static uint32_t dada_manual_touch, dada_input_seq, dada_arm_seq;
static uint32_t dada_origin_x, dada_origin_y;
static int dada_direction;
static uint64_t dada_last_up;
uint64_t dada_motion_tick;
static uint64_t dada_last_contact_ms, dada_last_move_ms;
extern void redwood_touch_post_stationary(uint32_t, uint32_t, uint32_t);
''', 'desktop:state')
    anchor = 'redwood_touch_post(down[i] ? REDWOOD_TOUCH_MOVE : REDWOOD_TOUCH_DOWN, i, post_x, y);'
    s = r1(s, anchor, r'''__atomic_add_fetch(&dada_input_seq, 1u, __ATOMIC_RELAXED);
			if (!down[i] && i == 0) {
				dada_origin_x = post_x;
				dada_origin_y = y;
			}
			if (stationary) redwood_touch_post_stationary(i, post_x, y);
			else ''' + anchor, 'desktop:motion')
    anchor = '\n\t\t\tredwood_touch_post(REDWOOD_TOUCH_UP, i, last_x[i], last_y[i]);'
    s = r1(s, anchor, anchor + r'''
			uint32_t seq = __atomic_add_fetch(&dada_input_seq, 1u, __ATOMIC_RELAXED);
			int dx = (int)last_x[i] - (int)dada_origin_x;
			int dy = (int)last_y[i] - (int)dada_origin_y;
			int dir = dx > 19660 ? 1 : dx < -19660 ? -1 : 0;
			
			if (i != 0 || dada_origin_y < 32000 || dada_origin_y > 51500 || dy < -4600 || dy > 4600) dir = 0;
			if (dir && dir == -dada_direction && now_ms - dada_last_up < 1600)
				__atomic_store_n(&dada_arm_seq, seq, __ATOMIC_RELEASE);
			dada_direction = dir;
			dada_last_up = now_ms;''', 'desktop:arm')
    anchor = 'static void\ndada_autoswipe_thread('
    s = r1(s, anchor, r'''extern bool hakios_dada_camera_streaming(void);
extern bool hakios_dada_panel_is_off(void) __attribute__((weak));
extern uint64_t hakios_fb_presented(uint64_t *, uint64_t *);
extern void dada_clock_sample(uint32_t *);
uint32_t dada_bench_round;
uint64_t dada_bench_start;
uint64_t dada_bench_up;
uint32_t dada_flow_enabled;
uint32_t dada_bench_seq;

/* Test-only telemetry. Never accept input through sysctl. */
#include <sys/sysctl.h>
static int
sysctl_dada_uiflow SYSCTL_HANDLER_ARGS
{
    #pragma unused(oidp, arg1, arg2)
    extern bool redwood_input_panel_is_dark(void);
    int flags = 0;
    if (__atomic_load_n(&dada_flow_enabled, __ATOMIC_ACQUIRE)) {
        flags = 1 | (hakios_dada_camera_streaming() ? 2 : 0)
                  | (__atomic_load_n(&dada_input_seq, __ATOMIC_ACQUIRE) ? 4 : 0)
                  | ((redwood_input_panel_is_dark() || (hakios_dada_panel_is_off && hakios_dada_panel_is_off())) ? 8 : 0)
                  | (hakios_fb_presented(NULL, NULL) >= 440 ? 16 : 0)
                  | (__atomic_load_n(&dada_bench_round, __ATOMIC_ACQUIRE) ? 32 : 0);
    }
    return SYSCTL_OUT(req, &flags, sizeof(flags));
}
SYSCTL_PROC(_hw, OID_AUTO, dada_uiflow, CTLTYPE_INT | CTLFLAG_RD | CTLFLAG_LOCKED,
    NULL, 0, sysctl_dada_uiflow, "I", "Dada UI test state");

static void
dada_test_lock_button(void)
{
	redwood_touch_post(REDWOOD_BUTTON_DOWN, REDWOOD_BUTTON_LOCK, 0, 0);
	delay_for_interval(88, NSEC_PER_MSEC);
	redwood_touch_post(REDWOOD_BUTTON_UP, REDWOOD_BUTTON_LOCK, 0, 0);
}

static bool
dada_drag_cancel(uint32_t seq)
{
	return __atomic_load_n(&dada_input_seq, __ATOMIC_ACQUIRE) != seq ||
	    hakios_dada_camera_streaming() || (hakios_dada_panel_is_off && hakios_dada_panel_is_off());
}

static void
dada_drag_test(bool twice)
{
	/* Dada desktop trace. Endpoints are rounded percentages. Old logs lack MOVE times. */
	static const int path[][4] = {
		{87,65,45,67}, {79,61,43,64}, {87,61,38,63}, {50,71,95,69},
		{83,66,40,69}, {45,70,91,69}, {55,68,96,67}, {78,71,33,72},
		{80,70,35,75}, {54,73,97,71}, {44,76,96,76}
	};
	uint32_t seq = 0;
	for (unsigned t = 0; t < 1200; t++) {
		seq = __atomic_load_n(&dada_arm_seq, __ATOMIC_ACQUIRE);
		if (seq && !dada_drag_cancel(seq)) {
			delay_for_interval(650, NSEC_PER_MSEC);
			if (!dada_drag_cancel(seq)) break;
		}
		seq = 0;
		delay_for_interval(100, NSEC_PER_MSEC);
	}
	if (!seq) return;
	unsigned count = sizeof(path) / sizeof(path[0]);
	for (unsigned j = 0; j < count * (twice ? 2u : 1u); j++) {
		if (dada_drag_cancel(seq)) break;
		const int *p = path[j % count];
		int x = p[0]*65535/100, y = p[1]*65535/100;
		int steps = 16 + (int)(j % 4u) * 3;
		__atomic_store_n(&dada_bench_start, mach_absolute_time(), __ATOMIC_RELAXED);
		__atomic_store_n(&dada_bench_round, j+1, __ATOMIC_RELEASE);
		redwood_touch_post(REDWOOD_TOUCH_DOWN, 9, x, y);
		for (int i = 1; i <= steps; ++i) {
			delay_for_interval(8, NSEC_PER_MSEC);
			if (dada_drag_cancel(seq)) break;
			x = (p[0]*steps + (p[2]-p[0])*i)*65535/(100*steps);
			y = (p[1]*steps + (p[3]-p[1])*i)*65535/(100*steps);
			redwood_touch_post(REDWOOD_TOUCH_MOVE, 9, x, y);
		}
		redwood_touch_post(REDWOOD_TOUCH_UP, 9, x, y);
		delay_for_interval(160, NSEC_PER_MSEC);
		__atomic_store_n(&dada_bench_round, 0, __ATOMIC_RELEASE);
		delay_for_interval(190 + 55 * (j % 3), NSEC_PER_MSEC);
	}
	say("uibench: done\n");
}
static void
dada_camera_swipe(__unused void *arg, __unused wait_result_t wr)
{
	uint32_t mode = 0;
	if (PE_parse_boot_argn("camst", &mode, sizeof(mode)) && (mode == 3 || mode == 4)) {
		dada_drag_test(mode == 4);
		return;
	}
	/* Test-only: launch the lock-screen camera by a single horizontal gesture. */
	for (unsigned t = 0; t < 800; t++) {
		if (hakios_fb_presented(NULL, NULL) >= 440) break;
		delay_for_interval(50, NSEC_PER_MSEC);
	}
	if (hakios_fb_presented(NULL, NULL) < 440) return;
	delay_for_interval(300, NSEC_PER_MSEC);
	if (__atomic_load_n(&dada_manual_touch, __ATOMIC_RELAXED) || hakios_dada_camera_streaming() ||
	    (hakios_dada_panel_is_off && hakios_dada_panel_is_off())) {
		say("camui: skipped, touch, camera active or panel dark\n");
		return;
	}
	say("camui: left swipe\n");
	uint32_t x = 56700;
	redwood_touch_post(REDWOOD_TOUCH_DOWN, 9, x, 34400);
	for (uint32_t i = 1; i <= 20; ++i) {
		delay_for_interval(11, NSEC_PER_MSEC);
		if (__atomic_load_n(&dada_manual_touch, __ATOMIC_RELAXED)) break;
		x -= 2400;
		redwood_touch_post(REDWOOD_TOUCH_MOVE, 9, x, 34400);
	}
	delay_for_interval(10, NSEC_PER_MSEC);
	redwood_touch_post(REDWOOD_TOUCH_UP, 9, x, 34400);
	for (int pass = 0; pass < 2; ++pass) {
		delay_for_interval(pass ? 9 : 12, NSEC_PER_SEC);
		if (__atomic_load_n(&dada_manual_touch, __ATOMIC_RELAXED)) return;
		if (!hakios_dada_camera_streaming() ||
		    (hakios_dada_panel_is_off && hakios_dada_panel_is_off())) break;
		say("camui: switch %d\n", pass);
		redwood_touch_post(REDWOOD_TOUCH_DOWN, 9, 55500, 57500);
		delay_for_interval(62, NSEC_PER_MSEC);
		redwood_touch_post(REDWOOD_TOUCH_UP, 9, 55500, 57500);
	}
	delay_for_interval(8, NSEC_PER_SEC);
	if (__atomic_load_n(&dada_manual_touch, __ATOMIC_RELAXED)) return;
	if (!hakios_dada_panel_is_off || !hakios_dada_panel_is_off()) {
		say("camui: close via lock\n");
		dada_test_lock_button();
	}
	for (unsigned i = 0; i < 40 && hakios_dada_camera_streaming(); i++)
		delay_for_interval(100, NSEC_PER_MSEC);
	say("camui: camera stopped=%d\n", !hakios_dada_camera_streaming());
}

''' + anchor, 'cam:swipe')
    anchor = '\tif (PE_parse_boot_argn("autoswipe", &autoswipe, sizeof(autoswipe)) && autoswipe &&'
    return r1(s, anchor, r'''	uint32_t camst = 0;
	if (PE_parse_boot_argn("camst", &camst, sizeof(camst)) && camst == 5)
        __atomic_store_n(&dada_flow_enabled, 1u, __ATOMIC_RELEASE);
    if (camst >= 2 && camst <= 4 &&
	    kernel_thread_start(dada_camera_swipe, NULL, &thread) == KERN_SUCCESS) {
		thread_deallocate(thread);
	}
''' + anchor, 'cam:swipe-gate')


def patch_dpu_poll_v105(s: str) -> str:
    s = r1(s, 'static bool\nflush_taken(uint32_t limit_us)',
           'static bool\nflush_taken_legacy(uint32_t limit_us)', 'dpu:legacy_poll')
    key = 'static inline int\ndada_dpu_zc_select_slot('
    poll = Path(__file__).with_name('dpu_poll.inc').read_text(encoding='utf8')
    return r1(s, key, poll + '\n' + key, 'dpu:adaptive_poll')


def patch_fb_v103(s: str) -> str:
    # A touch or panel wake can rearm the call after the old one was dequeued.
    # XNU snapshots param1 on dequeue. Discard only that superseded callback.
    anchor = 'thread_call_enter_delayed_with_leeway(fVSyncCall, NULL, fVSyncTime,'
    assert s.count(anchor) == 3, 'fb:vsync_deadlines'
    s = s.replace(anchor, 'thread_call_enter_delayed_with_leeway(fVSyncCall, (thread_call_param_t)(uintptr_t)fVSyncTime, fVSyncTime,')
    s = r1(s, 'thread_call_enter_delayed(fVSyncCall, fVSyncTime);',
           'thread_call_enter1_delayed(fVSyncCall, (thread_call_param_t)(uintptr_t)fVSyncTime, fVSyncTime);', 'fb:vsync_normal')
    anchor = 'vsyncFired(thread_call_param_t self, thread_call_param_t unused)'
    assert s.count(anchor) == 2, 'fb:vsync_callback'
    s = s.replace(anchor, anchor.replace('unused', 'due'))
    s = r1(s, 'self)->vsync();', 'self)->vsync((uint64_t)(uintptr_t)due);', 'fb:vsync_forward')
    s = r1(s, 'void vsync(void);', 'void vsync(uint64_t due);', 'fb:vsync_decl')
    s = r1(s, 'IOMobileFramebufferUserClient::vsync(void)', 'IOMobileFramebufferUserClient::vsync(uint64_t due)', 'fb:vsync_impl')
    s = r1(s, '\tnow = fVSyncTime;\n\tif (fClosed || fCallbacks[kFBNotifyVSync]',
           """\tif (due != fVSyncTime) {
		IOLockUnlock(fLock);
		return;
	}
	now = fVSyncTime;
	if (fClosed || fCallbacks[kFBNotifyVSync]""", 'fb:vsync_superseded')
    # Port replacement drops the old send right after unlocking. Hold our own
    # reference while delivering outside fLock, as in the optional time callback.
    anchor = '\t\tsetAsyncReference64(ref, fPorts[kFBNotifyVSync],'
    s = r1(s, anchor, """\t\tport = ipc_port_copy_send_mqueue(fPorts[kFBNotifyVSync]);
		if (port && port != (mach_port_t)~(uintptr_t)0)
			setAsyncReference64(ref, port,""", 'fb:vsync_copy')
    s = r1(s, 'io_user_reference_t args[6];\n\tuint64_t now;', 'io_user_reference_t args[6];\n\tmach_port_t port = MACH_PORT_NULL;\n\tuint64_t now;', 'fb:vsync_port')
    s = r1(s, '\t\tsend = true;\n\t\tarmVSync();','\t\tsend = port && port != (mach_port_t)~(uintptr_t)0;\n\t\tarmVSync();', 'fb:vsync_send')
    anchor = 'sendAsyncResult64WithOptions(ref, kIOReturnSuccess, args, 6, kIOUserNotifyOptionCanDrop);'
    s = r1(s, anchor, anchor + '\n\t\tipc_port_release_send(port);', 'fb:vsync_release')
    s = r1(s, 's->drawn & 0xff', '__atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE) & 0xff', 'fb:drawn_trace')
    s = r1(s, 'surfaces[0]->sid, surfaces[0]->drawn);', 'surfaces[0]->sid, __atomic_load_n(&surfaces[0]->drawn, __ATOMIC_ACQUIRE));', 'fb:drawn_stat')
    """Add fix32 fScanHold2, K90 9f09817 signed drawLayer clip, and lockless hakios_fb_presented() for Wave-73."""
    # 1. fix32 gDdHold2 3-stage surface retirement (only if not already present)
    if 'gDdHold2' not in s and 'fScanRetiringSurface = prev;' in s:
        s = r1(
            s,
            'static TUNABLE(uint32_t, gFilter, "fb_filter", 1);',
            'static TUNABLE(uint32_t, gFilter, "fb_filter", 1);\n'
            'static TUNABLE(uint32_t, gDdHold2, "dadascan_dd_hold2", 1);\n'
            'static MiniIOSurface * gDdHold2Surf;',
            'fb:add_hold2_tunable',
        )
        s = r1(
            s,
            '\t\t\tfScanRetiringSurface = prev;\n'
            '\t\t\tfRetiringID = swapID;',
            '\t\t\tif (gDdHold2 != 0u) {\n'
            '\t\t\t\tMiniIOSurface * drop = gDdHold2Surf;\n'
            '\t\t\t\tgDdHold2Surf = prev;\n'
            '\t\t\t\tfScanRetiringSurface = drop;\n'
            '\t\t\t} else {\n'
            '\t\t\t\tfScanRetiringSurface = prev;\n'
            '\t\t\t}\n'
            '\t\t\tfRetiringID = swapID;',
            'fb:wire_hold2_retire',
        )
    # 2. K90 9f09817: signed [0, fPanelWidth/fPanelHeight] clamp in drawLayer() (eliminates unsigned wraparound)
    s = r1(
        s,
        '\tif (px1 <= px0 || py1 <= py0) {\n\t\treturn;\n\t}',
        '\tif (px1 <= px0 || py1 <= py0) {\n\t\treturn;\n\t}\n'
        '\t/* V103 (K90 9f09817): reject off-panel layers before unsigned cast wraparound. */\n'
        '\tif (px1 <= 0 || py1 <= 0 || px0 >= (int32_t)fPanelWidth || py0 >= (int32_t)fPanelHeight) {\n'
        '\t\treturn;\n'
        '\t}',
        'fb:k90_signed_clip_guard',
    )
    # 3. V103q (Wave-73): export lockless presented frame/GPU-wait/late counters for hakios_dada_cpu.c
    s = r1(
        s,
        'static TUNABLE(uint32_t, gFilter, "fb_filter", 1);',
        'static TUNABLE(uint32_t, gFilter, "fb_filter", 1);\n'
        'static TUNABLE(uint32_t, gDadaCamTest, "camst", 0);\n'
        'extern "C" uint32_t dada_bench_round, dada_bench_seq;\n'
        'extern "C" uint64_t dada_bench_start, dada_bench_up;\n'
        'extern "C" bool hakios_dada_camera_streaming(void);\n'
        'static volatile uint64_t gFbPresentedFrames;\n'
        'static volatile uint64_t gFbPresentedWaitTicks;\n'
        'static volatile uint64_t gFbPresentedSlow;',
        'fb:w73_presented_globals',
    )
    s = r1(
        s,
        '\t\t\tfStatSwapsLate += fSwapTime != 0 && now - fSwapTime > period && now - fSwapTime < pause;',
        '\t\t\tbool swapLate = (fSwapTime != 0 && now - fSwapTime > period && now - fSwapTime < pause);\n'
        '\t\t\tfStatSwapsLate += swapLate;\n'
        '\t\t\tif (swapLate) {\n'
        '\t\t\t\t__atomic_add_fetch(&gFbPresentedSlow, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t}',
        'fb:w73_count_slow',
    )
    s = r1(
        s,
        '\tfStatWaiting += ready - began;',
        '\tuint64_t waitTicks = ready - began;\n'
        '\tfStatWaiting += waitTicks;\n'
        '\t__atomic_add_fetch(&gFbPresentedWaitTicks, waitTicks, __ATOMIC_RELAXED);',
        'fb:w73_count_wait',
    )
    s = r1(
        s,
        '\tfSwapsShown++;',
        r'''	if (gDadaCamTest >= 3 && gDadaCamTest <= 5) {
		static uint32_t lastPass, over12, over18, over26, worst, total;
		static uint64_t prev;
		uint32_t seq = __atomic_load_n(&dada_bench_seq, __ATOMIC_ACQUIRE);
		uint32_t pass = __atomic_load_n(&dada_bench_round, __ATOMIC_ACQUIRE);
		const uint64_t start = micros(__atomic_load_n(&dada_bench_start, __ATOMIC_RELAXED));
		const uint64_t stamp = micros(mach_absolute_time());
        if (gDadaCamTest == 5) {
            const uint64_t up = __atomic_load_n(&dada_bench_up, __ATOMIC_ACQUIRE);
            if (up && stamp > micros(up) + 160000) pass = 0;
        }
		__atomic_thread_fence(__ATOMIC_ACQUIRE);
		if (!(seq & 1u) && seq == __atomic_load_n(&dada_bench_seq, __ATOMIC_RELAXED) &&
		    (!pass || stamp >= start)) {
		if (lastPass != pass) {
			if (pass) IOLog("uifirst: pass=%u us=%llu\n", pass, stamp - start);
			if (lastPass) IOLog("uidelta: pass=%u n=%u >12=%u >18=%u >26=%u max=%u\n",
			    lastPass, total, over12, over18, over26, worst);
			lastPass = pass;
			total = over12 = over18 = over26 = worst = 0;
		} else if (pass) {
			const uint32_t gap = (uint32_t)(stamp - prev);
			total++;
			over12 += gap > 12000;
			over18 += gap > 18000;
			over26 += gap > 26000;
			if (gap > worst) worst = gap;
		}
		prev = stamp;
		}
	}
	if (gDadaCamTest == 2) {
		static uint64_t prev, maxGap;
		static unsigned n, h18, h26, h35, paused, transitions, probes;
		static uint32_t lastPixels[6];
		const uint64_t stamp = micros(mach_absolute_time());
		const uint64_t gap = prev ? stamp - prev : 0;
		prev = stamp;
		if (gap >= 100000) paused++;
		else {
			if (gap > maxGap) maxGap = gap;
			h18 += gap > 18000; h26 += gap > 26000; h35 += gap > 35000;
		}
		MiniIOSurface *p = fScanLiveSurface;
		if (hakios_dada_camera_streaming() && p && p->pixels() && p->info.bytesPerElement == 4 &&
		    p->info.width == fWidth && p->info.height == fHeight && p->info.bytesPerRow >= fWidth * 4u &&
		    (uint64_t)p->info.offset + (uint64_t)p->info.bytesPerRow * fHeight <= p->info.allocSize) {
			bool different = false;
			unsigned k = 0;
			for (unsigned iy = 4; iy <= 5; iy++) {
				for (unsigned ix = 4; ix <= 6; ix++) {
					const uint32_t *at = (const uint32_t *)(void *)(p->pixels() +
					    (size_t)(fHeight * iy / 10) * p->info.bytesPerRow + 4 * (fWidth * ix / 10));
					surfaceMemoryWriteBack(at, 4);
					const uint32_t v = *(volatile const uint32_t *)at;
					different |= lastPixels[k] != v;
					lastPixels[k++] = v;
				}
			}
			if (probes && different) transitions++;
			probes++;
		}
		if (++n >= 120) {
			IOLog("camui: shown=%u t=%llu >18=%u >26=%u >35=%u pause=%u max=%llu probes=%u changes=%u\n",
			    fSwapsShown, stamp, h18, h26, h35, paused, maxGap, probes, transitions);
			n = h18 = h26 = h35 = paused = transitions = probes = 0;
			maxGap = 0;
		}
	}
	fSwapsShown++;
'''
        '\t__atomic_add_fetch(&gFbPresentedFrames, 1ull, __ATOMIC_RELAXED);',
        'fb:w73_count_frames',
    )
    s = r1(
        s,
        'extern "C" void hakios_fb_panel_wake(void);',
        'extern "C" uint64_t hakios_fb_presented(uint64_t *wait_out, uint64_t *slow_out);\n'
        'uint64_t\n'
        'hakios_fb_presented(uint64_t *wait_out, uint64_t *slow_out)\n'
        '{\n'
        '\tif (wait_out != NULL) {\n'
        '\t\t*wait_out = __atomic_load_n(&gFbPresentedWaitTicks, __ATOMIC_RELAXED);\n'
        '\t}\n'
        '\tif (slow_out != NULL) {\n'
        '\t\t*slow_out = __atomic_load_n(&gFbPresentedSlow, __ATOMIC_RELAXED);\n'
        '\t}\n'
        '\treturn __atomic_load_n(&gFbPresentedFrames, __ATOMIC_RELAXED);\n'
        '}\n\n'
        'extern "C" void hakios_fb_panel_wake(void);',
        'fb:w73_export_presented',
    )
    # 4. V103u (dada-v79-work): never stamp fShown[slot].drawn until presentation actually succeeds
    #    (aborted MiniIOSurfaceDrawn timeout / panel_is_off / scanout<0 / panel_busy must not poison fShown!),
    #    and tighten sustained static-surface re-swap spin (stale_streak >= 4 -> 500 us) while preserving
    #    full 12/6/2 ms protection for genuine GPU-race swaps (stale_streak 0..3).
    s = r1(
        s,
        'static inline uint32_t\n'
        'fb_stale_wait_budget_ms(uint32_t hz, uint32_t stale_streak)\n'
        '{\n'
        '\tuint32_t base_ms = hz >= 110u ? 12u : (hz >= 55u ? 24u : 33u);\n'
        '\tif (stale_streak >= 2u) {\n'
        '\t\treturn 2u;\n'
        '\t}\n'
        '\tif (stale_streak == 1u) {\n'
        '\t\treturn base_ms / 2u;\n'
        '\t}\n'
        '\treturn base_ms;\n'
        '}',
        'static inline uint32_t\n'
        'fb_stale_wait_budget_ms(uint32_t hz, uint32_t stale_streak)\n'
        '{\n'
        '\tuint32_t base_ms = hz >= 110u ? 12u : (hz >= 55u ? 24u : 33u);\n'
        '\tif (stale_streak >= 4u) {\n'
        '\t\treturn 1u;\n'
        '\t}\n'
        '\tif (stale_streak >= 2u) {\n'
        '\t\treturn 2u;\n'
        '\t}\n'
        '\tif (stale_streak == 1u) {\n'
        '\t\treturn base_ms / 2u;\n'
        '\t}\n'
        '\treturn base_ms;\n'
        '}',
        'fb:v103u_stale_budget_streak4',
    )
    s = r1(
        s,
        '\tuint32_t layers = 0;\n'
        '\tMiniIOSurface * recorded = NULL;\n'
        '\tbool report;',
        '\tuint32_t layers = 0;\n'
        '\tuint32_t observed[SWAP_LAYERS] = {};\n'
        '\tMiniIOSurface * recorded = NULL;\n'
        '\tbool report;',
        'fb:v103u_observed_decl',
    )
    s = r1(
        s,
        '\t\tif (slot == SHOWN_SLOTS) {\n'
        '\t\t\tslot = fShownNext++ % SHOWN_SLOTS;\n'
        '\t\t\tfShown[slot].sid = s->sid;\n'
        '\t\t\tfShown[slot].staleStreak = 0;\n'
        '\t\t}\n'
        '\t\tfShown[slot].drawn = curDrawn;',
        '',
        'fb:v103u_defer_fshown_record',
    )
    s = r1(s, 'MiniIOSurfaceDrawn(surfaces[layer], SWAP_GPU_MS)',
           'MiniIOSurfaceDrawn(surfaces[layer], SWAP_GPU_MS, observed[layer])',
           'fb:record_completed_draw')
    s = r1(
        s,
        '\tdrawn = mach_absolute_time();\n'
        '\tif (recorded != NULL) {',
        '\t/* V103u (dada-v79): commit fShown only after presentation succeeds so aborted swaps never poison freshness. */\n'
        '\tfor (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {\n'
        '\t\tMiniIOSurface * s = surfaces[layer];\n'
        '\t\tif (s == NULL || !fb_should_wait_stale_w33(updatedMask, layer)) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tunsigned slot = 0;\n'
        '\t\twhile (slot < SHOWN_SLOTS && fShown[slot].sid != s->sid) {\n'
        '\t\t\tslot++;\n'
        '\t\t}\n'
        '\t\tif (slot == SHOWN_SLOTS) {\n'
        '\t\t\tslot = fShownNext++ % SHOWN_SLOTS;\n'
        '\t\t\tfShown[slot].sid = s->sid;\n'
        '\t\t\tfShown[slot].staleStreak = 0;\n'
        '\t\t}\n'
        '\t\tfShown[slot].drawn = observed[layer];\n'
        '\t}\n'
        '\tdrawn = mach_absolute_time();\n'
        '\tif (recorded != NULL) {',
        'fb:v103u_commit_fshown_after_present',
    )
    motion = Path(__file__).with_name('dada_motion.h').read_text(encoding='utf8')
    stamp = 'static volatile uint64_t gFBLastPresentAbs;'
    s = r1(s, stamp, motion + '\nstatic volatile uint64_t gFBLastActivePresentAbs;\n'
           'static volatile uint32_t gFBActiveFastStreak;\n' + stamp, 'fb:motion_state')
    a = s.index('\t/* v54: something moves again:')
    b = s.index('\n}', a)
    s = s[:a] + r"""	/* Wave 58. Delayed producers must not move the clock backwards. */
	uint64_t prevP = __atomic_load_n(&gFBLastPresentAbs, __ATOMIC_RELAXED);
	while (prevP < now && !__atomic_compare_exchange_n(&gFBLastPresentAbs, &prevP, now,
	    false, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {}
	if (prevP >= now) return;
	uint64_t gapNs = UINT64_MAX, ageNs = UINT64_MAX;
	uint64_t touchAbs = __atomic_load_n(&redwood_touch_activity, __ATOMIC_RELAXED);
	if (prevP) absolutetime_to_nanoseconds(now - prevP, &gapNs);
	if (touchAbs) absolutetime_to_nanoseconds(now > touchAbs ? now - touchAbs : 0, &ageNs);
	uint32_t streak = __atomic_load_n(&gFBActiveFastStreak, __ATOMIC_RELAXED);
	bool active = !prevP || dada_active_present(gapNs, ageNs, &streak);
	__atomic_store_n(&gFBActiveFastStreak, streak, __ATOMIC_RELAXED);
	if (active) {
		uint64_t last = __atomic_load_n(&gFBLastActivePresentAbs, __ATOMIC_RELAXED);
		while (last < now && !__atomic_compare_exchange_n(&gFBLastActivePresentAbs, &last, now,
		    false, __ATOMIC_RELEASE, __ATOMIC_RELAXED)) {}
		if (__atomic_load_n(&gFBVsyncSlowed, __ATOMIC_ACQUIRE)) fbVsyncKickAsync();
	}""" + s[b:]
    wake = '__atomic_store_n(&gFBLastPresentAbs, mach_absolute_time(), __ATOMIC_RELAXED);'
    assert s.count(wake) == 2
    s = s.replace(wake, 'uint64_t wakeNow = mach_absolute_time();\n'
                  '\t\t__atomic_store_n(&gFBLastPresentAbs, wakeNow, __ATOMIC_RELAXED);\n'
                  '\t\t__atomic_store_n(&gFBLastActivePresentAbs, wakeNow, __ATOMIC_RELEASE);\n'
                  '\t\t__atomic_store_n(&gFBActiveFastStreak, 0u, __ATOMIC_RELAXED);')
    s = r1(s, 'uint64_t lastP = __atomic_load_n(&gFBLastPresentAbs, __ATOMIC_RELAXED);',
           'uint64_t lastP = __atomic_load_n(&gFBLastActivePresentAbs, __ATOMIC_ACQUIRE);', 'fb:active_present')
    # Dada blanks by setting brightness to zero while the physical panel stays on.
    # Enable long sleeps only with a registered client wake path. Queue the wake
    # outside the input lock, even if a timer is in the process of slowing down.
    s = r1(s, 'extern "C" uint64_t redwood_touch_activity;',
           'extern "C" uint64_t redwood_touch_activity;\n'
           'extern "C" bool redwood_input_panel_is_dark(void);\n'
           'extern "C" void dada_fb_backlight_wake(void);\n'
           'extern "C" void dada_fb_backlight_wake(void) { fbVsyncKickAsync(); }', 'fb:backlight_wake')
    s = r1(s, 'uint64_t period_ns = fb_vsync_period_ns(false, refreshHz());',
           'bool dark = gFBWakeFastVsync && gFBClientsLock != NULL && gFBKickCall != NULL &&\n'
           '\t    redwood_input_panel_is_dark();\n'
           '\tuint64_t period_ns = fb_vsync_period_ns(dark, refreshHz());', 'fb:dark_ticks')
    s = r1(s, 'if (!hakios_dada_panel_is_off()) {\n\t\thakios_fb_panel_wake();',
           'if (!hakios_dada_panel_is_off() && !redwood_input_panel_is_dark()) {\n'
           '\t\thakios_fb_panel_wake();', 'fb:skip_dark_kick')
    # V104. Adapt the K90 23G90 frame-info protocol. Dada exposes the
    # actual flush completion, but has no validated K90 tear-check registers.
    s = r1(s, '#include <IOKit/IOUserClient.h>', '#include <IOKit/IOUserClient.h>\n'
           '#include <IOKit/IOKitServer.h>', 'fb:message_port')
    s = r1(s, '#define kFBNotifyVSync', '#define kFBNotifyFrameInfo 3u\n#define kFBNotifyVSync', 'fb:frame_type')
    s = r1(s, 'static void fbVsyncKickAsync(void);', r"""static void fbVsyncKickAsync(void);
static TUNABLE(uint32_t, gDadaFrameInfo, "fbfi", 0);
static void dadaFrameLatched(uint32_t swap, uint64_t when);
""", 'fb:frame_toggle')
    s = r1(s, '\t\tbool latched = hakios_dada_scanout_wait_latch(12000);\n'
           '\t\t__atomic_fetch_add(&fScanZcLatchWait, mach_absolute_time() - latchBegan, __ATOMIC_RELAXED);',
           '\t\tbool latched = hakios_dada_scanout_wait_latch(12000);\n'
           '\t\tuint64_t completed = mach_absolute_time();\n'
           '\t\t__atomic_fetch_add(&fScanZcLatchWait, completed - latchBegan, __ATOMIC_RELAXED);',
           'fb:latch_time')
    s = r1(s, '\t\tIOLockWakeup(fRetireLock, &fRetireDoneGen, false);\n\t\tIOLockUnlock(fRetireLock);',
           '\t\tIOLockWakeup(fRetireLock, &fRetireDoneGen, false);\n\t\tIOLockUnlock(fRetireLock);\n'
           '\t\tif (latched && targetSwapID && gDadaFrameInfo && !redwood_input_panel_is_dark())\n'
           '\t\t\tdadaFrameLatched(targetSwapID, completed);', 'fb:finish_before_notify')
    s = r1(s, '\tvoid claimSwapClient(void);', '\tuint32_t fDadaFrameMask;\n\tvoid claimSwapClient(void);', 'fb:mask')
    s = r1(s, '\tfbRegisterClient(this);', '\tfDadaFrameMask = 0;\n\tfbRegisterClient(this);', 'fb:clear_mask')
    s = r1(s, '\tIOMobileFramebuffer * owner(void) const', r"""	bool wantsDadaTime() const { return __atomic_load_n(&fDadaFrameMask, __ATOMIC_ACQUIRE) != 0; }
	void dadaSendTime(uint32_t swap, uint64_t ticks);
	IOMobileFramebuffer * owner(void) const""", 'fb:frame_methods')
    s = r1(s, 'static void\nfbRegisterClient(', r"""/* Only subscribe to Presentation_time. The two halves are the wire format
 * used by QuartzCore. Never send while holding a display or registry lock. */
void
IOMobileFramebufferUserClient::dadaSendTime(uint32_t swap, uint64_t ticks)
{
	OSAsyncReference64 ref = {};
	mach_port_t port = MACH_PORT_NULL;
	IOLockLock(fLock);
	if (!fClosed && wantsDadaTime() && fCallbacks[kFBNotifyFrameInfo] &&
	    fPorts[kFBNotifyFrameInfo] && fPorts[kFBNotifyFrameInfo] != (mach_port_t)~(uintptr_t)0) {
		port = ipc_port_copy_send_mqueue(fPorts[kFBNotifyFrameInfo]);
		if (port && port != (mach_port_t)~(uintptr_t)0)
			setAsyncReference64(ref, port, fCallbacks[kFBNotifyFrameInfo], fRefcons[kFBNotifyFrameInfo], fTask);
	}
	IOLockUnlock(fLock);
	if (!port || port == (mach_port_t)~(uintptr_t)0) return;
	io_user_reference_t payload[4] = { 0x80000001u, swap, (uint32_t)ticks, ticks >> 32 };
	IOReturn result = sendAsyncResult64WithOptions(ref, kIOReturnSuccess, payload, 4, kIOUserNotifyOptionCanDrop);
	ipc_port_release_send(port);
	static uint64_t sent, dropped;
	if (result == kIOReturnSuccess) {
		uint64_t n = __atomic_add_fetch(&sent, 1ull, __ATOMIC_RELAXED);
		if (n == 1 || (n & 1023ull) == 0)
			IOLog("dada: frameinfo sent=%llu dropped=%llu swap=%u\n", (unsigned long long)n,
			    (unsigned long long)__atomic_load_n(&dropped, __ATOMIC_RELAXED), swap);
	} else {
		__atomic_add_fetch(&dropped, 1ull, __ATOMIC_RELAXED);
	}
}

static void
dadaFrameLatched(uint32_t swap, uint64_t when)
{
	if (!gFBClientsLock) return;
	IOMobileFramebufferUserClient *clients[kFBMaxTrackedClients];
	unsigned count = 0;
	IOLockLock(gFBClientsLock);
	for (unsigned i = 0; i < kFBMaxTrackedClients; i++) {
		IOMobileFramebufferUserClient *c = gFBClients[i];
		if (!c || !c->wantsDadaTime()) continue;
		c->retain();
		clients[count++] = c;
	}
	IOLockUnlock(gFBClientsLock);
	uint64_t ticks = absolutetime_to_continuoustime(when);
	for (unsigned i = 0; i < count; ++i) {
		clients[i]->dadaSendTime(swap, ticks);
		clients[i]->release();
	}
}

static void
fbRegisterClient(""", 'fb:clock_delivery')
    s = r1(s, '\tcase kFBMethodRequestPowerChange:\n\tcase kFBMethodChangeFrameInfo:\n\t\treturn kIOReturnSuccess;',
           r"""	case kFBMethodRequestPowerChange:
		return kIOReturnSuccess;
	case kFBMethodChangeFrameInfo:
		if (args->scalarInputCount >= 2 && in[0] == kFBNotifyFrameInfo) {
			__atomic_store_n(&fDadaFrameMask, gDadaFrameInfo ? (uint32_t)(in[1] & 1u) : 0u, __ATOMIC_RELEASE);
		}
		return kIOReturnSuccess;""", 'fb:frame_mask')
    a = s.index('\tcase kFBMethodSupportedFrameInfo:')
    b = s.index('\tcase kFBMethodGetBlock:', a)
    s = s[:a] + r"""	case kFBMethodSupportedFrameInfo: {
		bool supported = gDadaFrameInfo && gFBClientsLock && fOwner && fOwner->fScan && fOwner->fRetireStarted;
		if (args->scalarOutputCount) {
			args->scalarOutputCount = supported && args->scalarOutputCount >= 2 ? 2 : 1;
			out[0] = supported ? 1 : 0;
			if (args->scalarOutputCount == 2) out[1] = 0;
		}
		if (args->structureOutput && args->structureOutputSize) {
			bzero(args->structureOutput, args->structureOutputSize);
			if (supported) strlcpy((char *)args->structureOutput, "Presentation_time", args->structureOutputSize);
		}
		return kIOReturnSuccess;
	}

""" + s[b:]
    # Use the existing two-slot queue and its lock for the submission time.
    s = r1(s, 'unsigned        fSwapFirst, fSwapsWaiting;', '''unsigned        fSwapFirst, fSwapsWaiting;
	uint64_t        fDadaSubmit[SWAP_QUEUE];''', 'desktop:slots')
    s = r1(s, '\t\t\t\tfSwapsWaiting++;', '\t\t\t\tfDadaSubmit[slot] = now;\n\t\t\t\tfSwapsWaiting++;', 'desktop:arrival')
    anchor = 'uint32_t updatedMask = fSwapUpdatedMask[fSwapFirst];'
    s = r1(s, anchor, anchor+'\n\t\tuint64_t arrival = fDadaSubmit[fSwapFirst];', 'desktop:read')
    for k in ('void show(', 'IOMobileFramebuffer::show('):
        signature = k + 'const uint8_t * swap, MiniIOSurface ** surfaces, uint32_t updatedMask, bool *pending'
        s = r1(s, signature, signature+', uint64_t arrival', 'desktop:'+k)
    s = r1(s, 'show(swap, surfaces, updatedMask, &pending);', 'show(swap, surfaces, updatedMask, &pending, arrival);', 'desktop:pass')
    s = r1(s, 'const uint64_t traceStale = traceStart != 0 ? mach_absolute_time() : 0;',
           'const uint64_t traceStale = mach_absolute_time();', 'desktop:stale')
    anchor = '\t\t\t\tfGestureFrameTimes[bucket]++;'
    s = r1(s, anchor, anchor+r'''
				if ((gFBTrace || gDadaCamTest >= 3) && nanos >= 18) {
					const uint64_t start = ready - waitTicks;
					const uint64_t cut = arrival < fLastFrame ? fLastFrame : arrival;
					if (cut <= start) {
						IOLog("dada: drag swap=%u gap=%llu submit=%llu queue=%llu stale=%llu gpu=%llu beat=%llu\n",
						    swapWord(swap, SWAP_ID), micros(began-fLastFrame), micros(cut-fLastFrame),
						    micros(start-cut), micros(traceStale-start), micros(ready-traceStale), micros(began-ready));
					}
				}''', 'desktop:delay')
    anchor = 'dadaFrameLatched(targetSwapID, completed);'
    s = r1(s, anchor, anchor+r'''
		const uint64_t touch = __atomic_load_n(&redwood_touch_activity, __ATOMIC_RELAXED);
		static uint64_t previous = 0;
		uint64_t gapUs = previous ? micros(completed - previous) : 0;
		if ((gFBTrace || gDadaCamTest >= 3) && touch && completed >= touch && micros(completed-touch) < 500000 &&
		    (!latched || (gapUs >= 18000 && gapUs < 90000)))
			IOLog("dada: latch swap=%u gap=%llu wait=%llu ok=%u\n", targetSwapID, gapUs,
			    micros(completed-latchBegan), (unsigned)latched);
		if (latched) previous = completed;''', 'desktop:latch')
    # All objects in this routine exist before the first error branch.
    anchor = 'attributes == NULL || product == NULL || timings == NULL || colors == NULL || none == NULL) {\n\t\treturn;'
    s = r1(s, anchor, anchor.replace('return;', 'goto releaseModes;'), 'fb:mode_alloc_failure')
    s = r1(s, '\tOSSafeReleaseNULL(timings);',
           'releaseModes:\n\tOSSafeReleaseNULL(timings);', 'fb:mode_release')
    s = r1(s, 'if (ids[l] != 0 && !has[l]) {',
           'if ((ids[l] != 0 && !has[l]) || (has[l] && !surfaces[l]->pixels())) {',
           'fb:reject_unmapped')
    s = r1(s, 'if (sx < 0 || sy < 0 || (uint32_t) (sx + sw) > s->info.width || (uint32_t) (sy + sh) > s->info.height)',
           'if (sx < 0 || sy < 0 || sw <= 0 || sh <= 0 || (uint64_t)sx + sw > s->info.width || (uint64_t)sy + sh > s->info.height)',
           'fb:clip_source')
    for axis, length in (('dx','dw'),('dy','dh')):
        s = r1(s, f'(int64_t) ({axis} + {length}) * fPanel',
               f'((int64_t){axis} + {length}) * fPanel', 'fb:clip_' + axis)
    # nx789j uses priority 85 for the presenter, copy workers and latch reaper.
    # -1 resolves to kernel_task->priority in thread_create_internal.
    anchor = 'int hakios_dada_scanout_init('
    s = r1(s, anchor, 'kern_return_t kernel_thread_start_priority(thread_continue_t, void *, integer_t, thread_t *);\n' + anchor, 'fb:priority_decl')
    anchor = 'static TUNABLE(uint32_t, gVSyncTrace, "fb_vsync_trace", 0);'
    s = r1(s, anchor, anchor + '\nstatic TUNABLE(uint32_t, gFBPriority85, "fb85", 1);', 'fb:priority_switch')
    for entry in ('presenterMain', 'latchReaperMain', 'helperMain'):
        s = r1(s, f'kernel_thread_start(&IOMobileFramebuffer::{entry}, this, &thread)',
               f'kernel_thread_start_priority(&IOMobileFramebuffer::{entry}, this, gFBPriority85 ? 85 : -1, &thread)',
               'fb:priority_' + entry)
    # Keep the normal fast path. Allow a missed refresh to complete within
    # two 120 Hz periods before falling back to Dada's deferred release.
    s = r1(s, '\t\tbool latched = hakios_dada_scanout_wait_latch(12000);\n\t\tuint64_t completed',
           '\t\tbool latched = hakios_dada_scanout_wait_latch(gFBPriority85 ? 18000 : 12000);\n\t\tuint64_t completed',
           'fb:async_second_refresh')
    return s


# ---------------------------------------------------------------------------
# 4. Performance: SM8750 UFS 4.0 31-Slot + Poller Yield/Sleep + 1 MiB UPL (Wave-61)
#    + K90 750a52c Solid-State / Throttle Mask / VFS Transfer & Queue Limits
# ---------------------------------------------------------------------------

def patch_ufshc_h_v103(s: str) -> str:
    """Expose UFSHC_PRD_MAX, UFSHC_PRDT_ENTRIES, and ufshc_queue_depth() for VFS I/O limits (K90 750a52c)."""
    s = r1(
        s,
        'bool ufshc_available(void);',
        '#define UFSHC_PRD_MAX         (256u << 10)\n'
        '#define UFSHC_PRDT_ENTRIES    64u\n\n'
        'bool ufshc_available(void);\n'
        'uint32_t ufshc_queue_depth(void);',
        'ufshc_h:k90_750a52c_limits',
    )
    return s


def patch_ufs_v103(s: str) -> str:
    """Wave-61 1 MiB UPL + K90 750a52c solid-state throttle mask (15 ms tier-2) & VFS transfer/queue limits."""
    s = r1(
        s,
        '\t\tmax_io = (uint64_t)ufshc_slot_buffer_bytes();',
        '\t\t/* V103 Wave-61: 1 MiB UPL width in native 31-slot mode (4x 256 KiB parallel slots). */\n'
        '\t\tmax_io = ufs_native_on ? ((uint64_t)ufshc_slot_buffer_bytes() * 4ULL) : (uint64_t)ufshc_slot_buffer_bytes();\n'
        '\t\tif (max_io > (1ULL << 20)) max_io = (1ULL << 20);',
        'ufs:wave61_1mb_upl',
    )
    # V103q (K90 750a52c): report shared disk0 throttle mask, non-virtual internal SSD, segment & queue limits
    # on BOTH UFS_HFS_MINOR (/private/var) AND regular partitions (/dev/ufs_darwin System) so XNU picks 15 ms tier-2 throttle.
    s = r1(
        s,
        '\t\tcase DKIOCISSOLIDSTATE:\n'
        '\t\t\t*(uint32_t *)data = 1u;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETMAXBLOCKCOUNTREAD:\n'
        '\t\tcase DKIOCGETMAXBLOCKCOUNTWRITE:\n'
        '\t\t\t*(uint64_t *)data = max_io / ufs_hfs_bsize;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETMAXBYTECOUNTREAD:\n'
        '\t\tcase DKIOCGETMAXBYTECOUNTWRITE:\n'
        '\t\t\t*(uint64_t *)data = max_io;\n'
        '\t\t\treturn 0;',
        '\t\tcase DKIOCISSOLIDSTATE:\n'
        '\t\t\t*(uint32_t *)data = 1u;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETTHROTTLEMASK:\n'
        '\t\t\t*(uint64_t *)data = 1ULL;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCISVIRTUAL:\n'
        '\t\t\t*(uint32_t *)data = 0u;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETLOCATION:\n'
        '\t\t\t*(uint64_t *)data = DK_LOCATION_INTERNAL;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETMAXBLOCKCOUNTREAD:\n'
        '\t\tcase DKIOCGETMAXBLOCKCOUNTWRITE:\n'
        '\t\t\t*(uint64_t *)data = max_io / ufs_hfs_bsize;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETMAXBYTECOUNTREAD:\n'
        '\t\tcase DKIOCGETMAXBYTECOUNTWRITE:\n'
        '\t\t\t*(uint64_t *)data = max_io;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETMAXSEGMENTCOUNTREAD:\n'
        '\t\tcase DKIOCGETMAXSEGMENTCOUNTWRITE:\n'
        '\t\t\t*(uint64_t *)data = UFSHC_PRDT_ENTRIES;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETMAXSEGMENTBYTECOUNTREAD:\n'
        '\t\tcase DKIOCGETMAXSEGMENTBYTECOUNTWRITE:\n'
        '\t\t\t*(uint64_t *)data = UFSHC_PRD_MAX;\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETMINSEGMENTALIGNMENTBYTECOUNT:\n'
        '\t\t\t*(uint64_t *)data = sizeof(uint32_t);\n'
        '\t\t\treturn 0;\n'
        '\t\tcase DKIOCGETCOMMANDPOOLSIZE:\n'
        '\t\t\t*(uint32_t *)data = (ufs_native_on && ufshc_queue_depth() > 0u) ? ufshc_queue_depth() : 1u;\n'
        '\t\t\treturn 0;',
        'ufs:k90_750a52c_hfs_ioctls',
    )
    s = r1(
        s,
        '\tcase DKIOCISSOLIDSTATE:\n'
        '\t\t*(uint32_t *)data = 1u;\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCGETMAXBLOCKCOUNTREAD:\n'
        '\t\t*(uint64_t *)data = ufs_buffer_size / ufs_bsize[part];\n'
        '\t\treturn 0;',
        '\tcase DKIOCISSOLIDSTATE:\n'
        '\t\t*(uint32_t *)data = 1u;\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCGETTHROTTLEMASK:\n'
        '\t\t*(uint64_t *)data = 1ULL;\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCISVIRTUAL:\n'
        '\t\t*(uint32_t *)data = 0u;\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCGETLOCATION:\n'
        '\t\t*(uint64_t *)data = DK_LOCATION_INTERNAL;\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCGETMAXBLOCKCOUNTREAD:\n'
        '\tcase DKIOCGETMAXBLOCKCOUNTWRITE:\n'
        '\t\t*(uint64_t *)data = ufs_buffer_size / ufs_bsize[part];\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCGETMAXBYTECOUNTREAD:\n'
        '\tcase DKIOCGETMAXBYTECOUNTWRITE:\n'
        '\t\t*(uint64_t *)data = ufs_buffer_size;\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCGETMAXSEGMENTCOUNTREAD:\n'
        '\tcase DKIOCGETMAXSEGMENTCOUNTWRITE:\n'
        '\t\t*(uint64_t *)data = UFSHC_PRDT_ENTRIES;\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCGETMAXSEGMENTBYTECOUNTREAD:\n'
        '\tcase DKIOCGETMAXSEGMENTBYTECOUNTWRITE:\n'
        '\t\t*(uint64_t *)data = UFSHC_PRD_MAX;\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCGETMINSEGMENTALIGNMENTBYTECOUNT:\n'
        '\t\t*(uint64_t *)data = sizeof(uint32_t);\n'
        '\t\treturn 0;\n'
        '\tcase DKIOCGETCOMMANDPOOLSIZE:\n'
        '\t\t*(uint32_t *)data = (ufs_native_on && ufs_lun[part] != 0xff && ufshc_queue_depth() > 0u) ? ufshc_queue_depth() : 1u;\n'
        '\t\treturn 0;',
        'ufs:k90_750a52c_part_ioctls',
    )
    return s


def patch_ufshc_v103(s: str) -> str:
    """Wave-61: write slot cap (16/31 so >=15 slots stay free for UI/APFS reads), poller 1ms sleep, page-aligned UEFI map."""
    s = r1(
        s,
        '#include <vm/vm_kern_xnu.h>  /* xnu-12377: KMA_*/kmem_alloc moved to the internal header */',
        '#include <vm/vm_kern_xnu.h>  /* xnu-12377: KMA/kmem_alloc moved to the internal header */',
        'ufshc:fix_nested_comment',
    )
    s = r1(
        s,
        '#define SLOTS               32                  /* this kernel\'s list */',
        '#define SLOTS               32                  /* this kernel\'s list */\n'
        '#define UFSHC_WRITE_MAX_INFLIGHT 16u            /* V103 Wave-61: keep >=15 slots free for UI/APFS reads */\n'
        '#define UFSHC_POLLER_SPIN_US     1000u          /* V103 Wave-61: yield <=1ms, then sleep during slow NAND GC */',
        'ufshc:wave61_defines',
    )
    s = r1(
        s,
        '\t\t/* until one of them is done, or another waiter comes */\n'
        '\t\twhile (((db = hc_read(UFSHC_UTRLDBR)) & waiting) == waiting && hc_waiting == waiting) {\n'
        '\t\t\thc_poller_polls++;\n'
        '\t\t\t__builtin_arm_yield();\n'
        '\t\t}',
        '\t\t/* V103 Wave-61: tight-yield up to 1 ms, then 1 ms sleep during slow NAND GC/flush */\n'
        '\t\t{\n'
        '\t\t\tuint64_t poll_t0 = mach_absolute_time();\n'
        '\t\t\twhile (((db = hc_read(UFSHC_UTRLDBR)) & waiting) == waiting && hc_waiting == waiting) {\n'
        '\t\t\t\thc_poller_polls++;\n'
        '\t\t\t\tuint64_t elapsed_ns = 0;\n'
        '\t\t\t\tabsolutetime_to_nanoseconds(mach_absolute_time() - poll_t0, &elapsed_ns);\n'
        '\t\t\t\tif (elapsed_ns >= (uint64_t)UFSHC_POLLER_SPIN_US * 1000ULL) {\n'
        '\t\t\t\t\tdelay_for_interval(1, NSEC_PER_MSEC);\n'
        '\t\t\t\t\tpoll_t0 = mach_absolute_time();\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\t__builtin_arm_yield();\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}',
        'ufshc:wave61_poller_sleep',
    )
    s = r1(
        s,
        '\tuint32_t head = 0, tail = 0, per = hc_slot_buffer / BLOCK;\n'
        '\tint error = 0;\n\n'
        '\tif (!hc_usable || !hc_in || hc_dead || hc_closed || !hc_write_enabled) {\n'
        '\t\treturn EROFS;\n'
        '\t}\n'
        '\tif (len == 0 || (offset % BLOCK) != 0 || (len % BLOCK) != 0) {\n'
        '\t\treturn EINVAL;\n'
        '\t}\n'
        '\twhile ((len > 0 && error == 0) || head != tail) {\n'
        '\t\twhile (len > 0 && error == 0 && tail - head < SLOTS) {',
        '\tuint32_t head = 0, tail = 0, per = hc_slot_buffer / BLOCK;\n'
        '\tuint32_t wcap = UFSHC_WRITE_MAX_INFLIGHT;\n'
        '\tint error = 0;\n\n'
        '\tif (!hc_usable || !hc_in || hc_dead || hc_closed || !hc_write_enabled) {\n'
        '\t\treturn EROFS;\n'
        '\t}\n'
        '\tif (len == 0 || (offset % BLOCK) != 0 || (len % BLOCK) != 0) {\n'
        '\t\treturn EINVAL;\n'
        '\t}\n'
        '\twhile ((len > 0 && error == 0) || head != tail) {\n'
        '\t\twhile (len > 0 && error == 0 && tail - head < wcap) {',
        'ufshc:wave61_write_cap',
    )
    s = r1(
        s,
        '\t\thc_uefi_map_pa = uefi_pa & ~(uint64_t)PAGE_MASK;\n'
        '\t\thc_uefi_map_size = PAGE_SIZE;\n'
        '\t\thc_uefi_map_va = ml_io_map_unmappable((vm_offset_t)hc_uefi_map_pa, PAGE_SIZE, VM_WIMG_WCOMB);',
        '\t\thc_uefi_map_pa = uefi_pa & ~(uint64_t)PAGE_MASK;\n'
        '\t\thc_uefi_map_size = round_page((uefi_pa & (uint64_t)PAGE_MASK) + 0x2000ULL);\n'
        '\t\thc_uefi_map_va = ml_io_map_unmappable((vm_offset_t)hc_uefi_map_pa, (vm_size_t)hc_uefi_map_size, VM_WIMG_WCOMB);',
        'ufshc:wave61_uefi_map_size',
    )
    s = r1(
        s,
        'uint32_t\nufshc_slot_buffer_bytes(void)\n{\n\treturn hc_slot_buffer;\n}',
        'uint32_t\nufshc_slot_buffer_bytes(void)\n{\n\treturn hc_slot_buffer;\n}\n\n'
        'uint32_t\nufshc_queue_depth(void)\n{\n\treturn hc_nslots;\n}',
        'ufshc:k90_750a52c_queue_depth',
    )
    return s


# ---------------------------------------------------------------------------
# 5. Performance: APFS O(N) Hash-Cookie readdir + VNODE_READDIR_EXTENDED (K90 70be165)
# ---------------------------------------------------------------------------

def stage_apfs_readdir_v103(ov: Path) -> None:
    """Copy K90 70be165 apfs_lib_readdir.inc & apfs_vnops_readdir.inc (preserving dada D97C/CommCenter synth d_type!) and patch apfs_lib.h/c, apfs_vnops.c, apfs_vfsops.c."""
    apfs_dir = ov / 'bsd/miscfs/apfs'
    (apfs_dir / 'apfs_lib_readdir.inc').write_text(
        (K90_APFS / 'apfs_lib_readdir.inc').read_text(encoding='utf-8'),
        encoding='utf-8',
        newline='\n',
    )
    vn_inc = (K90_APFS / 'apfs_vnops_readdir.inc').read_text(encoding='utf-8')
    vn_inc = (
        '#ifndef apfs_graft_ino\n#define apfs_graft_ino(am, id) ((void)(am), (id))\n#endif\n'
        '#ifndef apfs_lock_shared\n#define apfs_lock_shared(am) apfs_lock(am)\n#endif\n'
        '#ifndef apfs_unlock_shared\n#define apfs_unlock_shared(am) apfs_unlock(am)\n#endif\n'
    ) + vn_inc
    # CRITICAL: Preserve Xiaomi 15 D97C_LINK (DT_LNK) and CommCenter/abm-helper/camera/v53 jobs (DT_REG) in synthetic entries,
    # skip shadowed override entries that already exist on disk (no duplicates), and substitute override inode IDs in
    # apfs_readdir_cb() so readdir() d_ino matches lookup()/stat() st_ino for overridden files like V53.plist!
    vn_inc = r1(
        vn_inc,
        '\treturn apfs_rd_push(rc, name, name_len, file_id, d_type, cookie);',
        '\tif (rc->rd_am->am_nsynth > 0) {\n'
        '\t\tconst struct apfs_synth *ov = apfs_synth_find(rc->rd_am, rc->rd_dir_id, name, name_len);\n'
        '\t\tif (ov != NULL && ov->override) {\n'
        '\t\t\tfile_id = ov->id;\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn apfs_rd_push(rc, name, name_len, file_id, d_type, cookie);',
        'apfs_vnops_readdir:override_dino',
    )
    vn_inc = r1(
        vn_inc,
        '\tstruct apfs_mount *rd_am;       /* whose identifiers the entries carry (apfs_graft_ino) */',
        '\tstruct apfs_mount *rd_am;       /* whose identifiers the entries carry (apfs_graft_ino) */\n'
        '\tuint64_t    rd_dir_id;          /* V103: parent dir obj_id for override d_ino resolution */',
        'apfs_vnops_readdir:rd_dir_id_field',
    )
    vn_inc = r1(
        vn_inc,
        '\trc.rd_am = am;',
        '\trc.rd_am = am;\n\trc.rd_dir_id = an->an_id;',
        'apfs_vnops_readdir:rd_dir_id_init',
    )
    vn_inc = r1(
        vn_inc,
        '\t\tfor (i = synth_start; error == 0 && i < am->am_nsynth; i++) {\n'
        '\t\t\tif (am->am_synth[i].parent == an->an_id) {\n'
        '\t\t\t\terror = apfs_rd_push(&rc, am->am_synth[i].name,\n'
        '\t\t\t\t    strlen(am->am_synth[i].name), am->am_synth[i].id, DT_DIR,\n'
        '\t\t\t\t    synth_base + (uint64_t)i);\n'
        '\t\t\t}\n'
        '\t\t}',
        '\t\tfor (i = synth_start; error == 0 && i < am->am_nsynth; i++) {\n'
        '\t\t\tif (am->am_synth[i].parent == an->an_id) {\n'
        '\t\t\t\tconst struct apfs_synth *sy = &am->am_synth[i];\n'
        '\t\t\t\tif (sy->shadowed) continue;\n'
        '\t\t\t\tconst char *entry = d97c_name(sy);\n'
        '\t\t\t\terror = apfs_rd_push(&rc, entry, strlen(entry), sy->id,\n'
        '\t\t\t\t    sy->id == D97C_LINK ? DT_LNK : (cc_job(sy->id) ? DT_REG : DT_DIR),\n'
        '\t\t\t\t    synth_base + (uint64_t)i);\n'
        '\t\t\t}\n'
        '\t\t}',
        'apfs_vnops_readdir:preserve_dada_synth_types',
    )
    (apfs_dir / 'apfs_vnops_readdir.inc').write_text(vn_inc, encoding='utf-8', newline='\n')

    # 1. apfs_lib.h: declare apfs_dir_hashed_cb and apfs_readdir_from (matching k90 exact signature)
    lib_h_p = apfs_dir / 'apfs_lib.h'
    lib_h = lib_h_p.read_text(encoding='utf-8')
    lib_h = r1(
        lib_h,
        'typedef int (*apfs_dir_cb)(void *ctx, const char *name, size_t name_len,\n'
        '    uint64_t file_id, uint8_t d_type);\n'
        'int apfs_readdir(struct apfs_vol *vol, uint64_t dir_id, apfs_dir_cb cb, void *ctx);',
        'typedef int (*apfs_dir_cb)(void *ctx, const char *name, size_t name_len,\n'
        '    uint64_t file_id, uint8_t d_type);\n'
        'typedef int (*apfs_dir_hashed_cb)(void *ctx, const char *name, size_t name_len,\n'
        '    uint32_t name_hash, uint64_t file_id, uint8_t d_type);\n'
        'int apfs_readdir(struct apfs_vol *vol, uint64_t dir_id, apfs_dir_cb cb, void *ctx);\n'
        'int apfs_readdir_from(struct apfs_vol *vol, uint64_t dir_id, uint32_t start_hash,\n'
        '    apfs_dir_hashed_cb cb, void *ctx);',
        'apfs_lib.h:readdir_from',
    )
    lib_h_p.write_text(lib_h, encoding='utf-8', newline='\n')

    # 2. apfs_lib.c: fix seek_cmp() APFS_J_DREC_LEN_MASK + replace apfs_readdir with #include "apfs_lib_readdir.inc"
    lib_c_p = apfs_dir / 'apfs_lib.c'
    lib_c = lib_c_p.read_text(encoding='utf-8')
    lib_c = r1(
        lib_c,
        '\tif (t->with_nlh && kl >= 12 && le32(k + 8) < t->nlh) {\n\t\treturn -1;\n\t}',
        '\tif (t->with_nlh && kl >= 12 &&\n'
        '\t    (le32(k + 8) & ~(uint32_t)APFS_J_DREC_LEN_MASK) <\n'
        '\t    (t->nlh & ~(uint32_t)APFS_J_DREC_LEN_MASK)) {\n\t\treturn -1;\n\t}',
        'apfs_lib.c:seek_cmp_hash_mask',
    )
    rd_start = lib_c.index('int\napfs_readdir(struct apfs_vol *vol, uint64_t dir_id, apfs_dir_cb cb, void *ctx)')
    rd_end = lib_c.index('\nstruct lookup_ctx {', rd_start)
    lib_c = lib_c[:rd_start] + '#include "apfs_lib_readdir.inc"\n' + lib_c[rd_end:]
    lib_c_p.write_text(lib_c, encoding='utf-8', newline='\n')

    # 3. apfs_vnops.c: replace O(N^2) apfs_vnop_readdir with #include "apfs_vnops_readdir.inc"
    vn_p = apfs_dir / 'apfs_vnops.c'
    vn = vn_p.read_text(encoding='utf-8')
    vn_rd_start = vn.index('#define APFS_DIRSIZ(namlen)')
    vn_rd_end = vn.index('static int\napfs_vnop_readlink(', vn_rd_start)
    vn = vn[:vn_rd_start] + '#include "apfs_vnops_readdir.inc"\n\n' + vn[vn_rd_end:]
    vn_p.write_text(vn, encoding='utf-8', newline='\n')

    # 4. apfs_vfsops.c: set VFC_VFSREADDIR_EXTENDED in apfs_init()
    vf_p = apfs_dir / 'apfs_vfsops.c'
    vf = vf_p.read_text(encoding='utf-8')
    vf = r1(
        vf,
        'static int\napfs_init(__unused struct vfsconf *vfsc)\n{\n\treturn 0;\n}',
        'static int\napfs_init(struct vfsconf *vfsc)\n{\n'
        '\tif (vfsc != NULL) {\n'
        '\t\tvfsc->vfc_flags |= VFC_VFSREADDIR_EXTENDED;\n'
        '\t}\n'
        '\treturn 0;\n}',
        'apfs_vfsops.c:vfc_readdir_extended',
    )
    vf_p.write_text(vf, encoding='utf-8', newline='\n')


def patch_apfs_h_v103(s: str) -> str:
    """Add override/shadowed flags inside existing struct apfs_synth padding (identical struct size)."""
    return r1(
        s,
        '\tbool     alias;                 /* another name for a directory of the volume */\n'
        '\tchar     name[APFS_SYNTH_NAMELEN];',
        '\tbool     alias;                 /* another name for a directory of the volume */\n'
        '\tbool     override;              /* V103: shadow existing on-disk file in lookup() */\n'
        '\tbool     shadowed;              /* V103: existing on-disk entry already listed in readdir() */\n'
        '\tchar     name[APFS_SYNTH_NAMELEN];',
        'apfs_h:synth_override_flags',
    )


def patch_apfs_vfsops_v103(s: str) -> str:
    """Expose Dual32 CommCenter+abm+cameracaptured (if absent) and override V53 Jetsam plist cleanly."""
    old = '''\tfor (unsigned i=0;i<D96_CC_COUNT;i++) {
\t\tstruct apfs_inode existing;
\t\tif (apfs_lookup(&am->am_vol,parent,cc_jobs[i].name,strlen(cc_jobs[i].name),&id,&dt) != ENOENT ||
\t\t    apfs_inode_get(&am->am_vol,D96_CC_BASE+i,&existing) != ENOENT) {
\t\t\tloader_log_line("D96e existing job or inode, skipped\\n");
\t\t\treturn;
\t\t}
\t}
\tam->am_synth = kalloc_data(APFS_SYNTH_MAX * sizeof(*am->am_synth),Z_WAITOK|Z_ZERO);
\tif (!am->am_synth) return;
\tfor (unsigned i=0;i<D96_CC_COUNT;i++) {
\t\tstruct apfs_synth *sy=&am->am_synth[i];
\t\tsy->parent=parent;
\t\tsy->id=D96_CC_BASE+i;
\t\tstrlcpy(sy->name,cc_jobs[i].name,sizeof(sy->name));
\t}
\tam->am_nsynth=D96_CC_COUNT;
\tloader_log_line("D96e System CommCenter jobs=4 ro\\n");'''
    new = '''\tam->am_synth = kalloc_data(APFS_SYNTH_MAX * sizeof(*am->am_synth),Z_WAITOK|Z_ZERO);
\tif (!am->am_synth) return;
\tuint32_t added = 0;
\tfor (unsigned i=0;i<D96_CC_COUNT;i++) {
\t\tstruct apfs_inode existing;
\t\tif (apfs_inode_get(&am->am_vol,D96_CC_BASE+i,&existing) != ENOENT) {
\t\t\tcontinue;
\t\t}
\t\tint lk = apfs_lookup(&am->am_vol,parent,cc_jobs[i].name,strlen(cc_jobs[i].name),&id,&dt);
\t\tif (!cc_jobs[i].override && lk != ENOENT) {
\t\t\tcontinue;
\t\t}
\t\tif (added >= APFS_SYNTH_MAX) {
\t\t\tbreak;
\t\t}
\t\tstruct apfs_synth *sy=&am->am_synth[added++];
\t\tsy->parent=parent;
\t\tsy->id=D96_CC_BASE+i;
\t\tsy->override=(cc_jobs[i].override != 0);
\t\tsy->shadowed=(cc_jobs[i].override != 0 && lk == 0);
\t\tstrlcpy(sy->name,cc_jobs[i].name,sizeof(sy->name));
\t}
\tam->am_nsynth=added;
\tif (added == 0) {
\t\tloader_log_line("D96e existing job or inode, skipped\\n");
\t\treturn;
\t}
\tloader_log_line("D96e System CommCenter+abm+cam+v53 jobs ro\\n");'''
    return r1(s, old, new, 'apfs_vfsops:d96_v103_jobs_override')


def patch_apfs_vnops_override_v103(s: str) -> str:
    """Resolve synthetic override entries (V53 Jetsam plist) before on-disk apfs_lookup()."""
    old = '''\tapfs_lock(am);
\tif (dn->an_id >= APFS_SYNTH_BASE) {
\t\terror = ENOENT;                 /* nothing of a synthetic directory is on the volume */
\t} else {
\t\terror = apfs_lookup(&am->am_vol, dn->an_id, cnp->cn_nameptr,
\t\t    (size_t)cnp->cn_namelen, &id, &dt);
\t}
\tif (error == ENOENT && am->am_nsynth > 0) {
\t\tconst struct apfs_synth *sy = apfs_synth_find(am, dn->an_id, cnp->cn_nameptr,
\t\t    (size_t)cnp->cn_namelen);

\t\tif (sy != NULL) {
\t\t\tid = sy->id;
\t\t\terror = 0;
\t\t}
\t}
\tapfs_unlock(am);'''
    new = '''\tapfs_lock(am);
\terror = ENOENT;
\tif (am->am_nsynth > 0) {
\t\tconst struct apfs_synth *ov = apfs_synth_find(am, dn->an_id, cnp->cn_nameptr,
\t\t    (size_t)cnp->cn_namelen);
\t\tif (ov != NULL && ov->override) {
\t\t\tid = ov->id;
\t\t\terror = 0;
\t\t}
\t}
\tif (error == ENOENT) {
\t\tif (dn->an_id >= APFS_SYNTH_BASE) {
\t\t\terror = ENOENT;                 /* nothing of a synthetic directory is on the volume */
\t\t} else {
\t\t\terror = apfs_lookup(&am->am_vol, dn->an_id, cnp->cn_nameptr,
\t\t\t    (size_t)cnp->cn_namelen, &id, &dt);
\t\t}
\t\tif (error == ENOENT && am->am_nsynth > 0) {
\t\t\tconst struct apfs_synth *sy = apfs_synth_find(am, dn->an_id, cnp->cn_nameptr,
\t\t\t    (size_t)cnp->cn_namelen);

\t\t\tif (sy != NULL) {
\t\t\t\tid = sy->id;
\t\t\t\terror = 0;
\t\t\t}
\t\t}
\t}
\tapfs_unlock(am);'''
    return r1(s, old, new, 'apfs_vnops:synth_override_lookup')


def patch_camera_smmu_cb2_v103(cam_smmu_inc: Path) -> None:
    """Protect cb=2 (Xiaomi 15 hakios_dada_dpu 6-slot dynamic SMMU zero-copy) from Camera M2 bank allocation."""
    src = cam_smmu_inc.read_text(encoding='utf-8')
    src = r1(
        src,
        '\t\t\tif (!referenced[bank] && cam_smmu_bank_free(bank)) {',
        '\t\t\t/* V103 Xiaomi 15: never allocate cb=2 (reserved for hakios_dada_dpu 6-slot SMMU zero-copy). */\n'
        '\t\t\tif (bank != 2u && !referenced[bank] && cam_smmu_bank_free(bank)) {',
        'cam_smmu:protect_cb2',
    )
    cam_smmu_inc.write_text(src, encoding='utf-8', newline='\n')


def patch_camera_exposure_dada_v103(cam_exp_inc: Path) -> None:
    """Align OVX9100 & OV32B40 GAIN_MAX (4080), OVX9100 vertOffset margin (40 >= 38), 4x default gain, and even exp/gain."""
    src = cam_exp_inc.read_text(encoding='utf-8')
    src = r1(
        src,
        '#define OV20B_M4_GAIN_MAX       4088u',
        '#define OV20B_M4_GAIN_MAX       4080u /* V103q: stock OV32B40 CalculateExposure 0x5e04 max 4080 (0x0ff0) */',
        'cam_exp:ov32b40_gain_max_4080',
    )
    src = r1(
        src,
        '#define OVX8000_M24_MARGIN      32u',
        '#define OVX8000_M24_MARGIN      40u /* V103r: stock OVX9100 vertOffset=38 (driver[89]=0x26), rounded even */',
        'cam_exp:ovx9100_margin_40',
    )
    src = r1(
        src,
        '#define OVX8000_M24_GAIN_MAX    4096u',
        '#define OVX8000_M24_GAIN_DEFAULT 1024u /* V103t: 4x indoor start gain (matches front OV32B40; avoids dark frame 1) */\n'
        '#define OVX8000_M24_GAIN_MAX    4080u /* V103q: stock OVX9100 CalculateExposure 0x5edc max 15.9375x (0x0ff0) */',
        'cam_exp:ovx9100_gain_max_4080',
    )
    src = r1(
        src,
        '\t\tcam_native_gain = OVX8000_M24_GAIN_UNITY;',
        '\t\tcam_native_gain = OVX8000_M24_GAIN_DEFAULT;',
        'cam_exp:ovx9100_default_gain_4x',
    )
    # V103r: quantize OVX9100 lines & gain to even directly in cam_native_exposure_set() so cam_native_applied_*
    # matches cam_native_* exactly and odd AE requests never trigger endless every-frame I2C rewrites!
    src = r1(
        src,
        '\tif (cam_native_is_ovx8000_m24(p)) {\n'
        '\t\tuint32_t fll = frame_lines >= OVX8000_M24_FLL_MIN ?\n'
        '\t\t    MIN(frame_lines, OVX8000_M24_FLL_MAX) : OVX8000_M24_FLL_MIN;\n'
        '\t\tuint32_t max_lines = fll - OVX8000_M24_MARGIN;\n'
        '\t\tcam_native_frame_lines = fll;\n'
        '\t\tcam_native_exposure_lines = MIN(MAX(lines, 8u), max_lines);\n'
        '\t\tcam_native_gain = MIN(MAX(gain, OVX8000_M24_GAIN_UNITY), OVX8000_M24_GAIN_MAX);\n'
        '\t\treturn true;\n'
        '\t}',
        '\tif (cam_native_is_ovx8000_m24(p)) {\n'
        '\t\tuint32_t fll = frame_lines >= OVX8000_M24_FLL_MIN ?\n'
        '\t\t    MIN(frame_lines, OVX8000_M24_FLL_MAX) : OVX8000_M24_FLL_MIN;\n'
        '\t\tuint32_t max_lines = (fll - OVX8000_M24_MARGIN) & ~1u;\n'
        '\t\tuint32_t q_lines = MIN(MAX(lines, 8u), max_lines) & ~1u;\n'
        '\t\tif (q_lines < 8u) q_lines = 8u;\n'
        '\t\tuint32_t q_gain = MIN(MAX(gain, OVX8000_M24_GAIN_UNITY), OVX8000_M24_GAIN_MAX) & ~1u;\n'
        '\t\tif (q_gain < OVX8000_M24_GAIN_UNITY) q_gain = OVX8000_M24_GAIN_UNITY;\n'
        '\t\tcam_native_frame_lines = fll;\n'
        '\t\tcam_native_exposure_lines = q_lines;\n'
        '\t\tcam_native_gain = q_gain;\n'
        '\t\treturn true;\n'
        '\t}',
        'cam_exp:ovx9100_quantize_even_in_set',
    )
    cam_exp_inc.write_text(src, encoding='utf-8', newline='\n')


def patch_camera_bayer_dada_v103(cam_profile_inc: Path) -> None:
    """Fix Xiaomi 15 Bayer CFA order in cam_native_read() while preserving SHA-256 validated .tab profiles.

    Verified against stock Xiaomi 15 sensormodule .bin w[6] (colorFilterArrangement) and K90 camsensor_profile.py:
      - Rear wide OVX9100 (sensor==1, mode 24): stock w[6]=4 -> RGGB (bayer=0), was GRBG (1)
      - Front OV32B40     (sensor==2, mode 5):  stock w[6]=1 -> BGGR (bayer=3), was GRBG (1)
    """
    src = cam_profile_inc.read_text(encoding='utf-8')
    src = r1(
        src,
        '\tframe.bayer = cam_profile->bayer;',
        '\t/* V103t: Xiaomi 15 verified CFA: OVX9100 mode 24 = RGGB (0), OV32B40 mode 5 = BGGR (3). */\n'
        '\tframe.bayer = (cam_profile->sensor == 1u) ? 0u :\n'
        '\t    ((cam_profile->sensor == 2u) ? 3u : cam_profile->bayer);',
        'cam_profile:dada_bayer_cfa',
    )
    cam_profile_inc.write_text(src, encoding='utf-8', newline='\n')


def patch_camera_lens_dada_v103(cam_clock_inc: Path) -> None:
    """Replace the donor actuator only. Preserve the Dada clock and exposure tables."""
    src = cam_clock_inc.read_text(encoding='utf-8')
    a = src.index('/*\n * Back camera lens,')
    b = src.index('static bool\ncam_native_register_table(', a)
    lens = Path(__file__).with_name('dada_ak7316.inc').read_text(encoding='utf8')
    src = src[:a] + lens.rstrip() + '\n\n' + src[b:]
    # V103k/n: OVX9100 mode 24 runs 3.31 Gsps (7.548 Gbps/trio -> 7.548G/16 = 472 MHz cphy_rx_clk!)
    # Stock Xiaomi 15 dada.dtb runs IFE_LITE_CSID @ 480 MHz (svs, hid_div=4) and cphy_rx_clk @ 480 MHz (nominal).
    src = r1(
        src,
        '\t{ CAMCC_IFE_LITE_CMD_RCGR, (1u << 20) | (1u << 8) | 8u, 0, 0 },\n'
        '\t{ CAMCC_IFE_LITE_CSID_CMD_RCGR, (1u << 20) | (1u << 8) | 8u, 0, 0 },',
        '\t{ CAMCC_IFE_LITE_CMD_RCGR, (1u << 20) | (1u << 8) | 4u, 0, 0 },\n'
        '\t{ CAMCC_IFE_LITE_CSID_CMD_RCGR, (1u << 20) | (1u << 8) | 4u, 0, 0 },',
        'cam_clock:ife_lite_480mhz',
    )
    src = r1(
        src,
        'static uint32_t\ncam_native_rx_level(void)\n{\n'
        '\tuint64_t previous = 0;\n'
        '\tfor (uint32_t level = 1; level <= 3; level++) {\n'
        '\t\tuint32_t offset = CAM_CRM_C + CAM_CRM_RX_VCD * CAM_CRM_VCD_STRIDE +\n'
        '\t\t    level * CAM_CRM_LEVEL_STRIDE;\n'
        '\t\tuint32_t config = reg_rd(cam_crm_base, offset + 0x150u);\n'
        '\t\tuint32_t packed = reg_rd(cam_crm_base, offset + 0x154u);\n'
        '\t\tuint32_t source = (config >> 8) & 7u;\n'
        '\t\tif (config == UINT32_MAX || packed == UINT32_MAX || source != 1u ||\n'
        '\t\t    (config & (3u << 12)) != 0) {\n'
        '\t\t\treturn 0;\n'
        '\t\t}\n'
        '\t\tuint32_t l = packed & 0xffu, alpha = packed >> 16;\n'
        '\t\tuint64_t parent = l != 0 ? 19200000ULL * l +\n'
        '\t\t    (19200000ULL * alpha >> 16) : 1200000000ULL;\n'
        '\t\tuint64_t rate = parent * 2u / ((config & 0x1fu) + 1u);\n'
        '\t\tif (rate <= previous) {\n'
        '\t\t\treturn 0;\n'
        '\t\t}\n'
        '\t\tif (rate >= 266666666ULL) {\n'
        '\t\t\treturn level;\n'
        '\t\t}\n'
        '\t\tprevious = rate;\n'
        '\t}\n'
        '\treturn 0;\n'
        '}',
        'static uint32_t\ncam_native_rx_level(void)\n{\n'
        '\tuint64_t previous = 0, best_rate = 0;\n'
        '\tuint32_t best_level = 0;\n'
        '\tuint64_t min_rate = (cam_profile != NULL && cam_profile->sensor == 1u) ? 480000000ULL : 266666666ULL;\n'
        '\tfor (uint32_t level = 1; level <= 5; level++) {\n'
        '\t\tuint32_t offset = CAM_CRM_C + CAM_CRM_RX_VCD * CAM_CRM_VCD_STRIDE +\n'
        '\t\t    level * CAM_CRM_LEVEL_STRIDE;\n'
        '\t\tuint32_t config = reg_rd(cam_crm_base, offset + 0x150u);\n'
        '\t\tuint32_t packed = reg_rd(cam_crm_base, offset + 0x154u);\n'
        '\t\tuint32_t source = (config >> 8) & 7u;\n'
        '\t\tif (config == UINT32_MAX || packed == UINT32_MAX || source != 1u ||\n'
        '\t\t    (config & (3u << 12)) != 0) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tuint32_t l = packed & 0xffu, alpha = packed >> 16;\n'
        '\t\tuint64_t parent = l != 0 ? 19200000ULL * l +\n'
        '\t\t    (19200000ULL * alpha >> 16) : 1200000000ULL;\n'
        '\t\tuint64_t rate = parent * 2u / ((config & 0x1fu) + 1u);\n'
        '\t\tif (rate <= previous) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tbest_level = level;\n'
        '\t\tbest_rate = rate;\n'
        '\t\tif (rate >= min_rate) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tprevious = rate;\n'
        '\t}\n'
        '\tif (best_level != 0) {\n'
        '\t\tsay("crm rx_clk sensor=%u picked level=%u rate=%llu MHz\\n",\n'
        '\t\t    cam_profile != NULL ? cam_profile->sensor : 0u, best_level,\n'
        '\t\t    (unsigned long long)(best_rate / 1000000ULL));\n'
        '\t}\n'
        '\treturn best_level;\n'
        '}',
        'cam_clock:crm_rx_480mhz_cphy',
    )
    # V103m/p/q/r: OVX9100 mode 24 sets 0x3506=0xf8 (stock dada_sunny_ovx9100_wide_ii.so never writes 0x3506),
    # writes 0x3840 (FLL MSB), masks exposure/gain LSB to even values BEFORE the applied-equality check so
    # odd values can never re-trigger every-frame I2C writes, and uses group hold 0 (0x3208=0x00/0x10/0xa0);
    # stock OV32B40 front uses group hold 3 (0x3208=0x03/0x13/0xa3).
    src = r1(
        src,
        '\tuint32_t fll = cam_native_frame_lines;\n'
        '\tuint32_t lines = cam_native_exposure_lines;\n'
        '\tuint32_t gain = cam_native_gain;\n'
        '\tif (!force && fll == cam_native_applied_frame_lines &&\n'
        '\t    lines == cam_native_applied_exposure_lines &&\n'
        '\t    gain == cam_native_applied_gain) {\n'
        '\t\treturn true;\n'
        '\t}\n'
        '\t/* Dada OV32B40 and OVX9100 both store 0x3500..0x3502 in whole lines. */\n'
        '\tuint32_t raw_exp = lines;\n'
        '\tbool back = cam_profile->sensor == 1u;',
        '\tbool back = cam_profile->sensor == 1u;\n'
        '\tuint32_t fll = cam_native_frame_lines;\n'
        '\tuint32_t lines = back ? (cam_native_exposure_lines & ~1u) : cam_native_exposure_lines;\n'
        '\tuint32_t gain = back ? (cam_native_gain & ~1u) : cam_native_gain;\n'
        '\tif (!force && fll == cam_native_applied_frame_lines &&\n'
        '\t    lines == cam_native_applied_exposure_lines &&\n'
        '\t    gain == cam_native_applied_gain) {\n'
        '\t\treturn true;\n'
        '\t}\n'
        '\t/* Dada OV32B40 and OVX9100 both store 0x3500..0x3502 in whole lines. */\n'
        '\tuint32_t raw_exp = lines;',
        'cam_clock:ovx9100_even_exp_gain',
    )
    src = r1(
        src,
        '\tconst struct {\n'
        '\t\tuint16_t reg;\n'
        '\t\tuint8_t val;\n'
        '\t} exp_ops[] = {\n'
        '\t\t{ 0x3208u, 0x00u },\n'
        '\t\t{ 0x380eu, (uint8_t)((fll >> 8) & 0xffu) },\n'
        '\t\t{ 0x380fu, (uint8_t)(fll & 0xffu) },\n'
        '\t\t{ 0x3500u, (uint8_t)((raw_exp >> 16) & 0xffu) },\n'
        '\t\t{ 0x3501u, (uint8_t)((raw_exp >> 8) & 0xffu) },\n'
        '\t\t{ 0x3502u, (uint8_t)(raw_exp & 0xffu) },\n'
        '\t\t{ 0x3508u, (uint8_t)((gain >> 8) & 0x7fu) },\n'
        '\t\t{ 0x3509u, (uint8_t)(gain & 0xffu) },\n'
        '\t\t{ 0x3506u, gain >= 4u * OVX8000_M24_GAIN_UNITY ? 0xfbu : 0xf9u },\n'
        '\t\t{ 0x3208u, 0x10u },\n'
        '\t\t{ 0x3208u, 0xa0u },\n'
        '\t};\n'
        '\tsize_t first = back ? 0 : 1u, end = back ? sizeof(exp_ops) / sizeof(exp_ops[0]) : 8u;',
        '\t/* V103s/t: atomic group hold on both sensors (OVX9100 group 0 = 0x00/0x10/0xa0, OV32B40 group 3 = 0x03/0x13/0xa3);\n'
        '\t * OVX9100 writes 0x5006=0x00 + unity digital gain 0x350a..c=0x01,0x00,0x00;\n'
        '\t * OV32B40 stock FillExposureSettings writes unity digital gain 0x3510..2=0x01,0x00,0x00. */\n'
        '\tuint8_t gh_id = back ? 0x00u : 0x03u;\n'
        '\tconst struct {\n'
        '\t\tuint16_t reg;\n'
        '\t\tuint8_t val;\n'
        '\t} exp_ops[] = {\n'
        '\t\t{ 0x3208u, gh_id },\n'
        '\t\t{ 0x3840u, (uint8_t)((fll >> 16) & 0xffu) },\n'
        '\t\t{ 0x380eu, (uint8_t)((fll >> 8) & 0xffu) },\n'
        '\t\t{ 0x380fu, (uint8_t)(fll & 0xffu) },\n'
        '\t\t{ 0x5006u, 0x00u },\n'
        '\t\t{ 0x3500u, (uint8_t)((raw_exp >> 16) & 0xffu) },\n'
        '\t\t{ 0x3501u, (uint8_t)((raw_exp >> 8) & 0xffu) },\n'
        '\t\t{ 0x3502u, (uint8_t)(raw_exp & 0xffu) },\n'
        '\t\t{ 0x3508u, (uint8_t)((gain >> 8) & 0x7fu) },\n'
        '\t\t{ 0x3509u, (uint8_t)(gain & 0xffu) },\n'
        '\t\t{ 0x350au, 0x01u },\n'
        '\t\t{ 0x350bu, 0x00u },\n'
        '\t\t{ 0x350cu, 0x00u },\n'
        '\t\t{ 0x3510u, 0x01u },\n'
        '\t\t{ 0x3511u, 0x00u },\n'
        '\t\t{ 0x3512u, 0x00u },\n'
        '\t\t{ 0x3208u, (uint8_t)(0x10u | gh_id) },\n'
        '\t\t{ 0x3208u, (uint8_t)(0xa0u | gh_id) },\n'
        '\t};\n'
        '\tsize_t first = 0u, end = sizeof(exp_ops) / sizeof(exp_ops[0]);',
        'cam_clock:skip_k90_0x3506_and_gh3_ov32b40',
    )
    src = r1(
        src,
        '\tfor (size_t k = first; k < end; k++) {\n'
        '\t\tbool exp_ok = back ?',
        '\tfor (size_t k = first; k < end; k++) {\n'
        '\t\tif (!back && (exp_ops[k].reg == 0x3840u || exp_ops[k].reg == 0x5006u ||\n'
        '\t\t    (exp_ops[k].reg >= 0x350au && exp_ops[k].reg <= 0x350cu))) continue;\n'
        '\t\tif (back && (exp_ops[k].reg >= 0x3510u && exp_ops[k].reg <= 0x3512u)) continue;\n'
        '\t\tbool exp_ok = back ?',
        'cam_clock:skip_3840_on_front',
    )
    cam_clock_inc.write_text(src, encoding='utf-8', newline='\n')


def patch_camera_bobb2_dada_v103(cam_hw_inc: Path, cam_clock_inc: Path) -> None:
    """Restore bobb2 = 3296 mV AUTO on camera power-up (preserves never-disable guard on power-down).

    dada.dtb pm_humu_bob2 (0x3fd) is consumed exclusively by camera nodes and boots at 2.720 V
    (qcom,init-voltage = 0x298100). Passing mv=0u caused hakios_rpmh_send_raw() to skip the
    voltage write, starving both rear OVX9100 AVDD (gpio127 external 2.90 V LDO) and front
    OV32B40 AVDD (ldom3 2.80 V) below dropout so both sensors output pure black level 64.
    """
    hw = cam_hw_inc.read_text(encoding='utf-8')
    hw = r1(
        hw,
        '\t{ "bobb2",  0u,    ANNIBALE_RPMH_MODE_NONE, false }, /* shared BOB2 parent: preserve boot voltage/mode */',
        '\t{ "bobb2",  3296u, ANNIBALE_RPMH_MODE_AUTO, false }, /* V103s: dada.dtb pm_humu_bob2 3.296 V camera parent (never disabled on power-down) */',
        'cam_hw:bobb2_3296mv',
    )
    cam_hw_inc.write_text(hw, encoding='utf-8', newline='\n')

    clk = cam_clock_inc.read_text(encoding='utf-8')
    clk = r1(
        clk,
        '\t\t\t\tok = (power[i].value == 3296000u) &&\n'
        '\t\t\t\t    annibale_rpmh_regulator("bobb2", 0u, true, ANNIBALE_RPMH_MODE_NONE);',
        '\t\t\t\tok = (power[i].value == 3296000u) &&\n'
        '\t\t\t\t    annibale_rpmh_regulator("bobb2", 3296u, true, ANNIBALE_RPMH_MODE_AUTO);',
        'cam_clock:bobb2_3296mv',
    )
    clk = r1(
        clk,
        '\t\tcase 1:\n'
        '\t\t\tif (back) {\n'
        '\t\t\t\ttlmm_config_pin(GPIO_WIDE_VANA, 0, 0, 2, true, power[i].value != 0);\n'
        '\t\t\t\tok = (reg_rd(tlmm_base, GPIO_WIDE_VANA * 0x1000u + 4u) & 2u) ==\n'
        '\t\t\t\t    (power[i].value != 0 ? 2u : 0);\n'
        '\t\t\t} else {',
        '\t\tcase 1:\n'
        '\t\t\tif (back) {\n'
        '\t\t\t\ttlmm_config_pin(GPIO_WIDE_VANA, 0, 0, 2, true, power[i].value != 0);\n'
        '\t\t\t\tuint32_t vana_cfg = reg_rd(tlmm_base, GPIO_WIDE_VANA * 0x1000u);\n'
        '\t\t\t\tuint32_t vana_io = reg_rd(tlmm_base, GPIO_WIDE_VANA * 0x1000u + 4u);\n'
        '\t\t\t\tok = (vana_io & 2u) == (power[i].value != 0 ? 2u : 0);\n'
        '\t\t\t\tif (power[i].value != 0) {\n'
        '\t\t\t\t\tsay("wide VANA gpio%u=1 cfg=%#x io=%#x (bobb2=3296mV)\\n",\n'
        '\t\t\t\t\t    GPIO_WIDE_VANA, vana_cfg, vana_io);\n'
        '\t\t\t\t}\n'
        '\t\t\t} else {',
        'cam_clock:log_wide_vana',
    )
    cam_clock_inc.write_text(clk, encoding='utf-8', newline='\n')


def patch_camera_phy_dada_o3_v103(cam_phy_inc: Path) -> None:
    """Switch CSIPHY3 C-PHY rate table from K90 2.5 Gsps (0x00/0x12) to Xiaomi 15 O3 3.5 Gsps (0x01/0x0f)."""
    src = cam_phy_inc.read_text(encoding='utf-8')
    for lane_prefix in ('0x02', '0x06', '0x0a'):
        src = r1(
            src,
            f'\t{{ {lane_prefix}70, 0x00, 1u, 0u }},\n',
            f'\t{{ {lane_prefix}70, 0x01, 1u, 0u }},\n',
            f'cam_phy:o3_3p5gsps_{lane_prefix}70',
        )
        src = r1(
            src,
            f'\t{{ {lane_prefix}78, 0x12, 1u, 0u }},\n',
            f'\t{{ {lane_prefix}78, 0x0f, 1u, 0u }},\n',
            f'cam_phy:o3_3p5gsps_{lane_prefix}78',
        )
    cam_phy_inc.write_text(src, encoding='utf-8', newline='\n')


def patch_camera_lane_assign_dada_v103(cam_native_inc: Path) -> None:
    """Fix Xiaomi 15 CSI2 lane_assign, VC, and C-PHY EPD in CAM980_RX_CFG0/RX_CFG1/PATH_CFG0 (OVX9100: 0x0210/VC0/EPD, OV32B40: 0x3210/VC2)."""
    src = cam_native_inc.read_text(encoding='utf-8')
    src = r1(
        src,
        '\tbool back = cam_profile->sensor == 1u;\n'
        '\tuint32_t receive = (cam_profile->lane_count - 1u) | (cam_profile->lane_assign << 4) |\n'
        '\t    ((back ? 4u : 5u) << 20) | (back ? 1u << 24 : 0);\n'
        '\tcsid_wr(CAM980_RX_CFG0, receive);\n'
        '\tcsid_wr(CAM980_RX_CFG1, (1u << 6) | 1u);\n'
        '\t/* Native RAW10 -> MIPI RAW10: decode 2, packing 1; timestamp strobe 2. */\n'
        '\tuint32_t path = (cam_profile->virtual_channel << 22) | (cam_profile->data_type << 16) |\n'
        '\t    (2u << 12) | (1u << 6) | (2u << 8);',
        '\tbool back = cam_profile->sensor == 1u;\n'
        '\t/* V103i-o: stock Xiaomi 15 sensormodules + OVX9100 C-PHY v2.0 EPD verified on silicon:\n'
        '\t *   - Rear wide OVX9100 (mode 24): lane_assign=0x0210, VC=0, DT=0x2b, RX_CFG1 EPD bit 8 (0x141)\n'
        '\t *   - Front OV32B40 (mode 5):      lane_assign=0x3210, VC=2 (0x4813=0x02), DT=0x2b, RX_CFG1 0x41 */\n'
        '\tuint32_t lane_assign = cam_profile->lane_assign != 0u ? cam_profile->lane_assign :\n'
        '\t    (back ? 0x0210u : 0x3210u);\n'
        '\tuint32_t vc = back ? 0u : 2u;\n'
        '\tuint32_t receive = (cam_profile->lane_count - 1u) | (lane_assign << 4) |\n'
        '\t    ((back ? 4u : 5u) << 20) | (back ? 1u << 24 : 0);\n'
        '\tcsid_wr(CAM980_RX_CFG0, receive);\n'
        '\tcsid_wr(CAM980_RX_CFG1, (back ? (1u << 8) : 0u) | (1u << 6) | 1u);\n'
        '\t/* Native RAW10 -> MIPI RAW10: decode 2, packing 1; timestamp strobe 2. */\n'
        '\tuint32_t path = (vc << 22) | (cam_profile->data_type << 16) |\n'
        '\t    (2u << 12) | (1u << 6) | (2u << 8);',
        'cam_native:dada_lane_assign_and_vc',
    )
    src = r1(
        src,
        '\tsay("capture error=%d seq=%llu buf=%#x consumed=%#x top=%#x rx=%#x path=%#x fsr=%#x "',
        '\tsay("capture error=%d seq=%llu rx_cfg0=%#x rx_cfg1=%#x path_cfg0=%#x pkts=%u crc=%u buf=%#x consumed=%#x top=%#x rx=%#x path=%#x fsr=%#x "',
        'cam_native:log_rx_cfg0_fmt',
    )
    src = r1(
        src,
        '\t    error, (unsigned long long)sequence, cam_capture.buf_done,',
        '\t    error, (unsigned long long)sequence, reg_rd(csid_lite_base, CAM980_RX_CFG0),\n'
        '\t    reg_rd(csid_lite_base, CAM980_RX_CFG1), reg_rd(csid_lite_base, CAM980_PATH_CFG0),\n'
        '\t    reg_rd(csid_lite_base, 0x240u), reg_rd(csid_lite_base, 0x248u), cam_capture.buf_done,',
        'cam_native:log_rx_cfg0_arg',
    )
    cam_native_inc.write_text(src, encoding='utf-8', newline='\n')


def patch_backlight_dark_v103(s: str) -> str:
    """Notify Wave-70 touch guard on Xiaomi 15 backlight blank/wake edges (outside bl.lock)."""
    s = r1(
        s,
        'bool hakios_dada_panel_is_off(void);',
        'bool hakios_dada_panel_is_off(void);\n'
        'void redwood_input_set_panel_dark(bool dark) __attribute__((weak));',
        'backlight:decl_input_dark',
    )
    s = r1(
        s,
        '\tif (do_blank) {\n'
        '\t\tif (!hakios_dada_panel_is_off()) {\n'
        '\t\t\t(void) hakios_dada_panel_blank_dbv();\n'
        '\t\t}\n'
        '\t\tIOLockLock(bl.lock);\n'
        '\t\tif (!bl.apply_pending) {\n'
        '\t\t\tbl.applied_v = 0;\n'
        '\t\t}\n'
        '\t\tIOLockUnlock(bl.lock);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tif (v != 0 && hakios_dada_panel_set_brightness(v)) {\n'
        '\t\tIOLockLock(bl.lock);\n'
        '\t\tbl.applied_v = v;\n'
        '\t\tIOLockUnlock(bl.lock);\n'
        '\t}',
        '\tif (do_blank) {\n'
        '\t\tif (redwood_input_set_panel_dark != NULL) {\n'
        '\t\t\tredwood_input_set_panel_dark(true);\n'
        '\t\t}\n'
        '\t\tif (!hakios_dada_panel_is_off()) {\n'
        '\t\t\t(void) hakios_dada_panel_blank_dbv();\n'
        '\t\t}\n'
        '\t\tIOLockLock(bl.lock);\n'
        '\t\tif (!bl.apply_pending) {\n'
        '\t\t\tbl.applied_v = 0;\n'
        '\t\t}\n'
        '\t\tIOLockUnlock(bl.lock);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tif (v != 0 && hakios_dada_panel_set_brightness(v)) {\n'
        '\t\tif (redwood_input_set_panel_dark != NULL) {\n'
        '\t\t\tredwood_input_set_panel_dark(false);\n'
        '\t\t}\n'
        '\t\tIOLockLock(bl.lock);\n'
        '\t\tbl.applied_v = v;\n'
        '\t\tIOLockUnlock(bl.lock);\n'
        '\t}',
        'backlight:notify_input_dark',
    )
    return s


# ---------------------------------------------------------------------------
# 6. ADSP FastRPC Channel Upgrade + bsd_init + loader_return (fix37 + camera/sensors)
# ---------------------------------------------------------------------------

def patch_adsp_v103(s: str) -> str:
    """Widen CHANNEL_FASTRPC intents {0x400, 8}, send max 1024 B, req>=512B, and wire lock-safe sensors/FastRPC events."""
    s = r1(
        s,
        '[CHANNEL_FASTRPC] = { .name = "fastrpcglink-apps-dsp", .ours = 4, .intents = { { 0x100, 16 }, { 0, 0 }, { 0, 0 } } },',
        '[CHANNEL_FASTRPC] = { .name = "fastrpcglink-apps-dsp", .ours = 4, .intents = { { 0x400, 8 }, { 0, 0 }, { 0, 0 } } },',
        'adsp:fastrpc_intents_400x8',
    )
    s = r1(
        s,
        '\tif (data == NULL || length == 0 || length > 256) {',
        '\tif (data == NULL || length == 0 || length > 1024) {',
        'adsp:fastrpc_send_1024',
    )
    s = r1(
        s,
        '\t\t\tglink_say(g, GLINK_INTENT_REQUEST, channel->ours, length, NULL, 0);',
        '\t\t\tuint32_t req_len = (channel == &g->channel[CHANNEL_FASTRPC] && length < 512u) ? 512u : length;\n'
        '\t\t\tglink_say(g, GLINK_INTENT_REQUEST, channel->ours, req_len, NULL, 0);',
        'adsp:fastrpc_req_min_512',
    )
    # 1. Strictly filter QRTR NEW_SERVER & DEL_SERVER callbacks to service 400 (SNS_CLIENT)
    s = r1(
        s,
        '\t\tif (redwood_sensors_service_event != NULL) {\n'
        '\t\t\tredwood_sensors_service_event(true, control->words[2], control->words[3]);\n'
        '\t\t}',
        '\t\tif (control->words[0] == 400u && redwood_sensors_service_event != NULL) {\n'
        '\t\t\tredwood_sensors_service_event(true, control->words[2], control->words[3]);\n'
        '\t\t}',
        'adsp:qrtr_new_server_sns400',
    )
    s = r1(
        s,
        '\t\tif (redwood_sensors_service_event != NULL) {\n'
        '\t\t\tredwood_sensors_service_event(false, control->words[2], control->words[3]);\n'
        '\t\t}',
        '\t\tif (control->words[0] == 400u && redwood_sensors_service_event != NULL) {\n'
        '\t\t\tredwood_sensors_service_event(false, control->words[2], control->words[3]);\n'
        '\t\t}',
        'adsp:qrtr_del_server_sns400',
    )
    # 2. Wire CHANNEL_FASTRPC open/close notifications strictly outside glink_lock
    s = r1(
        s,
        '\t\t\tlck_mtx_lock(&glink_lock);\n'
        '\t\t\tglink_pump(&glink);\n'
        '\t\t\tpacket = NULL;\n'
        '\t\t\tfor (unsigned c = 0; c < CHANNELS && packet == NULL; c++) {\n'
        '\t\t\t\tstruct glink_channel *channel = &glink.channel[c];\n\n'
        '\t\t\t\tif ((packet = channel->first) != NULL) {\n'
        '\t\t\t\t\tchannel->first = packet->next;\n'
        '\t\t\t\t\tchannel->last = channel->first == NULL ? NULL : channel->last;\n'
        '\t\t\t\t\tfrom = c;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tlck_mtx_unlock(&glink_lock);',
        '\t\t\tlck_mtx_lock(&glink_lock);\n'
        '\t\t\tbool fastrpc_was_open = glink.channel[CHANNEL_FASTRPC].open;\n'
        '\t\t\tglink_pump(&glink);\n'
        '\t\t\tbool fastrpc_now_open = glink.channel[CHANNEL_FASTRPC].open;\n'
        '\t\t\tpacket = NULL;\n'
        '\t\t\tfor (unsigned c = 0; c < CHANNELS && packet == NULL; c++) {\n'
        '\t\t\t\tstruct glink_channel *channel = &glink.channel[c];\n\n'
        '\t\t\t\tif ((packet = channel->first) != NULL) {\n'
        '\t\t\t\t\tchannel->first = packet->next;\n'
        '\t\t\t\t\tchannel->last = channel->first == NULL ? NULL : channel->last;\n'
        '\t\t\t\t\tfrom = c;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tlck_mtx_unlock(&glink_lock);\n'
        '\t\t\tif (!fastrpc_was_open && fastrpc_now_open && redwood_sensors_adsp_up != NULL) {\n'
        '\t\t\t\tredwood_sensors_adsp_up();\n'
        '\t\t\t} else if (fastrpc_was_open && !fastrpc_now_open && redwood_sensors_adsp_down != NULL) {\n'
        '\t\t\t\tredwood_sensors_adsp_down();\n'
        '\t\t\t}',
        'adsp:fastrpc_open_close_notify',
    )
    # 3. Allow rx_port == 0 wildcard multiplexer in redwood_adsp_qrtr_set_rx() so all 4 dada QRTR ports receive RX
    s = r1(
        s,
        '\t\tif (header.type == QRTR_DATA && rx != NULL && header.to_port == rx_port) {',
        '\t\tif (header.type == QRTR_DATA && rx != NULL && (rx_port == 0u || header.to_port == rx_port)) {',
        'adsp:qrtr_wildcard_rx_port',
    )
    return s


def patch_cpu_cam_streaming_v103(s: str) -> str:
    key = 'extern bool hakios_dada_gpu_set_speed(uint32_t index);'
    s = r1(s, key, key + '\nextern bool hakios_dada_gpu_set_thermal_cap(uint32_t cap_idx);', 'cpu:gpu_cap_decl')
    key = '\t\t(void)hakios_dada_gpu_set_speed(gpu);'
    s = r1(s, key, '\t\t(void)hakios_dada_gpu_set_thermal_cap(gpu_cap);\n' + key, 'cpu:gpu_boot_cap')
    # Keep the gaming window for profile 2. Use the v78 balanced stages on
    # ordinary touches, independent of the shorter motion floor below.
    s = r1(s, '\t} else {\n\t\ts1_ms = 350u;\n\t\ts2_ms = 1000u;\n\t}',
           '\t} else {\n\t\ts1_ms = 240u;\n\t\ts2_ms = 700u;\n\t}', 'cpu:balanced_touch_v78')
    s = r1(s, 'if (want != gpu && hakios_dada_gpu_set_speed(want))',
           'if ((want != gpu || gpu_relimit) && hakios_dada_gpu_set_speed(want))', 'cpu:gpu_relimit')
    s = r1(s,'uint32_t level[4], cap[4], down[4] = { 0 }','uint32_t level[4] = { 0 }, cap[4] = { 0 }, down[4] = { 0 }','cpu:initial_levels')
    """Wire hakios_dada_camera_streaming() + unlock SM8750 1100 MHz GPU cap + disable sluggish gov_ease/prime_rest defaults."""
    # RedMagic v78 passive startup guard. A short touch wake must not undo
    # the hot boot ceiling. Keep the smaller of the boot and battery limits.
    key = 'static inline uint32_t\ndada_cpu_thermal_soft_cap_lvl_w46('
    s = r1(s, key, r"""
static inline bool
dada_boot_hot(bool was_hot, uint32_t uptime_s, int32_t soc_dc)
{
	if (uptime_s >= DADA_BOOT_THERM_WINDOW_S_W25 || soc_dc <= -2000 || soc_dc >= 1500) return false;
	return soc_dc >= (was_hot ? DADA_STEADY_SOFT_L2_DC_W46 : DADA_STEADY_SOFT_L3_DC_W46);
}

""" + key, 'cpu:hot_boot')
    key = '\t\tuint32_t eff_cap[4] = { 0 };'
    s = r1(s, key, '\t\tboot_hot = nx789j && g_cpu_profile == 1 && eff_mode == 1 &&\n'
                   '\t\t    dada_boot_hot(boot_hot, gov_uptime_s, temp);\n' + key, 'cpu:hot_boot_tick')
    key = '\t\t\tif (b_khz != 0u) {'
    s = r1(s, key, r"""			if (boot_hot && d <= 1u) {
				uint32_t boot_khz = d == 0u ? DADA_BOOT_PERF_BASE_KHZ_W25 : DADA_BOOT_PRIME_BASE_KHZ_W25;
				b_khz = b_khz == 0u ? boot_khz : MIN(b_khz, boot_khz);
			}
""" + key, 'cpu:hot_boot_ceiling')
    # Shorten the ramp for frame preparation. Keep battery and thermal caps downstream.
    anchor = 'uint32_t eff_boost = dada_cpu_touch_boost_khz_v28(eff_mode, g_cpu_profile, boost_khz, d, touch_stage);'
    s = r1(s, anchor, anchor + r'''
				if (g_cpu_profile == 1 && eff_mode == 1 && !panel_dark && !cam_live) {
					/* Arm against the same floor the first MOVE will request.
					 * Keep the lower tap floor until a real movement arrives. */
					uint32_t floor_khz = MIN(d == 1u ? 2841600u : 2400000u,
					    dada_cpu_effective_boost_khz(1, boost_khz, d));
					s1_khz = MAX(s1_khz, floor_khz);
					if (touch_stage == 1u && touch_since_ns < 120000000ull) {
						extern uint64_t dada_motion_tick;
						uint64_t motion = __atomic_load_n(&dada_motion_tick, __ATOMIC_ACQUIRE);
						uint64_t age = 0;
						if (motion) {
							absolutetime_to_nanoseconds(now < motion ? 0 : now - motion, &age);
							if (age < 120000000ull) eff_boost = MAX(eff_boost, floor_khz);
						}
					}
				}''', 'desktop:motion_boost')
    s = r1(
        s,
        '#define hakios_dada_camera_streaming ((bool (*)(void))0)',
        'extern _Bool hakios_dada_camera_streaming(void) __attribute__((weak));',
        'cpu:wire_camera_streaming',
    )
    s = r1(
        s,
        '\t\t\tmax_mhz = has_gpu_mhz ? max_mhz : 900u;',
        '\t\t\tmax_mhz = has_gpu_mhz ? max_mhz : 1100u;',
        'cpu:gpu1100_v103g',
    )
    s = r1(
        s,
        'static uint32_t g_waveb_gov_ease_mode = 1u;',
        'static uint32_t g_waveb_gov_ease_mode = 0u;',
        'cpu:gov_ease0_v103g',
    )
    s = r1(
        s,
        'static uint32_t g_waveb_prime_rest_en = 1u;',
        'static uint32_t g_waveb_prime_rest_en = 0u;',
        'cpu:prime_rest0_v103g',
    )
    # V103m: Fix bright-screen non-touch 384 MHz / ql=1 / DDR 0x600 burst trap!
    # At cur_khz=384 MHz, eff_busy<=800 gives cur_khz*eff_busy*1.25 <= 384 MHz, stranding
    # non-touch UI/Metal/app-launch bursts (backboardd ca.display.prim, momentum scroll, shader loads)
    # at 384 MHz + DDR 0x600 + ql=1 (1714 ms T1 pipeline vs 144 ms at active clocks!).
    # Snap busy bright non-touch bursts cleanly to mid/knee OPP while preserving 384 MHz / 0x600 / ql=1 idle.
    s = r1(
        s,
        '\tif (!panel_dark) {\n'
        '\t\tif (domain == 0u) {\n'
        '\t\t\t/* v58-w17: step 384..556 MHz 2-tick saturation smoothly to 960 MHz (keeps DDR 0x600 & qlt=1);\n'
        '\t\t\t * only snap to knee_khz (1.79 GHz) once already >=748.8 MHz so 40 ms bursts cannot teleport 3.2x. */\n'
        '\t\t\tif (eff_busy >= 900u && cpu_ema >= hi_ema) {\n'
        '\t\t\t\tif (want_khz < (uint64_t)knee_khz) {\n'
        '\t\t\t\t\twant_khz = (uint64_t)knee_khz;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else if (eff_busy >= 900u && cpu_ema >= 480u) {\n'
        '\t\t\t\tif (want_khz < 1363200ull) {\n'
        '\t\t\t\t\twant_khz = 1363200ull;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else if (eff_busy >= 900u && cpu_ema >= hi_ema) {\n'
        '\t\t\t\tif (want_khz < 960000ull) {\n'
        '\t\t\t\t\twant_khz = 960000ull;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tif (busy_sum >= 2800u && eff_busy >= 850u && cpu_ema >= hi_ema && want_khz < 1363200ull) {\n'
        '\t\t\t\twant_khz = 1363200ull;\n'
        '\t\t\t}\n'
        '\t\t} else {\n'
        '\t\t\tif (eff_busy >= 900u && cpu_ema >= hi_ema) {\n'
        '\t\t\t\tif (want_khz < (uint64_t)knee_khz) {\n'
        '\t\t\t\t\twant_khz = (uint64_t)knee_khz;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else if (eff_busy >= 900u && cpu_ema >= 480u) {\n'
        '\t\t\t\tif (want_khz < 1958400ull) {\n'
        '\t\t\t\t\twant_khz = 1958400ull;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}',
        '\tif (!panel_dark) {\n'
        '\t\tif (domain == 0u) {\n'
        '\t\t\t/* V103m: immediate tick-0 anti-hitch lift out of 384 MHz on bright non-touch bursts;\n'
        '\t\t\t * true idle (<40% busy) still returns cleanly to 384 MHz after 40 ms down_hyst. */\n'
        '\t\t\tif (eff_busy >= 850u) {\n'
        '\t\t\t\tuint64_t lift = (cpu_ema >= 550u) ? (uint64_t)knee_khz : 1555200ull;\n'
        '\t\t\t\tif (want_khz < lift) {\n'
        '\t\t\t\t\twant_khz = lift;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else if (eff_busy >= 650u) {\n'
        '\t\t\t\tuint64_t lift = (cpu_ema >= 450u) ? 1555200ull : 1152000ull;\n'
        '\t\t\t\tif (want_khz < lift) {\n'
        '\t\t\t\t\twant_khz = lift;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tif (busy_sum >= 2000u && eff_busy >= 550u && want_khz < 1363200ull) {\n'
        '\t\t\t\twant_khz = 1363200ull;\n'
        '\t\t\t}\n'
        '\t\t} else {\n'
        '\t\t\tif (eff_busy >= 800u) {\n'
        '\t\t\t\tuint64_t lift = (cpu_ema >= 550u) ? (uint64_t)knee_khz : 1958400ull;\n'
        '\t\t\t\tif (want_khz < lift) {\n'
        '\t\t\t\t\twant_khz = lift;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else if (eff_busy >= 650u && want_khz < 1632000ull) {\n'
        '\t\t\t\twant_khz = 1632000ull;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}',
        'cpu:v103m_nontouch_lift',
    )
    s = r1(
        s,
        '\tbool high = cam_live || touch_stage == 1u || gpu_idx >= 9u || gpu_ema >= 350u ||\n'
        '\t    perf_khz >= 2400000u || prime_khz >= 2476800u ||\n'
        '\t    perf_demand_khz >= 1700000u || prime_demand_khz >= 1900000u;\n'
        '\tif (high) {\n'
        '\t\treturn ddr_active_ib;\n'
        '\t}\n'
        '\tuint32_t mid_perf_khz = (eff_mode >= 2) ? 1996800u : 1785600u;\n'
        '\tbool mid = (touch_stage == 2u || gpu_ema >= 100u || gpu_busy > 200u ||\n'
        '\t    perf_khz >= mid_perf_khz || prime_khz >= 1958400u ||\n'
        '\t    perf_demand_khz >= 950000u || prime_demand_khz >= 1150000u);',
        '\tbool high = cam_live || touch_stage == 1u || gpu_idx >= 9u || gpu_ema >= 350u ||\n'
        '\t    perf_khz >= 2400000u || prime_khz >= 2476800u ||\n'
        '\t    (perf_khz >= 1785600u && perf_busy >= 850u) ||\n'
        '\t    (prime_khz >= 1958400u && prime_busy >= 850u) ||\n'
        '\t    perf_demand_khz >= 1700000u || prime_demand_khz >= 1900000u;\n'
        '\tif (high) {\n'
        '\t\treturn ddr_active_ib;\n'
        '\t}\n'
        '\tuint32_t mid_perf_khz = (eff_mode >= 2) ? 1996800u : 1363200u;\n'
        '\tbool mid = (touch_stage == 2u || gpu_ema >= 100u || gpu_busy > 200u ||\n'
        '\t    perf_khz >= mid_perf_khz || prime_khz >= 1958400u ||\n'
        '\t    perf_busy >= 750u || prime_busy >= 750u ||\n'
        '\t    perf_demand_khz >= 950000u || prime_demand_khz >= 1150000u);',
        'cpu:v103m_ddr_burst_tier',
    )
    s = r1(
        s,
        '\t\t\tquiet_light = dada_quiet_light_guard_w46(quiet_light, compute_burst);',
        '\t\t\tquiet_light = dada_quiet_light_guard_w46(quiet_light, compute_burst);\n'
        '\t\t\tif (!panel_dark && ((domains > 0u && busy[0] >= 650u) ||\n'
        '\t\t\t    (domains > 1u && busy[1] >= 650u) || gpu_busy >= 250u)) {\n'
        '\t\t\t\tquiet_light = false;\n'
        '\t\t\t\tquiet_light_ticks = 0u;\n'
        '\t\t\t}',
        'cpu:v103m_ql_instant_exit',
    )
    s = r1(
        s,
        '\t} else if (gpu < mid_idx) {\n'
        '\t\tif (gpu_busy > 700u && gpu < gpu_cap) {\n'
        '\t\t\twant = MIN(MAX(gpu + 2u, mid_idx), gpu_cap);\n'
        '\t\t\t*gpu_down = 0u;\n'
        '\t\t} else if ((gpu_ema > 520u || gpu_busy > 600u) && gpu < gpu_cap) {',
        '\t} else if (gpu < mid_idx) {\n'
        '\t\tif (gpu_busy > 650u && gpu < gpu_cap) {\n'
        '\t\t\twant = MIN(MAX(gpu + 2u, mid_idx), gpu_cap);\n'
        '\t\t\t*gpu_down = 0u;\n'
        '\t\t} else if ((gpu_ema > 450u || gpu_busy > 450u) && gpu < gpu_cap) {',
        'cpu:v103m_gpu_120hz_step',
    )
    # V103q (GIT-LINCC Wave-73): frame-paced 30/60/90/120 FPS power/thermal governor (kill-switch game_pace_w73=0).
    # Preserves 100% of Geekbench 5/7 Compute, touch bursts, camera streaming, and 120 Hz active UI responsiveness,
    # while gliding sustained frame-capped games/video down to demand-matched GPU OPPs, relaxing 0x3fff DDR at >=42.5 C,
    # and scaling CPU GPU-feed floor to real demand (+35% headroom).
    s = r1(
        s,
        'static volatile uint32_t g_stat_gpu_bridge;        /* v58-w54: sustained Ring-1 GPU compute-bridge active flag */',
        'static volatile uint32_t g_stat_gpu_bridge;        /* v58-w54: sustained Ring-1 GPU compute-bridge active flag */\n'
        'static volatile int      g_gpu_therm_v78 = 1;      /* V103s (nx789j v78): SM8750 GPU therm/bridge/DDR/tpress */\n'
        'static volatile int      g_gpu_feed_floor = 1;     /* V103s (nx789j v78): GPU-sustained CPU submission-feed floor */\n'
        'static volatile int      g_therm_smooth_w66 = 1;   /* V103s (nx789j w66): 6-tier smooth thermal + 500ms +/-1 OPP slew */\n'
        'static volatile uint32_t g_stat_therm_tier_w66;\n'
        'static volatile uint32_t g_stat_slew_p0_khz_w66;\n'
        'static volatile uint32_t g_stat_slew_p1_khz_w66;\n'
        'static volatile uint32_t g_stat_slew_gpu_mhz_w66;\n'
        'static volatile uint64_t g_stat_slew_steps_w66;\n'
        'static volatile int      g_game_pace_w73 = 1;      /* V103q Wave-73: 30/60/90/120 FPS paced GPU/DDR/CPU governor */\n'
        'static volatile uint32_t g_stat_gp_cap_idx_w73;\n'
        'static volatile uint32_t g_stat_gp_cap_mhz_w73;\n'
        'static volatile uint32_t g_stat_gp_band_w73;\n'
        'static volatile uint64_t g_stat_gp_ddr_saved_w73;\n'
        'static volatile uint64_t g_stat_gp_cpu_saved_w73;\n'
        'static volatile uint64_t g_stat_gp_releases_w73;',
        'cpu:w73_globals',
    )
    s = r1(
        s,
        'extern uint64_t hakios_dada_gpu_total_submits(void) __attribute__((weak));',
        'extern uint64_t hakios_dada_gpu_total_submits(void) __attribute__((weak));\n'
        'extern uint64_t hakios_fb_presented(uint64_t *wait_out, uint64_t *slow_out) __attribute__((weak));',
        'cpu:w73_fb_presented_decl',
    )
    w73_helpers = (
        '/* ---- V103q Wave-73 frame-paced 30/60/90/120 FPS power/thermal governor (FP_ARITH=0) ---- */\n'
        '#define DADA_GP_W73_SPARE_STEP_US      500000u\n'
        '#define DADA_GP_W73_FAST_BUSY          880u\n'
        '#define DADA_GP_W73_FAST_EMA           820u\n'
        '#define DADA_GP_W73_DDR_COOL_DC        425\n'
        '#define DADA_GP_W73_DDR_BURST_DC       435\n'
        '#define DADA_GP_W73_CPU_WARM_DC        415\n'
        '#define DADA_GP_W73_CPU_HEADROOM_PCT   135ull\n'
        '#define DADA_GP_W73_PERF_MIN_FLOOR     1555200ull\n'
        '#define DADA_GP_W73_PRIME_MIN_FLOOR    1785600ull\n\n'
        'struct dada_game_pace_state_w73 {\n'
        '\tuint32_t cap_idx;\n'
        '\tuint32_t spare_us;\n'
        '\tuint8_t  fps_band;\n'
        '\tuint8_t  pad[3];\n'
        '};\n\n'
        'static inline uint8_t\n'
        'dada_game_pace_detect_band_w73(uint64_t elapsed_us, uint64_t frames, bool was_capped, uint8_t prev_band)\n'
        '{\n'
        '\tif (elapsed_us == 0ull || elapsed_us > 750000ull || frames == 0ull || frames > 120ull) return 0u;\n'
        '\tuint64_t fps_x10 = (frames * 10000000ull) / elapsed_us;\n'
        '\tif (was_capped && prev_band == 120u) { if (fps_x10 >= 1120ull && fps_x10 <= 1280ull) return 120u; }\n'
        '\telse if (fps_x10 >= 1160ull && fps_x10 <= 1280ull) return 120u;\n'
        '\tif (was_capped && prev_band == 90u) { if (fps_x10 >= 840ull && fps_x10 <= 960ull) return 90u; }\n'
        '\telse if (fps_x10 >= 870ull && fps_x10 <= 950ull) return 90u;\n'
        '\tif (was_capped && prev_band == 60u) { if (fps_x10 >= 540ull && fps_x10 <= 660ull) return 60u; }\n'
        '\telse if (fps_x10 >= 570ull && fps_x10 <= 650ull) return 60u;\n'
        '\tif (was_capped && prev_band == 30u) { if (fps_x10 >= 265ull && fps_x10 <= 335ull) return 30u; }\n'
        '\telse if (fps_x10 >= 280ull && fps_x10 <= 330ull) return 30u;\n'
        '\treturn 0u;\n'
        '}\n\n'
        'static inline bool\n'
        'dada_game_pace_fast_release_w73(struct dada_game_pace_state_w73 *st, bool gpu_burst_active,\n'
        '    uint32_t gpu_busy, uint32_t gpu_ema)\n'
        '{\n'
        '\tif (st == NULL || st->cap_idx == 0u) return false;\n'
        '\tif (gpu_burst_active || gpu_busy >= DADA_GP_W73_FAST_BUSY || gpu_ema >= DADA_GP_W73_FAST_EMA) {\n'
        '\t\tst->cap_idx = 0u; st->spare_us = 0u; st->fps_band = 0u;\n'
        '\t\treturn true;\n'
        '\t}\n'
        '\treturn false;\n'
        '}\n\n'
        'static inline uint32_t\n'
        'dada_game_pace_update_w73(struct dada_game_pace_state_w73 *st, bool enabled, bool gpu_burst_active,\n'
        '    bool slow_120, uint64_t elapsed_us, uint64_t frames, uint64_t wait_us,\n'
        '    uint32_t gpu_ema, uint32_t gpu_busy, uint32_t gpu_low, uint32_t gpu_cap, bool *released_out)\n'
        '{\n'
        '\tif (released_out != NULL) *released_out = false;\n'
        '\tif (st == NULL) return 0u;\n'
        '\tbool had_cap = (st->cap_idx != 0u);\n'
        '\tif (!enabled || gpu_burst_active || gpu_ema >= 840u || gpu_busy >= 900u || gpu_cap <= gpu_low) {\n'
        '\t\tst->cap_idx = 0u; st->spare_us = 0u; st->fps_band = 0u;\n'
        '\t\tif (had_cap && released_out != NULL) *released_out = true;\n'
        '\t\treturn 0u;\n'
        '\t}\n'
        '\tuint8_t band = dada_game_pace_detect_band_w73(elapsed_us, frames, had_cap, st->fps_band);\n'
        '\tif (band == 0u || (band == 120u && slow_120) || (had_cap && st->fps_band != 0u && band > st->fps_band)) {\n'
        '\t\tst->cap_idx = 0u; st->spare_us = 0u; st->fps_band = 0u;\n'
        '\t\tif (had_cap && released_out != NULL) *released_out = true;\n'
        '\t\treturn 0u;\n'
        '\t}\n'
        '\tuint32_t floor_idx, start_idx, ema_dn, ema_up;\n'
        '\tuint64_t wait_enter, wait_hold;\n'
        '\tif (band == 120u) { floor_idx = 10u; start_idx = 11u; wait_enter = 3800ull; wait_hold = 4400ull; ema_dn = 680u; ema_up = 760u; }\n'
        '\telse if (band == 90u) { floor_idx = 9u; start_idx = 11u; wait_enter = 5000ull; wait_hold = 5800ull; ema_dn = 660u; ema_up = 760u; }\n'
        '\telse if (band == 60u) { floor_idx = 8u; start_idx = 10u; wait_enter = 6500ull; wait_hold = 7800ull; ema_dn = 650u; ema_up = 760u; }\n'
        '\telse { floor_idx = 6u; start_idx = 9u; wait_enter = 9500ull; wait_hold = 12000ull; ema_dn = 600u; ema_up = 720u; }\n'
        '\tif (floor_idx < gpu_low) floor_idx = gpu_low;\n'
        '\tif (floor_idx >= gpu_cap) { st->cap_idx = 0u; st->spare_us = 0u; st->fps_band = 0u; return 0u; }\n'
        '\tif (!had_cap) {\n'
        '\t\tif (gpu_ema >= ema_dn || wait_us > frames * wait_enter) { st->spare_us = 0u; st->fps_band = 0u; return 0u; }\n'
        '\t\tuint32_t init_cap = (start_idx < gpu_cap) ? start_idx : (gpu_cap - 1u);\n'
        '\t\tst->cap_idx = (init_cap < floor_idx) ? floor_idx : init_cap;\n'
        '\t\tst->spare_us = 0u; st->fps_band = band;\n'
        '\t\treturn st->cap_idx;\n'
        '\t}\n'
        '\tif (st->cap_idx > gpu_cap) st->cap_idx = gpu_cap;\n'
        '\tst->fps_band = band;\n'
        '\tif (gpu_ema >= ema_up || gpu_busy >= 840u || wait_us > frames * wait_hold) {\n'
        '\t\tst->spare_us = 0u;\n'
        '\t\tif (released_out != NULL) *released_out = true;\n'
        '\t\tif (st->cap_idx + 1u >= gpu_cap) { st->cap_idx = 0u; st->fps_band = 0u; return 0u; }\n'
        '\t\tst->cap_idx++;\n'
        '\t\treturn st->cap_idx;\n'
        '\t}\n'
        '\tif (gpu_ema < ema_dn && wait_us <= frames * wait_enter) {\n'
        '\t\tuint32_t add = (elapsed_us > DADA_GP_W73_SPARE_STEP_US) ? DADA_GP_W73_SPARE_STEP_US : (uint32_t)elapsed_us;\n'
        '\t\tuint32_t next_spare = st->spare_us + add;\n'
        '\t\tif (next_spare >= DADA_GP_W73_SPARE_STEP_US) {\n'
        '\t\t\tif (st->cap_idx > floor_idx) { st->cap_idx--; st->spare_us = 0u; }\n'
        '\t\t\telse { st->spare_us = DADA_GP_W73_SPARE_STEP_US; }\n'
        '\t\t} else { st->spare_us = next_spare; }\n'
        '\t\treturn st->cap_idx;\n'
        '\t}\n'
        '\tst->spare_us = 0u;\n'
        '\treturn st->cap_idx;\n'
        '}\n\n'
        'static inline uint32_t\n'
        'dada_ddr_target_ib_w73(uint32_t base_ib, bool enabled, int profile, bool panel_dark,\n'
        '    bool gpu_burst_active, uint32_t game_pace_cap, uint32_t gpu_ema, int32_t batt_dc,\n'
        '    uint32_t ddr_active_ib, bool *saved_out)\n'
        '{\n'
        '\tif (saved_out != NULL) *saved_out = false;\n'
        '\tif (!enabled || panel_dark || profile == 2 || base_ib <= ddr_active_ib) return base_ib;\n'
        '\tbool valid_batt = (batt_dc > -2000 && batt_dc <= 1000);\n'
        '\tif (gpu_burst_active && (!valid_batt || batt_dc < DADA_GP_W73_DDR_BURST_DC)) return base_ib;\n'
        '\tif (game_pace_cap == 0u && gpu_ema >= 600u && (!valid_batt || batt_dc < DADA_GP_W73_DDR_COOL_DC)) return base_ib;\n'
        '\tif (saved_out != NULL) *saved_out = true;\n'
        '\treturn ddr_active_ib;\n'
        '}\n\n'
        'static inline uint64_t\n'
        'dada_cpu_burst_floor_khz_w73(uint64_t base_floor_khz, bool enabled, int profile, uint32_t domain,\n'
        '    uint32_t demand_khz, bool panel_dark, bool gpu_burst_active, uint32_t game_pace_cap,\n'
        '    int32_t batt_dc, bool *saved_out)\n'
        '{\n'
        '\tif (saved_out != NULL) *saved_out = false;\n'
        '\tif (!enabled || panel_dark || profile == 2 || base_floor_khz == 0ull || gpu_burst_active || domain > 1u) return base_floor_khz;\n'
        '\tbool warm = (batt_dc >= DADA_GP_W73_CPU_WARM_DC && batt_dc <= 1000);\n'
        '\tif (game_pace_cap == 0u && !warm) return base_floor_khz;\n'
        '\tuint64_t min_floor = (domain == 1u) ? DADA_GP_W73_PRIME_MIN_FLOOR : DADA_GP_W73_PERF_MIN_FLOOR;\n'
        '\tuint64_t dem_headroom = ((uint64_t)demand_khz * DADA_GP_W73_CPU_HEADROOM_PCT) / 100ull;\n'
        '\tuint64_t paced = (dem_headroom > min_floor) ? dem_headroom : min_floor;\n'
        '\tif (paced < base_floor_khz) {\n'
        '\t\tif (saved_out != NULL) *saved_out = true;\n'
        '\t\treturn paced;\n'
        '\t}\n'
        '\treturn base_floor_khz;\n'
        '}\n'
        '/* ---- End V103q Wave-73 frame-paced power/thermal governor ---- */\n\n'
        '/* ---- V103s (nx789j v78/v79 + Wave-66/73) SM8750 GPU therm, CPU feed floor, 6-tier smooth thermal & slew (FP_ARITH=0) ---- */\n'
        '#define DADA_GBURST_GPU_COOL_DC_V78         880\n'
        '#define DADA_GBURST_ACTIVE_BUSY_V78         150u\n'
        '#define DADA_GPU_FEED_PERF_HI_KHZ_V78       2745600u\n'
        '#define DADA_GPU_FEED_PERF_MID_KHZ_V78      2227200u\n'
        '#define DADA_GPU_FEED_PERF_LO_KHZ_V78       1785600u\n'
        '#define DADA_GPU_FEED_PRIME_HI_KHZ_V78      2880000u\n'
        '#define DADA_GPU_FEED_PRIME_LO_KHZ_V78      2246400u\n'
        '#define DADA_GBURST_ARM_DEM_MHZ_W58         300u\n'
        '#define DADA_GBURST_ARM_EMA_DEM_MHZ_W58     240u\n'
        '#define DADA_GBURST_KEEP_EMA_DEM_MHZ_W58    260u\n'
        '#define DADA_GPU_FEED_PERF_MIN_KHZ_W58      1152000u\n'
        '#define DADA_GPU_FEED_PERF_MIN_DEM_W58      500000u\n'
        '#define DADA_GPU_FEED_PRIME_MIN_KHZ_W58     1401600u\n'
        '#define DADA_GPU_FEED_PRIME_MIN_DEM_W58     450000u\n'
        '#define DADA_THERM_W66_MAX_TIER             6u\n'
        '#define DADA_THERM_W66_CONFIRM              2u\n\n'
        'struct dada_therm_smooth_state_w66 {\n'
        '\tuint8_t  up_streak;\n'
        '\tuint8_t  pending_tier;\n'
        '\tuint32_t slew_p0_lvl;\n'
        '\tuint32_t slew_p1_lvl;\n'
        '\tuint32_t slew_gpu_idx;\n'
        '};\n\n'
        'static inline uint32_t\n'
        'dada_gpu_thermal_step_cap_v78(bool enabled, bool nx789j, bool therm_split, int profile, int fan_duty,\n'
        '    int32_t gpu_temp_dc, int32_t soc_temp_dc, int32_t base_hot_dc, int32_t base_cool_dc,\n'
        '    int32_t base_too_hot_dc, int32_t any_too_hot_dc, uint32_t cur_cap, uint32_t gpu_low, uint32_t gpu_high)\n'
        '{\n'
        '\tif (!enabled || !nx789j || !therm_split) {\n'
        '\t\treturn dada_gpu_thermal_step_cap_v68(nx789j, therm_split, profile, fan_duty,\n'
        '\t\t    gpu_temp_dc, soc_temp_dc, base_hot_dc, base_cool_dc, base_too_hot_dc,\n'
        '\t\t    any_too_hot_dc, cur_cap, gpu_low, gpu_high);\n'
        '\t}\n'
        '\tint32_t h = base_hot_dc, k = base_cool_dc, th = base_too_hot_dc;\n'
        '\tif (profile == 2) {\n'
        '\t\tif (fan_duty >= 40) { h = MAX(h, 960); k = MAX(k, 880); th = MAX(th, 1020); }\n'
        '\t\telse { h = MAX(h, 930); k = MAX(k, 850); th = MAX(th, 990); }\n'
        '\t} else if (profile == 1) {\n'
        '\t\tif (fan_duty >= 40) { h = MAX(h, 950); k = MAX(k, 870); th = MAX(th, 1010); }\n'
        '\t\telse { h = MAX(h, 920); k = MAX(k, 840); th = MAX(th, 980); }\n'
        '\t} else {\n'
        '\t\th = MAX(h, 860); k = MAX(k, 790); th = MAX(th, 940);\n'
        '\t}\n'
        '\tbool valid_g = (gpu_temp_dc > -2000 && gpu_temp_dc < 1500);\n'
        '\tbool valid_s = (soc_temp_dc > -2000 && soc_temp_dc < 1500);\n'
        '\tif ((valid_g && gpu_temp_dc >= DADA_GPU_THERM_CRIT_DC_V68) ||\n'
        '\t    (valid_s && soc_temp_dc > any_too_hot_dc)) return gpu_low;\n'
        '\tif (valid_g && gpu_temp_dc > th) return (cur_cap > gpu_low + 2u) ? (cur_cap - 2u) : gpu_low;\n'
        '\tif (valid_g && gpu_temp_dc > h) return (cur_cap > gpu_low) ? (cur_cap - 1u) : gpu_low;\n'
        '\tif (valid_g && gpu_temp_dc < k && cur_cap < gpu_high) {\n'
        '\t\tuint32_t step = (gpu_temp_dc <= (k - 60)) ? 2u : 1u;\n'
        '\t\tuint32_t next = cur_cap + step;\n'
        '\t\treturn (next > gpu_high) ? gpu_high : next;\n'
        '\t}\n'
        '\treturn cur_cap;\n'
        '}\n\n'
        'static inline int\n'
        'dada_ios_thermal_pressure_v78(bool enabled, bool nx789j, int fan_duty, int32_t soc_dc, int32_t gpu_dc,\n'
        '    uint32_t batt_lvl, bool perf_throttled, bool prime_throttled, bool gpu_throttled)\n'
        '{\n'
        '\tif (!enabled || !nx789j) {\n'
        '\t\treturn dada_ios_thermal_pressure_w52(nx789j, fan_duty, soc_dc, gpu_dc,\n'
        '\t\t    batt_lvl, perf_throttled, prime_throttled, gpu_throttled);\n'
        '\t}\n'
        '\tbool s_ok = (soc_dc > -2000 && soc_dc < 1500);\n'
        '\tbool g_ok = (gpu_dc > -2000 && gpu_dc < 1500);\n'
        '\tbool active_fan = (fan_duty >= 40);\n'
        '\tint32_t s4 = active_fan ? 1150 : 1100, s3 = active_fan ? 1100 : 1040;\n'
        '\tint32_t s2 = active_fan ? 1050 : 960,  s1 = active_fan ? 980  : 880;\n'
        '\tint32_t g4 = active_fan ? 1020 : 990,  g3 = active_fan ? 970  : 940;\n'
        '\tint32_t g2 = active_fan ? 910  : 880,  g1 = active_fan ? 840  : 800;\n'
        '\tif ((s_ok && soc_dc >= s4) || (g_ok && gpu_dc >= g4)) return 4;\n'
        '\tif ((s_ok && soc_dc >= s3) || (g_ok && gpu_dc >= g3) || batt_lvl >= 3u) return 3;\n'
        '\tif ((s_ok && soc_dc >= s2) || (g_ok && gpu_dc >= g2) || batt_lvl >= 2u || (perf_throttled && prime_throttled)) return 2;\n'
        '\tif ((s_ok && soc_dc >= s1) || (g_ok && gpu_dc >= g1) || batt_lvl >= 1u || perf_throttled || prime_throttled || gpu_throttled) return 1;\n'
        '\treturn 0;\n'
        '}\n\n'
        'static inline uint32_t\n'
        'dada_gpu_next_level_v78(bool enabled, int eff_mode, int profile, bool panel_dark, uint32_t touch_stage,\n'
        '    bool gpu_burst_active, bool gpu_sustained, uint32_t batt_therm_lvl, int32_t gpu_temp_dc,\n'
        '    uint32_t gpu, uint32_t gpu_busy, uint32_t gpu_ema, uint32_t gpu_low, uint32_t gpu_cap,\n'
        '    uint32_t eff_boost_lvl, uint32_t mid_idx, uint32_t gpu_speeds, uint32_t *gpu_down)\n'
        '{\n'
        '\tuint32_t want = dada_gpu_next_level_v70(eff_mode, profile, panel_dark, touch_stage,\n'
        '\t    gpu_burst_active, gpu_sustained, batt_therm_lvl, gpu_temp_dc, gpu, gpu_busy, gpu_ema,\n'
        '\t    gpu_low, gpu_cap, eff_boost_lvl, mid_idx, gpu_speeds, gpu_down);\n'
        '\tif (!enabled || panel_dark || eff_mode <= 0 || batt_therm_lvl >= 2u) return want;\n'
        '\tbool cool_ok = (gpu_temp_dc <= -2000 || gpu_temp_dc >= 1500 || gpu_temp_dc < DADA_GBURST_GPU_COOL_DC_V78);\n'
        '\tif (!cool_ok) return MIN(want, gpu_cap);\n'
        '\tuint32_t eff_mid = mid_idx;\n'
        '\tif (eff_mid < gpu_low) eff_mid = gpu_low;\n'
        '\tif (eff_mid > gpu_cap) eff_mid = gpu_cap;\n'
        '\tif (gpu_sustained) {\n'
        '\t\tif (gpu_burst_active || gpu_busy >= DADA_GBURST_ACTIVE_BUSY_V78) { want = gpu_cap; *gpu_down = 0u; }\n'
        '\t\telse if (want < eff_mid) { want = eff_mid; *gpu_down = 0u; }\n'
        '\t} else if (gpu_burst_active && want < gpu_cap) {\n'
        '\t\tif (profile == 2 || (gpu_busy >= 650u && gpu_ema >= 250u)) {\n'
        '\t\t\tuint32_t fast = (gpu + 4u < gpu_cap) ? (gpu + 4u) : gpu_cap;\n'
        '\t\t\tif (fast > want) want = fast;\n'
        '\t\t\t*gpu_down = 0u;\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn MIN(want, gpu_cap);\n'
        '}\n\n'
        'static inline uint32_t\n'
        'dada_ddr_target_ib_v78(bool enabled, int eff_mode, bool panel_dark, bool cam_live, uint32_t touch_stage,\n'
        '    bool compute_burst, bool gpu_burst_active, bool gpu_sustained, uint32_t gpu_idx, uint32_t gpu_busy,\n'
        '    uint32_t gpu_ema, uint32_t perf_lvl, uint32_t perf_khz, uint32_t perf_busy, uint32_t perf_demand_khz,\n'
        '    uint32_t prime_lvl, uint32_t prime_khz, uint32_t prime_busy, uint32_t prime_demand_khz,\n'
        '    uint32_t ddr_peak_ib, uint32_t ddr_active_ib, uint32_t ddr_idle_ib, uint32_t ddr_dark_ib)\n'
        '{\n'
        '\tuint32_t base = dada_ddr_target_ib_w54(eff_mode, panel_dark, cam_live, touch_stage,\n'
        '\t    compute_burst, gpu_burst_active, gpu_sustained, gpu_idx, gpu_busy, gpu_ema,\n'
        '\t    perf_lvl, perf_khz, perf_busy, perf_demand_khz, prime_lvl, prime_khz, prime_busy, prime_demand_khz,\n'
        '\t    ddr_peak_ib, ddr_active_ib, ddr_idle_ib, ddr_dark_ib);\n'
        '\tif (!enabled || panel_dark || eff_mode <= 0 || ddr_peak_ib <= ddr_active_ib || base < ddr_active_ib) return base;\n'
        '\tuint32_t peak = (ddr_peak_ib > DADA_DDR_PEAK_MAX_IB_W47) ? DADA_DDR_PEAK_MAX_IB_W47 : ddr_peak_ib;\n'
        '\tif (gpu_idx >= 9u && (gpu_ema >= 600u || (gpu_sustained && (gpu_burst_active || gpu_busy >= DADA_GBURST_ACTIVE_BUSY_V78)))) {\n'
        '\t\treturn peak;\n'
        '\t}\n'
        '\treturn base;\n'
        '}\n\n'
        'static inline uint32_t\n'
        'dada_gpu_bridge_eff_busy_w58(uint32_t gpu_busy, uint32_t gpu_ema, uint32_t cur_gpu_mhz,\n'
        '    bool gpu_burst_active, bool already_sustained)\n'
        '{\n'
        '\tif (gpu_burst_active || cur_gpu_mhz == 0u) return gpu_busy;\n'
        '\tuint32_t dem_mhz = (uint32_t)(((uint64_t)gpu_busy * (uint64_t)cur_gpu_mhz) / 1000ull);\n'
        '\tuint32_t ema_dem_mhz = (uint32_t)(((uint64_t)gpu_ema * (uint64_t)cur_gpu_mhz) / 1000ull);\n'
        '\tif (already_sustained) return (ema_dem_mhz >= DADA_GBURST_KEEP_EMA_DEM_MHZ_W58) ? gpu_ema : 0u;\n'
        '\treturn (dem_mhz >= DADA_GBURST_ARM_DEM_MHZ_W58 && ema_dem_mhz >= DADA_GBURST_ARM_EMA_DEM_MHZ_W58) ? gpu_busy : 0u;\n'
        '}\n\n'
        'static inline bool\n'
        'dada_gpu_bridge_update_v79(struct dada_gpu_bridge_w54 *st, bool v78_en, int eff_mode,\n'
        '    bool panel_dark, uint32_t window_ms, bool gpu_burst_active, uint32_t gpu_busy)\n'
        '{\n'
        '\tif (!v78_en) return dada_gpu_bridge_update_w54(st, eff_mode, panel_dark, window_ms, gpu_burst_active, gpu_busy);\n'
        '\tif (st == NULL) return false;\n'
        '\tif (eff_mode <= 0 || panel_dark) { st->hi_ms = 0u; st->lo_ms = 0u; st->sustained = 0u; return false; }\n'
        '\tuint32_t dt = (window_ms < 20u) ? 20u : (window_ms > 60000u ? 60000u : window_ms);\n'
        '\tbool heavy = (gpu_busy >= 350u) || (gpu_burst_active && gpu_busy >= 200u);\n'
        '\tbool keep = (gpu_busy >= 220u) || gpu_burst_active;\n'
        '\tif (st->sustained == 0u) {\n'
        '\t\tst->lo_ms = 0u;\n'
        '\t\tif (heavy) {\n'
        '\t\t\tuint32_t next_hi = (uint32_t)st->hi_ms + dt;\n'
        '\t\t\tst->hi_ms = (next_hi > 60000u) ? 60000u : (uint16_t)next_hi;\n'
        '\t\t\tif (st->hi_ms >= 140u) st->sustained = 1u;\n'
        '\t\t} else { st->hi_ms = 0u; }\n'
        '\t} else if (keep) {\n'
        '\t\tst->lo_ms = 0u;\n'
        '\t} else {\n'
        '\t\tuint32_t next_lo = (uint32_t)st->lo_ms + dt;\n'
        '\t\tst->lo_ms = (next_lo > 60000u) ? 60000u : (uint16_t)next_lo;\n'
        '\t\tif (st->lo_ms >= 1500u) { st->sustained = 0u; st->hi_ms = 0u; st->lo_ms = 0u; }\n'
        '\t}\n'
        '\treturn st->sustained != 0u;\n'
        '}\n\n'
        'static inline uint32_t\n'
        'dada_cpu_feed_eff_busy_w58(uint32_t domain, uint32_t eff_busy, uint32_t cur_khz, uint32_t demand_khz)\n'
        '{\n'
        '\tif (domain == 0u && cur_khz < DADA_GPU_FEED_PERF_MIN_KHZ_W58 && demand_khz < DADA_GPU_FEED_PERF_MIN_DEM_W58) return 0u;\n'
        '\tif (domain == 1u && cur_khz < DADA_GPU_FEED_PRIME_MIN_KHZ_W58 && demand_khz < DADA_GPU_FEED_PRIME_MIN_DEM_W58) return 0u;\n'
        '\treturn eff_busy;\n'
        '}\n\n'
        'static inline uint64_t\n'
        'dada_cpu_burst_floor_khz_v78(bool enabled, int eff_mode, int profile, uint32_t domain,\n'
        '    uint32_t eff_busy, uint32_t knee_khz, bool panel_dark, uint32_t batt_lvl,\n'
        '    uint64_t touch_since_ns, uint64_t gburst_since_ns, bool gpu_sustained)\n'
        '{\n'
        '\tuint64_t base = dada_cpu_burst_floor_khz_w23e(eff_mode, profile, domain, eff_busy,\n'
        '\t    knee_khz, panel_dark, batt_lvl, touch_since_ns, gburst_since_ns);\n'
        '\tif (!enabled || panel_dark || eff_mode != 1 || profile == 2 || batt_lvl >= 2u || !gpu_sustained) return base;\n'
        '\tuint64_t feed = 0ull;\n'
        '\tif (domain == 0u) {\n'
        '\t\tif (eff_busy >= 700u) feed = (uint64_t)DADA_GPU_FEED_PERF_HI_KHZ_V78;\n'
        '\t\telse if (eff_busy >= 450u) feed = (uint64_t)DADA_GPU_FEED_PERF_MID_KHZ_V78;\n'
        '\t\telse if (eff_busy >= 200u) feed = (uint64_t)DADA_GPU_FEED_PERF_LO_KHZ_V78;\n'
        '\t} else if (domain == 1u) {\n'
        '\t\tif (eff_busy >= 550u) feed = (uint64_t)DADA_GPU_FEED_PRIME_HI_KHZ_V78;\n'
        '\t\telse if (eff_busy >= 250u) feed = (uint64_t)DADA_GPU_FEED_PRIME_LO_KHZ_V78;\n'
        '\t}\n'
        '\treturn (feed > base) ? feed : base;\n'
        '}\n\n'
        'static inline uint32_t\n'
        'dada_batt_therm_tier_w66(struct dada_therm_smooth_state_w66 *st, bool enabled, bool paced, int profile,\n'
        '    int fan_duty, int32_t batt_dc, uint32_t uptime_s, uint32_t prev_tier)\n'
        '{\n'
        '\tif (!enabled || batt_dc <= -2000 || batt_dc > 1000) {\n'
        '\t\tif (st != NULL) { st->up_streak = 0u; st->pending_tier = 0u; }\n'
        '\t\treturn 0u;\n'
        '\t}\n'
        '\tif (prev_tier > DADA_THERM_W66_MAX_TIER) prev_tier = DADA_THERM_W66_MAX_TIER;\n'
        '\tint32_t up[6];\n'
        '\tif (profile == 2 || fan_duty >= 80) { up[0]=418; up[1]=430; up[2]=440; up[3]=448; up[4]=454; up[5]=460; }\n'
        '\telse if (fan_duty >= 40) { up[0]=412; up[1]=424; up[2]=435; up[3]=444; up[4]=451; up[5]=457; }\n'
        '\telse if (paced) { up[0]=400; up[1]=412; up[2]=424; up[3]=434; up[4]=444; up[5]=455; }\n'
        '\telse { up[0]=405; up[1]=418; up[2]=430; up[3]=440; up[4]=448; up[5]=455; }\n'
        '\tuint32_t target = prev_tier;\n'
        '\tfor (uint32_t t = DADA_THERM_W66_MAX_TIER; t >= 1u; t--) {\n'
        '\t\tif (batt_dc >= up[t - 1u]) { if (t > target) target = t; break; }\n'
        '\t}\n'
        '\twhile (target > 0u) {\n'
        '\t\tint32_t hyst = (target == DADA_THERM_W66_MAX_TIER) ? 20 : 15;\n'
        '\t\tif (batt_dc <= up[target - 1u] - hyst) target--; else break;\n'
        '\t}\n'
        '\tif (uptime_s < DADA_BOOT_THERM_WINDOW_S_W25 && prev_tier == 0u && target <= 2u) target = 0u;\n'
        '\tif (target > prev_tier && target < DADA_THERM_W66_MAX_TIER && st != NULL) {\n'
        '\t\tif (st->pending_tier == (uint8_t)target) { if (st->up_streak < 255u) st->up_streak++; }\n'
        '\t\telse { st->pending_tier = (uint8_t)target; st->up_streak = 1u; }\n'
        '\t\tif (st->up_streak < DADA_THERM_W66_CONFIRM) return prev_tier;\n'
        '\t\tst->up_streak = 0u; st->pending_tier = 0u; return target;\n'
        '\t}\n'
        '\tif (st != NULL) { st->up_streak = 0u; st->pending_tier = 0u; }\n'
        '\treturn target;\n'
        '}\n\n'
        'static inline uint32_t\n'
        'dada_batt_therm_ios_lvl_w66(uint32_t tier)\n'
        '{\n'
        '\tif (tier >= 6u) return 3u;\n'
        '\tif (tier >= 4u) return 2u;\n'
        '\tif (tier >= 2u) return 1u;\n'
        '\treturn 0u;\n'
        '}\n\n'
        'static inline void\n'
        'dada_batt_therm_caps_w66(uint32_t tier, bool paced, int profile, int fan_duty, bool gpu_sustained,\n'
        '    struct dada_batt_therm_caps *out)\n'
        '{\n'
        '\t/* v78 W73 passive branch only. Retain legacy and gaming profiles. */\n'
        '\tif (paced && profile != 2 && fan_duty < 40) {\n'
        '\t\tstatic const uint32_t perf[]  = {0, 2572800, 2400000, 2227200, 1996800, 1785600, 1363200};\n'
        '\t\tstatic const uint32_t prime[] = {0, 2880000, 2668800, 2476800, 2246400, 1958400, 1478400};\n'
        '\t\tstatic const uint8_t gpu[]    = {0, 11, 10, 9, 8, 7, 5};\n'
        '\t\tstatic const uint8_t touch[]  = {0, 0, 1, 1, 2, 2, 3};\n'
        '\t\ttier = MIN(tier, DADA_THERM_W66_MAX_TIER);\n'
        '\t\tout->perf_max_khz = perf[tier]; out->prime_max_khz = prime[tier];\n'
        '\t\tout->gpu_max_idx = gpu[tier]; out->touch_cap = touch[tier];\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tbool high_headroom = (profile == 2 || fan_duty >= 80);\n'
        '\tbool game_bias = high_headroom || (gpu_sustained && fan_duty >= 40);\n'
        '\tout->perf_max_khz = 0u; out->prime_max_khz = 0u; out->gpu_max_idx = 0u; out->touch_cap = 0u;\n'
        '\tif (tier == 0u) return;\n'
        '\tif (tier == 1u) { out->perf_max_khz = high_headroom ? 2880000u : 2745600u; out->prime_max_khz = high_headroom ? 3283200u : 3072000u; out->gpu_max_idx = game_bias ? 13u : 12u; out->touch_cap = 0u; }\n'
        '\telse if (tier == 2u) { out->perf_max_khz = high_headroom ? 2745600u : 2572800u; out->prime_max_khz = high_headroom ? 3072000u : 2880000u; out->gpu_max_idx = game_bias ? 11u : 10u; out->touch_cap = 1u; }\n'
        '\telse if (tier == 3u) { out->perf_max_khz = high_headroom ? 2572800u : 2400000u; out->prime_max_khz = high_headroom ? 2880000u : 2668800u; out->gpu_max_idx = 10u; out->touch_cap = 1u; }\n'
        '\telse if (tier == 4u) { out->perf_max_khz = high_headroom ? 2400000u : 2227200u; out->prime_max_khz = high_headroom ? 2668800u : 2476800u; out->gpu_max_idx = 9u; out->touch_cap = 2u; }\n'
        '\telse if (tier == 5u) { out->perf_max_khz = high_headroom ? 2227200u : 1996800u; out->prime_max_khz = high_headroom ? 2476800u : 2246400u; out->gpu_max_idx = high_headroom ? 8u : 7u; out->touch_cap = 2u; }\n'
        '\telse { out->perf_max_khz = 1363200u; out->prime_max_khz = 1478400u; out->gpu_max_idx = 5u; out->touch_cap = 3u; }\n'
        '}\n\n'
        'static inline uint32_t\n'
        'dada_therm_cap_slew_w66(uint32_t *state_p1, bool target_active, uint32_t target_lvl,\n'
        '    bool emergency, uint32_t min_lvl, uint32_t unthrottled_max, bool *stepped)\n'
        '{\n'
        '\tif (stepped != NULL) *stepped = false;\n'
        '\tif (unthrottled_max < min_lvl) unthrottled_max = min_lvl;\n'
        '\tuint32_t goal = target_active ? target_lvl : unthrottled_max;\n'
        '\tif (goal < min_lvl) goal = min_lvl;\n'
        '\tif (goal > unthrottled_max) goal = unthrottled_max;\n'
        '\tif (state_p1 == NULL) return goal;\n'
        '\tuint32_t cur_enc = *state_p1;\n'
        '\tif (cur_enc == 0u && goal >= unthrottled_max) return unthrottled_max;\n'
        '\tuint32_t cur = (cur_enc == 0u) ? unthrottled_max : (cur_enc - 1u);\n'
        '\tif (cur > unthrottled_max) cur = unthrottled_max;\n'
        '\tif (cur < min_lvl) cur = min_lvl;\n'
        '\tuint32_t next;\n'
        '\tif (emergency) next = goal;\n'
        '\telse if (goal < cur) { next = (cur > goal + 1u) ? (cur - 1u) : goal; if (next != goal && stepped != NULL) *stepped = true; }\n'
        '\telse if (goal > cur) { next = (cur + 1u < goal) ? (cur + 1u) : goal; if (next != goal && stepped != NULL) *stepped = true; }\n'
        '\telse next = cur;\n'
        '\tif (next >= unthrottled_max && goal >= unthrottled_max) { *state_p1 = 0u; return unthrottled_max; }\n'
        '\t*state_p1 = next + 1u;\n'
        '\treturn next;\n'
        '}\n'
        '/* ---- End V103s (nx789j v78/v79 + Wave-66) helpers ---- */\n\n'
    )
    s = r1(
        s,
        '/* ---- Pure v72 frequency-scaled compute-burst & light-load bright CL5 guard',
        w73_helpers + '/* ---- Pure v72 frequency-scaled compute-burst & light-load bright CL5 guard',
        'cpu:w73_helpers',
    )
    s = r1(
        s,
        '\tbool gpu_sustained = false;',
        '\tbool gpu_sustained = false;\n'
        '\tbool boot_hot = false;\n'
        '\tstruct dada_therm_smooth_state_w66 therm_w66_st = { 0u, 0u, 0u, 0u, 0u };\n'
        '\tuint32_t therm_tier_w66 = 0u;\n'
        '\tstruct dada_game_pace_state_w73 gp_w73_st = { 0u, 0u, 0u, { 0u, 0u, 0u } };\n'
        '\tuint64_t gp_frame_start = 0ull, gp_frames_start = 0ull, gp_wait_start = 0ull, gp_slow_start = 0ull;',
        'cpu:w73_state_vars',
    )
    s = r1(
        s,
        '\t\tif (PE_parse_boot_argn("dadagpu_bright_slumber", &bslumb_arg, sizeof(bslumb_arg))) {\n'
        '\t\t\tg_gpu_bright_slumber = (bslumb_arg > 2u) ? 2 : (int)bslumb_arg;\n'
        '\t\t}',
        '\t\tif (PE_parse_boot_argn("dadagpu_bright_slumber", &bslumb_arg, sizeof(bslumb_arg))) {\n'
        '\t\t\tg_gpu_bright_slumber = (bslumb_arg > 2u) ? 2 : (int)bslumb_arg;\n'
        '\t\t}\n'
        '\t\tuint32_t gp_w73_arg = 1u;\n'
        '\t\tif (PE_parse_boot_argn("game_pace_w73", &gp_w73_arg, sizeof(gp_w73_arg))) {\n'
        '\t\t\tg_game_pace_w73 = gp_w73_arg != 0u ? 1 : 0;\n'
        '\t\t}\n'
        '\t\tuint32_t w66_arg = 1u;\n'
        '\t\tif (PE_parse_boot_argn("therm_smooth_w66", &w66_arg, sizeof(w66_arg))) {\n'
        '\t\t\tg_therm_smooth_w66 = w66_arg != 0u ? 1 : 0;\n'
        '\t\t}\n'
        '\t\tuint32_t v78_arg = 1u;\n'
        '\t\tif (PE_parse_boot_argn("gpu_therm_v78", &v78_arg, sizeof(v78_arg))) {\n'
        '\t\t\tg_gpu_therm_v78 = v78_arg != 0u ? 1 : 0;\n'
        '\t\t}\n'
        '\t\tuint32_t ff_arg = 1u;\n'
        '\t\tif (PE_parse_boot_argn("gpu_feed_floor", &ff_arg, sizeof(ff_arg))) {\n'
        '\t\t\tg_gpu_feed_floor = ff_arg != 0u ? 1 : 0;\n'
        '\t\t}',
        'cpu:w73_boot_arg',
    )
    # V103s: wire RedMagic v78 GPU thermal envelope + Wave-66 6-tier smooth thermal + 500ms +/-1 OPP slew glider
    s = r1(
        s,
        '\t\t\t\t\tgpu_cap = dada_gpu_thermal_step_cap_v68(nx789j, therm_split != 0,\n'
        '\t\t\t\t\t    g_cpu_profile, fan_duty_now, gpu_temp, temp,\n'
        '\t\t\t\t\t    hot, cool, too_hot, any_too_hot_eff, gpu_cap, GPU_LOW, gpu_high);',
        '\t\t\t\t\tgpu_cap = dada_gpu_thermal_step_cap_v78(g_gpu_therm_v78 != 0, nx789j, therm_split != 0,\n'
        '\t\t\t\t\t    g_cpu_profile, fan_duty_now, gpu_temp, temp,\n'
        '\t\t\t\t\t    hot, cool, too_hot, any_too_hot_eff, gpu_cap, GPU_LOW, gpu_high);',
        'cpu:v103s_gpu_therm_v78',
    )
    s = r1(
        s,
        '\t\t\t\t\tuint32_t next_blvl = nx789j\n'
        '\t\t\t\t\t    ? dada_batt_therm_next_level_w30(&batt_therm_st, g_batt_therm_en != 0,\n'
        '\t\t\t\t\t          g_cpu_profile, fan_duty_now, batt_dc, therm_uptime_s, batt_therm_lvl)\n'
        '\t\t\t\t\t    : dada_batt_therm_next_level_v56(g_batt_therm_en != 0,\n'
        '\t\t\t\t\t          g_cpu_profile, fan_duty_now, batt_dc, batt_therm_lvl);',
        '\t\t\t\t\tbool use_w66 = nx789j && (__atomic_load_n(&g_therm_smooth_w66, __ATOMIC_ACQUIRE) != 0);\n'
        '\t\t\t\t\tuint32_t next_blvl;\n'
        '\t\t\t\t\tif (use_w66) {\n'
        '\t\t\t\t\t\tuint32_t next_tier = dada_batt_therm_tier_w66(&therm_w66_st,\n'
        '\t\t\t\t\t\t    g_batt_therm_en != 0, __atomic_load_n(&g_game_pace_w73, __ATOMIC_ACQUIRE) != 0,\n'
        '\t\t\t\t\t\t    g_cpu_profile, fan_duty_now,\n'
        '\t\t\t\t\t\t    batt_dc, therm_uptime_s, therm_tier_w66);\n'
        '\t\t\t\t\t\tif (next_tier != therm_tier_w66) {\n'
        '\t\t\t\t\t\t\tsay("the governor: w66 smooth_therm T%u -> T%u (batt=%d.%d C iOS_cap=%d C profile=%d fan=%d%% gbr=%u)\\n",\n'
        '\t\t\t\t\t\t\t    therm_tier_w66, next_tier, batt_dc / 10,\n'
        '\t\t\t\t\t\t\t    (batt_dc < 0 ? -batt_dc : batt_dc) % 10, cap_c,\n'
        '\t\t\t\t\t\t\t    g_cpu_profile, fan_duty_now, gpu_sustained ? 1u : 0u);\n'
        '\t\t\t\t\t\t\ttherm_tier_w66 = next_tier;\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t\t__atomic_store_n(&g_stat_therm_tier_w66, therm_tier_w66, __ATOMIC_RELEASE);\n'
        '\t\t\t\t\t\tnext_blvl = dada_batt_therm_ios_lvl_w66(therm_tier_w66);\n'
        '\t\t\t\t\t} else {\n'
        '\t\t\t\t\t\ttherm_tier_w66 = 0u;\n'
        '\t\t\t\t\t\ttherm_w66_st.up_streak = 0u; therm_w66_st.pending_tier = 0u;\n'
        '\t\t\t\t\t\ttherm_w66_st.slew_p0_lvl = 0u; therm_w66_st.slew_p1_lvl = 0u; therm_w66_st.slew_gpu_idx = 0u;\n'
        '\t\t\t\t\t\t__atomic_store_n(&g_stat_therm_tier_w66, 0u, __ATOMIC_RELEASE);\n'
        '\t\t\t\t\t\tnext_blvl = nx789j\n'
        '\t\t\t\t\t\t    ? dada_batt_therm_next_level_w30(&batt_therm_st, g_batt_therm_en != 0,\n'
        '\t\t\t\t\t\t          g_cpu_profile, fan_duty_now, batt_dc, therm_uptime_s, batt_therm_lvl)\n'
        '\t\t\t\t\t\t    : dada_batt_therm_next_level_v56(g_batt_therm_en != 0,\n'
        '\t\t\t\t\t\t          g_cpu_profile, fan_duty_now, batt_dc, batt_therm_lvl);\n'
        '\t\t\t\t\t}',
        'cpu:v103s_w66_batt_therm_tier',
    )
    s = r1(
        s,
        '\t\t\t\t\tint tpress = dada_ios_thermal_pressure_w52(nx789j, fan_duty_now,\n'
        '\t\t\t\t\t    temp, gpu_temp, eff_blvl, p0_thr, p1_thr, g_thr);',
        '\t\t\t\t\tint tpress = dada_ios_thermal_pressure_v78(g_gpu_therm_v78 != 0, nx789j, fan_duty_now,\n'
        '\t\t\t\t\t    temp, gpu_temp, eff_blvl, p0_thr, p1_thr, g_thr);',
        'cpu:v103s_tpress_v78',
    )
    s = r1(
        s,
        '\t\t/* heat, every fifth full window (or every tick when sleeping >=1 s in deep dark idle);\n'
        '\t\t * skip on short_sample early touch/GPU-burst wakes so ticks % 5 / % 25 never double-step. */\n'
        '\t\tif (!short_sample) {',
        '\t\tbool therm_slew_outer_w66 = false;\n'
        '\t\t/* heat, every fifth full window (or every tick when sleeping >=1 s in deep dark idle);\n'
        '\t\t * skip on short_sample early touch/GPU-burst wakes so ticks % 5 / % 25 never double-step. */\n'
        '\t\tif (!short_sample) {',
        'cpu:v103s_slew_outer_flag',
    )
    s = r1(
        s,
        '\t\t\t\t/* Battery / chassis closed-loop thermal state (sampled every 500 ms bright / every deep tick) */\n'
        '\t\t\t\tif (ticks % 25 == 0 || sleep_ms >= 1000u) {',
        '\t\t\t\t/* Battery / chassis closed-loop thermal state (sampled every 500 ms bright / every deep tick) */\n'
        '\t\t\t\tif (ticks % 25 == 0 || sleep_ms >= 1000u) {\n'
        '\t\t\t\t\ttherm_slew_outer_w66 = true;',
        'cpu:v103s_slew_outer_set',
    )
    s = r1(
        s,
        '\t\tstruct dada_batt_therm_caps bcaps;\n'
        '\t\tif (nx789j) {\n'
        '\t\t\tdada_batt_therm_caps_w30(g_batt_therm_en != 0 ? batt_therm_lvl : 0u,\n'
        '\t\t\t    g_cpu_profile, fan_duty_now, &bcaps);\n'
        '\t\t} else {\n'
        '\t\t\tdada_batt_therm_caps_v56(g_batt_therm_en != 0 ? batt_therm_lvl : 0u,\n'
        '\t\t\t    g_cpu_profile, fan_duty_now, &bcaps);\n'
        '\t\t}',
        '\t\tstruct dada_batt_therm_caps bcaps;\n'
        '\t\tbool use_w73 = nx789j && __atomic_load_n(&g_game_pace_w73, __ATOMIC_ACQUIRE) != 0;\n'
        '\t\tbool frame_pacing = use_w73 && eff_mode == 1 && g_cpu_profile == 1 && !cam_live && !panel_dark &&\n'
        '\t\t    g_gpu_therm_v78 && gpu_speeds > 11u && gpu_low <= 11u && gpu_mhz[11] == 900u && hakios_fb_presented != NULL;\n'
        '\t\tbool use_w66_caps = nx789j && (__atomic_load_n(&g_therm_smooth_w66, __ATOMIC_ACQUIRE) != 0);\n'
        '\t\tif (use_w66_caps) {\n'
        '\t\t\tdada_batt_therm_caps_w66(g_batt_therm_en != 0 ? therm_tier_w66 : 0u, use_w73,\n'
        '\t\t\t    g_cpu_profile, fan_duty_now, gpu_sustained, &bcaps);\n'
        '\t\t\tif (therm_slew_outer_w66) {\n'
        '\t\t\t\tbool emerg_w66 = (g_batt_therm_en != 0 && therm_tier_w66 >= DADA_THERM_W66_MAX_TIER);\n'
        '\t\t\t\tif (domains > 0u) {\n'
        '\t\t\t\t\tbool stp = false;\n'
        '\t\t\t\t\tbool act = (bcaps.perf_max_khz != 0u);\n'
        '\t\t\t\t\tuint32_t t_lvl = act ? dada_cpu_level_for_max_khz(dom[0].khz, dom[0].levels,\n'
        '\t\t\t\t\t    dom[0].top_sustained, bcaps.perf_max_khz) : dom[0].top_sustained;\n'
        '\t\t\t\t\tuint32_t sl = dada_therm_cap_slew_w66(&therm_w66_st.slew_p0_lvl, act, t_lvl,\n'
        '\t\t\t\t\t    emerg_w66, 0u, dom[0].top_sustained, &stp);\n'
        '\t\t\t\t\tif (stp) __atomic_add_fetch(&g_stat_slew_steps_w66, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t__atomic_store_n(&g_stat_slew_p0_khz_w66,\n'
        '\t\t\t\t\t    therm_w66_st.slew_p0_lvl != 0u ? dom[0].khz[sl] : 0u, __ATOMIC_RELEASE);\n'
        '\t\t\t\t}\n'
        '\t\t\t\tif (domains > 1u) {\n'
        '\t\t\t\t\tbool stp = false;\n'
        '\t\t\t\t\tbool act = (bcaps.prime_max_khz != 0u);\n'
        '\t\t\t\t\tuint32_t t_lvl = act ? dada_cpu_level_for_max_khz(dom[1].khz, dom[1].levels,\n'
        '\t\t\t\t\t    dom[1].top_sustained, bcaps.prime_max_khz) : dom[1].top_sustained;\n'
        '\t\t\t\t\tuint32_t sl = dada_therm_cap_slew_w66(&therm_w66_st.slew_p1_lvl, act, t_lvl,\n'
        '\t\t\t\t\t    emerg_w66, 0u, dom[1].top_sustained, &stp);\n'
        '\t\t\t\t\tif (stp) __atomic_add_fetch(&g_stat_slew_steps_w66, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t__atomic_store_n(&g_stat_slew_p1_khz_w66,\n'
        '\t\t\t\t\t    therm_w66_st.slew_p1_lvl != 0u ? dom[1].khz[sl] : 0u, __ATOMIC_RELEASE);\n'
        '\t\t\t\t}\n'
        '\t\t\t\t{\n'
        '\t\t\t\t\tbool stp = false;\n'
        '\t\t\t\t\tbool act = (bcaps.gpu_max_idx != 0u);\n'
        '\t\t\t\t\tuint32_t sl = dada_therm_cap_slew_w66(&therm_w66_st.slew_gpu_idx, act,\n'
        '\t\t\t\t\t    bcaps.gpu_max_idx, emerg_w66, gpu_low, gpu_high, &stp);\n'
        '\t\t\t\t\tif (stp) __atomic_add_fetch(&g_stat_slew_steps_w66, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t__atomic_store_n(&g_stat_slew_gpu_mhz_w66,\n'
        '\t\t\t\t\t    (therm_w66_st.slew_gpu_idx != 0u && sl < gpu_speeds) ? gpu_mhz[sl] : 0u, __ATOMIC_RELEASE);\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tif (domains > 0u && therm_w66_st.slew_p0_lvl != 0u) {\n'
        '\t\t\t\tuint32_t sl0 = MIN(therm_w66_st.slew_p0_lvl - 1u, dom[0].top_sustained);\n'
        '\t\t\t\tbcaps.perf_max_khz = dom[0].khz[sl0];\n'
        '\t\t\t}\n'
        '\t\t\tif (domains > 1u && therm_w66_st.slew_p1_lvl != 0u) {\n'
        '\t\t\t\tuint32_t sl1 = MIN(therm_w66_st.slew_p1_lvl - 1u, dom[1].top_sustained);\n'
        '\t\t\t\tbcaps.prime_max_khz = dom[1].khz[sl1];\n'
        '\t\t\t}\n'
        '\t\t\tif (therm_w66_st.slew_gpu_idx != 0u) {\n'
        '\t\t\t\tuint32_t slg = MIN(therm_w66_st.slew_gpu_idx - 1u, gpu_high);\n'
        '\t\t\t\tbcaps.gpu_max_idx = MAX(slg, gpu_low);\n'
        '\t\t\t}\n'
        '\t\t} else if (nx789j) {\n'
        '\t\t\tdada_batt_therm_caps_w30(g_batt_therm_en != 0 ? batt_therm_lvl : 0u,\n'
        '\t\t\t    g_cpu_profile, fan_duty_now, &bcaps);\n'
        '\t\t} else {\n'
        '\t\t\tdada_batt_therm_caps_v56(g_batt_therm_en != 0 ? batt_therm_lvl : 0u,\n'
        '\t\t\t    g_cpu_profile, fan_duty_now, &bcaps);\n'
        '\t\t}',
        'cpu:v103s_w66_caps_slew',
    )
    s = r1(
        s,
        '\t\t\tuint64_t burst_floor_khz = dada_cpu_burst_floor_khz_w23e(eff_mode, g_cpu_profile, d,\n'
        '\t\t\t    eff_busy, knee_khz, panel_dark, g_batt_therm_en != 0 ? batt_therm_lvl : 0u,\n'
        '\t\t\t    touch_since_ns, gburst_since_ns);',
        '\t\t\tuint32_t feed_busy_w58 = dada_cpu_feed_eff_busy_w58(d, eff_busy, dom[d].khz[level[d]], cpu_demand_khz[d]);\n'
        '\t\t\tuint64_t burst_floor_khz = dada_cpu_burst_floor_khz_v78(g_gpu_feed_floor != 0, eff_mode, g_cpu_profile, d,\n'
        '\t\t\t    feed_busy_w58, knee_khz, panel_dark, g_batt_therm_en != 0 ? batt_therm_lvl : 0u,\n'
        '\t\t\t    touch_since_ns, gburst_since_ns, gpu_sustained);\n'
        '\t\t\tif (use_w73) {\n'
        '\t\t\t\tbool cpu_saved_w73 = false;\n'
        '\t\t\t\tbool gburst_cpu_w73 = (!panel_dark && gburst_since_ns < DADA_GPU_BURST_CPU_WIN_NS_W23E);\n'
        '\t\t\t\tuint32_t gp_cap_cpu = (frame_pacing && gpu_sustained) ? gp_w73_st.cap_idx : 0u;\n'
        '\t\t\t\tburst_floor_khz = dada_cpu_burst_floor_khz_w73(burst_floor_khz, true, g_cpu_profile, d,\n'
        '\t\t\t\t    cpu_demand_khz[d], panel_dark, gburst_cpu_w73, gp_cap_cpu, batt_dc, &cpu_saved_w73);\n'
        '\t\t\t\tif (cpu_saved_w73 && !short_sample) {\n'
        '\t\t\t\t\t__atomic_add_fetch(&g_stat_gp_cpu_saved_w73, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t}\n'
        '\t\t\t}',
        'cpu:w73_wire_cpu_floor',
    )
    s = r1(
        s,
        '\t\t\tif (!short_sample || panel_dark) {\n'
        '\t\t\t\tgpu_sustained = dada_gpu_bridge_update_w54(&gbridge_st, eff_mode, panel_dark,\n'
        '\t\t\t\t    short_sample ? 0u : window_ms, gburst_active, gpu_busy);\n'
        '\t\t\t\tg_stat_gpu_bridge = gpu_sustained ? 1u : 0u;\n'
        '\t\t\t}\n'
        '\t\t\tuint32_t eff_blvl_gpu = (g_batt_therm_en != 0) ? batt_therm_lvl : 0u;\n'
        '\t\t\tuint32_t want = (eff_mode <= 0)\n'
        '\t\t\t    ? dada_gpu_next_level(panel_dark, boosted, gpu, gpu_busy,\n'
        '\t\t\t          gpu_low, eff_gpu_cap, gpu_boost, gpu_speeds, &gpu_down)\n'
        '\t\t\t    : dada_gpu_next_level_v70(eff_mode, g_cpu_profile, panel_dark, touch_stage, gburst_active,\n'
        '\t\t\t          gpu_sustained, eff_blvl_gpu, gpu_temp, gpu, gpu_busy, gpu_ema,\n'
        '\t\t\t          gpu_low, eff_gpu_cap, eff_gpu_boost, eff_gpu_mid, gpu_speeds, &gpu_down);',
        '\t\t\tif (!short_sample || panel_dark) {\n'
        '\t\t\t\tuint32_t gb_eff_busy = dada_gpu_bridge_eff_busy_w58(gpu_busy, gpu_ema,\n'
        '\t\t\t\t    gpu < gpu_speeds ? gpu_mhz[gpu] : 0u, gburst_active, gpu_sustained);\n'
        '\t\t\t\tgpu_sustained = dada_gpu_bridge_update_v79(&gbridge_st, g_gpu_therm_v78 != 0,\n'
        '\t\t\t\t    eff_mode, panel_dark, short_sample ? 0u : window_ms, gburst_active, gb_eff_busy);\n'
        '\t\t\t\tg_stat_gpu_bridge = gpu_sustained ? 1u : 0u;\n'
        '\t\t\t}\n'
        '\t\t\tuint32_t eff_blvl_gpu = (g_batt_therm_en != 0) ? batt_therm_lvl : 0u;\n'
        '\t\t\tuint32_t want = (eff_mode <= 0)\n'
        '\t\t\t    ? dada_gpu_next_level(panel_dark, boosted, gpu, gpu_busy,\n'
        '\t\t\t          gpu_low, eff_gpu_cap, gpu_boost, gpu_speeds, &gpu_down)\n'
        '\t\t\t    : dada_gpu_next_level_v78(g_gpu_therm_v78 != 0, eff_mode, g_cpu_profile, panel_dark, touch_stage, gburst_active,\n'
        '\t\t\t          gpu_sustained, eff_blvl_gpu, gpu_temp, gpu, gpu_busy, gpu_ema,\n'
        '\t\t\t          gpu_low, eff_gpu_cap, eff_gpu_boost, eff_gpu_mid, gpu_speeds, &gpu_down);',
        'cpu:v103s_gpu_v78_bridge_v79',
    )
    # v78: decide the frame cap before either path consumes it. The controller
    # takes the uncapped thermal limit as input each tick, so it can release.
    key = '\t\t\tuint32_t eff_blvl_gpu = (g_batt_therm_en != 0) ? batt_therm_lvl : 0u;'
    s = r1(
        s, key,
        '\t\t\t/* V103q Wave-73: frame-paced GPU OPP ceiling for sustained 30/60/90/120 FPS loads */\n'
        '\t\t\tif (frame_pacing && gpu_sustained && eff_gpu_cap > gpu_low) {\n'
        '\t\t\t\tif (dada_game_pace_fast_release_w73(&gp_w73_st, gburst_active, gpu_busy, gpu_ema)) {\n'
        '\t\t\t\t\t__atomic_add_fetch(&g_stat_gp_releases_w73, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\tgp_frame_start = 0ull;\n'
        '\t\t\t\t} else if (!short_sample) {\n'
        '\t\t\t\t\tuint64_t wait_t = 0ull, slow_t = 0ull, el_ns = 0ull;\n'
        '\t\t\t\t\tuint64_t f_now = hakios_fb_presented(&wait_t, &slow_t);\n'
        '\t\t\t\t\tbool reset = (gp_frame_start == 0ull);\n'
        '\t\t\t\t\tif (!reset) absolutetime_to_nanoseconds(now - gp_frame_start, &el_ns);\n'
        '\t\t\t\t\tuint64_t win_ms = (gp_w73_st.cap_idx != 0u) ? 125u : 500u;\n'
        '\t\t\t\t\tif (reset || el_ns >= win_ms * NSEC_PER_MSEC) {\n'
        '\t\t\t\t\t\tif (!reset && el_ns > 0ull) {\n'
        '\t\t\t\t\t\t\tuint64_t w_ns = 0ull;\n'
        '\t\t\t\t\t\t\tuint64_t df = (f_now >= gp_frames_start) ? (f_now - gp_frames_start) : 0ull;\n'
        '\t\t\t\t\t\t\tuint64_t dw = (wait_t >= gp_wait_start) ? (wait_t - gp_wait_start) : 0ull;\n'
        '\t\t\t\t\t\t\tbool rel = false;\n'
        '\t\t\t\t\t\t\tabsolutetime_to_nanoseconds(dw, &w_ns);\n'
        '\t\t\t\t\t\t\t(void)dada_game_pace_update_w73(&gp_w73_st, true, gburst_active,\n'
        '\t\t\t\t\t\t\t    slow_t != gp_slow_start, el_ns / NSEC_PER_USEC, df,\n'
        '\t\t\t\t\t\t\t    w_ns / NSEC_PER_USEC, gpu_ema, gpu_busy, gpu_low, eff_gpu_cap, &rel);\n'
        '\t\t\t\t\t\t\tif (rel) __atomic_add_fetch(&g_stat_gp_releases_w73, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t\tgp_frame_start = now; gp_frames_start = f_now; gp_wait_start = wait_t; gp_slow_start = slow_t;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t\tif (gp_w73_st.cap_idx != 0u) {\n'
        '\t\t\t\t\teff_gpu_cap = MIN(eff_gpu_cap, MAX(gpu_low, gp_w73_st.cap_idx));\n'
        '\t\t\t\t}\n'
        '\t\t\t} else {\n'
        '\t\t\t\tgp_w73_st.cap_idx = 0u; gp_w73_st.spare_us = 0u; gp_w73_st.fps_band = 0u; gp_frame_start = 0ull;\n'
        '\t\t\t}\n'
        '\t\t\tg_stat_gp_cap_idx_w73 = gp_w73_st.cap_idx;\n'
        '\t\t\tg_stat_gp_cap_mhz_w73 = (gp_w73_st.cap_idx != 0u && gp_w73_st.cap_idx < gpu_speeds) ? gpu_mhz[gp_w73_st.cap_idx] : 0u;\n'
        '\t\t\tg_stat_gp_band_w73 = gp_w73_st.fps_band;\n'
        '\t\t\tbool gpu_relimit = hakios_dada_gpu_set_thermal_cap(eff_gpu_cap);\n' + key,
        'cpu:w73_wire_gpu_pace',
    )
    s = r1(
        s,
        '\t\t\tuint32_t base_target_ib = dada_ddr_target_ib_w54(eff_mode, panel_dark, cam_live, touch_stage,\n'
        '\t\t\t    compute_burst, gburst_active, gpu_sustained, gpu, gpu_busy, gpu_ema, level[0], p0_khz, busy[0], p0_dem,\n'
        '\t\t\t    p1_lvl, p1_khz, p1_busy, p1_dem, peak_ib, ddr_active_ib, ddr_idle_ib, ddr_dark_ib);',
        '\t\t\tuint32_t base_target_ib = dada_ddr_target_ib_v78(g_gpu_therm_v78 != 0, eff_mode, panel_dark, cam_live, touch_stage,\n'
        '\t\t\t    compute_burst, gburst_active, gpu_sustained, gpu, gpu_busy, gpu_ema, level[0], p0_khz, busy[0], p0_dem,\n'
        '\t\t\t    p1_lvl, p1_khz, p1_busy, p1_dem, peak_ib, ddr_active_ib, ddr_idle_ib, ddr_dark_ib);\n'
        '\t\t\tif (use_w73) {\n'
        '\t\t\t\tbool ddr_saved_w73 = false;\n'
        '\t\t\t\tbase_target_ib = dada_ddr_target_ib_w73(base_target_ib, true, g_cpu_profile, panel_dark,\n'
        '\t\t\t\t    gburst_active, gp_w73_st.cap_idx, gpu_ema, batt_dc, ddr_active_ib, &ddr_saved_w73);\n'
        '\t\t\t\tif (ddr_saved_w73 && !short_sample) {\n'
        '\t\t\t\t\t__atomic_add_fetch(&g_stat_gp_ddr_saved_w73, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t}\n'
        '\t\t\t}',
        'cpu:w73_wire_ddr_relax',
    )
    # V103s: relax profile==1 passive CPU thermal guard (82/76/92 -> 86/80/95 C) & f21 trigger (78 -> 83 C)
    # while preserving V103r cool-drain fix so brief Oryon bursts do not clip at 82 C.
    s = r1(
        s,
        '\t\tout->cpu_hot_dc = 820;\n'
        '\t\tout->cpu_cool_dc = 760;\n'
        '\t\tout->cpu_too_hot_dc = 920;',
        '\t\tout->cpu_hot_dc = 860;\n'
        '\t\tout->cpu_cool_dc = 800;\n'
        '\t\tout->cpu_too_hot_dc = 950;',
        'cpu:v103s_therm_860_800_950',
    )
    s = r1(
        s,
        '\t\t\tif (d <= 1u && !panel_dark && g_cpu_profile != 2) {\n'
        '\t\t\t\tuint32_t sus_khz = (d == 1u) ? 2649600u : 2400000u;\n'
        '\t\t\t\tif (temp >= 780 && govern_held_f21(&gburst_f21[d], dom[d].khz[level[d]], sus_khz, busy[d], window_ms, g_gov_sustain_ms_f21)) {',
        '\t\t\tif (d <= 1u && !panel_dark && g_cpu_profile != 2) {\n'
        '\t\t\t\tuint32_t sus_khz = (d == 1u) ? 2649600u : 2400000u;\n'
        '\t\t\t\tbool held_f21 = govern_held_f21(&gburst_f21[d], dom[d].khz[level[d]], sus_khz,\n'
        '\t\t\t\t    (temp >= 830) ? busy[d] : 0u, window_ms, g_gov_sustain_ms_f21);\n'
        '\t\t\t\tif (temp >= 830 && held_f21) {',
        'cpu:v103r_f21_cool_drain',
    )
    s += r'''
void dada_clock_sample(uint32_t *);
void dada_clock_sample(uint32_t *sum)
{
	sum[0] += g_stat_perf_khz / 1000;
	sum[1] += g_stat_prime_khz / 1000;
	sum[2] += g_stat_gpu_mhz;
	sum[3] += g_stat_gpu_busy;
}
'''
    s = r1(s, 'bool dark_sleep = hakios_dada_panel_is_off != NULL && hakios_dada_panel_is_off();',
           'extern bool redwood_input_panel_is_dark(void);\n'
           '\t\tbool dark_sleep = redwood_input_panel_is_dark() ||\n'
           '\t\t    (hakios_dada_panel_is_off != NULL && hakios_dada_panel_is_off());', 'cpu:blank_sleep')
    s = r1(s, 'bool panel_dark = hakios_dada_panel_is_off != NULL && hakios_dada_panel_is_off();',
           'bool panel_dark = redwood_input_panel_is_dark() ||\n'
           '\t\t    (hakios_dada_panel_is_off != NULL && hakios_dada_panel_is_off());', 'cpu:blank_cap')
    # The governor prints all eight slots even when only seven are configured.
    s = r1(s, 'int cluster[MAX_CPUS];',
           'int cluster[MAX_CPUS];\n\tmemset(cluster, 0xff, sizeof(cluster));',
           'cpu:empty_cluster_slots')
    key = 'if (short_sample && (touch_woken || gpu_burst_woken)) {\n\t\t\t\twant = dada_short_sample_floor_lvl_w32(want, gpu, eff_gpu_cap);'
    s = r1(s,key,r"""/* Only the governor may raise a single-queue clock request. */
			if (!panel_dark && !cam_live && eff_mode == 1 && g_cpu_profile == 1 &&
			    !eff_blvl_gpu && touch_since_ns < 400000000ull && gpu_speeds > 1u) {
				extern uint64_t dada_motion_tick;
				extern uint32_t hakios_dada_gpu_scroll_floor(uint64_t, uint64_t, int32_t);
				uint64_t m = __atomic_load_n(&dada_motion_tick, __ATOMIC_ACQUIRE);
				if (m && m <= now) {
					uint64_t now_ns = 0, motion_ns = 0;
					absolutetime_to_nanoseconds(now, &now_ns);
					absolutetime_to_nanoseconds(m, &motion_ns);
					uint32_t floor_idx = hakios_dada_gpu_scroll_floor(now_ns, motion_ns, hakios_dada_cpu_soc_temp_dc());
					want = MAX(want, MIN(floor_idx, eff_gpu_cap));
				}
			}
			""" +key, 'cpu:single_queue_floor')
    return s


def patch_sched_prim_v105(s: str) -> str:
    """Use the NX789J W46/W69 policy already compiled into this kernel.
    Dada fix16 returns before the hint guard and idle picker. Its raw priority
    comparison treats scanout (85) as UI work and ignores base priority.
    Keep fast_pri=37 as a diagnostic rollback.
    """
    for marker in ('hakios_should_override_idle_hint(processor->cpu_id,',
                   'cpuid = hakios_pick_idle_cpu(idle_map, pick_pri,',
                   'int pick_pri = (thread->base_pri > thread->sched_pri)'):
        if s.count(marker) != 1:
            raise ValueError('missing scheduler path: '+marker)
    s = r1(s, 'With fast_pri (default BASEPRI_USER_INITIATED=37),',
           'With the optional fast_pri=37,', 'sched:legacy_note')
    return r1(s, 'TUNABLE(uint32_t, hakios_fast_pri, "fast_pri", BASEPRI_USER_INITIATED);',
              'TUNABLE(uint32_t, hakios_fast_pri, "fast_pri", 0);', 'sched:use_rm_picker')


def patch_fw_memory_v105(s: str) -> str:
    # The channel also forwards partial H4 packets. Read the opcode only
    # after checking the command header, even when the vendor shim is off.
    event = '\tconst uint8_t event[7] = { 0x04, 0x0e, 0x04, 0x01, packet[1], packet[2], 0x00 };\n'
    s = r1(s, event, '', 'bt:defer_event')
    opcode = '\tif ((packet[2] & 0xfc) != 0xfc) {'
    s = r1(s, opcode, event + opcode, 'bt:checked_event')
    # Keep the driver's long-lived fw_get ABI. The two synchronous readers
    # must return each allocation to the matching allocator, on every exit.
    key = 'static uint8_t *\nfw_file(const char *name, uint32_t *size)\n{'
    s = r1(s,key,r"""enum dada_fw_storage { FW_HEAP, FW_RESERVED, FW_KMEM };

static void
fw_file_put(uint8_t *data, uint32_t size, enum dada_fw_storage storage)
{
	if (data == NULL) return;
	if (storage == FW_KMEM) {
		kmem_free(kernel_map, (vm_offset_t)data, round_page(size));
	} else if (storage == FW_HEAP) {
		kfree_data(data, size);
	}
}

static uint8_t *
fw_file(const char *name, uint32_t *size, enum dada_fw_storage *storage)
{""", 'fw:storage')
    s = r1(s,'int left = 0, error;\n\tconst uint8_t *in_image;', 'int left = 0, error = ENOENT;\n\tconst uint8_t *in_image;', 'fw:error')
    key = 'in_image = redwood_image_file("fw", name, &image_size, NULL);'
    s = r1(s,key,'*size = 0;\n\tif (storage != NULL) *storage = FW_HEAP;\n\t'+key,'fw:init')
    key = 'bool used_kmem = false, used_scratch = false;'
    s = r1(s,key,'enum dada_fw_storage kind = FW_HEAP;','fw:local')
    s = r1(s,'used_scratch = true;', 'kind = FW_RESERVED;', 'fw:reserved')
    s = r1(s,'used_kmem = true;', 'kind = FW_KMEM;', 'fw:kmem')
    a = s.index('\t\t\t\tif (used_scratch) {')
    b = s.index('\t\t\t\tdata = NULL;',a)
    s = s[:a] + '\t\t\t\tfw_file_put(data, (uint32_t)attributes.va_data_size, kind);\n' + s[b:]
    s = r1(s, 'if (error != 0 || (uint64_t)left >= piece)', 'if (error != 0 || left < 0 || (uint64_t)left >= piece)', 'fw:short')
    key = '\t*size = (uint32_t)attributes.va_data_size;\n\treturn data;'
    s = r1(s,key,'\tif (data == NULL) return NULL;\n\tif (storage != NULL) *storage = kind;\n'+key,'fw:success')
    key = 'image = fw_file(which == 2 ? "amss20.bin" : "amss.bin", &size);'
    s = r1(s,key,'enum dada_fw_storage storage;\n\t'+key.replace('&size);','&size, &storage);'),'fw:amss')
    assert s.count('kfree_data(image, size);') == 3
    s = s.replace('kfree_data(image, size);','fw_file_put(image, size, storage);')
    s = r1(s,'if (segments > MAX_SEGMENTS)', 'if (segments == 0 || segments > MAX_SEGMENTS)', 'fw:bounds')
    s = r1(s,'uint8_t *data = fw_file(name, &size), cmd', 'enum dada_fw_storage storage;\n\tuint8_t *data = fw_file(name, &size, &storage), cmd','fw:bt')
    s = r1(s,'kfree_data(data, size);\n\tif (ok)', 'fw_file_put(data, size, storage);\n\tif (ok)','fw:bt_free')
    return r1(s,'buf = fw_file(file, &n);','buf = fw_file(file, &n, NULL);','fw:platform')


def patch_cpu_start_v105(s: str) -> str:
    key = 'psci_smp_start_cpu(int cpu)\n{\n\tcpu_data_t *cdp = cpu_datap(cpu);'
    return r1(s,key,"""psci_smp_start_cpu(int cpu)
{
	if (cpu < 0 || cpu >= MAX_CPUS || cpu >= 32) return KERN_INVALID_ARGUMENT;
	cpu_data_t *cdp = cpu_datap(cpu);
	if (cdp == NULL) return KERN_FAILURE;""",'cpu:start_bounds')


def patch_cpu_idle_w69_v103(s: str) -> str:
    s = r1(s, 'if (chosen >= 0 && mode != 0 && pmask != 0ULL)',
           'if ((unsigned)chosen < 64u && mode != 0 && pmask != 0ULL)', 'idle:mask_bounds')
    """Port RedMagic Wave-66/Wave-69 background Prime core isolation (pri<=10 active, pri<=20 idle) to hakios_cpu_idle.c."""
    w69_pure = (
        '/* W66_BG_PRIME_ISOLATION_PURE_START */\n'
        '#define HAKIOS_BG_PRIME_ISO_MAX_PRI_W66        20\n'
        '#define HAKIOS_BG_PRIME_ISO_ACTIVE_MAX_PRI_W69 10\n\n'
        'static inline int\n'
        'hakios_w69_bg_prime_iso_max_pri(bool dark, bool active_burst)\n'
        '{\n'
        '\treturn (!dark && active_burst) ? HAKIOS_BG_PRIME_ISO_ACTIVE_MAX_PRI_W69\n'
        '\t                               : HAKIOS_BG_PRIME_ISO_MAX_PRI_W66;\n'
        '}\n\n'
        'static inline bool\n'
        'hakios_w69_should_block_bg_prime_hint(int hint_cpu, uint64_t idle_map, uint64_t prime_mask,\n'
        '    int pri, int mode, bool bg_iso_en, bool dark, bool active_burst)\n'
        '{\n'
        '\tif (!bg_iso_en || mode == 0 || prime_mask == 0ULL || idle_map == 0ULL ||\n'
        '\t    hint_cpu < 0 || hint_cpu >= 64) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tif (pri > hakios_w69_bg_prime_iso_max_pri(dark, active_burst)) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\treturn ((prime_mask >> (unsigned)hint_cpu) & 1ULL) != 0ULL;\n'
        '}\n\n'
        'static inline int\n'
        'hakios_w69_filter_bg_prime_spill(int chosen, uint64_t prime_mask, int pri,\n'
        '    int mode, bool bg_iso_en, bool dark, bool active_burst)\n'
        '{\n'
        '\tif (!bg_iso_en || mode == 0 || chosen < 0 || chosen >= 64 || prime_mask == 0ULL) {\n'
        '\t\treturn chosen;\n'
        '\t}\n'
        '\tif (pri > hakios_w69_bg_prime_iso_max_pri(dark, active_burst)) {\n'
        '\t\treturn chosen;\n'
        '\t}\n'
        '\tif (((prime_mask >> (unsigned)chosen) & 1ULL) != 0ULL) {\n'
        '\t\treturn -1;\n'
        '\t}\n'
        '\treturn chosen;\n'
        '}\n'
        '/* W66_BG_PRIME_ISOLATION_PURE_END */\n\n'
    )
    s = r1(
        s,
        '/* W46_COMPUTE_UPMIGRATE_PURE_END */\n\n'
        'extern uint64_t redwood_touch_last;',
        '/* W46_COMPUTE_UPMIGRATE_PURE_END */\n\n' + w69_pure + 'extern uint64_t redwood_touch_last;',
        'cpu_idle:w69_pure_helpers',
    )
    s = r1(
        s,
        'static uint64_t hakios_sched_compute_mig;       /* v58-w46: committed AST_QUANTUM Perf->Prime upmigrations */',
        'static uint64_t hakios_sched_compute_mig;       /* v58-w46: committed AST_QUANTUM Perf->Prime upmigrations */\n'
        'static int      hakios_bg_prime_iso_en = 1;     /* V103s (w66/w69): isolate BG/UT off Prime */\n'
        'static uint64_t hakios_sched_bg_prime_blk;      /* V103s (w66/w69): total BG Prime hint/spill blocks */',
        'cpu_idle:w69_globals',
    )
    s = r1(
        s,
        'void hakios_prime_sched_stats(uint64_t *to_prime, uint64_t *to_perf, uint64_t *hint_migr);',
        'int hakios_bg_prime_iso_get(void);\n'
        'int hakios_bg_prime_iso_get(void) { return os_atomic_load(&hakios_bg_prime_iso_en, relaxed); }\n'
        'void hakios_bg_prime_iso_set(int mode);\n'
        'void hakios_bg_prime_iso_set(int mode) { if (mode >= 0 && mode <= 1) os_atomic_store(&hakios_bg_prime_iso_en, mode, release); }\n'
        'void hakios_bg_sched_stats_w66(uint64_t *bg_prime_blk);\n'
        'void hakios_bg_sched_stats_w66(uint64_t *bg_prime_blk) { if (bg_prime_blk != NULL) *bg_prime_blk = os_atomic_load(&hakios_sched_bg_prime_blk, relaxed); }\n\n'
        'void hakios_prime_sched_stats(uint64_t *to_prime, uint64_t *to_perf, uint64_t *hint_migr);',
        'cpu_idle:w69_exports',
    )
    s = r1(
        s,
        '\tif (mode == 1 && !dark && !touch && hakios_gpu_burst_active_now_w32()) {\n'
        '\t\ttouch = true;\n'
        '\t}\n'
        '\tbool cburst = (mode != 0 && !dark) ? hakios_compute_burst_active_now_w46() : false;\n'
        '\tbool qlight = (mode == 1 && !dark && !touch && !cburst) &&\n'
        '\t    (os_atomic_load(&hakios_sched_quiet_light, relaxed) != 0u);\n'
        '\tbool ov = hakios_should_override_idle_hint_w46(hint_cpu, idle_map, pmask, pri, mode, dark, touch, cburst);\n\n'
        '\tif (!ov && hakios_v56_should_drain_prime_hint(hint_cpu, idle_map, pmask, pri, mode, dark, touch, qlight)) {\n'
        '\t\tov = true;\n'
        '\t}\n'
        '\tif (!ov && hakios_w23_should_guard_prime_lowpri_hint(hint_cpu, idle_map, pmask, pri, mode, dark, touch, qlight)) {\n'
        '\t\tov = true;\n'
        '\t\tos_atomic_inc(&hakios_sched_prime_guard, relaxed);\n'
        '\t}',
        '\tbool gburst = (mode != 0 && !dark) ? hakios_gpu_burst_active_now_w32() : false;\n'
        '\tif (mode == 1 && !dark && !touch && gburst) {\n'
        '\t\ttouch = true;\n'
        '\t}\n'
        '\tbool cburst = (mode != 0 && !dark) ? hakios_compute_burst_active_now_w46() : false;\n'
        '\tbool qlight = (mode == 1 && !dark && !touch && !cburst) &&\n'
        '\t    (os_atomic_load(&hakios_sched_quiet_light, relaxed) != 0u);\n'
        '\tbool ov = hakios_should_override_idle_hint_w46(hint_cpu, idle_map, pmask, pri, mode, dark, touch, cburst);\n\n'
        '\tif (!ov && hakios_v56_should_drain_prime_hint(hint_cpu, idle_map, pmask, pri, mode, dark, touch, qlight)) {\n'
        '\t\tov = true;\n'
        '\t}\n'
        '\tif (!ov && hakios_w23_should_guard_prime_lowpri_hint(hint_cpu, idle_map, pmask, pri, mode, dark, touch, qlight)) {\n'
        '\t\tov = true;\n'
        '\t\tos_atomic_inc(&hakios_sched_prime_guard, relaxed);\n'
        '\t}\n'
        '\tif (!ov && hakios_w69_should_block_bg_prime_hint(hint_cpu, idle_map, pmask, pri, mode,\n'
        '\t    os_atomic_load(&hakios_bg_prime_iso_en, relaxed) != 0, dark, (gburst || cburst))) {\n'
        '\t\tov = true;\n'
        '\t\tos_atomic_inc(&hakios_sched_bg_prime_blk, relaxed);\n'
        '\t}',
        'cpu_idle:w69_hint_hook',
    )
    s = r1(
        s,
        '\tif (mode == 1 && !dark && !touch && hakios_gpu_burst_active_now_w32()) {\n'
        '\t\ttouch = true;\n'
        '\t}\n'
        '\tbool cburst = (mode != 0 && !dark) ? hakios_compute_burst_active_now_w46() : false;\n'
        '\tbool qlight = (mode == 1 && !dark && !touch && !cburst) &&\n'
        '\t    (os_atomic_load(&hakios_sched_quiet_light, relaxed) != 0u);\n'
        '\tint chosen = hakios_pick_idle_cpu_w46(idle_map, pmask, pri, mode, rr_cursor, dark, touch, cburst);\n\n'
        '\tchosen = hakios_v56_filter_quiet_prime_spill(chosen, pmask, pri, mode, dark, touch, qlight);',
        '\tbool gburst = (mode != 0 && !dark) ? hakios_gpu_burst_active_now_w32() : false;\n'
        '\tif (mode == 1 && !dark && !touch && gburst) {\n'
        '\t\ttouch = true;\n'
        '\t}\n'
        '\tbool cburst = (mode != 0 && !dark) ? hakios_compute_burst_active_now_w46() : false;\n'
        '\tbool qlight = (mode == 1 && !dark && !touch && !cburst) &&\n'
        '\t    (os_atomic_load(&hakios_sched_quiet_light, relaxed) != 0u);\n'
        '\tint chosen = hakios_pick_idle_cpu_w46(idle_map, pmask, pri, mode, rr_cursor, dark, touch, cburst);\n\n'
        '\tchosen = hakios_v56_filter_quiet_prime_spill(chosen, pmask, pri, mode, dark, touch, qlight);\n'
        '\t{\n'
        '\t\tint pre_bg = chosen;\n'
        '\t\tchosen = hakios_w69_filter_bg_prime_spill(chosen, pmask, pri, mode,\n'
        '\t\t    os_atomic_load(&hakios_bg_prime_iso_en, relaxed) != 0, dark, (gburst || cburst));\n'
        '\t\tif (pre_bg >= 0 && chosen < 0) {\n'
        '\t\t\tos_atomic_inc(&hakios_sched_bg_prime_blk, relaxed);\n'
        '\t\t}\n'
        '\t}',
        'cpu_idle:w69_pick_hook',
    )
    return s


def patch_gic_irq_storm_v103(s: str) -> str:
    """Port UniXNU/ArmCpu 3c8744f always-on runaway SPI storm protection & hard drain ceiling to gic_v3_irq.c."""
    s = r1(
        s,
        'uint64_t        gic_unhandled_count;\nuint32_t        gic_last_unhandled;',
        'uint64_t        gic_unhandled_count;\nuint32_t        gic_last_unhandled;\n'
        'volatile uint64_t gic_spi_storm_count;\n'
        'volatile uint32_t gic_spi_storm_id;',
        'gic:storm_counters',
    )
    s = r1(
        s,
        'static void\ngic_irq_handler(__unused void *target, __unused void *refCon, __unused void *nub, __unused int source)\n{\n'
        '\tint cpu = cpu_number();\n\n'
        '\tfor (;;) {\n'
        '\t\tuint64_t iar = __builtin_arm_rsr64("ICC_IAR1_EL1");\n'
        '\t\tuint32_t intid = (uint32_t)(iar & 0xffffff);\n\n'
        '\t\tif (intid >= GIC_INTID_SPURIOUS_MIN) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tgic_active_iar[cpu] = iar | GIC_IAR_TAKEN;\n\n'
        '\t\tif (intid == GIC_INTID_VTIMER) {\n'
        '\t\t\t/* same sequence as the FIQ path in sleh_fiq() */\n'
        '\t\t\tgetCpuDatap()->cpu_decrementer = -1; /* Large */\n'
        '\t\t\trtclock_intr(TRUE);\n'
        '\t\t} else if (intid == GIC_SGI_SIGNAL) {\n'
        '\t\t\tcpu_signal_handler();\n'
        '\t\t} else if (intid == GIC_SGI_STOP) {\n'
        '\t\t\t/* comes back only if nobody has in fact asked for that */\n'
        '\t\t\tpsci_smp_stop_here();\n'
        '\t\t} else if (intid >= GIC_INTID_SPI_MIN && gic_spi_handle(intid)) {\n'
        '\t\t\t/* a driver\'s */\n'
        '\t\t} else {\n'
        '\t\t\t/* nobody owns this interrupt yet: keep it from storming */\n'
        '\t\t\tgic_mask(intid);\n'
        '\t\t\tgic_unhandled_count++;\n'
        '\t\t\tgic_last_unhandled = intid;\n'
        '\t\t}\n\n'
        '\t\t__builtin_arm_wsr64("ICC_EOIR1_EL1", iar);\n'
        '\t\t__builtin_arm_isb(ISB_SY);\n'
        '\t\tgic_active_iar[cpu] = 0;\n'
        '\t}\n'
        '}',
        'static void\ngic_irq_handler(__unused void *target, __unused void *refCon, __unused void *nub, __unused int source)\n{\n'
        '\tstatic const uint32_t kSpiStormLimit = 16384u;\n'
        '\tstatic const uint32_t kIrqDrainPanicLimit = 200000u;\n'
        '\tint cpu = cpu_number();\n'
        '\tuint32_t drained = 0u, storm_id = 0u, storm_votes = 0u;\n\n'
        '\tfor (;;) {\n'
        '\t\tuint64_t iar = __builtin_arm_rsr64("ICC_IAR1_EL1");\n'
        '\t\tuint32_t intid = (uint32_t)(iar & 0xffffff);\n\n'
        '\t\tif (intid >= GIC_INTID_SPURIOUS_MIN) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tif (++drained > kIrqDrainPanicLimit) {\n'
        '\t\t\tpanic("gic_v3_irq: runaway IRQ drain >%u cpu=%d id=%u storm=%llu(%u)",\n'
        '\t\t\t    kIrqDrainPanicLimit, cpu, intid,\n'
        '\t\t\t    (unsigned long long)__atomic_load_n(&gic_spi_storm_count, __ATOMIC_RELAXED),\n'
        '\t\t\t    __atomic_load_n(&gic_spi_storm_id, __ATOMIC_RELAXED));\n'
        '\t\t}\n'
        '\t\tgic_active_iar[cpu] = iar | GIC_IAR_TAKEN;\n\n'
        '\t\tif (intid == GIC_INTID_VTIMER) {\n'
        '\t\t\t/* same sequence as the FIQ path in sleh_fiq() */\n'
        '\t\t\tgetCpuDatap()->cpu_decrementer = -1; /* Large */\n'
        '\t\t\trtclock_intr(TRUE);\n'
        '\t\t} else if (intid == GIC_SGI_SIGNAL) {\n'
        '\t\t\tcpu_signal_handler();\n'
        '\t\t} else if (intid == GIC_SGI_STOP) {\n'
        '\t\t\t/* comes back only if nobody has in fact asked for that */\n'
        '\t\t\tpsci_smp_stop_here();\n'
        '\t\t} else if (intid >= GIC_INTID_SPI_MIN && gic_spi_handle(intid)) {\n'
        '\t\t\t/* V103q (UniXNU ArmCpu 3c8744f): Boyer-Moore runaway SPI storm guard */\n'
        '\t\t\tif (storm_votes == 0u) {\n'
        '\t\t\t\tstorm_id = intid;\n'
        '\t\t\t\tstorm_votes = 1u;\n'
        '\t\t\t} else if (storm_id == intid) {\n'
        '\t\t\t\tif (++storm_votes >= kSpiStormLimit) {\n'
        '\t\t\t\t\tgic_mask(intid);\n'
        '\t\t\t\t\t__atomic_store_n(&gic_spi_storm_id, intid, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t__atomic_add_fetch(&gic_spi_storm_count, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\tstorm_votes = 0u;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else {\n'
        '\t\t\t\tstorm_votes--;\n'
        '\t\t\t}\n'
        '\t\t} else {\n'
        '\t\t\t/* nobody owns this interrupt yet: keep it from storming */\n'
        '\t\t\tgic_mask(intid);\n'
        '\t\t\tgic_unhandled_count++;\n'
        '\t\t\tgic_last_unhandled = intid;\n'
        '\t\t}\n\n'
        '\t\t__builtin_arm_wsr64("ICC_EOIR1_EL1", iar);\n'
        '\t\t__builtin_arm_isb(ISB_SY);\n'
        '\t\tgic_active_iar[cpu] = 0;\n'
        '\t}\n'
        '}',
        'gic:runaway_spi_storm_guard',
    )
    return s


def patch_camera_streaming_export_v103(s: str) -> str:
    """Export hakios_dada_camera_streaming() from Camera M2 for hakios_dada_cpu.c governor awareness."""
    # The return-to-loader path cannot sleep or reinitialize CCI.
    a = s.index('\t\tuint32_t pos = cam_native_applied_focus;', s.index('cam_return_lens_park(void)'))
    b = s.index('\n\t}\n\tcam_native_lens_ready = false;', a)
    assert 'OVX8000_LENS_REST' in s[a:b]
    s = s[:a] + ('\t\tif (cam_vaf_powered && cam_return_cci0_write(DADA_AK_ADDR, 2u, 0x40u, 0u, 2u)) {\n'
                 '\t\t\tcam_return_spin_us(200u);\n\t\t}') + s[b:]
    return s + (
        '\nbool hakios_dada_camera_streaming(void);\n'
        'bool\nhakios_dada_camera_streaming(void)\n{\n'
        '\treturn __atomic_load_n(&cam_sensor_streaming, __ATOMIC_RELAXED);\n'
        '}\n'
    )


def patch_audio_skip_legacy_cam_v103(s: str) -> str:
    """Skip legacy Redwood SM8550/8650 redwood_camera_init() on Xiaomi 15 (dada=1) so cam=5 safely exposes /arm-io/isp for Camera.app."""
    return r1(
        s,
        '\tredwood_torch_init();\n'
        '\tredwood_camera_init();',
        '\tredwood_torch_init();\n'
        '\t{\n'
        '\t\tuint32_t dada_on = 0;\n'
        '\t\tif (!PE_parse_boot_argn("dada", &dada_on, sizeof(dada_on)) || dada_on == 0) {\n'
        '\t\t\tredwood_camera_init();\n'
        '\t\t}\n'
        '\t}',
        'audio:skip_legacy_redwood_cam_on_dada',
    )


def patch_bsd_init_v103(s: str) -> str:
    """Start /dev/annibale-sensors (with AnnibaleSPU + FastRPC) in bsd_init (hakios_dada_camera_init already runs in redwood_input.c)."""
    return r1(
        s,
        '\t\thakios_ipa_boot_init();         /* attach pdp_ip0..3 before launchd/CommCenter */',
        '\t\thakios_ipa_boot_init();         /* attach pdp_ip0..3 before launchd/CommCenter */\n'
        '\t\t{\n'
        '\t\t\textern void annibale_sensors_init(void);\n'
        '\t\t\tannibale_sensors_init();\n'
        '\t\t}',
        'bsd_init:start_sensors',
    )


def patch_loader_return_v103(s: str) -> str:
    """Ensure fix37 reliable USB log ring + quiesce sensors/FastRPC & Camera M2 on loader return."""
    if 'loader_log_put_locked' not in s:
        s = p_usb.patch_loader_return_reliable(s)
    if 'redwood_sensors_quiesce' not in s:
        s = r1(
            s,
            'extern void hakios_dada_camera_quiesce(void);',
            'extern void hakios_dada_camera_quiesce(void);\n'
            'extern void redwood_sensors_quiesce(void) __attribute__((weak));',
            'loader_return:decl_sensors_quiesce',
        )
        s = r1(
            s,
            '\thakios_dada_camera_quiesce();',
            '\tif (redwood_sensors_quiesce != NULL) redwood_sensors_quiesce();\n'
            '\thakios_dada_camera_quiesce();',
            'loader_return:call_sensors_quiesce',
        )
    # V103r: fix 64-bit format specifiers in crash & stack reports (preserve full 64-bit ESR & shared-region slide)
    s = r1(
        s,
        '\tsnprintf(line, sizeof(line), "hakios: crash %s[%d] signal %d pc %llx lr %llx sp %llx far %llx esr %x slide %x\\n",\n'
        '\t    name, pid, sig, HK_USER_ADDR(get_saved_state_pc(ss)), HK_USER_ADDR(get_saved_state_lr(ss)),\n'
        '\t    get_saved_state_sp(ss), get_saved_state_far(ss), get_saved_state_esr(ss), task->task_shared_region_slide);',
        '\tsnprintf(line, sizeof(line), "hakios: crash %s[%d] signal %d pc %llx lr %llx sp %llx far %llx esr %llx slide %llx\\n",\n'
        '\t    name, pid, sig, HK_USER_ADDR(get_saved_state_pc(ss)), HK_USER_ADDR(get_saved_state_lr(ss)),\n'
        '\t    get_saved_state_sp(ss), get_saved_state_far(ss), (unsigned long long)get_saved_state_esr(ss),\n'
        '\t    (unsigned long long)task->task_shared_region_slide);',
        'loader_return:fix_crash_64bit_fmt',
    )
    s = r1(
        s,
        '\t\tsnprintf(line, sizeof(line), "hakios: stacks of %s (slide %x)\\n", p ? proc_name_address(p) : "?",\n'
        '\t\t    task->task_shared_region_slide);',
        '\t\tsnprintf(line, sizeof(line), "hakios: stacks of %s (slide %llx)\\n", p ? proc_name_address(p) : "?",\n'
        '\t\t    (unsigned long long)task->task_shared_region_slide);',
        'loader_return:fix_stack_slide_64bit_fmt',
    )
    # V103t: emit periodic 60s memory_report() via redwood_tl() with live RedwoodGPU bo/kept/zpool MB
    # so live USB logs always show the exact breakdown of wired/surfaces/ramfs/compressor/gpu_bo/avail!
    s = r1(
        s,
        'extern void MiniIOSurfaceUsage(uint32_t *count, uint64_t *bytes);',
        'extern void MiniIOSurfaceUsage(uint32_t *count, uint64_t *bytes);\n'
        'extern void redwood_tl(const char *format, ...) __printflike(1, 2);\n'
        'extern void dada_gpu_trim_idle(void);\n'
        'extern void redwood_gpu_mem_snapshot(uint32_t *clients, uint64_t *bo_bytes, uint64_t *kept_bytes, uint64_t *zpool_bytes) __attribute__((weak));',
        'loader_return:decl_gpu_mem_snapshot',
    )
    s = r1(
        s,
        'static void\n'
        'memory_report(void)\n'
        '{\n'
        '\tchar line[256];\n\n'
        '\tredwood_memory_line(line, sizeof(line));\n'
        '\tprintf("%s", line);\n'
        '\tredwood_adreno_minute();                /* (and how warm the GPU is, if it is in use) */\n'
        '}',
        'static void\n'
        'memory_report(void)\n'
        '{\n'
        '\tchar line[256];\n'
        '\tuint32_t g_cli = 0;\n'
        '\tuint64_t g_bo = 0, g_kept = 0, g_zpool = 0;\n\n'
        '\tdada_gpu_trim_idle();\n'
        '\tredwood_memory_line(line, sizeof(line));\n'
        '\tredwood_tl("%s", line);\n'
        '\tif (redwood_gpu_mem_snapshot != NULL) {\n'
        '\t\tredwood_gpu_mem_snapshot(&g_cli, &g_bo, &g_kept, &g_zpool);\n'
        '\t\tredwood_tl("memory-gpu: clients=%u bo=%llu kept=%llu zpool=%llu MB\\n",\n'
        '\t\t    g_cli, (unsigned long long)(g_bo >> 20), (unsigned long long)(g_kept >> 20),\n'
        '\t\t    (unsigned long long)(g_zpool >> 20));\n'
        '\t}\n'
        '\tredwood_adreno_minute();                /* (and how warm the GPU is, if it is in use) */\n'
        '}',
        'loader_return:memory_report_tl',
    )
    return s


# ---------------------------------------------------------------------------
# 7. Camera M2 (dada_camera_m2_fix35 + fix41 MMCX/MXC/MM0/MM1 Display-Freeze Fix!)
# ---------------------------------------------------------------------------

def patch_camera_rpmh_fix41(cam_rpmh_h: Path) -> None:
    """Apply mandatory fix41 patch: NEVER vote 0 on shared mmcx.lvl / mxc.lvl / mx.lvl / MM0 / MM1!"""
    src = cam_rpmh_h.read_text(encoding='utf-8')
    src = r1(
        src,
        '\tif (kbps == 0) {\n'
        '\t\tif (dada_rpmh_has("mxc.lvl")) {\n'
        '\t\t\tok = hakios_rpmh_arc_request(client, "mxc.lvl", 0u) && ok;\n'
        '\t\t} else if (dada_rpmh_has("mx.lvl")) {\n'
        '\t\t\tok = hakios_rpmh_arc_request(client, "mx.lvl", 0u) && ok;\n'
        '\t\t}\n'
        '\t\tif (dada_rpmh_has("mmcx.lvl")) {\n'
        '\t\t\tok = hakios_rpmh_arc_request(client, "mmcx.lvl", 0u) && ok;\n'
        '\t\t}\n'
        '\t}',
        '\t/* fix41: preserve shared mmcx.lvl / mxc.lvl / mx.lvl for MDSS/DISPCC (no DPU RPMh vote). */\n'
        '\t(void)level;',
        'cam_rpmh:fix41_mmcx',
    )
    src = r1(
        src,
        '\tfor (unsigned i = 0; i < count; i++) {\n'
        '\t\tif (!dada_rpmh_has(path[i].bcm)) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tuint32_t x = 0, y = kbps != 0 ? path[i].mask : 0u;\n'
        '\t\tif (path[i].mask == 0) {\n'
        '\t\t\tx = hakios_rpmh_bcm_kbps(path[i].bcm, kbps, path[i].buswidth * path[i].channels);\n'
        '\t\t\ty = hakios_rpmh_bcm_kbps(path[i].bcm, peak, path[i].buswidth);\n'
        '\t\t}\n'
        '\t\tok = hakios_rpmh_bcm_request(client, path[i].bcm, x, y, i < 2u) && ok;\n'
        '\t}',
        '\tfor (unsigned i = 0; i < count; i++) {\n'
        '\t\tif (!dada_rpmh_has(path[i].bcm)) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\t/* fix41: preserve shared MM0/MM1 MNOC bandwidth votes so DISPCC/MDSS never freeze. */\n'
        '\t\tif (kbps == 0 && (path[i].bcm[0] == \'M\' && path[i].bcm[1] == \'M\')) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tuint32_t x = 0, y = kbps != 0 ? path[i].mask : 0u;\n'
        '\t\tif (path[i].mask == 0) {\n'
        '\t\t\tx = hakios_rpmh_bcm_kbps(path[i].bcm, kbps, path[i].buswidth * path[i].channels);\n'
        '\t\t\ty = hakios_rpmh_bcm_kbps(path[i].bcm, peak, path[i].buswidth);\n'
        '\t\t}\n'
        '\t\tok = hakios_rpmh_bcm_request(client, path[i].bcm, x, y, i < 2u) && ok;\n'
        '\t}',
        'cam_rpmh:fix41_mm0_mm1',
    )
    cam_rpmh_h.write_text(src, encoding='utf-8', newline='\n')


# ---------------------------------------------------------------------------
# 8. Wave-67 GPU Graphics Ledger Accounting & Anti-Respring OOM Guard (RedwoodGPU.cpp)
# ---------------------------------------------------------------------------

def patch_redwood_gpu_w67_v103(s: str) -> str:
    """Credit StorageModePrivate GPU VRAM to per-task phys_footprint (zero double-count) & prevent OOM resprings."""
    s = r1(
        s,
        '#include <mach/vm_param.h>\n'
        '#include <sys/sysctl.h>',
        '#include <mach/vm_param.h>\n'
        '#include <mach/vm_statistics.h>\n'
        '#include <sys/sysctl.h>',
        'gpu_w67:vm_statistics_h',
    )
    s = r1(
        s,
        'extern "C" unsigned int vm_page_free_count, vm_page_wire_count;',
        'extern "C" unsigned int vm_page_free_count, vm_page_wire_count, memorystatus_available_pages;',
        'gpu_w67:memstat_avail_extern',
    )
    w67_helpers = '''static TUNABLE(uint32_t, gGPUWaitSpinBrightUs, "gpu_wait_spin_bright_us", 45);
/* V103t (nx789j Wave-67/68/77 + Fullscreen Ring-Sync + Small-BO Guard):
 * - Keeps gpu_ledger_acct=1 & gpu_mem_guard=1 + adds Wave-77 IO-coherent RW_HOST imports (gpu_host_iocoher=1).
 * - Keeps fKept capped at 64/32 MiB (0 under 1536 MiB), gates gpuZeroPool/prewarm under 1536 MiB,
 *   proactively reclaims GPU+MiniIOSurface caches, enforces 448/384 MiB avail floor above 16 MiB, 256/192 below,
 *   and applies the 68% wired ceiling to large BOs (>16 MiB) so 8 MiB camera preview buffers are
 *   never starved while runaway 384 MiB allocations stay blocked.
 * - Fullscreen cross-ring sync (gpu_ring_sync_fs_ms=100, fs_px=400000) active with dadagpu_preempt=1. */
static TUNABLE_WRITEABLE(uint32_t, gGPULedgerAcct, "gpu_ledger_acct", 1);
static TUNABLE_WRITEABLE(uint32_t, gGPUMemGuard, "gpu_mem_guard", 1);
static TUNABLE_WRITEABLE(uint32_t, gGPUHostIocoher, "gpu_host_iocoher", 1);
static TUNABLE_WRITEABLE(uint32_t, gGPURingSyncFullscreenMs, "gpu_ring_sync_fs_ms", 100);
static TUNABLE_WRITEABLE(uint32_t, gGPURingSyncFullscreenPx, "gpu_ring_sync_fs_px", 400000);
static uint64_t gGPURingSyncFsWaits, gGPURingSyncFsTimeouts;

/* ---- Wave-67/68/77 GPU memory ledger, IO-coherent host import & anti-respring OOM guard helpers (FP_ARITH=0) ---- */
#define REDWOOD_GPU_MEM_SOFT_RECLAIM_MB_W67     1536ull
#define REDWOOD_GPU_MEM_FLOOR_MB_W67            448ull
#define REDWOOD_GPU_MEM_POST_FLOOR_MB_W67       384ull
#define REDWOOD_GPU_MEM_MAX_WIRED_PCT_W67       68u
#define REDWOOD_GPU_MEM_SMALL_BO_EXEMPT_W103T   (16ull << 20)
#define REDWOOD_GPU_MEM_RECLAIM_COOLDOWN_MS_W67 250u
#define REDWOOD_GPU_KEPT_COMP_BYTES_W68         (64ull << 20)
#define REDWOOD_GPU_KEPT_CLIENT_BYTES_W68       (32ull << 20)

static inline bool
redwood_host_is_coherent_w77(uint32_t cfg_enable, bool hw_iocoher_ready)
{
\treturn cfg_enable != 0u && hw_iocoher_ready;
}

static inline uint32_t
redwood_host_flags_w77(bool readonly, bool coherent)
{
\tuint32_t f = GPU_BUFFER_HOST;
\tif (readonly) {
\t\tf |= MSM_BO_GPU_READONLY;
\t}
\tif (coherent) {
\t\tf |= MSM_BO_CACHED_COHERENT;
\t}
\treturn f;
}

static inline bool
redwood_host_needs_flush_w77(uint32_t flags)
{
\tif ((flags & GPU_BUFFER_HOST) == 0u) {
\t\treturn false;
\t}
\treturn (flags & (MSM_BO_GPU_READONLY | MSM_BO_CACHED_COHERENT)) == 0u;
}

static inline bool
redwood_surface_is_fullscreen_client(uint32_t width, uint32_t height, uint32_t min_pixels)
{
\tif (width == 0u || height == 0u || min_pixels == 0u) {
\t\treturn false;
\t}
\treturn (uint64_t) width * (uint64_t) height >= (uint64_t) min_pixels;
}

static inline uint64_t
redwood_gpu_pages_to_mb_w67(uint64_t pages, uint64_t page_size_bytes)
{
\treturn (pages * page_size_bytes) >> 20;
}

static inline uint64_t
redwood_gpu_kept_cap_bytes_w68(uint32_t guard_en, bool is_compositor, uint64_t avail_mb,
    uint64_t soft_reclaim_mb, uint64_t legacy_cap_bytes)
{
\tif (guard_en == 0u) return legacy_cap_bytes;
\tif (avail_mb < soft_reclaim_mb) return 0ull;
\tuint64_t cap = is_compositor ? REDWOOD_GPU_KEPT_COMP_BYTES_W68 : REDWOOD_GPU_KEPT_CLIENT_BYTES_W68;
\treturn cap < legacy_cap_bytes ? cap : legacy_cap_bytes;
}

static inline bool
redwood_gpu_ledger_params_w67(uint32_t acct_en, bool to_pool, int * out_tag, uint32_t * out_flags)
{
\tif (acct_en == 0u) {
\t\tif (out_tag != NULL) *out_tag = 0;
\t\tif (out_flags != NULL) *out_flags = 0u;
\t\treturn false;
\t}
\tif (out_tag != NULL) *out_tag = kIOMemoryLedgerTagGraphics;
\tif (out_flags != NULL) *out_flags = VM_LEDGER_FLAG_FROM_KERNEL | (to_pool ? kIOMemoryLedgerFlagNoFootprint : 0u);
\treturn true;
}

static inline bool
redwood_gpu_mem_should_reclaim_w67(uint32_t guard_en, uint64_t avail_mb, uint64_t soft_reclaim_mb)
{
\treturn guard_en != 0u && avail_mb < soft_reclaim_mb;
}

static inline bool
redwood_gpu_mem_allow_alloc_w67(uint32_t guard_en, bool is_compositor, uint64_t avail_mb,
    uint64_t wired_mb, uint64_t total_mb, uint64_t req_bytes,
    uint64_t floor_mb, uint64_t post_floor_mb, uint32_t max_wired_pct)
{
\tif (guard_en == 0u || is_compositor) {
\t\treturn true;
\t}
\tuint64_t req_mb = (req_bytes >> 20) + (((req_bytes & ((1ull << 20) - 1ull)) != 0ull) ? 1ull : 0ull);
\tif (req_bytes <= REDWOOD_GPU_MEM_SMALL_BO_EXEMPT_W103T) {
\t\tif (floor_mb > 256ull) floor_mb = 256ull;
\t\tif (post_floor_mb > 192ull) post_floor_mb = 192ull;
\t}
\tif (avail_mb < floor_mb || avail_mb < post_floor_mb || (avail_mb - post_floor_mb) < req_mb) {
\t\treturn false;
\t}
\t/* Apply wired-% ceiling to large BOs (>16 MiB) while still protecting small BOs via avail floor. */
\tif (req_bytes > REDWOOD_GPU_MEM_SMALL_BO_EXEMPT_W103T &&
\t    total_mb != 0ull && max_wired_pct > 0u && max_wired_pct < 100u) {
\t\tuint64_t post_wired_mb = wired_mb + req_mb;
\t\tif (post_wired_mb < wired_mb || post_wired_mb > (UINT64_MAX / 100ull) ||
\t\t    post_wired_mb * 100ull > total_mb * (uint64_t) max_wired_pct) {
\t\t\treturn false;
\t\t}
\t}
\treturn true;
}

static struct {
\tuint64_t credit_ok, credit_err, take_ok, take_err, disown_ok, disown_err;
\tuint64_t prewarm_ok, prewarm_err, reclaim_cnt, reclaim_bytes, jetsam_cnt, jetsam_bytes, guard_deny;
\tuint32_t last_err;
} gGPUMemStatW67;
static uint64_t gGPUPressureReclaimNs;'''
    s = r1(
        s,
        'static TUNABLE(uint32_t, gGPUWaitSpinBrightUs, "gpu_wait_spin_bright_us", 120);',
        w67_helpers,
        'gpu_w67:helpers',
    )
    # 1. Disown to kernel_task (NO_FOOTPRINT) before zpool enqueue (strictly outside gGPULock)
    s = r1(
        s,
        '\tbool allowEnqueue = (targetCapMb != 0ull);\n'
        '\tstruct redwood_zpool_item evicted[2 * GPU_ZPOOL_MID_SLOTS];\n'
        '\tuint32_t evCount = 0;\n'
        '\tbool wake = false;\n'
        '\tif (gZeroPoolLock != NULL && allowEnqueue) {\n'
        '\t\tIOLockLock(gZeroPoolLock);\n'
        '\t\tfor (uint32_t i = 0; i < batch->count; i++) {\n'
        '\t\t\tif (batch->items[i].memory != NULL &&\n'
        '\t\t\t    redwood_zpool_enqueue_pending(&gZeroPoolCore, batch->items[i].memory,',
        '\tbool allowEnqueue = (targetCapMb != 0ull);\n'
        '\tuint64_t availMb = redwood_gpu_pages_to_mb_w67((uint64_t) memorystatus_available_pages, PAGE_SIZE);\n'
        '\tif (redwood_gpu_mem_should_reclaim_w67(__atomic_load_n(&gGPUMemGuard, __ATOMIC_RELAXED),\n'
        '\t    availMb, REDWOOD_GPU_MEM_SOFT_RECLAIM_MB_W67)) {\n'
        '\t\tallowEnqueue = false;\n'
        '\t}\n'
        '\tstruct redwood_zpool_item evicted[2 * GPU_ZPOOL_MID_SLOTS];\n'
        '\tuint32_t evCount = 0;\n'
        '\tbool wake = false;\n'
        '\tbool eligible[GPU_ZPOOL_BATCH_MAX];\n'
        '\tbool canPool = (gZeroPoolLock != NULL && allowEnqueue && gGPUZeroPool != 0 && !gGPUCached && gZeroPoolWorkerRunning);\n'
        '\tint ltag = 0;\n'
        '\tuint32_t lflags = 0;\n'
        '\tbool doLedger = canPool &&\n'
        '\t    redwood_gpu_ledger_params_w67(__atomic_load_n(&gGPULedgerAcct, __ATOMIC_RELAXED), true, &ltag, &lflags);\n'
        '\tfor (uint32_t i = 0; i < batch->count && i < GPU_ZPOOL_BATCH_MAX; i++) {\n'
        '\t\teligible[i] = false;\n'
        '\t\tif (!canPool || batch->items[i].memory == NULL) continue;\n'
        '\t\tif (doLedger) {\n'
        '\t\t\tIOReturn lkr = batch->items[i].memory->setOwnership(kernel_task, ltag, lflags);\n'
        '\t\t\tif (lkr == kIOReturnSuccess) {\n'
        '\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.disown_ok, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\teligible[i] = true;\n'
        '\t\t\t} else {\n'
        '\t\t\t\t__atomic_store_n(&gGPUMemStatW67.last_err, (uint32_t) lkr, __ATOMIC_RELAXED);\n'
        '\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.disown_err, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t}\n'
        '\t\t} else {\n'
        '\t\t\teligible[i] = true;\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (canPool) {\n'
        '\t\tIOLockLock(gZeroPoolLock);\n'
        '\t\tfor (uint32_t i = 0; i < batch->count && i < GPU_ZPOOL_BATCH_MAX; i++) {\n'
        '\t\t\tif (eligible[i] && batch->items[i].memory != NULL &&\n'
        '\t\t\t    redwood_zpool_enqueue_pending(&gZeroPoolCore, batch->items[i].memory,',
        'gpu_w67:zpool_disown',
    )
    # 2. Tag prewarmed zpool descriptors as GRAPHICS + NO_FOOTPRINT strictly before prepare(),
    #    and abort prewarm when availMb < REDWOOD_GPU_MEM_SOFT_RECLAIM_MB_W67 (RedMagic L1726-1730)
    s = r1(
        s,
        '\tfor (uint32_t pw = 0; pw < prewarmTarget; pw++) {\n'
        '\t\tuint64_t popGen = 0;',
        '\tfor (uint32_t pw = 0; pw < prewarmTarget; pw++) {\n'
        '\t\tuint64_t pwAvailMb = redwood_gpu_pages_to_mb_w67((uint64_t) memorystatus_available_pages, PAGE_SIZE);\n'
        '\t\tif (redwood_gpu_mem_should_reclaim_w67(__atomic_load_n(&gGPUMemGuard, __ATOMIC_RELAXED),\n'
        '\t\t    pwAvailMb, REDWOOD_GPU_MEM_SOFT_RECLAIM_MB_W67)) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tuint64_t popGen = 0;',
        'gpu_w67:prewarm_avail_guard',
    )
    # Note: MiniIOSurfaceDrainKept(false) is wired once below in reclaimMemory() (avoid duplicate drain call).
    # 2b. RedMagic Fullscreen/Large-Surface Cross-Ring Sync (prevents Ring-0 preempting Ring-1 Camera/3D after 3 ms)
    s = r1(
        s,
        '\tif (skip_left != NULL) {\n'
        '\t\t*skip_left = timeout_streak >= 4u ? 3u : 1u;\n'
        '\t}\n'
        '\treturn 1u;\n'
        '}',
        '\tif (skip_left != NULL) {\n'
        '\t\t*skip_left = timeout_streak >= 4u ? 3u : 1u;\n'
        '\t}\n'
        '\treturn 1u;\n'
        '}\n\n'
        'static inline uint32_t\n'
        'redwood_ring_sync_effective_budget_ms(uint32_t base_ms, uint32_t fs_ms, bool has_fullscreen,\n'
        '    bool adapt, uint32_t timeout_streak, uint32_t * skip_left)\n'
        '{\n'
        '\tif (has_fullscreen && fs_ms != 0u) {\n'
        '\t\treturn fs_ms > 250u ? 250u : fs_ms;\n'
        '\t}\n'
        '\treturn redwood_ring_sync_budget_ms(base_ms, adapt, timeout_streak, skip_left);\n'
        '}',
        'gpu_w67:ring_sync_eff_helper',
    )
    s = r1(
        s,
        '\tif (gGPURingSyncMs != 0 && !fYields && dada_gpu_rings()) {\n'
        '\t\tuint32_t max_f1 = 0;\n\n'
        '\t\tfor (uint32_t i = 0; i < request->nr_bos; i++) {\n'
        '\t\t\tstruct gpu_buffer * b = buffer(bos[i].handle);\n\n'
        '\t\t\tif (b != NULL && b->surface != NULL) {\n'
        '\t\t\t\tuint32_t f1 = b->surface->drawnOn[1];\n\n'
        '\t\t\t\tif (f1 != 0 && !redwood_gpu_done(f1)) {\n'
        '\t\t\t\t\tuint32_t pair[2] = { max_f1, f1 };\n'
        '\t\t\t\t\tmax_f1 = redwood_newest_ring_fence(pair, 2u);\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (max_f1 != 0) {\n'
        '\t\t\tuint32_t budgetMs = redwood_ring_sync_budget_ms(gGPURingSyncMs, gGPURingSyncAdapt != 0,\n'
        '\t\t\t    gGPURingSyncTimeoutStreak, &gGPURingSyncSkipLeft);\n\n'
        '\t\t\tgGPURingSyncCleanStreak = 0;\n'
        '\t\t\tif (budgetMs != 0) {\n'
        '\t\t\t\tuint64_t waited = mach_absolute_time();\n'
        '\t\t\t\tbool synced = gpuWait(max_f1, budgetMs);\n\n'
        '\t\t\t\tgGPURingSyncWaits++;\n'
        '\t\t\t\tgGPURingSyncWaited += mach_absolute_time() - waited;\n'
        '\t\t\t\tif (synced) {\n'
        '\t\t\t\t\tgGPURingSyncTimeoutStreak = 0;\n'
        '\t\t\t\t\tgGPURingSyncSkipLeft = 0;\n'
        '\t\t\t\t} else if (gGPURingSyncTimeoutStreak < 255u) {\n'
        '\t\t\t\t\tgGPURingSyncTimeoutStreak++;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else {\n'
        '\t\t\t\tgGPURingSyncSkipped++;\n'
        '\t\t\t}\n'
        '\t\t}',
        '\tif ((gGPURingSyncMs != 0 || __atomic_load_n(&gGPURingSyncFullscreenMs, __ATOMIC_RELAXED) != 0) &&\n'
        '\t    !fYields && dada_gpu_rings()) {\n'
        '\t\tuint32_t max_f1 = 0;\n'
        '\t\tbool has_fullscreen = false;\n'
        '\t\tuint32_t fs_ms = __atomic_load_n(&gGPURingSyncFullscreenMs, __ATOMIC_RELAXED);\n'
        '\t\tuint32_t fs_min_px = __atomic_load_n(&gGPURingSyncFullscreenPx, __ATOMIC_RELAXED);\n\n'
        '\t\tfor (uint32_t i = 0; i < request->nr_bos; i++) {\n'
        '\t\t\tstruct gpu_buffer * b = buffer(bos[i].handle);\n\n'
        '\t\t\tif (b != NULL && b->surface != NULL) {\n'
        '\t\t\t\tuint32_t f1 = b->surface->drawnOn[1];\n'
        '\t\t\t\tbool is_fs = redwood_surface_is_fullscreen_client(b->surface->info.width,\n'
        '\t\t\t\t    b->surface->info.height, fs_min_px);\n\n'
        '\t\t\t\tif (f1 != 0 && !redwood_gpu_done(f1)) {\n'
        '\t\t\t\t\tuint32_t pair[2] = { max_f1, f1 };\n'
        '\t\t\t\t\tmax_f1 = redwood_newest_ring_fence(pair, 2u);\n'
        '\t\t\t\t\tif (is_fs) {\n'
        '\t\t\t\t\t\thas_fullscreen = true;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (max_f1 != 0) {\n'
        '\t\t\tuint32_t budgetMs = redwood_ring_sync_effective_budget_ms(gGPURingSyncMs, fs_ms,\n'
        '\t\t\t    has_fullscreen, gGPURingSyncAdapt != 0, gGPURingSyncTimeoutStreak, &gGPURingSyncSkipLeft);\n'
        '\t\t\tbool used_fs_budget = has_fullscreen && fs_ms != 0u;\n\n'
        '\t\t\tgGPURingSyncCleanStreak = 0;\n'
        '\t\t\tif (budgetMs != 0) {\n'
        '\t\t\t\tuint64_t waited = mach_absolute_time();\n'
        '\t\t\t\tbool synced = gpuWait(max_f1, budgetMs);\n\n'
        '\t\t\t\tgGPURingSyncWaits++;\n'
        '\t\t\t\tgGPURingSyncWaited += mach_absolute_time() - waited;\n'
        '\t\t\t\tif (used_fs_budget) {\n'
        '\t\t\t\t\tgGPURingSyncFsWaits++;\n'
        '\t\t\t\t\tif (synced) {\n'
        '\t\t\t\t\t\tgGPURingSyncTimeoutStreak = 0;\n'
        '\t\t\t\t\t\tgGPURingSyncSkipLeft = 0;\n'
        '\t\t\t\t\t} else {\n'
        '\t\t\t\t\t\tgGPURingSyncFsTimeouts++;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t} else if (synced) {\n'
        '\t\t\t\t\tgGPURingSyncTimeoutStreak = 0;\n'
        '\t\t\t\t\tgGPURingSyncSkipLeft = 0;\n'
        '\t\t\t\t} else if (gGPURingSyncTimeoutStreak < 255u) {\n'
        '\t\t\t\t\tgGPURingSyncTimeoutStreak++;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else {\n'
        '\t\t\t\tgGPURingSyncSkipped++;\n'
        '\t\t\t}\n'
        '\t\t}',
        'gpu_w67:fullscreen_ring_sync',
    )
    s = r1(
        s,
        '\t\t\t\tIOLog("RedwoodGPU: %llu Ring-0 compositor submits synced Ring-1 surfaces (gpu_ring_sync_ms=%u, skipped=%llu), %llu us each\\n",\n'
        '\t\t\t\t    gGPURingSyncWaits, gGPURingSyncMs, gGPURingSyncSkipped,\n'
        '\t\t\t\t    gGPURingSyncWaits ? synced / 1000 / gGPURingSyncWaits : 0);',
        '\t\t\t\tredwood_tl("RedwoodGPU: %llu Ring-0 compositor submits synced Ring-1 surfaces (ms=%u fs_ms=%u fs=%llu/%llu skipped=%llu), %llu us each\\n",\n'
        '\t\t\t\t    gGPURingSyncWaits, gGPURingSyncMs, __atomic_load_n(&gGPURingSyncFullscreenMs, __ATOMIC_RELAXED),\n'
        '\t\t\t\t    gGPURingSyncFsWaits, gGPURingSyncFsTimeouts, gGPURingSyncSkipped,\n'
        '\t\t\t\t    gGPURingSyncWaits ? synced / 1000 / gGPURingSyncWaits : 0);',
        'gpu_w67:fullscreen_ring_sync_log',
    )
    s = r1(
        s,
        '\t\t\tgGPURingSyncWaits = gGPURingSyncWaited = gGPURingSyncSkipped = 0;',
        '\t\t\tgGPURingSyncWaits = gGPURingSyncWaited = gGPURingSyncSkipped = 0;\n'
        '\t\t\tgGPURingSyncFsWaits = gGPURingSyncFsTimeouts = 0;',
        'gpu_w67:fullscreen_ring_sync_reset',
    )
    # 2. Tag prewarmed zpool descriptors as GRAPHICS + NO_FOOTPRINT strictly before prepare()
    s = r1(
        s,
        '\t\tIOBufferMemoryDescriptor * mem = IOBufferMemoryDescriptor::inTaskWithOptions(NULL,\n'
        '\t\t    kIODirectionInOut | kIOMemoryPageable | kIOMapWriteCombineCache,\n'
        '\t\t    (vm_size_t) GPU_ZPOOL_BIG_BYTES, PAGE_SIZE);\n'
        '\t\tbool zeroedOk = false;\n'
        '\t\tif (mem != NULL && mem->prepare() == kIOReturnSuccess) {',
        '\t\tuint32_t acctEn = __atomic_load_n(&gGPULedgerAcct, __ATOMIC_RELAXED);\n'
        '\t\tIOOptionBits prewarmOpts = kIODirectionInOut | kIOMemoryPageable | kIOMapWriteCombineCache |\n'
        '\t\t    (acctEn != 0u ? kIOMemoryPurgeable : 0u);\n'
        '\t\tIOBufferMemoryDescriptor * mem = IOBufferMemoryDescriptor::inTaskWithOptions(NULL,\n'
        '\t\t    prewarmOpts, (vm_size_t) GPU_ZPOOL_BIG_BYTES, PAGE_SIZE);\n'
        '\t\tbool zeroedOk = false;\n'
        '\t\tbool tagOk = (mem != NULL);\n'
        '\t\tif (mem != NULL) {\n'
        '\t\t\tint ltag = 0;\n'
        '\t\t\tuint32_t lflags = 0;\n'
        '\t\t\tif (redwood_gpu_ledger_params_w67(acctEn, true, &ltag, &lflags)) {\n'
        '\t\t\t\tIOReturn lkr = mem->setOwnership(kernel_task, ltag, lflags);\n'
        '\t\t\t\tif (lkr == kIOReturnSuccess) {\n'
        '\t\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.prewarm_ok, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\t__atomic_store_n(&gGPUMemStatW67.last_err, (uint32_t) lkr, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.prewarm_err, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\ttagOk = false;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (tagOk && mem->prepare() == kIOReturnSuccess) {',
        'gpu_w67:prewarm_tag',
    )
    # 3. Proactive pressure reclaim + zpoolTake re-ownership + anti-respring guard + gemNew ledger credit
    s = r1(
        s,
        '\tif (!wantCoherent) {\n'
        '\t\tmemory = gpuZeroPoolTake(size);\n'
        '\t}\n'
        '\tif (memory == NULL) {\n'
        '\t\t/*\n'
        '\t\t * dada: the memory is no task\'s (pageable, wired here by prepare(), mapped only into the client that asks for it), not\n'
        '\t\t * the kernel\'s: kernel buffers come from the kernel\'s shared data range, which the Metal clients\' buffers filled until\n'
        '\t\t * every allocation of the system\'s, IOSurfaces\' too, failed with KERN_NO_SPACE (g2k4, g2k5: about 1.2 GB of buffers, with\n'
        '\t\t * gigabytes of memory free). The zeroes are pushed out of the cache through a passing kernel mapping.\n'
        '\t\t */\n'
        '\t\tfor (int attempt = 0; attempt < 2; attempt++) {\n'
        '\t\t\tmemory = IOBufferMemoryDescriptor::inTaskWithOptions(NULL, kIODirectionInOut | kIOMemoryPageable |\n'
        '\t\t\t    ((gGPUCached || wantCoherent) ? kIOMapDefaultCache : kIOMapWriteCombineCache), (vm_size_t) size, PAGE_SIZE);\n'
        '\t\t\tif (memory != NULL && memory->prepare() != kIOReturnSuccess) {\n'
        '\t\t\t\tmemory->release();\n'
        '\t\t\t\tmemory = NULL;\n'
        '\t\t\t}',
        '\tuint32_t guardEn = __atomic_load_n(&gGPUMemGuard, __ATOMIC_RELAXED);\n'
        '\tuint64_t availMb = redwood_gpu_pages_to_mb_w67((uint64_t) memorystatus_available_pages, PAGE_SIZE);\n'
        '\tif (redwood_gpu_mem_should_reclaim_w67(guardEn, availMb, REDWOOD_GPU_MEM_SOFT_RECLAIM_MB_W67)) {\n'
        '\t\tuint64_t nowNs = 0;\n'
        '\t\tabsolutetime_to_nanoseconds(mach_absolute_time(), &nowNs);\n'
        '\t\tuint64_t lastNs = __atomic_load_n(&gGPUPressureReclaimNs, __ATOMIC_RELAXED);\n'
        '\t\tif (lastNs == 0 || nowNs - lastNs >= (uint64_t) REDWOOD_GPU_MEM_RECLAIM_COOLDOWN_MS_W67 * NSEC_PER_MSEC) {\n'
        '\t\t\tif (__atomic_compare_exchange_n(&gGPUPressureReclaimNs, &lastNs, nowNs, false, __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) {\n'
        '\t\t\t\tuint64_t goal = size < (256ull << 20) ? (256ull << 20) : size;\n'
        '\t\t\t\tuint64_t freed = reclaimMemory(goal);\n'
        '\t\t\t\tif (freed != 0) {\n'
        '\t\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.reclaim_cnt, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.reclaim_bytes, freed, __ATOMIC_RELAXED);\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (!wantCoherent) {\n'
        '\t\tmemory = gpuZeroPoolTake(size);\n'
        '\t\tif (memory != NULL) {\n'
        '\t\t\tint ltag = 0;\n'
        '\t\t\tuint32_t lflags = 0;\n'
        '\t\t\tif (redwood_gpu_ledger_params_w67(__atomic_load_n(&gGPULedgerAcct, __ATOMIC_RELAXED), false, &ltag, &lflags) &&\n'
        '\t\t\t    fTask != TASK_NULL && fTask == current_task()) {\n'
        '\t\t\t\tIOReturn lkr = memory->setOwnership(fTask, ltag, lflags);\n'
        '\t\t\t\tif (lkr == kIOReturnSuccess) {\n'
        '\t\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.take_ok, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\t__atomic_store_n(&gGPUMemStatW67.last_err, (uint32_t) lkr, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.take_err, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\tmemory->release();\n'
        '\t\t\t\t\tmemory = NULL;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (memory == NULL) {\n'
        '\t\tuint64_t totalMb = max_mem >> 20;\n'
        '\t\tuint64_t wiredMb = redwood_gpu_pages_to_mb_w67((uint64_t) vm_page_wire_count, PAGE_SIZE);\n'
        '\t\tavailMb = redwood_gpu_pages_to_mb_w67((uint64_t) memorystatus_available_pages, PAGE_SIZE);\n'
        '\t\tif (!redwood_gpu_mem_allow_alloc_w67(guardEn, !fYields, availMb, wiredMb, totalMb, size,\n'
        '\t\t    REDWOOD_GPU_MEM_FLOOR_MB_W67, REDWOOD_GPU_MEM_POST_FLOOR_MB_W67, REDWOOD_GPU_MEM_MAX_WIRED_PCT_W67)) {\n'
        '\t\t\tuint64_t goal = size < (64ull << 20) ? (64ull << 20) : size;\n'
        '\t\t\tuint64_t freed = reclaimMemory(goal);\n'
        '\t\t\tif (freed != 0) {\n'
        '\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.reclaim_cnt, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.reclaim_bytes, freed, __ATOMIC_RELAXED);\n'
        '\t\t\t}\n'
        '\t\t\tavailMb = redwood_gpu_pages_to_mb_w67((uint64_t) memorystatus_available_pages, PAGE_SIZE);\n'
        '\t\t\twiredMb = redwood_gpu_pages_to_mb_w67((uint64_t) vm_page_wire_count, PAGE_SIZE);\n'
        '\t\t\tif (!redwood_gpu_mem_allow_alloc_w67(guardEn, !fYields, availMb, wiredMb, totalMb, size,\n'
        '\t\t\t    REDWOOD_GPU_MEM_FLOOR_MB_W67, REDWOOD_GPU_MEM_POST_FLOOR_MB_W67, REDWOOD_GPU_MEM_MAX_WIRED_PCT_W67)) {\n'
        '\t\t\t\tuint64_t denies = __atomic_fetch_add(&gGPUMemStatW67.guard_deny, 1ull, __ATOMIC_RELAXED) + 1ull;\n'
        '\t\t\t\tif (denies <= 8ull || (denies & 63ull) == 0ull) {\n'
        '\t\t\t\t\tuint32_t totCli = 0;\n'
        '\t\t\t\t\tuint64_t totBo = 0, totKept = 0, totZp = 0;\n'
        '\t\t\t\t\tredwood_gpu_mem_snapshot(&totCli, &totBo, &totKept, &totZp);\n'
        '\t\t\t\t\tredwood_tl("RedwoodGPU: mem-guard denied %llu KB for pid %d (avail=%lluMB wired=%llu/%lluMB client=%lluMB bo=%lluMB kept=%lluMB zpool=%lluMB deny=%llu)\\n",\n'
        '\t\t\t\t\t    size >> 10, fPid, availMb, wiredMb, totalMb, fBufferBytes >> 20,\n'
        '\t\t\t\t\t    totBo >> 20, totKept >> 20, totZp >> 20, denies);\n'
        '\t\t\t\t}\n'
        '\t\t\t\treturn kIOReturnNoMemory;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tfor (int attempt = 0; attempt < 2; attempt++) {\n'
        '\t\t\tuint32_t acctEn = __atomic_load_n(&gGPULedgerAcct, __ATOMIC_RELAXED);\n'
        '\t\t\tIOOptionBits allocOpts = kIODirectionInOut | kIOMemoryPageable |\n'
        '\t\t\t    (acctEn != 0u ? kIOMemoryPurgeable : 0u) |\n'
        '\t\t\t    ((gGPUCached || wantCoherent) ? kIOMapDefaultCache : kIOMapWriteCombineCache);\n'
        '\t\t\tmemory = IOBufferMemoryDescriptor::inTaskWithOptions(NULL, allocOpts, (vm_size_t) size, PAGE_SIZE);\n'
        '\t\t\tif (memory != NULL) {\n'
        '\t\t\t\tint ltag = 0;\n'
        '\t\t\t\tuint32_t lflags = 0;\n'
        '\t\t\t\tif (redwood_gpu_ledger_params_w67(acctEn, false, &ltag, &lflags) &&\n'
        '\t\t\t\t    fTask != TASK_NULL && fTask == current_task()) {\n'
        '\t\t\t\t\tIOReturn lkr = memory->setOwnership(fTask, ltag, lflags);\n'
        '\t\t\t\t\tif (lkr == kIOReturnSuccess) {\n'
        '\t\t\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.credit_ok, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t} else {\n'
        '\t\t\t\t\t\t__atomic_store_n(&gGPUMemStatW67.last_err, (uint32_t) lkr, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t\t__atomic_fetch_add(&gGPUMemStatW67.credit_err, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t\tif (memory->prepare() != kIOReturnSuccess) {\n'
        '\t\t\t\t\tmemory->release();\n'
        '\t\t\t\t\tmemory = NULL;\n'
        '\t\t\t\t}\n'
        '\t\t\t}',
        'gpu_w67:gemnew_ledger_and_guard',
    )
    # 4. Wave-68 (nx789j 5afe912): cap per-client kept GPU buffer pool (64/32 MiB, 0 under 1536 MiB) + oldest==NULL guard
    s = r1(
        s,
        '\tif (gGPUKeep == 0 || size < GPU_KEEP_FROM || size > GPU_KEPT_BYTES / 4 || memory == NULL ||\n'
        '\t    (kernel == NULL && OSDynamicCast(IOBufferMemoryDescriptor, memory) == NULL)) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tfor (;;) {\n'
        '\t\tstruct gpu_kept * oldest = NULL;\n\n'
        '\t\tplace = NULL;\n'
        '\t\tfor (uint32_t i = 0; i < GPU_KEPT; i++) {\n'
        '\t\t\tif (fKept[i].memory == NULL) {\n'
        '\t\t\t\tplace = place != NULL ? place : &fKept[i];\n'
        '\t\t\t} else if (oldest == NULL || fKept[i].since < oldest->since) {\n'
        '\t\t\t\toldest = &fKept[i];\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (place != NULL && fKeptBytes + size <= GPU_KEPT_BYTES) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tdropKept(oldest, batch);\n'
        '\t}',
        '\tuint64_t availMb = redwood_gpu_pages_to_mb_w67((uint64_t) memorystatus_available_pages, PAGE_SIZE);\n'
        '\tuint64_t keptCap = redwood_gpu_kept_cap_bytes_w68(__atomic_load_n(&gGPUMemGuard, __ATOMIC_RELAXED),\n'
        '\t    !fYields, availMb, REDWOOD_GPU_MEM_SOFT_RECLAIM_MB_W67, GPU_KEPT_BYTES);\n'
        '\tif (gGPUKeep == 0 || keptCap == 0ull || size < GPU_KEEP_FROM || size > keptCap / 2 || memory == NULL ||\n'
        '\t    (kernel == NULL && OSDynamicCast(IOBufferMemoryDescriptor, memory) == NULL)) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tfor (;;) {\n'
        '\t\tstruct gpu_kept * oldest = NULL;\n\n'
        '\t\tplace = NULL;\n'
        '\t\tfor (uint32_t i = 0; i < GPU_KEPT; i++) {\n'
        '\t\t\tif (fKept[i].memory == NULL) {\n'
        '\t\t\t\tplace = place != NULL ? place : &fKept[i];\n'
        '\t\t\t} else if (oldest == NULL || fKept[i].since < oldest->since) {\n'
        '\t\t\t\toldest = &fKept[i];\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (place != NULL && fKeptBytes + size <= keptCap) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tif (oldest == NULL) {\n'
        '\t\t\treturn false;\n'
        '\t\t}\n'
        '\t\tdropKept(oldest, batch);\n'
        '\t}',
        'gpu_w68:keep_cap_and_null_guard',
    )
    # 5. Wave-67 non-blocking tryLock zpool drain + MiniIOSurfaceDrainKept + redwood_gpu_jetsam_reclaim()
    s = r1(
        s,
        'static uint64_t\n'
        'gpuZeroPoolDrain(bool markShutdown)\n'
        '{\n'
        '\tstruct redwood_zpool_item drained[2 * GPU_ZPOOL_SLOTS];\n'
        '\tuint32_t count = 0;\n'
        '\tuint64_t freed = 0;\n\n'
        '\tif (gZeroPoolLock == NULL) {\n'
        '\t\treturn 0;\n'
        '\t}\n'
        '\tIOLockLock(gZeroPoolLock);\n'
        '\tcount = redwood_zpool_drain(&gZeroPoolCore, drained, 2 * GPU_ZPOOL_SLOTS, markShutdown, &freed);\n'
        '\tif (markShutdown) {\n'
        '\t\tIOLockWakeup(gZeroPoolLock, &gZeroPoolCore, false);\n'
        '\t}\n'
        '\tIOLockUnlock(gZeroPoolLock);\n'
        '\tfor (uint32_t i = 0; i < count; i++) {\n'
        '\t\tif (drained[i].handle != NULL) {\n'
        '\t\t\t((IOBufferMemoryDescriptor *) drained[i].handle)->release();\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn freed;\n'
        '}',
        'static uint64_t\n'
        'gpuZeroPoolDrainEx(bool markShutdown, bool tryLock)\n'
        '{\n'
        '\tstruct redwood_zpool_item drained[2 * GPU_ZPOOL_SLOTS];\n'
        '\tuint32_t count = 0;\n'
        '\tuint64_t freed = 0;\n\n'
        '\tif (gZeroPoolLock == NULL) {\n'
        '\t\treturn 0;\n'
        '\t}\n'
        '\tif (tryLock) {\n'
        '\t\tif (!IOLockTryLock(gZeroPoolLock)) {\n'
        '\t\t\treturn 0;\n'
        '\t\t}\n'
        '\t} else {\n'
        '\t\tIOLockLock(gZeroPoolLock);\n'
        '\t}\n'
        '\tcount = redwood_zpool_drain(&gZeroPoolCore, drained, 2 * GPU_ZPOOL_SLOTS, markShutdown, &freed);\n'
        '\tif (markShutdown) {\n'
        '\t\tIOLockWakeup(gZeroPoolLock, &gZeroPoolCore, false);\n'
        '\t}\n'
        '\tIOLockUnlock(gZeroPoolLock);\n'
        '\tfor (uint32_t i = 0; i < count; i++) {\n'
        '\t\tif (drained[i].handle != NULL) {\n'
        '\t\t\t((IOBufferMemoryDescriptor *) drained[i].handle)->release();\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn freed;\n'
        '}\n\n'
        'static uint64_t\n'
        'gpuZeroPoolDrain(bool markShutdown)\n'
        '{\n'
        '\treturn gpuZeroPoolDrainEx(markShutdown, false);\n'
        '}\n\n'
        'static uint64_t\n'
        'gpuZeroPoolDrainTry(void)\n'
        '{\n'
        '\treturn gpuZeroPoolDrainEx(false, true);\n'
        '}',
        'gpu_w67:zpool_drain_trylock',
    )
    s = r1(
        s,
        'public:\n'
        '\tvirtual bool initWithTask(task_t owningTask, void * securityID, UInt32 type, OSDictionary * properties) APPLE_KEXT_OVERRIDE;',
        'public:\n'
        '\tstatic void snapshotMemTotals(uint32_t * clients_out, uint64_t * bo_bytes_out, uint64_t * kept_bytes_out);\n'
        '\tstatic uint64_t jetsamReclaimAll(void);\n'
        '\tvirtual bool initWithTask(task_t owningTask, void * securityID, UInt32 type, OSDictionary * properties) APPLE_KEXT_OVERRIDE;',
        'gpu_w67:decl_jetsam_reclaim',
    )
    # 5b. RedMagic Wave-77 IO-coherent RW_HOST imports (eliminates kernel VA map + dc civac on coherent SM8750)
    s = r1(
        s,
        '\tuint64_t coher_made, coher_reused;      /* Wave-54: MSM_BO_CACHED_COHERENT allocations & fKept reuses */\n'
        '} gGPUStat;',
        '\tuint64_t coher_made, coher_reused;      /* Wave-54: MSM_BO_CACHED_COHERENT allocations & fKept reuses */\n'
        '\tuint64_t host_coher_made, host_coher_skipped; /* Wave-77: IO-coherent RW_HOST imports & skipped flush bytes */\n'
        '} gGPUStat;',
        'gpu_w77:stat_host_coher',
    )
    s = r1(
        s,
        '\tIOMemoryMap * map = memory->map(kIOMapAnywhere | (readonly ? kIOMapReadOnly : 0));       /* the kernel\'s view, to push the program\'s writes out of the cache */\n'
        '\tif (map == NULL) {\n'
        '\t\tmemory->complete();\n'
        '\t\tmemory->release();\n'
        '\t\treturn kIOReturnVMError;\n'
        '\t}\n'
        '\t/* Clean CPU D-cache once at import (outside gGPULock) so immutable read-only pages and\n'
        '\t * freshly imported host buffers are immediately coherent with DRAM before first GPU read. */\n'
        '\tredwood_gpu_to_memory((uint8_t *) map->getVirtualAddress() + from, request->bytes);\n'
        '\tredwood_gpu_to_memory(NULL, 0);\n'
        '\tIOLockLock(gGPULock);\n'
        '\tb = newBuffer(memory, from, size, GPU_BUFFER_HOST | (readonly ? MSM_BO_GPU_READONLY : 0), &request->handle);\n'
        '\tif (b != NULL && size >= (12u << 20)) {\n'
        '\t\tstatic uint32_t said;\n\n'
        '\t\t/* (dada, flicker hunt: a full-screen buffer of a program\'s own pages is not tied to a surface -- nothing waits for it) */\n'
        '\t\tif (gpu_log != 0 && said++ < 24) {\n'
        '\t\t\tIOLog("RedwoodGPU: pid %d: %llu bytes of its own memory at %#llx as buffer %u (no surface)\\n", proc_selfpid(),\n'
        '\t\t\t    (unsigned long long) size, (unsigned long long) request->address, request->handle);\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (b != NULL) {\n'
        '\t\tb->memory = memory;\n'
        '\t\tb->map = map;\n'
        '\t\tb->kernel = (uint8_t *) map->getVirtualAddress() + from;\n'
        '\t\tb->flushSize = request->bytes;\n'
        '\t\tb->seen = true;                 /* the program writes it whenever it likes: pushed out for every submission */\n'
        '\t}\n'
        '\tIOLockUnlock(gGPULock);\n'
        '\tif (b == NULL) {\n'
        '\t\tmap->release();',
        '\tbool hostCoherent = redwood_host_is_coherent_w77(__atomic_load_n(&gGPUHostIocoher, __ATOMIC_RELAXED),\n'
        '\t    hakios_dada_gpu_ready() && dada_gpu_iocoher_ready());\n'
        '\tIOMemoryMap * map = NULL;\n'
        '\tif (!hostCoherent) {\n'
        '\t\tmap = memory->map(kIOMapAnywhere | (readonly ? kIOMapReadOnly : 0));\n'
        '\t\tif (map == NULL) {\n'
        '\t\t\tmemory->complete();\n'
        '\t\t\tmemory->release();\n'
        '\t\t\treturn kIOReturnVMError;\n'
        '\t\t}\n'
        '\t\tredwood_gpu_to_memory((uint8_t *) map->getVirtualAddress() + from, request->bytes);\n'
        '\t\tredwood_gpu_to_memory(NULL, 0);\n'
        '\t}\n'
        '\tuint32_t hostFlags = redwood_host_flags_w77(readonly, hostCoherent);\n'
        '\tIOLockLock(gGPULock);\n'
        '\tb = newBuffer(memory, from, size, hostFlags, &request->handle);\n'
        '\tif (b != NULL && size >= (12u << 20)) {\n'
        '\t\tstatic uint32_t said;\n\n'
        '\t\tif (gpu_log != 0 && said++ < 24) {\n'
        '\t\t\tIOLog("RedwoodGPU: pid %d: %llu bytes of its own memory at %#llx as buffer %u (no surface, coher=%u)\\n", proc_selfpid(),\n'
        '\t\t\t    (unsigned long long) size, (unsigned long long) request->address, request->handle, hostCoherent ? 1u : 0u);\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (b != NULL) {\n'
        '\t\tb->memory = memory;\n'
        '\t\tb->map = map;\n'
        '\t\tb->kernel = (map != NULL) ? ((uint8_t *) map->getVirtualAddress() + from) : NULL;\n'
        '\t\tb->flushSize = request->bytes;\n'
        '\t\tb->seen = !hostCoherent;\n'
        '\t\tif (hostCoherent) {\n'
        '\t\t\t__atomic_fetch_add(&gGPUStat.host_coher_made, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t}\n'
        '\t}\n'
        '\tIOLockUnlock(gGPULock);\n'
        '\tif (b == NULL) {\n'
        '\t\tif (map != NULL) {\n'
        '\t\t\tmap->release();\n'
        '\t\t}',
        'gpu_w77:host_buffer_iocoher',
    )
    s = r1(
        s,
        '\t\t} else if (b->flags & GPU_BUFFER_HOST) {\n'
        '\t\t\tif (b->flags & MSM_BO_GPU_READONLY) {\n'
        '\t\t\t\t/* Read-only host pages were flushed once in hostBuffer(); CPU cannot modify them. */\n'
        '\t\t\t\tgGPUStat.host_ro_skipped += b->flushSize ? b->flushSize : b->size;\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t}',
        '\t\t} else if (b->flags & GPU_BUFFER_HOST) {\n'
        '\t\t\tif (!redwood_host_needs_flush_w77(b->flags)) {\n'
        '\t\t\t\tuint64_t skip_len = b->flushSize ? b->flushSize : b->size;\n'
        '\t\t\t\tif (b->flags & MSM_BO_CACHED_COHERENT) {\n'
        '\t\t\t\t\t__atomic_fetch_add(&gGPUStat.host_coher_skipped, skip_len, __ATOMIC_RELAXED);\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\tgGPUStat.host_ro_skipped += skip_len;\n'
        '\t\t\t\t}\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t}',
        'gpu_w77:submit_host_skip_flush',
    )
    s = r1(
        s,
        '\tkept += gpuZeroPoolDrain(false);',
        '\tkept += gpuZeroPoolDrain(false);\n'
        '\tkept += MiniIOSurfaceDrainKept(false);',
        'gpu_w67:reclaim_drain_surfaces',
    )
    s = r1(
        s,
        'extern "C" uint64_t redwood_gpu_jetsam_reclaim(void);',
        'extern "C" uint64_t redwood_gpu_jetsam_reclaim(void);\n'
        'extern "C" void redwood_gpu_mem_snapshot(uint32_t * clients_out, uint64_t * bo_bytes_out, uint64_t * kept_bytes_out, uint64_t * zpool_bytes_out);',
        'gpu_w67:decl_mem_snapshot_c',
    ) if 'extern "C" uint64_t redwood_gpu_jetsam_reclaim(void);' in s else s
    s = r1(
        s,
        'static SYSCTL_PROC(_hw, OID_AUTO, redwood_gpu_zpool_stats,\n'
        '    CTLTYPE_STRING | CTLFLAG_RD | CTLFLAG_LOCKED,\n'
        '    NULL, 0, sysctl_redwood_gpu_zpool_stats, "A", "RedwoodGPU async zero-pool summary");',
        'static SYSCTL_PROC(_hw, OID_AUTO, redwood_gpu_zpool_stats,\n'
        '    CTLTYPE_STRING | CTLFLAG_RD | CTLFLAG_LOCKED,\n'
        '    NULL, 0, sysctl_redwood_gpu_zpool_stats, "A", "RedwoodGPU async zero-pool summary");\n'
        'extern "C" void redwood_gpu_mem_snapshot(uint32_t * clients_out, uint64_t * bo_bytes_out, uint64_t * kept_bytes_out, uint64_t * zpool_bytes_out);\n'
        'static SYSCTL_UINT(_hw, OID_AUTO, nx789j_gpu_host_iocoher, CTLFLAG_RW | CTLFLAG_LOCKED,\n'
        '    &gGPUHostIocoher, 0, "RedwoodGPU hardware IO-coherency for RW_HOST buffers (1=on, 0=legacy dc civac)");\n'
        'static SYSCTL_UINT(_hw, OID_AUTO, nx789j_gpu_ledger_acct, CTLFLAG_RW | CTLFLAG_LOCKED,\n'
        '    &gGPULedgerAcct, 0, "RedwoodGPU Wave-67 StorageModePrivate graphics ledger accounting (1=on, 0=off)");\n'
        'static SYSCTL_UINT(_hw, OID_AUTO, nx789j_gpu_mem_guard, CTLFLAG_RW | CTLFLAG_LOCKED,\n'
        '    &gGPUMemGuard, 0, "RedwoodGPU Wave-67 proactive reclaim + headroom anti-respring guard (1=on, 0=off)");',
        'gpu_w77:sysctls_decl',
    )
    s = r1(
        s,
        '\t\tmemcpy(args->structureOutput, &r, args->structureOutputSize);\n'
        '\t}\n'
        '\treturn ret;\n'
        '}',
        '\t\tmemcpy(args->structureOutput, &r, args->structureOutputSize);\n'
        '\t}\n'
        '\treturn ret;\n'
        '}\n\n'
        'void\n'
        'RedwoodGPUUserClient::snapshotMemTotals(uint32_t * clients_out, uint64_t * bo_bytes_out, uint64_t * kept_bytes_out)\n'
        '{\n'
        r'''    uint32_t clients = 0;
    uint64_t boBytes = 0, keptBytes = 0;
    struct usage {
        int pid;
        uint32_t mb, count, maxKB, largeMB, largeCount;
        uint64_t imported, host, local, kept, retiring;
        struct { uint32_t kb, flags; uint16_t count, mapped, submitted; } groups[6];
        unsigned used, overflow;
    };
    struct usage top[8] = {};
    unsigned listed = 0;

    if (gGPULock != NULL) {
        IOLockLock(gGPULock);
        for (uint32_t i = 0; i < GPU_CLIENTS; i++) {
            RedwoodGPUUserClient *c = gGPUClients[i];
            if (c == NULL || c->fClosed) continue;
            clients++;
            boBytes += c->fBufferBytes;
            keptBytes += c->fKeptBytes;
            if (c->fBufferBytes < (64ull << 20) || listed == 8 || !c->fBuffers) continue;
            usage &u = top[listed++];
            u.pid = c->fPid;
            u.mb = (uint32_t)(c->fBufferBytes >> 20);
            u.count = c->fBufferCount;
            u.kept = c->fKeptBytes;
            for (unsigned k = 0; k < c->fLeftCount; k++) u.retiring += c->fLeft[k].size;
            for (unsigned k = 0, seen = 0; k < GPU_BUFFERS && seen < u.count; ++k) {
                const gpu_buffer &b = c->fBuffers[k];
                if (!b.memory) continue;
                ++seen;
                if (b.surface != NULL) u.imported += b.size;
                else if (b.flags & GPU_BUFFER_HOST) u.host += b.size;
                else u.local += b.size;
                if ((b.size >> 10) > u.maxKB) u.maxKB = (uint32_t)(b.size >> 10);
                if (b.size >= (32ull << 20)) {
                    ++u.largeCount;
                    u.largeMB += (uint32_t)(b.size >> 20);
                    if (b.surface || (b.flags & GPU_BUFFER_HOST)) continue;
                    unsigned j = 0;
                    while (j < u.used && (u.groups[j].kb != (b.size >> 10) || u.groups[j].flags != b.flags)) ++j;
                    if (j == 6) { ++u.overflow; continue; }
                    if (j == u.used) ++u.used;
                    auto &group = u.groups[j];
                    group.kb = (uint32_t)(b.size >> 10);
                    group.flags = b.flags;
                    ++group.count;
                    if (b.seen) ++group.mapped;
                    if (b.fence) ++group.submitted;
                }
            }
        }
        IOLockUnlock(gGPULock);
    }
    for (unsigned i = 0; i < listed; ++i) {
        const usage &u = top[i];
        char name[24] = {};
        proc_name(u.pid, name, sizeof(name));
        redwood_tl("gpu-owner: %s[%d] %u MB in %u buffers, max=%u KB, >=32MB: %u MB in %u\n",
            name, u.pid, u.mb, u.count, u.maxKB, u.largeMB, u.largeCount);
        redwood_tl("gpu-kb: pid=%d local=%llu surface=%llu host=%llu kept=%llu retiring=%llu\n",
            u.pid, (unsigned long long)(u.local >> 10), (unsigned long long)(u.imported >> 10),
            (unsigned long long)(u.host >> 10), (unsigned long long)(u.kept >> 10),
            (unsigned long long)(u.retiring >> 10));
        for (unsigned j = 0; j < u.used; ++j) {
            const auto &g = u.groups[j];
            redwood_tl("gpu-large: pid=%d kb=%u flags=%x n=%u mapreq=%u fence=%u\n",
                u.pid, g.kb, g.flags, (unsigned)g.count, (unsigned)g.mapped, (unsigned)g.submitted);
        }
        if (u.overflow) redwood_tl("gpu-large: pid=%d ungrouped=%u\n", u.pid, u.overflow);
    }
'''
        '\tif (clients_out != NULL) *clients_out = clients;\n'
        '\tif (bo_bytes_out != NULL) *bo_bytes_out = boBytes;\n'
        '\tif (kept_bytes_out != NULL) *kept_bytes_out = keptBytes;\n'
        '}\n\n'
        'extern "C" void\n'
        'redwood_gpu_mem_snapshot(uint32_t * clients_out, uint64_t * bo_bytes_out, uint64_t * kept_bytes_out, uint64_t * zpool_bytes_out)\n'
        '{\n'
        '\tRedwoodGPUUserClient::snapshotMemTotals(clients_out, bo_bytes_out, kept_bytes_out);\n'
        '\tuint64_t zpoolBytes = 0;\n'
        '\tif (gZeroPoolLock != NULL) {\n'
        '\t\tIOLockLock(gZeroPoolLock);\n'
        '\t\tzpoolBytes = gZeroPoolCore.big.ready_bytes + gZeroPoolCore.big.pending_bytes +\n'
        '\t\t    gZeroPoolCore.big.in_flight_bytes + gZeroPoolCore.mid.ready_bytes +\n'
        '\t\t    gZeroPoolCore.mid.pending_bytes + gZeroPoolCore.mid.in_flight_bytes;\n'
        '\t\tIOLockUnlock(gZeroPoolLock);\n'
        '\t}\n'
        '\tif (zpool_bytes_out != NULL) *zpool_bytes_out = zpoolBytes;\n'
        '}\n\n'
        'static int\n'
        'sysctl_redwood_gpu_mem_stats SYSCTL_HANDLER_ARGS\n'
        '{\n'
        '\tchar buf[512];\n'
        '\tuint32_t clients = 0;\n'
        '\tuint64_t boBytes = 0, keptBytes = 0, zpoolBytes = 0;\n'
        '\t(void)oidp; (void)arg1; (void)arg2;\n'
        '\tif (req->newptr != USER_ADDR_NULL) return EPERM;\n'
        '\tredwood_gpu_mem_snapshot(&clients, &boBytes, &keptBytes, &zpoolBytes);\n'
        '\tuint64_t availMb = redwood_gpu_pages_to_mb_w67((uint64_t) memorystatus_available_pages, PAGE_SIZE);\n'
        '\tuint64_t wiredMb = redwood_gpu_pages_to_mb_w67((uint64_t) vm_page_wire_count, PAGE_SIZE);\n'
        '\tuint64_t totalMb = max_mem >> 20;\n'
        '\tint len = snprintf(buf, sizeof(buf),\n'
        '\t    "acct=%u guard=%u host_coher=%u(%llu/%lluMB) clients=%u bo_mb=%llu kept_mb=%llu zpool_mb=%llu "\n'
        '\t    "avail_mb=%llu wired_mb=%llu total_mb=%llu reclaim=%llu(%lluMB) jetsam=%llu(%lluMB) deny=%llu last_err=%#x",\n'
        '\t    __atomic_load_n(&gGPULedgerAcct, __ATOMIC_RELAXED),\n'
        '\t    __atomic_load_n(&gGPUMemGuard, __ATOMIC_RELAXED),\n'
        '\t    __atomic_load_n(&gGPUHostIocoher, __ATOMIC_RELAXED),\n'
        '\t    (unsigned long long)__atomic_load_n(&gGPUStat.host_coher_made, __ATOMIC_RELAXED),\n'
        '\t    (unsigned long long)(__atomic_load_n(&gGPUStat.host_coher_skipped, __ATOMIC_RELAXED) >> 20),\n'
        '\t    clients, (unsigned long long)(boBytes >> 20), (unsigned long long)(keptBytes >> 20),\n'
        '\t    (unsigned long long)(zpoolBytes >> 20), (unsigned long long)availMb,\n'
        '\t    (unsigned long long)wiredMb, (unsigned long long)totalMb,\n'
        '\t    (unsigned long long)__atomic_load_n(&gGPUMemStatW67.reclaim_cnt, __ATOMIC_RELAXED),\n'
        '\t    (unsigned long long)(__atomic_load_n(&gGPUMemStatW67.reclaim_bytes, __ATOMIC_RELAXED) >> 20),\n'
        '\t    (unsigned long long)__atomic_load_n(&gGPUMemStatW67.jetsam_cnt, __ATOMIC_RELAXED),\n'
        '\t    (unsigned long long)(__atomic_load_n(&gGPUMemStatW67.jetsam_bytes, __ATOMIC_RELAXED) >> 20),\n'
        '\t    (unsigned long long)__atomic_load_n(&gGPUMemStatW67.guard_deny, __ATOMIC_RELAXED),\n'
        '\t    __atomic_load_n(&gGPUMemStatW67.last_err, __ATOMIC_RELAXED));\n'
        '\tif (len < 0) return EINVAL;\n'
        '\tsize_t outLen = (size_t)len < sizeof(buf) ? (size_t)len + 1 : sizeof(buf);\n'
        '\treturn SYSCTL_OUT(req, buf, outLen);\n'
        '}\n'
        'static SYSCTL_PROC(_hw, OID_AUTO, nx789j_gpu_mem_stats, CTLTYPE_STRING | CTLFLAG_RD | CTLFLAG_LOCKED,\n'
        '    NULL, 0, sysctl_redwood_gpu_mem_stats, "A", "RedwoodGPU Wave-67/77 memory ledger, coherency & reclaim stats");\n\n'
        'uint64_t\n'
        'RedwoodGPUUserClient::jetsamReclaimAll(void)\n'
        '{\n'
        '\tuint64_t freed = 0;\n\n'
        '\tif (hakios_dada_gpu_ready()) {\n'
        '\t\thakios_dada_gpu_note_vm_reclaim();\n'
        '\t}\n'
        '\tfreed += gpuZeroPoolDrainTry();\n'
        '\tfreed += MiniIOSurfaceDrainKept(true);\n'
        '\tif (gGPULock == NULL || !IOLockTryLock(gGPULock)) {\n'
        '\t\treturn freed;\n'
        '\t}\n'
        '\tIOMemoryDescriptor * releaseList[128];\n'
        '\tuint32_t releaseCount = 0;\n'
        '\tbool needTlbFlush = false;\n\n'
        '\tfor (uint32_t i = 0; i < GPU_CLIENTS; i++) {\n'
        '\t\tRedwoodGPUUserClient * c = gGPUClients[i];\n'
        '\t\tif (c == NULL || c->fClosed) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\t/* V103h: never call c->reap(NULL) under gGPULock from memorystatus_thread (reap releases\n'
        '\t\t * VM/MiniIOSurface objects inline, risking AB-BA lock inversion with gGPULock). */\n'
        '\t\tfor (uint32_t k = 0; k < GPU_KEPT && releaseCount < 128u; k++) {\n'
        '\t\t\tstruct gpu_kept * kept = &c->fKept[k];\n'
        '\t\t\tif (kept->memory == NULL) {\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t\tif (redwood_gpu_ready()) {\n'
        '\t\t\t\tif (hakios_dada_gpu_ready()) {\n'
        '\t\t\t\t\tdada_gpu_unmap_deferred(kept->address, kept->size);\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\tredwood_gpu_unmap(kept->address, kept->size);\n'
        '\t\t\t\t}\n'
        '\t\t\t\tredwood_gpu_address_free(kept->address, kept->size);\n'
        '\t\t\t\tneedTlbFlush = true;\n'
        '\t\t\t}\n'
        '\t\t\treleaseList[releaseCount++] = kept->memory;\n'
        '\t\t\tfreed += kept->size;\n'
        '\t\t\tkept->memory = NULL;\n'
        '\t\t\tc->fKeptBytes -= kept->size;\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {\n'
        '\t\tdada_gpu_tlb_flush();\n'
        '\t}\n'
        '\tIOLockUnlock(gGPULock);\n'
        '\tfor (uint32_t r = 0; r < releaseCount; r++) {\n'
        '\t\treleaseList[r]->release();\n'
        '\t}\n'
        '\treturn freed;\n'
        '}\n\n'
        'extern "C" uint64_t\n'
        'redwood_gpu_jetsam_reclaim(void)\n'
        '{\n'
        '\t/* V103r: always reclaim idle gpuZeroPool / MiniIOSurface / fKept caches via deadlock-free\n'
        '\t * tryLock when XNU Jetsam purges caches, even with proactive BoAlloc mem-guard disabled. */\n'
        '\tuint64_t freed = RedwoodGPUUserClient::jetsamReclaimAll();\n'
        '\t__atomic_fetch_add(&gGPUMemStatW67.jetsam_cnt, 1ull, __ATOMIC_RELAXED);\n'
        '\tif (freed != 0) {\n'
        '\t\t__atomic_fetch_add(&gGPUMemStatW67.jetsam_bytes, freed, __ATOMIC_RELAXED);\n'
        '\t}\n'
        '\treturn freed;\n'
        '}',
        'gpu_w67:jetsam_reclaim_impl',
    )
    s = r1(
        s,
        '\t\tIOLog("RedwoodGPU: async zero-pool 2.0 active (cap=%llu MB: big=%llu MB/%u + mid=%llu MB/%u, prewarm=%u)\\n",',
        '\t\tredwood_tl("RedwoodGPU: async zero-pool 2.0 active (cap=%llu MB: big=%llu MB/%u + mid=%llu MB/%u, prewarm=%u)\\n",',
        'gpu_w67:log_zpool_active_tl',
    )
    s = r1(
        s,
        '\t\tIOLog("RedwoodGPU: no memory for a buffer of %llu bytes (%u buffers, %llu MB with this client)\\n", size, fBufferCount,',
        '\t\tredwood_tl("RedwoodGPU: no memory for a buffer of %llu bytes (%u buffers, %llu MB with this client)\\n", size, fBufferCount,',
        'gpu_w67:log_oom_tl',
    )
    s = r1(
        s,
        '\t\tIOLog("RedwoodGPU: no addresses left for a buffer of %llu bytes\\n", size);',
        '\t\tredwood_tl("RedwoodGPU: no addresses left for a buffer of %llu bytes\\n", size);',
        'gpu_w67:log_noaddr_tl',
    )
    s = r1(
        s,
        '\t\tIOLog("RedwoodGPU: no handles left for a buffer of %llu bytes\\n", size);',
        '\t\tredwood_tl("RedwoodGPU: no handles left for a buffer of %llu bytes\\n", size);',
        'gpu_w67:log_nohandle_tl',
    )
    # 7. V103u (dada-v78-work): fix freeBuffer() handle-reuse UAF when gpuWait drops gGPULock,
    #    preserve busy buffers on terminal timeout, deduplicate reap() pending fence checks, and
    #    fix unsigned uint64 timestamp underflow in gemNew() kept-BO eviction.
    s = r1(
        s,
        'void\n'
        'RedwoodGPUUserClient::freeBuffer(struct gpu_buffer * b, struct gpu_zpool_batch * batch)\n'
        '{\n'
        '\tbool busy = redwood_gpu_ready() && b->fence != 0 && !redwood_gpu_done(b->fence);\n\n'
        '\tif (busy && fLeftCount == GPU_LEFT) {\n'
        '\t\tbusy = !gpuWait(b->fence, 1000);        /* (nowhere to keep it: this one is waited for) */\n'
        '\t}\n'
        '\tif (busy && fLeftCount < GPU_LEFT) {\n'
        '\t\tstruct gpu_left * left = &fLeft[fLeftCount++];\n\n'
        '\t\tleft->memory = b->memory;\n'
        '\t\tleft->map = b->map;\n'
        '\t\tleft->surface = b->surface;\n'
        '\t\tleft->kernel = b->kernel;\n'
        '\t\tleft->address = b->address;\n'
        '\t\tleft->size = b->size;\n'
        '\t\tleft->fence = b->fence;\n'
        '\t\tleft->flags = b->flags;\n'
        '\t} else {\n'
        '\t\tif (busy) {\n'
        '\t\t\tstatic uint32_t said;\n\n'
        '\t\t\tif (b->surface == NULL) {\n'
        '\t\t\t\tb->memory->retain();\n'
        '\t\t\t} else {\n'
        '\t\t\t\tb->surface->memory->retain();\n'
        '\t\t\t}\n'
        '\t\t\tif (said++ < 8) {\n'
        '\t\t\t\tIOLog("RedwoodGPU: the GPU is not done with what it was given: a buffer of %llu bytes stays its own\\n", b->size);\n'
        '\t\t\t}\n'
        '\t\t} else if (b->surface == NULL && redwood_gpu_ready() && keep(b->memory, b->kernel, b->address, b->size, b->flags, batch)) {\n'
        '\t\t\tb->memory = NULL;               /* (now the kept one\'s) */\n'
        '\t\t} else if (redwood_gpu_ready()) {\n'
        '\t\t\tredwood_gpu_unmap(b->address, b->size);\n'
        '\t\t\tredwood_gpu_address_free(b->address, b->size);\n'
        '\t\t}\n'
        '\t\tif (b->map != NULL) {\n'
        '\t\t\tb->map->release();\n'
        '\t\t}\n'
        '\t\tif (b->memory != NULL) {\n'
        '\t\t\tif (!busy && b->surface == NULL && b->map == NULL && redwood_gpu_ready() &&\n'
        '\t\t\t    gpuZeroPoolStage(batch, b->memory, b->size, b->flags)) {\n'
        '\t\t\t\tb->memory = NULL;\n'
        '\t\t\t} else {\n'
        '\t\t\t\tb->memory->release();\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (b->surface != NULL) {\n'
        '\t\t\tMiniIOSurfaceDrop(b->surface);\n'
        '\t\t}\n'
        '\t}\n'
        '\tb->memory = NULL;\n'
        '\tb->surface = NULL;\n'
        '\tfBufferCount--;\n'
        '\tfBufferBytes -= b->size;\n'
        '}',
        'void\n'
        'RedwoodGPUUserClient::freeBuffer(struct gpu_buffer * b, struct gpu_zpool_batch * batch)\n'
        '{\n'
        '\tbool busy = redwood_gpu_ready() && b->fence != 0 && !redwood_gpu_done(b->fence);\n\n'
        '\t/* V103u (dada-v78): reclaim finished fLeft slots before blocking; detach before gpuWait drops gGPULock. */\n'
        '\tif (busy && fLeftCount == GPU_LEFT) {\n'
        '\t\treap(batch);\n'
        '\t}\n'
        '\tstruct gpu_buffer detached;\n'
        '\tif (busy && fLeftCount == GPU_LEFT) {\n'
        '\t\tdetached = *b;\n'
        '\t\tb->memory = NULL;\n'
        '\t\tb->surface = NULL;\n'
        '\t\tb->map = NULL;\n'
        '\t\tfBufferCount--;\n'
        '\t\tfBufferBytes -= detached.size;\n'
        '\t\tb = &detached;\n'
        '\t\tbusy = !gpuWait(b->fence, 1000);\n'
        '\t}\n'
        '\tif (busy && fLeftCount < GPU_LEFT) {\n'
        '\t\tstruct gpu_left * left = &fLeft[fLeftCount++];\n\n'
        '\t\tleft->memory = b->memory;\n'
        '\t\tleft->map = b->map;\n'
        '\t\tleft->surface = b->surface;\n'
        '\t\tleft->kernel = b->kernel;\n'
        '\t\tleft->address = b->address;\n'
        '\t\tleft->size = b->size;\n'
        '\t\tleft->fence = b->fence;\n'
        '\t\tleft->flags = b->flags;\n'
        '\t} else {\n'
        '\t\tif (busy) {\n'
        '\t\t\tstatic uint32_t said;\n\n'
        '\t\t\t/* GPU may still write: keep map, backing memory, and surface ref pinned on terminal timeout. */\n'
        '\t\t\tif (said++ < 8) {\n'
        '\t\t\t\tIOLog("RedwoodGPU: the GPU is not done with what it was given: a buffer of %llu bytes stays its own\\n", b->size);\n'
        '\t\t\t}\n'
        '\t\t} else if (b->surface == NULL && redwood_gpu_ready() && keep(b->memory, b->kernel, b->address, b->size, b->flags, batch)) {\n'
        '\t\t\tb->memory = NULL;               /* (now the kept one\'s) */\n'
        '\t\t} else if (redwood_gpu_ready()) {\n'
        '\t\t\tredwood_gpu_unmap(b->address, b->size);\n'
        '\t\t\tredwood_gpu_address_free(b->address, b->size);\n'
        '\t\t}\n'
        '\t\tbool wasMapped = (b->map != NULL);\n'
        '\t\tif (!busy && b->map != NULL) {\n'
        '\t\t\tb->map->release();\n'
        '\t\t\tb->map = NULL;\n'
        '\t\t}\n'
        '\t\tif (!busy && b->memory != NULL) {\n'
        '\t\t\tif (b->surface == NULL && !wasMapped && redwood_gpu_ready() &&\n'
        '\t\t\t    gpuZeroPoolStage(batch, b->memory, b->size, b->flags)) {\n'
        '\t\t\t\tb->memory = NULL;\n'
        '\t\t\t} else {\n'
        '\t\t\t\tb->memory->release();\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (!busy && b->surface != NULL) {\n'
        '\t\t\tMiniIOSurfaceDrop(b->surface);\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (b == &detached) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tb->memory = NULL;\n'
        '\tb->surface = NULL;\n'
        '\tb->map = NULL;\n'
        '\tfBufferCount--;\n'
        '\tfBufferBytes -= b->size;\n'
        '}',
        'gpu_w67:v103u_freebuffer_detach_uaf',
    )
    s = r1(
        s,
        'void\n'
        'RedwoodGPUUserClient::reap(struct gpu_zpool_batch * batch)\n'
        '{\n'
        '\tfor (uint32_t i = 0; i < fLeftCount;) {\n'
        '\t\tstruct gpu_left * left = &fLeft[i];\n\n'
        '\t\tif (redwood_gpu_ready() && !redwood_gpu_done(left->fence)) {\n'
        '\t\t\ti++;\n'
        '\t\t\tcontinue;\n'
        '\t\t}',
        'void\n'
        'RedwoodGPUUserClient::reap(struct gpu_zpool_batch * batch)\n'
        '{\n'
        '\tuint32_t pending = 0;\n'
        '\tfor (uint32_t i = 0; i < fLeftCount;) {\n'
        '\t\tstruct gpu_left * left = &fLeft[i];\n\n'
        '\t\tif ((pending != 0 && pending == left->fence) ||\n'
        '\t\t    (redwood_gpu_ready() && !redwood_gpu_done(left->fence))) {\n'
        '\t\t\tpending = left->fence;\n'
        '\t\t\ti++;\n'
        '\t\t\tcontinue;\n'
        '\t\t}',
        'gpu_w67:v103u_reap_dedup_pending',
    )
    s = r1(
        s,
        '\tnanoseconds_to_absolutetime(GPU_KEPT_SECONDS * NSEC_PER_SEC, &old);\n'
        '\tfor (uint32_t i = 0; i < GPU_KEPT; i++) {\n'
        '\t\tstruct gpu_kept * k = &fKept[i];\n\n'
        '\t\tif (k->memory != NULL && began - k->since > old) {\n'
        '\t\t\tdropKept(k, &zbatch);\n'
        '\t\t}',
        '\tnanoseconds_to_absolutetime((uint64_t) GPU_KEPT_SECONDS * NSEC_PER_SEC, &old);\n'
        '\t/* V103u (dada-v78): began predates gGPULock; guard unsigned subtraction against newer k->since. */\n'
        '\tfor (uint32_t i = 0; fKeptBytes != 0 && i < GPU_KEPT; i++) {\n'
        '\t\tstruct gpu_kept * k = &fKept[i];\n\n'
        '\t\tif (k->memory != NULL && began > k->since && began - k->since > old) {\n'
        '\t\t\tdropKept(k, &zbatch);\n'
        '\t\t}',
        'gpu_w67:v103u_kept_underflow_guard',
    )
    return patch_gpu_surfaces_v105(s)


def patch_gpu_surfaces_v105(s: str) -> str:
    # During close, gpuWaitAll temporarily drops the lock. No allocation can
    # restart a closing client, even when a kept buffer is immediately ready.
    key = 'struct gpu_kept * found = NULL;'
    s = r1(s,key,"""if (fClosed || fBuffers == NULL) {
		IOLockUnlock(gGPULock);
		return kIOReturnNotOpen;
	}
	""" +key,'gpu:closing_keep')
    key = 'if (handle == 0 || handle > GPU_BUFFERS || fBuffers[handle - 1].memory == NULL)'
    s = r1(s,key,'if (fBuffers == NULL || handle == 0 || handle > GPU_BUFFERS || fBuffers[handle - 1].memory == NULL)', 'gpu:no_table')
    # Debug mode 2 alone clears memory. Finish before publishing the handle.
    s = r1(s,"""\t\t\tIOLockUnlock(gGPULock);
			gpuZeroPoolSubmitBatch(&zbatch);
			if (gGPUKeep == 2 && b->kernel != NULL) {
				bzero(b->kernel, (size_t) b->size);
			}""","""\t\t\tif (gGPUKeep == 2 && b->kernel != NULL) {
				bzero(b->kernel, (size_t) b->size);
			}
			IOLockUnlock(gGPULock);
			gpuZeroPoolSubmitBatch(&zbatch);""", 'gpu:clear_before_publish')
    s = r1(s, 'uint32_t fence = surface->drawn;', 'uint32_t fence = __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);', 'gpu:first_fence')
    s = r1(s, '\t\t\t\tb->surface->drawn = request->fence;\n', '', 'gpu:move_publish')
    anchor = 'b->surface->drawnOn[request->fence & 1] = request->fence;\n\t\t\t\t}'
    s = r1(s, anchor, anchor + '\n\t\t\t\t__atomic_store_n(&b->surface->drawn, request->fence, __ATOMIC_RELEASE);', 'gpu:publish')
    s = r1(s, '\tfLastFence = request->fence != 0 ? request->fence : fLastFence;\n','', 'gpu:move_latest')
    anchor = '\tif (fProbe && request->fence != 0) {'
    s = r1(s, anchor, '\tif (request->fence != 0) fLastFence = request->fence;\n'+anchor, 'gpu:latest_after_retry')
    s = r1(s, 'request->fence == 0 && !gGPUReported', 'request->fence == 0 && !__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE)', 'gpu:check_failure')
    s = r1(s, 'gGPUReported = !redwood_gpu_recover();\n\t\tif (!gGPUReported) {',
           'bool still_dead = !redwood_gpu_recover();\n\t\t__atomic_store_n(&gGPUReported, still_dead, __ATOMIC_RELEASE);\n\t\tif (!still_dead) {', 'gpu:retry')
    # Private to RedwoodGPU.cpp. The per-handle link occupies padding before fence.
    s = r1(s, 'struct gpu_buffer {', """#define GPU_SURFACE_BUCKETS 512
static_assert(GPU_BUFFERS <= 65535, "surface index uses 16-bit handles");
struct gpu_buffer {""", 'surface:bucket_count')
    s = r1(s, '\tuint32_t                        fence;          /* the last submission',
           '\tuint16_t                        surfaceNext;    /* next 1-based handle, 0 ends a chain */\n'
           '\tuint32_t                        fence;          /* the last submission', 'surface:link')
    s = r1(s, '\tuint32_t                fSubmitPoolMask;', """\tuint32_t                fSubmitPoolMask;
\tuint16_t                fSurfaceHeads[GPU_SURFACE_BUCKETS];
\tstruct gpu_buffer * findSurface(MiniIOSurface *s, uint32_t *handle);
\tvoid unlinkSurface(struct gpu_buffer *b);""", 'surface:index')
    s = r1(s, '\tfBuffers = IONewZero(struct gpu_buffer, GPU_BUFFERS);',
           '\tbzero(fSurfaceHeads, sizeof(fSurfaceHeads));\n\tfBuffers = IONewZero(struct gpu_buffer, GPU_BUFFERS);',
           'surface:clear')
    s = r1(s, '\tbool busy = redwood_gpu_ready() && b->fence != 0 && !redwood_gpu_done(b->fence);',
           '\tunlinkSurface(b); /* Before any wait that can recycle this handle. */\n'
           '\tbool busy = redwood_gpu_ready() && b->fence != 0 && !redwood_gpu_done(b->fence);', 'surface:remove')
    s = r1(s, 'uint64_t shift = 0, uint64_t length = 0);',
           'uint64_t shift = 0, uint64_t length = 0, MiniIOSurface *surface = NULL);', 'surface:new_decl')
    s = r1(s, '    uint64_t shift, uint64_t length)\n{\n\tstruct gpu_buffer * b = NULL;',
           '    uint64_t shift, uint64_t length, MiniIOSurface *surface)\n{\n\tstruct gpu_buffer * b = NULL;',
           'surface:new_def')
    s = r1(s, '\t\taddress = reclaimSpace(size);', """\t\taddress = reclaimSpace(size);
\t\tif (surface != NULL && (b = findSurface(surface, handle)) != NULL) {
\t\t\tif (address != 0 && redwood_gpu_ready()) {
\t\t\t\tredwood_gpu_address_free(address, size);
\t\t\t}
\t\t\treturn b;
\t\t}""", 'surface:reclaim_recheck')
    s = r1(s, '\tIOReturn clientSurfaceBuffer(MiniIOSurface * s, struct redwood_surface * request, uint64_t began);\n',
           '', 'surface:one_import')
    start = s.index('/*\n * The memory of an IOSurface as a buffer:')
    end = s.index('IOReturn\nRedwoodGPUUserClient::gemInfo(', start)
    old = s[start:end]
    assert old.count('fBuffers[i].surface == s') == 3 and old.count('b->surface = s;') == 5
    s = s[:start] + Path(__file__).with_name('gpu_surfaces.inc').read_text(encoding='utf8') + '\n' + s[end:]
    # If creating the shared snapshot failed, the client owns its private
    # copy. A cache flush alone cannot update the pixels in that copy.
    s = r1(s, '\t\t\t} else if (seed == b->seed && !b->seen && began - b->pushed < again) {',
           """\t\t\t} else if (s->client != NULL && s->snapshot == NULL && b->memory != s->client) {
\t\t\t\tif (seed == b->seed && b->pushed != 0) {
\t\t\t\t\tcontinue;
\t\t\t\t}
\t\t\t\tif (seed != b->seed) {
\t\t\t\t\tmemcpy(b->kernel, s->kpixels, (size_t)s->info.allocSize);
\t\t\t\t\tb->seed = seed;
\t\t\t\t}
\t\t\t\tb->pushed = began;
\t\t\t} else if (seed == b->seed && !b->seen && began - b->pushed < again) {""", 'surface:refresh')
    assert 'clientSurfaceBuffer(' not in s and s.count('b->surface = s;') == 1
    # V106. The single-ring producer publishes drawn with release ordering.
    # No client table is needed while the presenter holds the surface.
    # The hardware can start executing before submit returns its ticket. In
    # that small window sample under the producer lock, including first draw.
    key = 'bool\nMiniIOSurfaceDrawn('
    s = r1(s,key,r"""static bool gpuPublishing;
static inline uint32_t
gpuPublishedDraw(MiniIOSurface *surface)
{
	if (gGPULock && __atomic_load_n(&gpuPublishing, __ATOMIC_ACQUIRE)) {
		IOLockLock(gGPULock);
		uint32_t value = __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);
		IOLockUnlock(gGPULock);
		return value;
	}
	return __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);
}

""" + key,'gpu:publication_window')
    key = '\tdada_gpu_next_ring(fYields ? 1 : 0);\n\trequest->fence = redwood_gpu_submit('
    s = r1(s,key,'\t__atomic_store_n(&gpuPublishing, true, __ATOMIC_SEQ_CST);\n'+key,'gpu:publishing')
    key = '\tstruct gpu_zpool_batch zbatch;\n\tzbatch.count = 0;'
    s = r1(s,key,'\t__atomic_store_n(&gpuPublishing, false, __ATOMIC_RELEASE);\n'+key,'gpu:published')
    start = s.index('bool\nMiniIOSurfaceDrawn(')
    end = s.index('\n}', start)
    s = s[:start] + r"""bool
MiniIOSurfaceDrawn(MiniIOSurface * surface, uint64_t milliseconds, uint32_t &observed)
{
	uint64_t began = mach_absolute_time();
	uint64_t timeout_us = MIN(milliseconds, (uint64_t)GPU_PATIENCE_MS) * 1000u;
	uint32_t fence = gpuPublishedDraw(surface);
	if (fence == 0 || gGPULock == NULL) {
		observed = fence;
		return true;
	}
	/* A concurrent submit can replace either ticket while we sleep. The display
	 * records only the generation we checked, with one deadline for all retries. */
	for (;;) {
		uint64_t ns;
		if (dada_gpu_rings()) {
			uint32_t raw[2], uniq[2];
			IOLockLock(gGPULock);
			bool ready = redwood_gpu_ready();
			fence = __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);
			raw[0] = surface->drawnOn[0];
			raw[1] = surface->drawnOn[1];
			IOLockUnlock(gGPULock);
			if (!ready) {
				observed = fence;
				return true;
			}
			uint32_t count = redwood_dedup_fences(raw, 2u, uniq);
			absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
			uint64_t used = ns / NSEC_PER_USEC;
			if (!gpuWaitListLockFree(uniq, count, used < timeout_us ? timeout_us - used : 0)) return false;
		} else if (!redwood_gpu_ready()) {
			observed = fence;
			return true;
		} else if (!redwood_gpu_done(fence)) {
			absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
			uint64_t used = ns / NSEC_PER_USEC;
			if (used >= timeout_us || !gpuWaitLockFree(fence, timeout_us - used)) return false;
		}
		uint32_t latest = gpuPublishedDraw(surface);
		if (latest == fence || latest == 0) {
			observed = latest;
			return true;
		}
		absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
		if (ns / NSEC_PER_USEC >= timeout_us) return false;
		fence = latest;
	}""" + s[end:]
    # Transfer existing refs, never a pointer to a reusable handle. Unmap and
    # address recycling stay serialized. Do not defer terminal timeouts.
    key = 'struct gpu_zpool_batch {'
    s = r1(s, key, r"""struct gpu_finished {
	IOMemoryMap *map;
	IOMemoryDescriptor *memory;
	MiniIOSurface *surface;
};
struct gpu_zpool_batch {
	struct gpu_finished finished[GPU_ZPOOL_BATCH_MAX];
	uint32_t nfinished;""", 'gpu:finished_storage')
    key = 'static IOLock * gZeroPoolLock;'
    s = r1(s, key, r"""static inline void
gpuReleaseFinished(struct gpu_finished item)
{
	if (item.map) item.map->release();
	if (item.memory) item.memory->release();
	if (item.surface) MiniIOSurfaceDrop(item.surface);
}

static inline void
gpuFinishLater(struct gpu_zpool_batch *batch, IOMemoryMap *map,
    IOMemoryDescriptor *memory, MiniIOSurface *surface)
{
	if (!map && !memory && !surface) return;
	struct gpu_finished item = { map, memory, surface };
	if (batch && batch->nfinished < GPU_ZPOOL_BATCH_MAX) {
		batch->finished[batch->nfinished++] = item;
	} else {
		gpuReleaseFinished(item);
	}
}

static void
gpuDrainFinished(struct gpu_zpool_batch *batch)
{
	uint32_t n = batch->nfinished;
	batch->nfinished = 0;
	for (uint32_t i = 0; i < n; i++) gpuReleaseFinished(batch->finished[i]);
}

""" + key, 'gpu:finished_helpers')
    key = 'gpuZeroPoolSubmitBatch(struct gpu_zpool_batch * batch)\n{'
    s = r1(s,key,key+'\n\tif (batch && batch->nfinished) gpuDrainFinished(batch);','gpu:finished_drain')
    s = r1(s,'\tzbatch.count = 0;', '\tzbatch.count = zbatch.nfinished = 0;', 'gpu:finished_init')
    s = r1(s,'if (zbatch.count != 0)', 'if (zbatch.count || zbatch.nfinished)', 'gpu:finished_submit')
    start = s.index('\t\tbool wasMapped = (b->map != NULL);',s.index('RedwoodGPUUserClient::freeBuffer('))
    end = s.index('\n\t}\n\tif (b == &detached)',start)
    s = s[:start]+r"""		if (!busy) {
			if (b->memory && !b->surface && !b->map && redwood_gpu_ready() &&
			    gpuZeroPoolStage(batch, b->memory, b->size, b->flags)) b->memory = NULL;
			gpuFinishLater(batch, b->map, b->memory, b->surface);
			b->map = NULL;
		}""" + s[end:]
    start = s.index('\t\tif (left->map != NULL)',s.index('RedwoodGPUUserClient::reap('))
    end = s.index('\t\t*left = fLeft[',start)
    s = s[:start]+r"""		if (left->memory && !left->surface && !left->map && redwood_gpu_ready() &&
		    gpuZeroPoolStage(batch, left->memory, left->size, left->flags)) left->memory = NULL;
		gpuFinishLater(batch, left->map, left->memory, left->surface);
""" + s[end:]
    # Active handles are never reclaimed. The camera service can stay alive
    # indefinitely without making another gemNew call to expire its cache.
    key = 'class RedwoodGPUUserClient : public IOUserClient'
    s = r1(s,key,'extern "C" bool hakios_dada_camera_streaming(void);\n'+key,'gpu:camera_state')
    key = 'bool                    fYields;'
    s = r1(s,key,'bool                    fCamera;\n\t'+key,'gpu:role')
    key = 'fYields = strcmp(name, "backboardd") != 0;'
    s = r1(s,key,key+'\n\t\tfCamera = !strcmp(name, "cameracaptured");','gpu:role_camera')
    key = 'if (flags & GPU_BUFFER_HOST) {'
    where = s.index(key, s.index('RedwoodGPUUserClient::keep('))
    s = s[:where] + 'if (fClosed || (fCamera && !hakios_dada_camera_streaming())) return false;\n\t' + s[where:]
    key = 'static uint64_t jetsamReclaimAll(void);'
    s = r1(s,key,key+'\n\tstatic void trimIdle(void);','gpu:trim_decl')
    key = 'void\nRedwoodGPUUserClient::snapshotMemTotals('
    s = r1(s,key,r"""/* Run on the existing maintenance tick. Never wait behind a submit.
 * Release expired cache entries only, after invalidating translations. */
void
RedwoodGPUUserClient::trimIdle(void)
{
	if (!gGPULock || !IOLockTryLock(gGPULock)) return;
	if (!redwood_gpu_ready()) {
		IOLockUnlock(gGPULock);
		return;
	}
	IOMemoryDescriptor *drop[64];
	unsigned n = 0;
	const bool streaming = hakios_dada_camera_streaming();
	const uint64_t now = mach_absolute_time();
	uint64_t age;
	nanoseconds_to_absolutetime((uint64_t) GPU_KEPT_SECONDS * NSEC_PER_SEC, &age);
	const bool deferred = hakios_dada_gpu_ready();
	for (unsigned i = 0; i < GPU_CLIENTS && n < 64; ++i) {
		RedwoodGPUUserClient *c = gGPUClients[i];
		if (!c || c->fClosed || !c->fKeptBytes) continue;
		for (unsigned j = 0; j < GPU_KEPT && n < 64; ++j) {
			gpu_kept &k = c->fKept[j];
			if (!k.memory) continue;
			if (!(c->fCamera && !streaming) && (now <= k.since || now - k.since <= age)) continue;
			if (deferred) dada_gpu_unmap_deferred(k.address, k.size);
			else redwood_gpu_unmap(k.address, k.size);
			redwood_gpu_address_free(k.address, k.size);
			drop[n++] = k.memory;
			c->fKeptBytes -= k.size;
			k.memory = NULL;
		}
	}
	if (deferred && n) dada_gpu_tlb_flush();
	IOLockUnlock(gGPULock);
	for (unsigned i = 0; i < n; ++i) drop[i]->release();
}

extern "C" void dada_gpu_trim_idle(void);
extern "C" void dada_gpu_trim_idle(void) { RedwoodGPUUserClient::trimIdle(); }

""" + key, 'gpu:trim_idle')
    # Never return pages to the allocator with stale device translations.
    # A full or absent batch can release immediately, so unmap synchronously.
    key = 'if (hakios_dada_gpu_ready()) {\n\t\t\tdada_gpu_unmap_deferred(k->address, k->size);'
    s = r1(s,key,key.replace('if (hakios_dada_gpu_ready())',
        'if (batch && batch->nfinished < GPU_ZPOOL_BATCH_MAX && hakios_dada_gpu_ready())'),
        'gpu:deferred_unmap_needs_storage')
    key = '\t\tk->memory->release();\n\t}\n\tk->memory = NULL;\n\tfKeptBytes -= k->size;'
    assert s.count(key)==2
    s = s.replace(key,key.replace('k->memory->release();','gpuFinishLater(batch, NULL, k->memory, NULL);'))
    # Production failures must not allocate a second 96/192 MiB block just
    # to log the return code. Preserve the failure report and error return.
    a = s.index('\t\t/* dada: why: the same size from the kernel',s.index('RedwoodGPUUserClient::gemNew('))
    b = s.index('\t\tredwood_tl("RedwoodGPU: no memory for a buffer',a)
    assert 'kmem_alloc(kernel_map, &probe' in s[a:b]
    s = s[:a]+s[b:]
    return s


def patch_gpu_cache_v103(s: str) -> str:
    # NX789J v78 shares a live ceiling with the submit path. Keep Dada's
    # cutoff and temperature sources. A task already waiting for the speed
    # lock has to see a new, lower ceiling before sending its bus vote.
    key = 'static bool gpu_apply_effective_speed_ex(uint32_t requested, bool wake_idle_bw);'
    s = r1(s, key, r"""static uint32_t gpu_therm_cap_idx;

static inline uint32_t
gpu_auto_cap_idx(void)
{
	uint32_t top = GPU_SPEEDS > 1u ? GPU_SPEEDS - 1u : 1u;
	uint32_t thermal = __atomic_load_n(&gpu_therm_cap_idx, __ATOMIC_ACQUIRE);
	uint32_t limit = __atomic_load_n(&gpu_max_idx, __ATOMIC_ACQUIRE);
	if (gpu_boot_cap_idx && gpu_boot_cap_idx < top) top = gpu_boot_cap_idx;
	if (thermal && thermal < top) top = thermal;
	return limit && limit < top ? limit : top;
}

bool hakios_dada_gpu_set_thermal_cap(uint32_t cap_idx);
bool
hakios_dada_gpu_set_thermal_cap(uint32_t cap_idx)
{
	uint32_t cap = cap_idx >= 1u && cap_idx < GPU_SPEEDS ? cap_idx : 0u;
	uint32_t old = __atomic_load_n(&gpu_therm_cap_idx, __ATOMIC_ACQUIRE);
	if (cap != old) __atomic_store_n(&gpu_therm_cap_idx, cap, __ATOMIC_RELEASE);
	return cap != old || __atomic_load_n(&gpu_cur_speed, __ATOMIC_ACQUIRE) > gpu_auto_cap_idx();
}

""" + key, 'gpu:live_thermal_cap')
    for indent, var in (('\t\t\t','top_sp'), ('\t\t','top_sp'), ('\t\t','btop')):
        old = (f'{indent}uint32_t {var} = GPU_SPEEDS > 1u ? GPU_SPEEDS - 1u : 1u;\n'
               f'{indent}if (gpu_boot_cap_idx >= 1u && gpu_boot_cap_idx < {var}) {{\n'
               f'{indent}\t{var} = gpu_boot_cap_idx;\n{indent}}}')
        s = r1(s, old, f'{indent}uint32_t {var} = gpu_auto_cap_idx();', 'gpu:cap_' + var)
    for key in ('__ATOMIC_RELAXED), gpu_boot_cap_idx,',
                'gpu_boot_cap_idx, __atomic_load_n(&gpu_lock_idx,',
                'req_sp, gpu_active_floor_cfg, gpu_boot_cap_idx,',
                'gpu_active_floor_cfg, cur_sp, gpu_boot_cap_idx,',
                'gpu_active_hold_ms, gpu_boot_cap_idx, GPU_SPEEDS);'):
        s = r1(s, key, key.replace('gpu_boot_cap_idx', 'gpu_auto_cap_idx()'), 'gpu:cap_wake')
    key = '\tuint32_t cur = __atomic_load_n(&gpu_cur_speed, __ATOMIC_RELAXED);\n\tbool dark_or_idle = gpu_panel_is_dark()'
    s = r1(s, key, '\tmax_i = gpu_auto_cap_idx();\n\tif (eff > max_i) eff = max_i;\n' + key, 'gpu:cap_vote')
    # NX789J active-floor accounting exists only in times_add_rings(). Give
    # single-queue UI work the same duration classifier, without the ring-1
    # launch boost, bypassing governor caps or waking a sleeping engine.
    a = s.index('static const uint32_t under[6]', s.index('\ntimes_add(void)\n{'))
    b = s.index('\n\t\t}',s.index('pid_add(times_pid[slot], ticks);',a))
    s = s[:a] + """time_taken(times[2 * slot + 1] - times[2 * slot], timed, times_pid[slot], 0u, false, 0ull);""" + s[b:]
    # Single queue results can be consumed on the first submit after an idle
    # gap. Use the last submit timestamp so old work cannot renew the hold.
    anchor = '__atomic_store_n(&gpu_last_mid_ns, now_ns, __ATOMIC_RELEASE);'
    s = r1(s,anchor,"""if (!preempt_on) {
			uint64_t submitted = __atomic_load_n(&gpu_last_submit_ns, __ATOMIC_ACQUIRE);
			if (submitted == 0 || submitted > now_ns) return;
			now_ns = submitted;
		}
		""" + anchor,'gpu:single_stamp')
    # Keep the low-level override exclusive to the preempting path. Single
    # queue requests are applied above through the thermal-aware governor.
    s = r1(s,'uint32_t active_floor = gpu_current_active_floor();',
           'uint32_t active_floor = preempt_on ? gpu_current_active_floor() : 0u;', 'gpu:floor_after_caps')
    key = '/* Legacy 9-argument entry preserved'
    s = r1(s,key,r"""uint32_t hakios_dada_gpu_scroll_floor(uint64_t now_ns, uint64_t motion_ns, int32_t temp_dc);
uint32_t
hakios_dada_gpu_scroll_floor(uint64_t now_ns, uint64_t motion_ns, int32_t temp_dc)
{
	if (preempt_on || motion_ns == 0 || motion_ns > now_ns ||
	    now_ns - motion_ns >= 400000000ull ||
	    __atomic_load_n(&gpu_idle_bw, __ATOMIC_ACQUIRE) ||
	    __atomic_load_n(&gpu_slumbering, __ATOMIC_ACQUIRE)) {
		return 0u;
	}
	uint64_t mid = __atomic_load_n(&gpu_last_mid_ns, __ATOMIC_ACQUIRE);
	uint64_t heavy = __atomic_load_n(&gpu_last_heavy_ns, __ATOMIC_ACQUIRE);
	/* Keep only the mid/heavy tiers, even on a very long single submit. */
	return dada_gpu_active_floor_index_hot(gpu_active_floor_cfg, false, temp_dc,
	    (int32_t)gpu_active_hot_dc, now_ns, mid, heavy, gpu_active_hold_ms,
	    gpu_boot_cap_idx, GPU_SPEEDS);
}

""" +key,'gpu:single_floor')
    """V103u (dada-v78): 4x-unrolled 256-byte dc civac batches with explicit memory clobber in hakios_dada_gpu.c."""
    s = r1(
        s,
        'to_memory(vm_offset_t start, vm_size_t size)\n'
        '{\n'
        '\tfor (vm_offset_t line = start & ~(vm_offset_t)63; line < start + size; line += 64) {\n'
        '\t\t__asm__ volatile ("dc civac, %0" : : "r" (line));\n'
        '\t}\n'
        '\t__asm__ volatile ("dsb sy");\n'
        '}',
        'to_memory(vm_offset_t start, vm_size_t size)\n'
        '{\n'
        '\tvm_offset_t line = start & ~(vm_offset_t)63;\n'
        '\tconst vm_offset_t end = start + size;\n'
        '\tif (size >= 256 && line < end) {\n'
        '\t\tdo {\n'
        '\t\t\t__asm__ volatile ("dc civac, %0\\n\\tdc civac, %1\\n\\tdc civac, %2\\n\\tdc civac, %3"\n'
        '\t\t\t    : : "r" (line), "r" (line + 64), "r" (line + 128), "r" (line + 192) : "memory");\n'
        '\t\t\tline += 256;\n'
        '\t\t} while (end - line >= 256);\n'
        '\t}\n'
        '\tfor (; line < end; line += 64) {\n'
        '\t\t__asm__ volatile ("dc civac, %0" : : "r" (line) : "memory");\n'
        '\t}\n'
        '\t__asm__ volatile ("dsb sy" ::: "memory");\n'
        '}',
        'gpu_cache:v103u_to_memory_unroll',
    )
    s = r1(
        s,
        'to_memory_range(vm_offset_t start, vm_size_t size)\n'
        '{\n'
        '\tif (size == 0) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tfor (vm_offset_t line = start & ~(vm_offset_t)63; line < start + size; line += 64) {\n'
        '\t\t__asm__ volatile ("dc civac, %0" : : "r" (line));\n'
        '\t}\n'
        '}',
        'to_memory_range(vm_offset_t start, vm_size_t size)\n'
        '{\n'
        '\tif (size == 0) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tvm_offset_t line = start & ~(vm_offset_t)63;\n'
        '\tconst vm_offset_t end = start + size;\n'
        '\tif (size >= 256 && line < end) {\n'
        '\t\tdo {\n'
        '\t\t\t__asm__ volatile ("dc civac, %0\\n\\tdc civac, %1\\n\\tdc civac, %2\\n\\tdc civac, %3"\n'
        '\t\t\t    : : "r" (line), "r" (line + 64), "r" (line + 128), "r" (line + 192) : "memory");\n'
        '\t\t\tline += 256;\n'
        '\t\t} while (end - line >= 256);\n'
        '\t}\n'
        '\tfor (; line < end; line += 64) {\n'
        '\t\t__asm__ volatile ("dc civac, %0" : : "r" (line) : "memory");\n'
        '\t}\n'
        '}',
        'gpu_cache:v103u_to_memory_range_unroll',
    )
    s = r1(s, 'static TUNABLE(uint32_t, gpu_preempt_arg, "dadagpu_preempt", 1);',
           'static TUNABLE(uint32_t, gpu_preempt_arg, "dadagpu_preempt", 0);', 'gpu:v102_queue')
    return s


def patch_miniiosurface_h_v103(s: str) -> str:
    """Export non-blocking MiniIOSurfaceDrainKept(tryLock) for Wave-67 Jetsam/GPU reclaim."""
    s = r1(s, 'MiniIOSurfaceDrawn(MiniIOSurface * surface, uint64_t milliseconds);',
           'MiniIOSurfaceDrawn(MiniIOSurface * surface, uint64_t milliseconds, uint32_t &observed);',
           'surface:completed_draw')
    s = r1(s, 'return kpixels + info.offset;',
           'return kpixels && info.offset < info.allocSize ? kpixels + info.offset : NULL;',
           'surface:base_before_offset')
    return r1(
        s,
        'void            MiniIOSurfaceClearKept(void);',
        'void            MiniIOSurfaceClearKept(void);\n'
        'uint64_t        MiniIOSurfaceDrainKept(bool tryLock);',
        'miniiosurface_h:drain_kept_decl',
    )


def patch_miniiosurface_cpp_v103(s: str) -> str:
    """Port RedMagic bounded kept pool (112/32 MiB anti-thrash + clear timer dedup) & non-blocking MiniIOSurfaceDrainKept."""
    # 1. Bounded bright/dark kept budgets + timer dedup flags + minisurf_kept_pick_slot() helper (FP_ARITH=0)
    s = r1(
        s,
        '#define SURFACE_KEPT            8               /* v36 (nx789j wave22): 8-slot pool avoids swapchain/overlay thrash */',
        '#define SURFACE_KEPT            8               /* v36 (nx789j wave22): 8-slot pool avoids swapchain/overlay thrash */\n'
        '#define SURFACE_KEPT_BRIGHT_MAX (112u << 20)    /* V103t (nx789j): 120 Hz swapchain + camera NV12 coexist */\n'
        '#define SURFACE_KEPT_DARK_MAX   (32u << 20)     /* V103t (nx789j): cap dark standby wired footprint */',
        'miniiosurface_cpp:kept_budget_defs',
    )
    s = r1(
        s,
        'static thread_call_t    gSurfaceClearing;',
        'static thread_call_t    gSurfaceClearing;\n'
        'static bool             gSurfaceClearArmed;\n'
        'static bool             gSurfaceClearArmedDark;',
        'miniiosurface_cpp:clear_armed_flags',
    )
    s = r1(
        s,
        'extern "C" bool hakios_dada_panel_is_off(void) __attribute__((weak));',
        '/* Pure-integer 8-slot kept-surface placement & anti-thrash victim selector (nx789j, FP_ARITH=0). */\n'
        'static inline int\n'
        'minisurf_kept_pick_slot(const uint64_t * slot_bytes, const uint64_t * slot_since, const bool * slot_busy,\n'
        '    uint32_t slot_count, uint64_t incoming_bytes, uint64_t budget_bytes, bool * out_evict)\n'
        '{\n'
        '\tif (out_evict != NULL) *out_evict = false;\n'
        '\tif (slot_bytes == NULL || slot_since == NULL || slot_busy == NULL || slot_count == 0u ||\n'
        '\t    incoming_bytes == 0ull || incoming_bytes > budget_bytes) {\n'
        '\t\treturn -1;\n'
        '\t}\n'
        '\tuint64_t total = 0;\n'
        '\tint empty = -1, oldest_same = -1, oldest_any = -1;\n'
        '\tuint32_t same_count = 0;\n'
        '\tfor (uint32_t i = 0; i < slot_count; i++) {\n'
        '\t\tif (slot_bytes[i] == 0ull) {\n'
        '\t\t\tif (empty < 0) empty = (int) i;\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\ttotal += slot_bytes[i];\n'
        '\t\tif (slot_bytes[i] == incoming_bytes) same_count++;\n'
        '\t\tif (!slot_busy[i]) {\n'
        '\t\t\tif (slot_bytes[i] == incoming_bytes && (oldest_same < 0 || slot_since[i] < slot_since[oldest_same])) {\n'
        '\t\t\t\toldest_same = (int) i;\n'
        '\t\t\t}\n'
        '\t\t\tif (oldest_any < 0 || slot_since[i] < slot_since[oldest_any]) {\n'
        '\t\t\t\toldest_any = (int) i;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n'
        '\tif (empty >= 0 && total + incoming_bytes <= budget_bytes && same_count < 4u) {\n'
        '\t\treturn empty;\n'
        '\t}\n'
        '\tif (oldest_same >= 0 && (same_count >= 3u || total + incoming_bytes > budget_bytes)) {\n'
        '\t\tif (out_evict != NULL) *out_evict = true;\n'
        '\t\treturn oldest_same;\n'
        '\t}\n'
        '\tif (oldest_any >= 0) {\n'
        '\t\tif (out_evict != NULL) *out_evict = true;\n'
        '\t\treturn oldest_any;\n'
        '\t}\n'
        '\treturn -1;\n'
        '}\n\n'
        'extern "C" bool hakios_dada_panel_is_off(void) __attribute__((weak));',
        'miniiosurface_cpp:pick_slot_helper',
    )
    s = r1(
        s,
        '\tIOLockLock(gSurfaceKeptLock);\n'
        '\tfor (unsigned i = 0; i < SURFACE_KEPT; i++) {\n'
        '\t\tIOBufferMemoryDescriptor * memory = gSurfaceKept[i].memory;',
        '\tIOLockLock(gSurfaceKeptLock);\n'
        '\tgSurfaceClearArmed = false;\n'
        '\tgSurfaceClearArmedDark = false;\n'
        '\tfor (unsigned i = 0; i < SURFACE_KEPT; i++) {\n'
        '\t\tIOBufferMemoryDescriptor * memory = gSurfaceKept[i].memory;',
        'miniiosurface_cpp:clear_kept_disarm',
    )
    old = (
        'static uint32_t\n'
        'surfaceMemoryDrainKept(void)\n'
        '{\n'
        '\tIOBufferMemoryDescriptor * drained[SURFACE_KEPT];\n'
        '\tuint32_t count = 0;\n'
        '\tuint64_t bytes = 0;\n\n'
        '\tif (gSurfaceKeptLock == NULL) {\n'
        '\t\treturn 0;\n'
        '\t}\n'
        '\tIOLockLock(gSurfaceKeptLock);\n'
        '\tfor (unsigned i = 0; i < SURFACE_KEPT; i++) {\n'
        '\t\tif (gSurfaceKept[i].memory != NULL && !gSurfaceKept[i].busy) {\n'
        '\t\t\tdrained[count++] = gSurfaceKept[i].memory;\n'
        '\t\t\tgSurfaceKept[i].memory = NULL;\n'
        '\t\t\tgSurfaceKept[i].clear = false;\n'
        '\t\t}\n'
        '\t}\n'
        '\tIOLockUnlock(gSurfaceKeptLock);\n'
        '\tfor (uint32_t i = 0; i < count; i++) {\n'
        '\t\tbytes += drained[i]->getCapacity();\n'
        '\t\tdrained[i]->release();\n'
        '\t}\n'
        '\tif (count > 0) {\n'
        '\t\tuint32_t events = __atomic_add_fetch(&gSurfaceDrainEvents, 1, __ATOMIC_RELAXED);\n'
        '\t\tif ((events & (events - 1)) == 0) {\n'
        '\t\t\tIOLog("MiniIOSurface: drained %u kept buffers (%llu KB) on alloc retry (%u events)\\n",\n'
        '\t\t\t    count, bytes >> 10, events);\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn count;\n'
        '}'
    )
    new = (
        'static uint64_t\n'
        'surfaceMemoryDrainKeptEx(bool tryLock, uint32_t * count_out)\n'
        '{\n'
        '\tIOBufferMemoryDescriptor * drained[SURFACE_KEPT];\n'
        '\tuint32_t count = 0;\n'
        '\tuint64_t bytes = 0;\n\n'
        '\tif (gSurfaceKeptLock == NULL) {\n'
        '\t\tif (count_out != NULL) *count_out = 0;\n'
        '\t\treturn 0;\n'
        '\t}\n'
        '\tif (tryLock) {\n'
        '\t\tif (!IOLockTryLock(gSurfaceKeptLock)) {\n'
        '\t\t\tif (count_out != NULL) *count_out = 0;\n'
        '\t\t\treturn 0;\n'
        '\t\t}\n'
        '\t} else {\n'
        '\t\tIOLockLock(gSurfaceKeptLock);\n'
        '\t}\n'
        '\tfor (unsigned i = 0; i < SURFACE_KEPT; i++) {\n'
        '\t\tif (gSurfaceKept[i].memory != NULL && !gSurfaceKept[i].busy) {\n'
        '\t\t\tdrained[count++] = gSurfaceKept[i].memory;\n'
        '\t\t\tgSurfaceKept[i].memory = NULL;\n'
        '\t\t\tgSurfaceKept[i].clear = false;\n'
        '\t\t\tgSurfaceKept[i].since = 0;\n'
        '\t\t}\n'
        '\t}\n'
        '\tgSurfaceClearArmed = false;\n'
        '\tgSurfaceClearArmedDark = false;\n'
        '\tIOLockUnlock(gSurfaceKeptLock);\n'
        '\tfor (uint32_t i = 0; i < count; i++) {\n'
        '\t\tbytes += drained[i]->getCapacity();\n'
        '\t\tdrained[i]->release();\n'
        '\t}\n'
        '\tif (count_out != NULL) {\n'
        '\t\t*count_out = count;\n'
        '\t}\n'
        '\tif (count > 0) {\n'
        '\t\tuint32_t events = __atomic_add_fetch(&gSurfaceDrainEvents, 1, __ATOMIC_RELAXED);\n'
        '\t\tif ((events & (events - 1)) == 0) {\n'
        '\t\t\tIOLog("MiniIOSurface: drained %u kept buffers (%llu KB) on alloc retry (%u events)\\n",\n'
        '\t\t\t    count, bytes >> 10, events);\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn bytes;\n'
        '}\n\n'
        'static uint32_t\n'
        'surfaceMemoryDrainKept(void)\n'
        '{\n'
        '\tuint32_t count = 0;\n'
        '\t(void)surfaceMemoryDrainKeptEx(false, &count);\n'
        '\treturn count;\n'
        '}\n\n'
        'uint64_t\n'
        'MiniIOSurfaceDrainKept(bool tryLock)\n'
        '{\n'
        '\treturn surfaceMemoryDrainKeptEx(tryLock, NULL);\n'
        '}'
    )
    s = r1(s, old, new, 'miniiosurface_cpp:drain_kept_impl')
    # 2. Replace surfaceMemoryBack with RedMagic bounded bright/dark byte budget + timer dedup
    old_back = (
        'static void\n'
        'surfaceMemoryBack(IOBufferMemoryDescriptor * memory)\n'
        '{\n'
        '\tIOBufferMemoryDescriptor * evicted = NULL;\n\n'
        '\tif (memory->getCapacity() >= SURFACE_KEEP_FROM && memory->getRetainCount() != 1) {\n'
        '\t\tOSIncrementAtomic(&gSurfacesNotKept[0]);\n'
        '\t}\n'
        '\tif (memory->getCapacity() >= SURFACE_KEEP_FROM && memory->getRetainCount() == 1 && gSurfaceKeptLock != NULL) {\n'
        '\t\tint oldest = -1;\n\n'
        '\t\tIOLockLock(gSurfaceKeptLock);\n'
        '\t\tfor (unsigned i = 0; i < SURFACE_KEPT && memory != NULL; i++) {\n'
        '\t\t\tif (gSurfaceKept[i].memory == NULL) {\n'
        '\t\t\t\tgSurfaceKept[i].memory = memory;\n'
        '\t\t\t\tgSurfaceKept[i].clear = gSurfaceKept[i].busy = false;\n'
        '\t\t\t\tgSurfaceKept[i].since = mach_absolute_time();\n'
        '\t\t\t\tmemory = NULL;\n'
        '\t\t\t} else if (!gSurfaceKept[i].busy && (oldest < 0 || gSurfaceKept[i].since < gSurfaceKept[oldest].since)) {\n'
        '\t\t\t\toldest = (int) i;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (memory != NULL && oldest >= 0) {\n'
        '\t\t\tevicted = gSurfaceKept[oldest].memory;\n'
        '\t\t\tgSurfaceKept[oldest].memory = memory;\n'
        '\t\t\tgSurfaceKept[oldest].clear = gSurfaceKept[oldest].busy = false;\n'
        '\t\t\tgSurfaceKept[oldest].since = mach_absolute_time();\n'
        '\t\t\tmemory = NULL;\n'
        '\t\t\tgSurfacesNotKept[1]++;\n'
        '\t\t}\n'
        '\t\tIOLockUnlock(gSurfaceKeptLock);\n'
        '\t\tif (evicted != NULL) {\n'
        '\t\t\tevicted->release();\n'
        '\t\t}\n'
        '\t\tif (memory == NULL) {\n'
        '\t\t\tif (gSurfaceClear) {\n'
        '\t\t\t\tAbsoluteTime deadline;\n\n'
        '\t\t\t\tbool panelDark = hakios_dada_panel_is_off != NULL && hakios_dada_panel_is_off();\n'
        '\t\t\t\tuint32_t delayMs = SURFACE_CLEAR_MS;\n'
        '\t\t\t\tuint32_t leewayMs = 0u;\n\n'
        '\t\t\t\tminisurf_clear_schedule_w22(panelDark, gSurfaceClearMs, SURFACE_CLEAR_MS, &delayMs, &leewayMs);\n'
        '\t\t\t\tclock_interval_to_deadline(delayMs, kMillisecondScale, &deadline);\n'
        '\t\t\t\tif (leewayMs != 0u) {\n'
        '\t\t\t\t\tuint64_t leewayAbs = 0;\n'
        '\t\t\t\t\tnanoseconds_to_absolutetime((uint64_t) leewayMs * NSEC_PER_MSEC, &leewayAbs);\n'
        '\t\t\t\t\tthread_call_enter_delayed_with_leeway(gSurfaceClearing, NULL, deadline, leewayAbs,\n'
        '\t\t\t\t\t    THREAD_CALL_DELAY_SYS_BACKGROUND | THREAD_CALL_DELAY_LEEWAY);\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\tthread_call_enter_delayed(gSurfaceClearing, deadline);\n'
        '\t\t\t\t}\n\n'
        '\t\t\t}\n'
        '\t\t\treturn;\n'
        '\t\t}\n'
        '\t}\n'
        '\tmemory->release();\n'
        '}'
    )
    new_back = (
        'static void\n'
        'surfaceMemoryBack(IOBufferMemoryDescriptor * memory)\n'
        '{\n'
        '\tIOBufferMemoryDescriptor * evicted[SURFACE_KEPT];\n'
        '\tuint32_t evCount = 0;\n'
        '\tvm_size_t cap = memory->getCapacity();\n\n'
        '\tif (cap >= SURFACE_KEEP_FROM && memory->getRetainCount() != 1) {\n'
        '\t\tOSIncrementAtomic(&gSurfacesNotKept[0]);\n'
        '\t}\n'
        '\tif (cap >= SURFACE_KEEP_FROM && memory->getRetainCount() == 1 && gSurfaceKeptLock != NULL) {\n'
        '\t\tbool panelDark = (hakios_dada_panel_is_off != NULL && hakios_dada_panel_is_off());\n'
        '\t\tuint64_t budget = panelDark ? SURFACE_KEPT_DARK_MAX : SURFACE_KEPT_BRIGHT_MAX;\n'
        '\t\tbool needSchedule = false;\n\n'
        '\t\tIOLockLock(gSurfaceKeptLock);\n'
        '\t\tuint64_t slotBytes[SURFACE_KEPT], slotSince[SURFACE_KEPT];\n'
        '\t\tbool slotBusy[SURFACE_KEPT];\n'
        '\t\tfor (unsigned i = 0; i < SURFACE_KEPT; i++) {\n'
        '\t\t\tslotBytes[i] = gSurfaceKept[i].memory != NULL ? (uint64_t) gSurfaceKept[i].memory->getCapacity() : 0ull;\n'
        '\t\t\tslotSince[i] = gSurfaceKept[i].since;\n'
        '\t\t\tslotBusy[i] = gSurfaceKept[i].busy;\n'
        '\t\t}\n'
        '\t\tint slot = minisurf_kept_pick_slot(slotBytes, slotSince, slotBusy, SURFACE_KEPT, (uint64_t) cap, budget, NULL);\n'
        '\t\tif (slot >= 0) {\n'
        '\t\t\tif (gSurfaceKept[slot].memory != NULL) {\n'
        '\t\t\t\tevicted[evCount++] = gSurfaceKept[slot].memory;\n'
        '\t\t\t\tgSurfacesNotKept[1]++;\n'
        '\t\t\t}\n'
        '\t\t\tgSurfaceKept[slot].memory = memory;\n'
        '\t\t\tgSurfaceKept[slot].clear = gSurfaceKept[slot].busy = false;\n'
        '\t\t\tgSurfaceKept[slot].since = mach_absolute_time();\n'
        '\t\t\tmemory = NULL;\n'
        '\t\t}\n'
        '\t\tfor (;;) {\n'
        '\t\t\tuint64_t tot = 0;\n'
        '\t\t\tint victim = -1;\n'
        '\t\t\tfor (unsigned i = 0; i < SURFACE_KEPT; i++) {\n'
        '\t\t\t\tif (gSurfaceKept[i].memory == NULL) continue;\n'
        '\t\t\t\ttot += gSurfaceKept[i].memory->getCapacity();\n'
        '\t\t\t\tif (!gSurfaceKept[i].busy && (int) i != slot &&\n'
        '\t\t\t\t    (victim < 0 || gSurfaceKept[i].since < gSurfaceKept[victim].since)) {\n'
        '\t\t\t\t\tvictim = (int) i;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tif (tot <= budget || victim < 0 || evCount >= SURFACE_KEPT) break;\n'
        '\t\t\tevicted[evCount++] = gSurfaceKept[victim].memory;\n'
        '\t\t\tgSurfaceKept[victim].memory = NULL;\n'
        '\t\t\tgSurfaceKept[victim].clear = gSurfaceKept[victim].busy = false;\n'
        '\t\t\tgSurfaceKept[victim].since = 0;\n'
        '\t\t}\n'
        '\t\tif (memory == NULL && gSurfaceClear) {\n'
        '\t\t\tif (!gSurfaceClearArmed || (gSurfaceClearArmedDark && !panelDark)) {\n'
        '\t\t\t\tgSurfaceClearArmed = true;\n'
        '\t\t\t\tgSurfaceClearArmedDark = panelDark;\n'
        '\t\t\t\tneedSchedule = true;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tIOLockUnlock(gSurfaceKeptLock);\n'
        '\t\tfor (uint32_t e = 0; e < evCount; e++) {\n'
        '\t\t\tevicted[e]->release();\n'
        '\t\t}\n'
        '\t\tif (memory == NULL) {\n'
        '\t\t\tif (needSchedule) {\n'
        '\t\t\t\tAbsoluteTime deadline;\n'
        '\t\t\t\tuint32_t delayMs = SURFACE_CLEAR_MS;\n'
        '\t\t\t\tuint32_t leewayMs = 0u;\n\n'
        '\t\t\t\tminisurf_clear_schedule_w22(panelDark, gSurfaceClearMs, SURFACE_CLEAR_MS, &delayMs, &leewayMs);\n'
        '\t\t\t\tclock_interval_to_deadline(delayMs, kMillisecondScale, &deadline);\n'
        '\t\t\t\tif (leewayMs != 0u) {\n'
        '\t\t\t\t\tuint64_t leewayAbs = 0;\n'
        '\t\t\t\t\tnanoseconds_to_absolutetime((uint64_t) leewayMs * NSEC_PER_MSEC, &leewayAbs);\n'
        '\t\t\t\t\tthread_call_enter_delayed_with_leeway(gSurfaceClearing, NULL, deadline, leewayAbs,\n'
        '\t\t\t\t\t    THREAD_CALL_DELAY_SYS_BACKGROUND | THREAD_CALL_DELAY_LEEWAY);\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\tthread_call_enter_delayed(gSurfaceClearing, deadline);\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\treturn;\n'
        '\t\t}\n'
        '\t}\n'
        '\tmemory->release();\n'
        '}'
    )
    s = r1(s, old_back, new_back, 'miniiosurface_cpp:bounded_kept_back')
    # Reuse the link only after a queued surface is detached from the table.
    a = s.index('static void\nsurfaceUnholdDeferred(')
    b = s.index('/* Forward declarations for K90 zero-use',a)
    s = s[:a] + """static bool
surfaceDetachLast(MiniIOSurface * s)
{
	if (--s->holders != 0) return false;
	gSurfaceTable[s->sid] = NULL;
	gSurfaceCount--;
	gSurfaceBytes -= s->info.allocSize;
	return true;
}

static void
surfaceUnholdDeferred(MiniIOSurface * s, MiniIOSurface ** deadList, unsigned * deadCount, unsigned deadCap)
{
	while (s != NULL && surfaceDetachLast(s)) {
		MiniIOSurface * parent = s->useParent;
		if (*deadCount < deadCap) {
			deadList[(*deadCount)++] = s;
		} else {
			s->release();
		}
		s = parent;
	}
}

""" + s[b:]
    s = r1(s, """\tIOLockLock(gSurfaceLock);
	while (gZeroHead != NULL) {
		MiniIOSurface * s = gZeroHead;
		gZeroHead = s->nextZero;
		s->nextZero = NULL;
		surfaceUnhold(s);
	}
	gZeroTail = NULL;
	gSendingZeroUses = false;
	IOLockWakeup(gSurfaceLock, &gSendingZeroUses, false);""", """\tMiniIOSurface * dead = NULL;
	MiniIOSurface ** tail = &dead;
	IOLockLock(gSurfaceLock);
	while (gZeroHead != NULL) {
		MiniIOSurface * s = gZeroHead;
		gZeroHead = s->nextZero;
		s->nextZero = NULL;
		/* Pending notifications own a hold. Only unlinked objects can
		 * reuse nextZero here. Keep child-before-parent release order. */
		while (s != NULL && surfaceDetachLast(s)) {
			*tail = s;
			tail = &s->nextZero;
			s = s->useParent;
		}
	}
	gZeroTail = NULL;
	gSendingZeroUses = false;
	IOLockWakeup(gSurfaceLock, &gSendingZeroUses, false);
	if (dead != NULL) {
		*tail = NULL;
		IOLockUnlock(gSurfaceLock);
		while (dead != NULL) {
			MiniIOSurface * s = dead;
			dead = s->nextZero;
			s->nextZero = NULL;
			s->release();
		}
		lockSurfaceRefs();
	}""", 'surf:release_after_notify')
    # Direct-mapped hints only, no cached pointers or extra lifetime holds.
    key = 'uint32_t                        fRefCapacity;'
    s = r1(s,key,key+'\n\tuint16_t                        fSurfaceHint[128];', 'surf:hint_slots')
    key = '\tfTask = owningTask;'
    s = r1(s,key,key+'\n\tbzero(fSurfaceHint, sizeof(fSurfaceHint));', 'surf:hint_init')
    key = 'IOSurfaceRootUserClient::findRef(uint32_t sid, bool detached)\n{'
    s = r1(s,key,key+"""
	/* Entries can be moved or detached. Never trust a cached slot alone. */
	if (!detached) {
		uint32_t i = (uint32_t)fSurfaceHint[sid & 127u] - 1u;
		if (i < fRefCount && !fRefs[i].detached && fRefs[i].surface->sid == sid) {
			return &fRefs[i];
		}
	}""", 'surf:hint_lookup')
    key = '\t*ref = fRefs[--fRefCount];'
    s = r1(s,key,key+"""
	if (ref < fRefs + fRefCount && !ref->detached) {
		uint32_t slot = (uint32_t)(ref - fRefs) + 1;
		if (slot <= UINT16_MAX) fSurfaceHint[ref->surface->sid & 127u] = (uint16_t)slot;
	}""", 'surf:hint_move')
    # W22 S1/S2, adapted to Dada's notification freeze and parent holds.
    s = r1(s, 'struct minisurf_client_ref * addRef(MiniIOSurface * surface);',
           'struct minisurf_client_ref * attachRefLocked(MiniIOSurface *, IOMemoryMap *, IOMemoryMap *);\n'
           '\tIOReturn mapAndReturn(MiniIOSurface *, bool, IOExternalMethodArguments *);', 'surf:declare')
    s = r1(s, '\tvoid dropRef(struct minisurf_client_ref * ref);\n', '', 'surf:no_inline_drop')
    start = s.index('struct minisurf_client_ref *\nIOSurfaceRootUserClient::addRef(')
    end = s.index('void\nIOSurfaceRootUserClient::dropRefDeferred(', start)
    s = s[:start] + Path(__file__).with_name('surface_refs.inc').read_text(encoding='utf8') + '\n' + s[end:]
    start = s.index('void\nIOSurfaceRootUserClient::dropRef(')
    end = s.index('\n}',start)+2
    s = s[:start] + s[end:]
    s = r1(s, """\twhile (fRefCount != 0) {
		dropRef(&fRefs[fRefCount - 1]);
	}
	deliverZeroUses();
	IOLockUnlock(gSurfaceLock);""", """\t/* Once closing, no caller can attach a new reference. */
	for (;;) {
		IOMemoryMap * maps[16], * pixels[16];
		MiniIOSurface * dead[32];
		unsigned nDead = 0, n = 0;
		while (fRefCount != 0 && n < 16) {
			dropRefDeferred(&fRefs[fRefCount - 1], &maps[n], &pixels[n], dead, &nDead, 32);
			n++;
		}
		bool more = fRefCount != 0;
		deliverZeroUses();
		IOLockUnlock(gSurfaceLock);
		for (unsigned i = 0; i < n; i++) {
			OSSafeReleaseNULL(maps[i]);
			OSSafeReleaseNULL(pixels[i]);
		}
		for (unsigned i = 0; i < nDead; i++) {
			dead[i]->release();
		}
		if (!more) break;
		lockSurfaceRefs();
	}""", 'surf:drain')
    a = s.index('IOSurfaceRootUserClient::methodCreate(IOExternalMethodArguments * args)')
    b = s.index('IOSurfaceRootUserClient::methodLookup(IOExternalMethodArguments * args)',a)
    create = s[a:b]
    start = create.index('\tlockSurfaceRefs();\n\tref = addRef(s);')
    end = create.index('\tmapped_at = mach_absolute_time() - mapped_at;',start)
    create = create[:start] + """\tuint32_t allocSize = s->info.allocSize;
	ret = mapAndReturn(s, false, args); /* consumes the creator's hold */
""" + create[end:]
    create = r1(create, '\tstruct minisurf_client_ref * ref;\n', '', 'surf:create_decl')
    create = r1(create, 'if (s->info.allocSize >= SURFACE_KEEP_FROM)', 'if (allocSize >= SURFACE_KEEP_FROM)', 'surf:create_lifetime')
    s = s[:a] + create + s[b:]
    s = r1(s, """\t\tref = addRef(gSurfaceTable[sid]);
		if (ref == NULL) {
			ret = kIOReturnNoMemory;
		}""", """\t\tMiniIOSurface * s = gSurfaceTable[sid];
		surfaceHold(s);
		IOLockUnlock(gSurfaceLock);
		return mapAndReturn(s, false, args);""", 'surf:lookup')
    s = r1(s, '\tbool known;\n\n\tif (args->scalarInputCount < 1)', '\n\tif (args->scalarInputCount < 1)', 'surf:known_decl')
    s = r1(s, """\tknown = ref != NULL;
	if (ref == NULL) {
		ref = addRef(right->surface);
	}
	ret = ref ? returnSurface(ref, known, args) : kIOReturnNoMemory;
	IOLockUnlock(gSurfaceLock);""", """\tif (ref != NULL) {
		ret = returnSurface(ref, true, args);
		IOLockUnlock(gSurfaceLock);
	} else {
		surfaceHold(right->surface);
		IOLockUnlock(gSurfaceLock);
		ret = mapAndReturn(right->surface, true, args);
	}""", 'surf:port')
    s = r1(s, 'for (uint32_t at = 0; pixels != NULL && at < size; at += 64)',
           'for (uint64_t at = 0; pixels != NULL && at + 4 <= size; at += 64)', 'surf:trace_tail')
    return s


def patch_kern_memorystatus_w67_v103(s: str) -> str:
    """Wire Wave-67/68 pre-kill GPU/IOSurface cache reclaim, 750ms post-FG-kill settle, proc_memstat_skip no-op, and hiwat diag."""
    s = r1(
        s,
        'static void\n'
        'memstat_purge_caches(jetsam_state_t state)',
        'extern uint64_t redwood_gpu_jetsam_reclaim(void) __attribute__((weak));\n'
        'extern void redwood_tl(const char *fmt, ...) __attribute__((weak));\n\n'
        'static void\n'
        'memstat_purge_caches(jetsam_state_t state)',
        'memstat_w67:reclaim_extern',
    )
    s = r1(
        s,
        '\t/* TODO: estimate wired memory recovered from zone_gc */\n'
        '\tmemorystatus_log("memorystatus: trimming kernel zone allocator\\n");\n'
        '\tzone_gc_trim();',
        '\tif (redwood_gpu_jetsam_reclaim != NULL) {\n'
        '\t\tuint64_t gpu_reclaimed = redwood_gpu_jetsam_reclaim();\n'
        '\t\tif (gpu_reclaimed != 0) {\n'
        '\t\t\tmemorystatus_log("memorystatus: recovered %llu MB from RedwoodGPU/MiniIOSurface caches\\n",\n'
        '\t\t\t    (unsigned long long)(gpu_reclaimed >> 20));\n'
        '\t\t\tif (redwood_tl != NULL) {\n'
        '\t\t\t\tredwood_tl("memorystatus: recovered %llu MB from RedwoodGPU/MiniIOSurface caches\\n",\n'
        '\t\t\t\t    (unsigned long long)(gpu_reclaimed >> 20));\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n\n'
        '\t/* TODO: estimate wired memory recovered from zone_gc */\n'
        '\tmemorystatus_log("memorystatus: trimming kernel zone allocator\\n");\n'
        '\tzone_gc_trim();',
        'memstat_w67:purge_caches_gpu',
    )
    s = r1(
        s,
        '\t\tif (priority >= JETSAM_PRIORITY_BACKGROUND && !state->bg_approached) {\n'
        '\t\t\tstate->bg_approached = true;\n'
        '\t\t\tmemorystatus_broadcast_jetsam_pressure(kVMPressureBackgroundJetsam);\n'
        '\t\t}\n'
        '\t}\n'
        '\tos_reason_free(jetsam_reason);',
        '\t\tif (priority >= JETSAM_PRIORITY_BACKGROUND && !state->bg_approached) {\n'
        '\t\t\tstate->bg_approached = true;\n'
        '\t\t\tmemorystatus_broadcast_jetsam_pressure(kVMPressureBackgroundJetsam);\n'
        '\t\t}\n'
        '\t\t/* Wave-67/68 anti-cascade guard: settle up to 750ms after Band 100..139 kills before Band 140..170. */\n'
        '\t\tif (priority >= JETSAM_PRIORITY_FOREGROUND && priority < 140) {\n'
        '\t\t\tfor (int settle = 0; settle < 30; settle++) {\n'
        '\t\t\t\tstruct memorystatus_system_health_s settle_health;\n'
        '\t\t\t\tif (memstat_check_system_health(&settle_health)) {\n'
        '\t\t\t\t\tbreak;\n'
        '\t\t\t\t}\n'
        '\t\t\t\tdelay_for_interval(25, NSEC_PER_MSEC);\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n'
        '\tos_reason_free(jetsam_reason);',
        'memstat_w67:fg_settle_poll',
    )
    # V103s (RedMagic Wave-68): pre-kill GPU/MiniIOSurface cache reclaim BEFORE idle/hiwat/top/aggressive kills!
    s = r1(
        s,
        '\twhile (true) {\n'
        '\t\tbool killed;\n'
        '\t\tstate->memory_reclaimed = 0;\n'
        '\t\tuint32_t cause = 0;\n\n'
        '\t\tmemorystatus_action_t action = memorystatus_pick_action(state, &cause,\n'
        '\t\t    highwater_remaining, suspended_swappable_apps_remaining, swappable_apps_remaining,\n'
        '\t\t    &state->jld_idle_kills);\n'
        '\t\tif (action == MEMORYSTATUS_KILL_NONE) {\n'
        '\t\t\tbreak;\n'
        '\t\t}',
        '\tbool gpu_reclaimed_this_pass = false;\n'
        '\twhile (true) {\n'
        '\t\tbool killed;\n'
        '\t\tstate->memory_reclaimed = 0;\n'
        '\t\tuint32_t cause = 0;\n\n'
        '\t\tmemorystatus_action_t action = memorystatus_pick_action(state, &cause,\n'
        '\t\t    highwater_remaining, suspended_swappable_apps_remaining, swappable_apps_remaining,\n'
        '\t\t    &state->jld_idle_kills);\n'
        '\t\tif (action == MEMORYSTATUS_KILL_NONE) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\t/* V103s (Wave-68): drain idle RedwoodGPU zpool / fKept / MiniIOSurface caches ONCE per pass\n'
        '\t\t * BEFORE killing idle, highwater, background, or foreground victims, then re-check health. */\n'
        '\t\tif (!gpu_reclaimed_this_pass && redwood_gpu_jetsam_reclaim != NULL &&\n'
        '\t\t    (action == MEMORYSTATUS_KILL_HIWATER || action == MEMORYSTATUS_KILL_TOP_PROCESS ||\n'
        '\t\t    action == MEMORYSTATUS_KILL_AGGRESSIVE || action == MEMORYSTATUS_KILL_IDLE ||\n'
        '\t\t    action == MEMORYSTATUS_KILL_LONG_IDLE)) {\n'
        '\t\t\tgpu_reclaimed_this_pass = true;\n'
        '\t\t\tuint64_t gpu_pre = redwood_gpu_jetsam_reclaim();\n'
        '\t\t\tif (gpu_pre != 0) {\n'
        '\t\t\t\tmemorystatus_log("memorystatus: pre-kill recovered %llu MB from RedwoodGPU/MiniIOSurface caches\\n",\n'
        '\t\t\t\t    (unsigned long long)(gpu_pre >> 20));\n'
        '\t\t\t\tif (redwood_tl != NULL) {\n'
        '\t\t\t\t\tredwood_tl("memorystatus: pre-kill recovered %llu MB from RedwoodGPU/MiniIOSurface caches\\n",\n'
        '\t\t\t\t\t    (unsigned long long)(gpu_pre >> 20));\n'
        '\t\t\t\t}\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t}',
        'memstat_w68:pre_kill_gpu_reclaim',
    )
    # V103s (RedMagic Wave-68): disable DEVELOPMENT P_MEMSTAT_SKIP so runaway apps cannot dodge Jetsam
    # and force code 0x4 (VM_PAGESHORTAGE) slaughter of 128 innocent background/system daemons!
    s = r1(
        s,
        'void\n'
        'proc_memstat_skip(proc_t p, boolean_t set)\n'
        '{\n'
        '#if DEVELOPMENT || DEBUG\n'
        '\tif (p) {\n'
        '\t\tproc_list_lock();\n'
        '\t\tif (set == TRUE) {\n'
        '\t\t\tp->p_memstat_state |= P_MEMSTAT_SKIP;\n'
        '\t\t} else {\n'
        '\t\t\tp->p_memstat_state &= ~P_MEMSTAT_SKIP;\n'
        '\t\t}\n'
        '\t\tproc_list_unlock();\n'
        '\t}\n'
        '#else\n'
        '#pragma unused(p, set)\n'
        '\t/*\n'
        '\t * do nothing\n'
        '\t */\n'
        '#endif /* DEVELOPMENT || DEBUG */\n'
        '\treturn;\n'
        '}',
        'void\n'
        'proc_memstat_skip(proc_t p, boolean_t set)\n'
        '{\n'
        '\t/* V103s (Wave-68): match RELEASE iOS kernel (no-op) so EXC_RESOURCE cannot grant\n'
        '\t * P_MEMSTAT_SKIP immunity to a runaway hog on 8 GiB no-swap iOS. */\n'
        '\t(void)p;\n'
        '\t(void)set;\n'
        '\treturn;\n'
        '}',
        'memstat_w68:disable_dev_skip',
    )
    s = r1(
        s,
        '\t\tuint64_t footprint_in_bytes = 0;\n'
        '\t\tuint64_t memlimit_in_bytes  = 0;',
        '\t\tuint64_t footprint_in_bytes = 0;\n'
        '\t\tuint64_t memlimit_in_bytes  = 0;\n'
        '\t\tint32_t hiwat_lim_mb = 0;',
        'memstat_w67:hiwat_lim_decl',
    )
    s = r1(
        s,
        '\t\t\t\tp->p_memstat_state |= P_MEMSTAT_TERMINATED;\n\n'
        '\t\t\t\tproc_list_unlock();',
        '\t\t\t\tp->p_memstat_state |= P_MEMSTAT_TERMINATED;\n'
        '\t\t\t\thiwat_lim_mb = p->p_memstat_memlimit;\n\n'
        '\t\t\t\tproc_list_unlock();',
        'memstat_w67:hiwat_lim_snapshot',
    )
    s = r1(
        s,
        '\t\t\tfootprint_in_bytes = 0;\n'
        '\t\t\tfreed_mem = memorystatus_kill_proc(p, kMemorystatusKilledHiwat, jetsam_reason, &killed, &footprint_in_bytes); /* purged and/or killed \'p\' */',
        '\t\t\tchar hiwat_comm[MAXCOMLEN + 1];\n'
        '\t\t\tstrlcpy(hiwat_comm, p->p_comm, sizeof(hiwat_comm));\n'
        '\t\t\tfootprint_in_bytes = 0;\n'
        '\t\t\tfreed_mem = memorystatus_kill_proc(p, kMemorystatusKilledHiwat, jetsam_reason, &killed, &footprint_in_bytes); /* purged and/or killed \'p\' */\n'
        '\t\t\t{\n'
        '\t\t\t\tstatic uint32_t hiwat_diag_count = 0;\n'
        '\t\t\t\tif (killed && __atomic_load_n(&hiwat_diag_count, __ATOMIC_RELAXED) < 16u &&\n'
        '\t\t\t\t    __atomic_fetch_add(&hiwat_diag_count, 1u, __ATOMIC_RELAXED) < 16u && redwood_tl != NULL) {\n'
        '\t\t\t\t\tredwood_tl("dada-jetsam: hiwat pid=%d (%s) fp=%lluMB lim=%dMB prio=%u avail=%lluMB\\n",\n'
        '\t\t\t\t\t    aPid, hiwat_comm, (unsigned long long)(footprint_in_bytes >> 20),\n'
        '\t\t\t\t\t    hiwat_lim_mb, aPid_ep,\n'
        '\t\t\t\t\t    (unsigned long long)(((uint64_t)memorystatus_available_pages * PAGE_SIZE) >> 20));\n'
        '\t\t\t\t}\n'
        '\t\t\t}',
        'memstat_w67:hiwat_diag',
    )
    return s


def patch_task_corpse_w68_v103(s: str) -> str:
    """Port RedMagic Wave-68 >=1024 MiB EXC_RESOURCE corpse-fork suppression to osfmk/kern/task.c."""
    return r1(
        s,
        '\t\tif (disable_exc_resource_during_audio && audio_active && task->task_jetsam_realtime_audio) {\n'
        '\t\t\tprintf("process %s[%d] crossed memory high watermark (%d MB); EXC_RESOURCE "\n'
        '\t\t\t    "suppressed due to audio playback.\\n", procname, pid, max_footprint_mb);\n'
        '\t\t} else {\n'
        '\t\t\ttask_enqueue_exception_with_corpse(task, EXC_RESOURCE,\n'
        '\t\t\t    code, EXCEPTION_CODE_MAX, NULL, FALSE);\n'
        '\t\t}',
        '\t\tif (disable_exc_resource_during_audio && audio_active && task->task_jetsam_realtime_audio) {\n'
        '\t\t\tprintf("process %s[%d] crossed memory high watermark (%d MB); EXC_RESOURCE "\n'
        '\t\t\t    "suppressed due to audio playback.\\n", procname, pid, max_footprint_mb);\n'
        '\t\t} else if (max_footprint_mb >= 1024) {\n'
        '\t\t\t/* V103s (Wave-68): suppress multi-GB EXC_RESOURCE corpse fork on 8 GiB no-swap iOS. */\n'
        '\t\t\tprintf("process %s[%d] crossed memory high watermark (%d MB); EXC_RESOURCE "\n'
        '\t\t\t    "corpse fork suppressed (>=1024 MB)\\n", procname, pid, max_footprint_mb);\n'
        '\t\t} else {\n'
        '\t\t\ttask_enqueue_exception_with_corpse(task, EXC_RESOURCE,\n'
        '\t\t\t    code, EXCEPTION_CODE_MAX, NULL, FALSE);\n'
        '\t\t}',
        'task_w68:suppress_large_corpse',
    )


# ---------------------------------------------------------------------------
# 9. Wave-70 Pre-Lock & Dark-Screen Edge-Touch Guard (redwood_input.c)
# ---------------------------------------------------------------------------

def patch_input_w70_v103(s: str) -> str:
    # Require complete records, so truncated writes never report a prefix as
    # a successful injected gesture.
    key = 'struct redwood_touch t;\n\tint error = 0;\n\n\twhile (uio_resid(uio) >= (user_ssize_t)sizeof(t)) {'
    s = r1(s,key,"""struct redwood_touch t = { 0 };
	int error = 0;
	if (uio_resid(uio) % (user_ssize_t)sizeof(t) != 0) return EINVAL;

	while (uio_resid(uio) >= (user_ssize_t)sizeof(t)) {""", 'touch:whole_records')
    """Port Wave-70 pre-lock & dark-screen edge-touch guard so edge palms across Power lock never wedge UIEventFetcher."""
    guard_code = r'''static uint32_t touch_lat = 2;          /* 2: not yet looked up */
static uint32_t touch_lock_guard = 2;   /* V103 Wave-70: default 1 (touch_lock_guard=0 to disable) */

extern bool hakios_dada_panel_is_off(void) __attribute__((weak));

#define RW_GUARD_MAX_SLOTS            16u
#define RW_GUARD_PRE_LOCK_DRAIN_MS    16u
#define RW_GUARD_PRE_LOCK_DRAIN_NS    (16ULL * 1000000ULL)
#define RW_GUARD_LOCK_SHORT_MAX_NS    (550ULL * 1000000ULL)
#define RW_GUARD_LOCK_GRACE_NS        (650ULL * 1000000ULL)
#define RW_GUARD_DARK_SETTLE_NS       (500ULL * 1000000ULL)
#define RW_GUARD_EDGE_LO              3277u
#define RW_GUARD_EDGE_HI              62258u

struct rw_touch_guard_state {
	uint32_t active_mask, suppressed_mask, waking_mask, other_btn_mask;
	uint32_t last_x[RW_GUARD_MAX_SLOTS], last_y[RW_GUARD_MAX_SLOTS];
	bool     panel_dark, lock_down, lock_rearm_inhibit;
	uint64_t dark_entered_ns, lock_down_ns, lock_grace_until_ns, last_pre_lock_release_ns;
	uint32_t pre_lock_releases, dark_releases, grace_drops, dark_drops, palm_drops, orphan_drops;
};

struct rw_touch_guard_out {
	uint32_t release_mask;
	bool     forward_event;
	bool     need_drain_delay;
};

static struct rw_touch_guard_state rw_guard;

static inline bool rw_touch_guard_is_edge_palm(uint32_t x) { return x < RW_GUARD_EDGE_LO || x > RW_GUARD_EDGE_HI; }

static inline uint32_t
rw_touch_guard_on_panel_dark(struct rw_touch_guard_state *st, bool enabled, bool dark, uint64_t now_ns)
{
	st->panel_dark = dark;
	st->lock_grace_until_ns = 0ULL;
	st->lock_rearm_inhibit = false;
	if (!dark) return 0u;
	st->dark_entered_ns = now_ns;
	if (!enabled || st->active_mask == 0u) return 0u;
	uint32_t rel = st->active_mask;
	st->suppressed_mask |= rel;
	st->active_mask = 0u;
	st->dark_releases += (uint32_t)__builtin_popcount(rel);
	return rel;
}

static inline struct rw_touch_guard_out
rw_touch_guard_step(struct rw_touch_guard_state *st, bool enabled, uint32_t type,
    uint32_t finger, uint32_t x, uint32_t y, uint64_t now_ns)
{
	struct rw_touch_guard_out out = { 0u, true, false };
	if (!enabled) return out;
	if (type == REDWOOD_BUTTON_DOWN || type == REDWOOD_BUTTON_UP) {
		if (finger != REDWOOD_BUTTON_LOCK) {
			if (finger < 32u) {
				if (type == REDWOOD_BUTTON_DOWN) {
					st->other_btn_mask |= (1u << finger);
					if (st->lock_down) st->lock_rearm_inhibit = true;
				} else {
					st->other_btn_mask &= ~(1u << finger);
				}
			}
			return out;
		}
		if (st->panel_dark) {
			st->lock_down = (type == REDWOOD_BUTTON_DOWN);
			st->lock_grace_until_ns = 0ULL;
			st->lock_rearm_inhibit = false;
			return out;
		}
		if (type == REDWOOD_BUTTON_DOWN) {
			st->lock_down = true;
			st->lock_down_ns = now_ns;
			if ((st->lock_grace_until_ns != 0ULL && now_ns < st->lock_grace_until_ns) || st->other_btn_mask != 0u) {
				st->lock_grace_until_ns = 0ULL;
				st->lock_rearm_inhibit = true;
			} else {
				st->lock_rearm_inhibit = false;
			}
			if (st->active_mask != 0u) {
				out.release_mask = st->active_mask;
				st->suppressed_mask |= st->active_mask;
				st->active_mask = 0u;
				st->last_pre_lock_release_ns = now_ns;
				st->pre_lock_releases += (uint32_t)__builtin_popcount(out.release_mask);
			}
		} else {
			bool short_click = !st->lock_down || (now_ns >= st->lock_down_ns && (now_ns - st->lock_down_ns) < RW_GUARD_LOCK_SHORT_MAX_NS);
			st->lock_down = false;
			if (st->active_mask != 0u) {
				out.release_mask = st->active_mask;
				st->suppressed_mask |= st->active_mask;
				st->active_mask = 0u;
				st->last_pre_lock_release_ns = now_ns;
				st->pre_lock_releases += (uint32_t)__builtin_popcount(out.release_mask);
				out.need_drain_delay = true;
			} else if (st->last_pre_lock_release_ns != 0ULL && now_ns >= st->last_pre_lock_release_ns &&
			    (now_ns - st->last_pre_lock_release_ns) < RW_GUARD_PRE_LOCK_DRAIN_NS) {
				out.need_drain_delay = true;
			}
			if (st->lock_rearm_inhibit || !short_click || st->other_btn_mask != 0u) {
				st->lock_rearm_inhibit = false;
			} else {
				st->lock_grace_until_ns = now_ns + RW_GUARD_LOCK_GRACE_NS;
			}
		}
		return out;
	}
	if (finger >= RW_GUARD_MAX_SLOTS) return out;
	uint32_t bit = 1u << finger;
	bool in_grace = (st->lock_grace_until_ns != 0ULL && now_ns < st->lock_grace_until_ns);
	if (type == REDWOOD_TOUCH_DOWN) {
		if (in_grace) { st->suppressed_mask |= bit; st->grace_drops++; out.forward_event = false; return out; }
		if (st->panel_dark) {
			bool edge_palm = rw_touch_guard_is_edge_palm(x);
			bool settling = (now_ns < st->dark_entered_ns || (now_ns - st->dark_entered_ns) < RW_GUARD_DARK_SETTLE_NS);
			if (st->suppressed_mask != 0u || settling || edge_palm) {
				st->suppressed_mask |= bit;
				if (edge_palm) st->palm_drops++; else st->dark_drops++;
				out.forward_event = false;
				return out;
			}
			st->waking_mask |= bit;
			out.forward_event = true;
			return out;
		}
		st->suppressed_mask &= ~bit;
		st->waking_mask &= ~bit;
		st->active_mask |= bit;
		st->last_x[finger] = x > 65535u ? 65535u : x;
		st->last_y[finger] = y > 65535u ? 65535u : y;
		return out;
	}
	if (type == REDWOOD_TOUCH_MOVE) {
		if (st->panel_dark) { st->dark_drops++; out.forward_event = false; return out; }
		if (in_grace) { st->grace_drops++; out.forward_event = false; return out; }
		if ((st->suppressed_mask & bit) != 0u || (st->waking_mask & bit) != 0u) { st->dark_drops++; out.forward_event = false; return out; }
		if ((st->active_mask & bit) == 0u) { st->orphan_drops++; out.forward_event = false; return out; }
		st->last_x[finger] = x > 65535u ? 65535u : x;
		st->last_y[finger] = y > 65535u ? 65535u : y;
		return out;
	}
	if (type == REDWOOD_TOUCH_UP) {
		if ((st->waking_mask & bit) != 0u) { st->waking_mask &= ~bit; out.forward_event = true; return out; }
		if ((st->suppressed_mask & bit) != 0u) { st->suppressed_mask &= ~bit; out.forward_event = false; return out; }
		if ((st->active_mask & bit) == 0u) { st->orphan_drops++; out.forward_event = false; return out; }
		st->active_mask &= ~bit;
		return out;
	}
	return out;
}

static bool
touch_lock_guard_enabled(void)
{
	uint32_t cur = __atomic_load_n(&touch_lock_guard, __ATOMIC_RELAXED);
	if (cur == 2u) {
		uint32_t val = 1u;
		cur = (PE_parse_boot_argn("touch_lock_guard", &val, sizeof(val)) && val == 0u) ? 0u : 1u;
		__atomic_store_n(&touch_lock_guard, cur, __ATOMIC_RELAXED);
	}
	return cur != 0u;
}'''
    s = r1(s, 'static uint32_t touch_lat = 2;          /* 2: not yet looked up */', guard_code, 'input_w70:guard_code')
    s = r1(
        s,
        'static void\n'
        'touch_post(uint32_t type, uint32_t finger, uint32_t x, uint32_t y, bool from_driver)\n'
        '{\n'
        '\tstruct redwood_touch *t;\n\n'
        '\tlck_mtx_lock(&touch_lock);\n'
        '\tif (touch_tail - touch_head == TOUCH_QUEUE) {\n'
        '\t\ttouch_head++;                   /* nobody reads: drop the oldest */\n'
        '\t}\n'
        '\tt = &touch_queue[touch_tail++ % TOUCH_QUEUE];\n'
        '\tt->time = mach_absolute_time();\n'
        '\tif (latency_lines()) {\n'
        '\t\tuint64_t ns;\n\n'
        '\t\tabsolutetime_to_nanoseconds(t->time, &ns);\n'
        '\t\tredwood_tl("tl: p %u %u %u %u at %llu\\n", type, finger, x, y, ns / 1000);\n'
        '\t}\n'
        '\tt->type = type;\n'
        '\tt->finger = finger;\n'
        '\tt->x = x > 65535 ? 65535 : x;\n'
        '\tt->y = y > 65535 ? 65535 : y;\n'
        '\tif (from_driver) {\n'
        '\t\tcount_fingers(type, finger);\n'
        '\t}\n'
        '\tlck_mtx_unlock(&touch_lock);\n'
        '\twakeup(&touch_queue);\n'
        '}',
        'static void\n'
        'touch_enqueue_locked(uint32_t type, uint32_t finger, uint32_t x, uint32_t y, uint64_t now, bool from_driver)\n'
        '{\n'
        '\tstruct redwood_touch *t;\n'
        '\tif (touch_tail - touch_head == TOUCH_QUEUE) touch_head++;\n'
        '\tt = &touch_queue[touch_tail++ % TOUCH_QUEUE];\n'
        '\tt->time = now;\n'
        '\tif (latency_lines()) {\n'
        '\t\tuint64_t ns;\n'
        '\t\tabsolutetime_to_nanoseconds(t->time, &ns);\n'
        '\t\tredwood_tl("tl: p %u %u %u %u at %llu\\n", type, finger, x, y, ns / 1000);\n'
        '\t}\n'
        '\tt->type = type;\n'
        '\tt->finger = finger;\n'
        '\tt->x = x > 65535 ? 65535 : x;\n'
        '\tt->y = y > 65535 ? 65535 : y;\n'
        '\tif (from_driver) count_fingers(type, finger);\n'
        '}\n\n'
        r'''extern uint64_t redwood_touch_last, redwood_touch_activity;
extern void hakios_dada_cpu_touch_hint(void) __attribute__((weak));
extern uint32_t dada_flow_enabled, dada_bench_round, dada_bench_seq;
extern uint64_t dada_bench_start, dada_bench_up, dada_motion_tick;

static void
touch_post(uint32_t type, uint32_t finger, uint32_t x, uint32_t y, bool from_driver, bool stationary, bool inject_boost)
'''

        '{\n'
        '\tuint64_t now = mach_absolute_time(), now_ns = 0ULL;\n'
        '\tabsolutetime_to_nanoseconds(now, &now_ns);\n'
        '\tbool en = touch_lock_guard_enabled();\n'
        '\tbool woke_early = false;\n'
        '\tlck_mtx_lock(&touch_lock);\n'
        '\tstruct rw_touch_guard_out out = rw_touch_guard_step(&rw_guard, en, type, finger, x, y, now_ns);\n'
        '\tif (out.release_mask != 0u) {\n'
        '\t\tfor (uint32_t f = 0u; f < RW_GUARD_MAX_SLOTS; f++) {\n'
        '\t\t\tif ((out.release_mask & (1u << f)) != 0u)\n'
        '\t\t\t\ttouch_enqueue_locked(REDWOOD_TOUCH_UP, f, rw_guard.last_x[f], rw_guard.last_y[f], now, true);\n'
        '\t\t}\n'
        '\t\tif (out.need_drain_delay) {\n'
        '\t\t\tlck_mtx_unlock(&touch_lock);\n'
        '\t\t\twakeup(&touch_queue);\n'
        '\t\t\twoke_early = true;\n'
        '\t\t\tdelay_for_interval(RW_GUARD_PRE_LOCK_DRAIN_MS, NSEC_PER_MSEC);\n'
        '\t\t\tnow = mach_absolute_time();\n'
        '\t\t\tlck_mtx_lock(&touch_lock);\n'
        '\t\t}\n'
        '\t} else if (out.need_drain_delay) {\n'
        '\t\tlck_mtx_unlock(&touch_lock);\n'
        '\t\tdelay_for_interval(RW_GUARD_PRE_LOCK_DRAIN_MS, NSEC_PER_MSEC);\n'
        '\t\tnow = mach_absolute_time();\n'
        '\t\tlck_mtx_lock(&touch_lock);\n'
        '\t}\n'
        r'''	bool hint = false;
	if (out.forward_event) {
		/* Publish the event and its timing in the same order. A waiting reader
		 * must never observe a new gesture with the previous pass's time. */
		if (!stationary) {
			const bool flow = !from_driver && finger == 9 &&
			    __atomic_load_n(&dada_flow_enabled, __ATOMIC_ACQUIRE);
			const uint64_t stamp = mach_absolute_time();
			__atomic_store_n(&redwood_touch_activity, stamp, __ATOMIC_RELAXED);
			if (flow && type == REDWOOD_TOUCH_DOWN) {
				/* Serialized by touch_lock. Display skips an in-progress update. */
				__atomic_add_fetch(&dada_bench_seq, 1u, __ATOMIC_ACQ_REL);
				__atomic_store_n(&dada_bench_start, stamp, __ATOMIC_RELAXED);
				__atomic_store_n(&dada_bench_up, 0, __ATOMIC_RELAXED);
				__atomic_add_fetch(&dada_bench_round, 1u, __ATOMIC_RELEASE);
				__atomic_add_fetch(&dada_bench_seq, 1u, __ATOMIC_RELEASE);
			} else if (flow && type == REDWOOD_TOUCH_UP) {
				__atomic_store_n(&dada_bench_up, stamp, __ATOMIC_RELEASE);
			}
			if (from_driver || flow || inject_boost) {
				if (type == REDWOOD_TOUCH_MOVE)
					__atomic_store_n(&dada_motion_tick, stamp, __ATOMIC_RELEASE);
				__atomic_store_n(&redwood_touch_last, stamp, __ATOMIC_RELEASE);
				hint = type == REDWOOD_TOUCH_DOWN || type == REDWOOD_TOUCH_MOVE || type == REDWOOD_BUTTON_DOWN;
			}
		}
		touch_enqueue_locked(type, finger, x, y, now, from_driver);
	}
	lck_mtx_unlock(&touch_lock);
	if (hint && hakios_dada_cpu_touch_hint != NULL) hakios_dada_cpu_touch_hint();
	if (out.forward_event || (out.release_mask != 0u && !woke_early)) wakeup(&touch_queue);
}

'''
        'static bool rw_panel_dark_cached;\n\n'
        'bool redwood_input_panel_is_dark(void);\n'
        'bool\n'
        'redwood_input_panel_is_dark(void)\n'
        '{\n'
        '\treturn __atomic_load_n(&rw_panel_dark_cached, __ATOMIC_ACQUIRE);\n'
        '}\n\n'
        'void redwood_input_set_panel_dark(bool dark);\n'
        'void\n'
        'redwood_input_set_panel_dark(bool dark)\n'
        '{\n'
        '\tuint64_t now = mach_absolute_time(), now_ns = 0ULL;\n'
        '\tabsolutetime_to_nanoseconds(now, &now_ns);\n'
        '\tuint32_t rel = 0u;\n'
        '\textern void dada_fb_backlight_wake(void);\n'
        '\tbool was_dark = __atomic_exchange_n(&rw_panel_dark_cached, dark, __ATOMIC_ACQ_REL);\n'
        '\tlck_mtx_lock(&touch_lock);\n'
        '\t/* V103 edge-dedup: ignore redundant bright brightness steps so lock fade-out never clears lock_grace_until_ns. */\n'
        '\tif (dark != rw_guard.panel_dark) {\n'
        '\t\trel = rw_touch_guard_on_panel_dark(&rw_guard, touch_lock_guard_enabled(), dark, now_ns);\n'
        '\t\tfor (uint32_t f = 0u; rel != 0u && f < RW_GUARD_MAX_SLOTS; f++) {\n'
        '\t\t\tif ((rel & (1u << f)) != 0u)\n'
        '\t\t\t\ttouch_enqueue_locked(REDWOOD_TOUCH_UP, f, rw_guard.last_x[f], rw_guard.last_y[f], now, true);\n'
        '\t\t}\n'
        '\t}\n'
        '\tlck_mtx_unlock(&touch_lock);\n'
        '\tif (rel != 0u) wakeup(&touch_queue);\n'
        '\tif (was_dark && !dark) dada_fb_backlight_wake();\n'
        '}',
        'input_w70:touch_post',
    )
    # Only bump activity/last-touch/CPU boost when touch_post() actually forwarded the event (dropped dark palms stay silent)
    s = r1(
        s,
        'void\n'
        'redwood_touch_post(uint32_t type, uint32_t finger, uint32_t x, uint32_t y)\n'
        '{\n'
        '\tuint64_t activity = mach_absolute_time();\n'
        '\t__atomic_store_n(&redwood_touch_activity, activity, __ATOMIC_RELAXED);\n'
        '\tredwood_touch_last = activity;\n'
        '\tif (hakios_dada_cpu_touch_hint != NULL) {\n'
        '\t\thakios_dada_cpu_touch_hint();\n'
        '\t}\n'
        '\ttouch_post(type, finger, x, y, true);\n'
        '}',
        'void\n'
        'redwood_touch_post(uint32_t type, uint32_t finger, uint32_t x, uint32_t y)\n'
        '{\n'
        r'''	touch_post(type, finger, x, y, true, false, false);
}

/* NX789J stationary keepalives maintain HID long presses without renewing boost. */
void redwood_touch_post_stationary(uint32_t finger, uint32_t x, uint32_t y);
void
redwood_touch_post_stationary(uint32_t finger, uint32_t x, uint32_t y)
{
	touch_post(REDWOOD_TOUCH_MOVE, finger, x, y, false, true, false);
}''',
        'input_w70:gate_driver_boost',
    )
    s = r1(
        s,
        '\t\tuint64_t activity = mach_absolute_time();\n'
        '\t\t__atomic_store_n(&redwood_touch_activity, activity, __ATOMIC_RELAXED);\n'
        '\t\tif (touch_boost_injected) {\n'
        '\t\t\tredwood_touch_last = activity;\n'
        '\t\t}\n'
        '\t\ttouch_post(t.type, t.finger, t.x, t.y, false);',
        '\t\ttouch_post(t.type, t.finger, t.x, t.y, false, false, touch_boost_injected != 0);',
        'input_w70:gate_injected_boost',
    )
    return s

