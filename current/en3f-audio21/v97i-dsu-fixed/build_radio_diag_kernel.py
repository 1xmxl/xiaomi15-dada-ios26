"""Build keep-prov kernel + radio telemetry print (D96m radio ...).

Adds to the D96j snapshot:
  extern "C" size_t hakios_bb_qmux_format_radio_stats(char *buf, size_t cap);
  D96m radio phase=<n> uim(slots=..) sub0(reg=..,srv=..,rat=..,endc=..) sig(obs=..,lte=..,nr=..,bars=..) dms(..) ...
so we can see why iOS shows grey bars / no data (registration state, RSRP, bars).

With --ssr-uim-recovery, a confirmed UIM session can be re-established after
an accepted modem subsystem restart through the existing D97i request path.
With --nas-signal-diag, D96n counts signal frames queued for userspace reads.
D105 counts IMS preference frames queued and dequeued on the same channels.
With --bsp-prov-fix, BSP 0xB00C per-slot TLVs 0x50/0x51 send wire value 3
(kProvisioned), ELQM 0xE7 0x0001/0x0003 reply OK, NAS outbound strips 0xA8/0xD0,
and D96m radio prints sub0 srv_domain.
With --lic-service, APPS hosts QMI License service 0x423 (1059) on QRTR so
Smart Transmit license checks do not trigger a ~480-500 s modem FATAL.
With --cold-boot-retry, DSM1/DSM2 and the GLINK SMEM descriptor are zeroed on
boot #0 and a clean cold-boot MPSS READY timeout retries up to 2 times.
With --audio-e1-ok, AUDIO (0xE1) replies OK to all requests, matching open-source
QcomBaseband (coachz_bb_mav25.h).
With --qmi-err-diag, D96j snapshots also emit zero-PII D96q ctl_bad / ctrl state,
D96p deduplicated QMI error tuples (local + modem), and D96r last 16 host QMI
requests via loader_log_line.
With --ps-cs-domain, host-bound full-service NAS 0x004D/0x004E (and 0x0024)
frames rewrite PS_ONLY (2) service domain to CS_PS (3) after raw radio stats
observation. NAS 0x0073 uses IMSA on the primary SIM with --native-ims,
otherwise the legacy fallback. D96m radio reports the frame count domp.
With --surface-oom-fix, vm_compressor_set_size caps in-core compressor KVA to
3072 MiB by default (configurable via vm_compressor_max_mb) so
kmem_data_shared_range expands from 857 MiB to ~2.4 GiB, and MiniIOSurface
drains its kept-buffer pool and retries once before reporting OOM.
With --ipa-pdp-boot-init, bsd_init calls hakios_ipa_boot_init() before PID 1
so pdp_ip0..3 raw-IP cellular interfaces are attached when bb_ipa=1.
With --ap-ims, CommCenter owns the PDP sessions and uses Skywalk for rd0.
Adding --cell-en1 reserves mux 4 for kernel IPv4 and leaves muxes 1..3 to iOS.
With --pass-ims-pref the AP receives the modem's NAS 0x73/0x74 as sent
and bb_ims_quiesce defaults to 0 to preserve the modem's IMS setting.
The Annibale 23G90 primary card encoding takes precedence over BSP50=3.
"""
import argparse
import json
import os
from hashlib import sha256
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'dada-wave76-baseband'))

import build_keep_provision_kernel as kp  # noqa: E402
import build_preboot_fix_kernel as pf  # noqa: E402
import build_commcenter_late_kernel as cl  # noqa: E402
import build_dsm_reset_kernel as dr  # noqa: E402
import dada_camera  # noqa: E402
import dada_camera_k90  # noqa: E402
import dada_cellular  # noqa: E402
import dada_cell_en1 as ce  # noqa: E402
import dada_handshake as dh  # noqa: E402
import dada_voice as dv  # noqa: E402
import dada_qmi_trace as dt  # noqa: E402
import dada_ims as di  # noqa: E402
import dada_native_ims as native  # noqa: E402
import dada_ap_ims as ap  # noqa: E402
import dada_charging  # noqa: E402
import dada_panel_idle  # noqa: E402
import dada_qtee  # noqa: E402
import dada_usb_debug  # noqa: E402
import rebuild_display_kernel as base  # noqa: E402
import dada_audio
import dada_island
from wave76_patch import KERNEL_MARKER, QMUX_SOURCE, QMUX_SOURCE_SHA256, patch_source  # noqa: E402

BB_SHA = kp.BB_SHA
SURFACE_SOURCE = Path('iokit/Kernel/MiniIOSurface.cpp')
SURFACE_SHA = '239baa5fdd7348e0c36b4c9fd9b3bfaf6c9ce64b894e0b6a78b5e9685c33df66'
COMPRESSOR_SOURCE = Path('osfmk/vm/vm_compressor.c')
COMPRESSOR_SHA = 'fd87f546adc069ac8033183de066992949367bee45686a099dc047c4d4ed29a2'
BSD_INIT_SOURCE = Path('bsd/kern/bsd_init.c')
BSD_INIT_SHA = '07b3632f35c93c4c542fdd080688ec7a65ae552fb762b6719b33a691a4258c0a'
SSR_UIM_RECOVERY_MARKER = b'D97i SSR UIM session recovery armed'
NAS_SIGNAL_DIAG_MARKER = b'D96n nas signal queue phase=%u'
IMS_QUEUE_MARKER = b'D105 NAS phase=%u'
BSP_PROV_FIX_MARKER = b'HakiosBaseband: BSP50/51=3 ELQM-E7 NAS-A8D0'
AP_BSP_MARKER = b'HakiosBaseband: BSP50=2 BSP51=3 ELQM-E7 NAS-A8D0'
RADIO_DOM_MARKER = b'sub0(reg=%u,srv=%u,dom=%u,rat=%s'
LIC_ANNOUNCE_MARKER = b'core=%u/5 (pd64/rmtfs14/dhms52/ssreq53/lic1059)'
LIC_REQ_MARKER = b'mpss-m1:   lic req#%u msg=0x%x tx=%u sec=%u len=%u'
DSM_ZERO_MARKER = b'DSM1/DSM2 zeroed while HLOS-owned then handed to MSS'
COLD_RETRY_MARKER = b'cold-boot READY timeout retry %u/4'
AUDIO_E1_OK_MARKER = b'HakiosBaseband: AUDIO-E1-ALL-OK'
QMI_ERR_DIAG_MARKER = b'D96p qmi_err phase=%u'
CTL_BAD_DIAG_MARKER = b'D96q ctl_bad phase=%u'
LAST_TX_DIAG_MARKER = b'D96r last_tx phase=%u'
PS_CS_DOMAIN_MARKER = b'HakiosBaseband: NAS-PS-CS-DOMAIN'
RADIO_DOMP_MARKER = b'dms(op=%d,obs=%u) domp=%u'
SURFACE_DRAIN_MARKER = b'MiniIOSurface: drained %u kept buffers (%llu KB) on alloc retry (%u events)'
COMPRESSOR_CAP_MARKER = b'vm_compressor_max_mb'
IPA_PDP_BOOT_MARKER = b'Dada bsd_init: hakios_ipa_boot_init'
CELL_EN1_MARKER = ce.CELL_EN1_MARKER
REDWOOD_NET_SOURCE = Path('bsd/dev/redwood_net.c')
REDWOOD_NET_SHA = '80ef76af6f8506df68fd5186581eb3dda4f313c80716c01eb4420b5f91f06388'
IPA_SOURCE = Path('bsd/dev/hakios_ipa_v55.c')
IPA_SHA = '4822acec08dac8df1cd071e946e5d701fc5847ad04090c25465e04ef972c6d69'
# edited in place in the xnu tree: REDWOOD_AUDIO_PATCH_HOST_CLOCK ioctl (CoreAudio 24 MHz -> 19.2 MHz)
REDWOOD_AUDIO_SOURCE = Path('bsd/dev/redwood_audio.c')
REDWOOD_AUDIO_SHA = '8d56fd29ccee3bf1afc000beb8b4839858bb2c3c182c58a00e015a58818379be'

DECL_OLD = 'extern "C" void\nd96j_bridge_snapshot(unsigned phase)\n{\n'
DECL_NEW = ('extern "C" size_t hakios_bb_qmux_format_radio_stats(char *buf, size_t cap);\n\n'
            'extern "C" void\nd96j_bridge_snapshot(unsigned phase)\n{\n')

SNAP_TAIL_OLD = ('\t\t\tsnprintf(qline, sizeof(qline), "D96k qmi phase=%u %s\\n", phase, qstats);\n'
                 '\t\t\tloader_log_line(qline);\n'
                 '\t\t}\n'
                 '\t}\n'
                 '}\n')
SNAP_TAIL_NEW = ('\t\t\tsnprintf(qline, sizeof(qline), "D96k qmi phase=%u %s\\n", phase, qstats);\n'
                 '\t\t\tloader_log_line(qline);\n'
                 '\t\t}\n'
                 '\t}\n'
                 '\t{\n'
                 '\t\tchar rst[768], rline[900];\n'
                 '\t\tsize_t rlen = hakios_bb_qmux_format_radio_stats(rst, sizeof(rst));\n'
                 '\t\tif (rlen > 0U) {\n'
                 '\t\t\tsnprintf(rline, sizeof(rline), "D96m radio phase=%u %s\\n", phase, rst);\n'
                 '\t\t\tloader_log_line(rline);\n'
                 '\t\t}\n'
                 '\t}\n'
                 '}\n')


def bridge_source(source):
    source = kp.bridge_source(source)
    source = base.replace_once(source, DECL_OLD, DECL_NEW)
    return base.replace_once(source, SNAP_TAIL_OLD, SNAP_TAIL_NEW)


def nas_signal_bridge_source(source):
    source = bridge_source(source)
    queue_fields = '\tuint32_t        frames_dropped;\n};'
    source = base.replace_once(source, queue_fields, (
        '\tuint32_t        nas_signal_queued[4];\n'
        '\tuint32_t        nas_signal_read[4];\n' + queue_fields
    ))
    push_function = 'static bool\nbb_ch_push_owned_locked('
    count_signal = '''static void
bb_count_nas_signal(uint32_t channel, unsigned counts[4], const uint8_t *data, uint32_t len)
{
\tconst uint32_t header_len = HAKIOS_BB_QMUX_HDR_LEN + HAKIOS_BB_QMI_SDU_HDR_LEN;
\tif ((channel != HAKIOS_BB_CH_QMUX1 && channel != HAKIOS_BB_CH_QMUX2) ||
\t    data == nullptr || len < header_len || data[4] != HAKIOS_BB_SVC_NAS) {
\t\treturn;
\t}
\tconst uint8_t *sdu = data + HAKIOS_BB_QMUX_HDR_LEN;
\tconst uint16_t msg = (uint16_t)(sdu[3] | (sdu[4] << 8));
\tconst uint16_t tlv_len = (uint16_t)(sdu[5] | (sdu[6] << 8));
\tif (tlv_len > len - header_len) {
\t\treturn;
\t}
\tif (msg == 0x004FU && sdu[0] == HAKIOS_BB_QMI_FLAG_RESP) {
\t\tcounts[0]++;
\t} else if (msg == 0x0051U && sdu[0] == HAKIOS_BB_QMI_FLAG_IND) {
\t\tcounts[1]++;
\t} else if (msg == 0x0073U && sdu[0] == HAKIOS_BB_QMI_FLAG_RESP) {
\t\tcounts[2]++;
\t} else if (msg == 0x0074U && sdu[0] == HAKIOS_BB_QMI_FLAG_IND) {
\t\tcounts[3]++;
\t}
}

'''
    source = base.replace_once(source, push_function, count_signal + push_function)
    queued = '\tch->frames_out++;\n\n\tIOLockWakeup'
    source = base.replace_once(source, queued, (
        '\tch->frames_out++;\n'
        '\tbb_count_nas_signal(ch_idx, ch->nas_signal_queued, buf, len);\n\n\tIOLockWakeup'
    ))
    async_read = '\t\t\tframe = bb_ch_pop_locked(c);\n'
    source = base.replace_once(source, async_read, async_read + (
        '\t\t\tbb_count_nas_signal(c, ch->nas_signal_read, frame.data, frame.len);\n'
    ))
    sync_read = '\tbb_frame frame = bb_ch_pop_locked(fChannel);\n'
    source = base.replace_once(source, sync_read, sync_read + (
        '\tbb_count_nas_signal(fChannel, ch->nas_signal_read, frame.data, frame.len);\n'
    ))
    snapshot = '\tunsigned last = g_bb->sahara.last_cmd, owned = q->owner ? 1U : 0U;\n\tIOLockUnlock(g_bb->lock);\n'
    return base.replace_once(source, snapshot, '''\tunsigned last = g_bb->sahara.last_cmd, owned = q->owner ? 1U : 0U;
\tconst bb_channel_queue &qmux1 = g_bb->ch[HAKIOS_BB_CH_QMUX1];
\tconst bb_channel_queue &qmux2 = g_bb->ch[HAKIOS_BB_CH_QMUX2];
\tunsigned response_queued = qmux1.nas_signal_queued[0] + qmux2.nas_signal_queued[0];
\tunsigned response_read = qmux1.nas_signal_read[0] + qmux2.nas_signal_read[0];
\tunsigned indication_queued = qmux1.nas_signal_queued[1] + qmux2.nas_signal_queued[1];
\tunsigned indication_read = qmux1.nas_signal_read[1] + qmux2.nas_signal_read[1];
\tunsigned pref_queued = qmux1.nas_signal_queued[2] + qmux2.nas_signal_queued[2];
\tunsigned pref_read = qmux1.nas_signal_read[2] + qmux2.nas_signal_read[2];
\tunsigned update_queued = qmux1.nas_signal_queued[3] + qmux2.nas_signal_queued[3];
\tunsigned update_read = qmux1.nas_signal_read[3] + qmux2.nas_signal_read[3];
\tunsigned pdp_blocked = g_bb->appender.pdp_blocked_mask;
\tunsigned appender_calls = __atomic_load_n(&g_bb->stat_appender_calls, __ATOMIC_RELAXED);
\tIOLockUnlock(g_bb->lock);
\tsnprintf(line, sizeof(line), "D105 NAS phase=%u queued/dequeued 73=%u/%u 74=%u/%u appender=%u blocked=0x%x\\n",
\t    phase, pref_queued, pref_read, update_queued, update_read, appender_calls, pdp_blocked);
\tloader_log_line(line);
\tsnprintf(line, sizeof(line), "D96n nas signal queue phase=%u response=%u/%u indication=%u/%u\\n",
\t    phase, response_queued, response_read, indication_queued, indication_read);
\tloader_log_line(line);
''')


def apply_qmi_err_diag(source):
    """Add zero-PII D96p/D96q/D96r QMI error, CTL BAD_SVC, ctrl, and last-TX diagnostics."""
    diag_types = '''#define HAKIOS_BB_DIAG_ERR_CAP      64U
#define HAKIOS_BB_DIAG_BAD_SVC_CAP  16U
#define HAKIOS_BB_DIAG_LAST_TX_CAP  16U

struct bb_diag_err_entry {
\tuint8_t  dir;     /* 1=modem RX err, 2=local reply err */
\tuint8_t  svc;
\tuint16_t msg_id;
\tuint16_t qmi_err;
\tuint16_t count;   /* saturates at 0xFFFF */
};

struct bb_diag_bad_svc_entry {
\tuint8_t  svc;
\tuint8_t  pad;
\tuint16_t count;   /* saturates at 0xFFFF */
};

struct bb_diag_tx_entry {
\tuint8_t  dir;     /* 0=TX(modem), 2=LO(local) */
\tuint8_t  svc;
\tuint16_t msg_id;
\tuint16_t qmi_err;
\tuint16_t pad;
};

'''
    source = base.replace_once(source, 'struct hakios_bb_runtime {\n', diag_types + 'struct hakios_bb_runtime {\n')
    source = base.replace_once(
        source,
        '\tbb_recent_qmi_ring            recent_qmi;\n',
        '\tbb_recent_qmi_ring            recent_qmi;\n'
        '\tbb_diag_err_entry             diag_errs[HAKIOS_BB_DIAG_ERR_CAP];\n'
        '\tuint32_t                      diag_err_count;\n'
        '\tuint32_t                      diag_err_ovf;\n'
        '\tbb_diag_bad_svc_entry         diag_bad_svcs[HAKIOS_BB_DIAG_BAD_SVC_CAP];\n'
        '\tuint32_t                      diag_bad_svc_count;\n'
        '\tuint32_t                      diag_bad_svc_ovf;\n'
        '\tbb_diag_tx_entry              diag_last_tx[HAKIOS_BB_DIAG_LAST_TX_CAP];\n'
        '\tuint32_t                      diag_last_tx_head;\n'
        '\tuint32_t                      diag_last_tx_count;\n',
    )
    diag_helpers = '''static void
bb_diag_record_err_locked(hakios_bb_runtime *rt, uint8_t dir, uint8_t svc,
    uint16_t msg_id, uint16_t qmi_err)
{
\tif (rt == nullptr || qmi_err == 0U) {
\t\treturn;
\t}
\tfor (uint32_t i = 0U; i < rt->diag_err_count && i < HAKIOS_BB_DIAG_ERR_CAP; i++) {
\t\tbb_diag_err_entry *e = &rt->diag_errs[i];
\t\tif (e->dir == dir && e->svc == svc && e->msg_id == msg_id && e->qmi_err == qmi_err) {
\t\t\tif (e->count < 0xFFFFU) {
\t\t\t\te->count++;
\t\t\t}
\t\t\treturn;
\t\t}
\t}
\tif (rt->diag_err_count < HAKIOS_BB_DIAG_ERR_CAP) {
\t\tbb_diag_err_entry *e = &rt->diag_errs[rt->diag_err_count++];
\t\te->dir = dir;
\t\te->svc = svc;
\t\te->msg_id = msg_id;
\t\te->qmi_err = qmi_err;
\t\te->count = 1U;
\t} else {
\t\trt->diag_err_ovf++;
\t}
}

static void
bb_diag_record_bad_svc_locked(hakios_bb_runtime *rt, const uint8_t *req, uint32_t req_len)
{
\tif (rt == nullptr || req == nullptr || req_len < 12U || req[4] != HAKIOS_BB_SVC_CTL) {
\t\treturn;
\t}
\tuint16_t tlv_len = (uint16_t)((uint16_t)req[10] | ((uint16_t)req[11] << 8));
\tif (12U + (uint32_t)tlv_len > req_len) {
\t\treturn;
\t}
\tconst uint8_t *tlvs = req + 12U;
\tuint8_t bad_svc = 0xFFU;
\tbool found = false;
\tfor (uint32_t pos = 0U; pos + 3U <= (uint32_t)tlv_len; ) {
\t\tuint8_t t = tlvs[pos];
\t\tuint16_t l = (uint16_t)((uint16_t)tlvs[pos + 1U] | ((uint16_t)tlvs[pos + 2U] << 8));
\t\tif (pos + 3U + (uint32_t)l > (uint32_t)tlv_len) {
\t\t\tbreak;
\t\t}
\t\tif (t == 0x01U && l >= 1U) {
\t\t\tbad_svc = tlvs[pos + 3U];
\t\t\tfound = true;
\t\t\tbreak;
\t\t}
\t\tpos += 3U + (uint32_t)l;
\t}
\tif (!found) {
\t\treturn;
\t}
\tfor (uint32_t i = 0U; i < rt->diag_bad_svc_count && i < HAKIOS_BB_DIAG_BAD_SVC_CAP; i++) {
\t\tif (rt->diag_bad_svcs[i].svc == bad_svc) {
\t\t\tif (rt->diag_bad_svcs[i].count < 0xFFFFU) {
\t\t\t\trt->diag_bad_svcs[i].count++;
\t\t\t}
\t\t\treturn;
\t\t}
\t}
\tif (rt->diag_bad_svc_count < HAKIOS_BB_DIAG_BAD_SVC_CAP) {
\t\tbb_diag_bad_svc_entry *e = &rt->diag_bad_svcs[rt->diag_bad_svc_count++];
\t\te->svc = bad_svc;
\t\te->pad = 0U;
\t\te->count = 1U;
\t} else {
\t\trt->diag_bad_svc_ovf++;
\t}
}

static void
bb_diag_record_tx_locked(hakios_bb_runtime *rt, uint8_t dir, uint8_t svc,
    uint16_t msg_id, uint16_t qmi_err)
{
\tif (rt == nullptr) {
\t\treturn;
\t}
\tbb_diag_tx_entry *e = &rt->diag_last_tx[rt->diag_last_tx_head];
\te->dir = dir;
\te->svc = svc;
\te->msg_id = msg_id;
\te->qmi_err = qmi_err;
\te->pad = 0U;
\trt->diag_last_tx_head = (rt->diag_last_tx_head + 1U) % HAKIOS_BB_DIAG_LAST_TX_CAP;
\tif (rt->diag_last_tx_count < HAKIOS_BB_DIAG_LAST_TX_CAP) {
\t\trt->diag_last_tx_count++;
\t}
}

'''
    source = base.replace_once(
        source,
        'static void\nd97g_result_locked(hakios_bb_runtime *rt, const struct hakios_bb_qmux_result &r,\n'
        '    const uint8_t *response)\n',
        diag_helpers +
        'static void\nd97g_result_locked(hakios_bb_runtime *rt, const struct hakios_bb_qmux_result &r,\n'
        '    const uint8_t *response, const uint8_t *req, uint32_t req_len)\n',
    )
    source = base.replace_once(
        source,
        '\t\tif (response[17] == HAKIOS_BB_QMI_ERR_BAD_SVC && response[18] == 0U)\n'
        '\t\t\trt->d97g_bad_svc++;\n',
        '\t\tif (response[17] == HAKIOS_BB_QMI_ERR_BAD_SVC && response[18] == 0U) {\n'
        '\t\t\trt->d97g_bad_svc++;\n'
        '\t\t\tbb_diag_record_bad_svc_locked(rt, req, req_len);\n'
        '\t\t}\n',
    )
    source = base.replace_once(
        source,
        '\t\td97g_result_locked(g_bb, r, stage->host[0]);\n',
        '\t\td97g_result_locked(g_bb, r, stage->host[0], data, len);\n',
    )
    source = base.replace_once(
        source,
        '\t\t\t\trerr = (uint16_t)((uint16_t)stage->host[0][18] |\n'
        '\t\t\t\t    ((uint16_t)stage->host[0][19] << 8));\n'
        '\t\t\t}\n',
        '\t\t\t\trerr = (uint16_t)((uint16_t)stage->host[0][18] |\n'
        '\t\t\t\t    ((uint16_t)stage->host[0][19] << 8));\n'
        '\t\t\t\tif (rerr == 0U && (stage->host[0][16] != 0U || stage->host[0][17] != 0U)) {\n'
        '\t\t\t\t\trerr = (uint16_t)((uint16_t)stage->host[0][16] |\n'
        '\t\t\t\t\t    ((uint16_t)stage->host[0][17] << 8));\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n',
    )
    source = base.replace_once(
        source,
        '\t\t\tbb_recent_qmi_push(&g_bb->recent_qmi, rdir, data[4], data[5], data[6], rmsg, rerr);\n',
        '\t\t\tbb_recent_qmi_push(&g_bb->recent_qmi, rdir, data[4], data[5], data[6], rmsg, rerr);\n'
        '\t\t\tif (rdir == 2U && rerr != 0U) {\n'
        '\t\t\t\tbb_diag_record_err_locked(g_bb, 2U, data[4], rmsg, rerr);\n'
        '\t\t\t}\n'
        '\t\t\tbb_diag_record_tx_locked(g_bb, rdir, data[4], rmsg, rerr);\n',
    )
    source = base.replace_once(
        source,
        '\t\tbb_recent_qmi_push(&g_bb->recent_qmi, 1U, r.service, r.cid, sb[0], smsg, serr);\n',
        '\t\tbb_recent_qmi_push(&g_bb->recent_qmi, 1U, r.service, r.cid, sb[0], smsg, serr);\n'
        '\t\tif (r.evt_has_err != 0U) {\n'
        '\t\t\tbb_diag_record_err_locked(g_bb, 1U, r.service, smsg, serr);\n'
        '\t\t}\n',
    )
    source = base.replace_once(
        source,
        '\tmemset(&g_bb->recent_qmi, 0, sizeof(g_bb->recent_qmi));\n',
        '\tmemset(&g_bb->recent_qmi, 0, sizeof(g_bb->recent_qmi));\n'
        '\tmemset(g_bb->diag_last_tx, 0, sizeof(g_bb->diag_last_tx));\n'
        '\tg_bb->diag_last_tx_head = 0U;\n'
        '\tg_bb->diag_last_tx_count = 0U;\n',
    )
    snap_diag = '''\t\t\tsnprintf(rline, sizeof(rline), "D96m radio phase=%u %s\\n", phase, rst);
\t\t\tloader_log_line(rline);
\t\t}
\t}
\t{
\t\tbb_diag_err_entry errs[HAKIOS_BB_DIAG_ERR_CAP];
\t\tbb_diag_bad_svc_entry bads[HAKIOS_BB_DIAG_BAD_SVC_CAP];
\t\tbb_diag_tx_entry txs[HAKIOS_BB_DIAG_LAST_TX_CAP];
\t\tuint32_t err_n = 0U, err_ovf = 0U;
\t\tuint32_t bad_n = 0U, bad_ovf = 0U, bad_total = 0U;
\t\tuint32_t tx_n = 0U;
\t\tuint32_t ctrl_calls = 0U, ctrl_resets = 0U, ctrl_unsup = 0U, ctrl_last = 0U;
\t\tuint64_t ctrl_mgr = 0ULL, ctrl_bb = 0ULL;
\t\tIOLockLock(g_bb->lock);
\t\terr_n = g_bb->diag_err_count;
\t\tif (err_n > HAKIOS_BB_DIAG_ERR_CAP) err_n = HAKIOS_BB_DIAG_ERR_CAP;
\t\terr_ovf = g_bb->diag_err_ovf;
\t\tif (err_n > 0U) memcpy(errs, g_bb->diag_errs, err_n * sizeof(errs[0]));
\t\tbad_n = g_bb->diag_bad_svc_count;
\t\tif (bad_n > HAKIOS_BB_DIAG_BAD_SVC_CAP) bad_n = HAKIOS_BB_DIAG_BAD_SVC_CAP;
\t\tbad_ovf = g_bb->diag_bad_svc_ovf;
\t\tbad_total = g_bb->d97g_bad_svc;
\t\tif (bad_n > 0U) memcpy(bads, g_bb->diag_bad_svcs, bad_n * sizeof(bads[0]));
\t\tctrl_calls = g_bb->ctrl.calls;
\t\tctrl_resets = g_bb->ctrl.resets;
\t\tctrl_unsup = g_bb->ctrl.unsupported;
\t\tctrl_last = g_bb->ctrl.last_unsupported;
\t\tctrl_mgr = g_bb->ctrl.manager_state;
\t\tctrl_bb = g_bb->ctrl.baseband_state;
\t\ttx_n = g_bb->diag_last_tx_count;
\t\tif (tx_n > HAKIOS_BB_DIAG_LAST_TX_CAP) tx_n = HAKIOS_BB_DIAG_LAST_TX_CAP;
\t\tuint32_t tx_start = (g_bb->diag_last_tx_head + HAKIOS_BB_DIAG_LAST_TX_CAP - tx_n) %
\t\t    HAKIOS_BB_DIAG_LAST_TX_CAP;
\t\tfor (uint32_t i = 0U; i < tx_n; i++) {
\t\t\ttxs[i] = g_bb->diag_last_tx[(tx_start + i) % HAKIOS_BB_DIAG_LAST_TX_CAP];
\t\t}
\t\tIOLockUnlock(g_bb->lock);

\t\tchar dline[320];
\t\tsize_t pos = 0U;
\t\tint w = snprintf(dline, sizeof(dline),
\t\t    "D96q ctl_bad phase=%u total=%u ovf=%u ctrl(calls=%u,resets=%u,unsup=%u,last=%u,mgr=0x%llx,bb=0x%llx) svcs(",
\t\t    phase, (unsigned)bad_total, (unsigned)bad_ovf,
\t\t    (unsigned)ctrl_calls, (unsigned)ctrl_resets, (unsigned)ctrl_unsup, (unsigned)ctrl_last,
\t\t    (unsigned long long)ctrl_mgr, (unsigned long long)ctrl_bb);
\t\tif (w > 0) pos = ((size_t)w < sizeof(dline)) ? (size_t)w : (sizeof(dline) - 1U);
\t\tfor (uint32_t i = 0U; i < bad_n && pos + 12U < sizeof(dline); i++) {
\t\t\tw = snprintf(dline + pos, sizeof(dline) - pos, "%s%02x:%u",
\t\t\t    (i > 0U) ? "," : "", (unsigned)bads[i].svc, (unsigned)bads[i].count);
\t\t\tif (w <= 0) break;
\t\t\tpos += ((size_t)w < sizeof(dline) - pos) ? (size_t)w : (sizeof(dline) - pos - 1U);
\t\t}
\t\tif (pos + 3U < sizeof(dline)) {
\t\t\tdline[pos++] = ')';
\t\t\tdline[pos++] = '\\n';
\t\t\tdline[pos] = '\\0';
\t\t}
\t\tloader_log_line(dline);

\t\tif (err_n == 0U) {
\t\t\tsnprintf(dline, sizeof(dline), "D96p qmi_err phase=%u uniq=0 ovf=%u\\n",
\t\t\t    phase, (unsigned)err_ovf);
\t\t\tloader_log_line(dline);
\t\t} else {
\t\t\tfor (uint32_t base_i = 0U; base_i < err_n; base_i += 8U) {
\t\t\t\tuint32_t end_i = (base_i + 8U < err_n) ? (base_i + 8U) : err_n;
\t\t\t\tpos = 0U;
\t\t\t\tw = snprintf(dline, sizeof(dline), "D96p qmi_err phase=%u idx=%u..%u/%u ovf=%u",
\t\t\t\t    phase, (unsigned)(base_i + 1U), (unsigned)end_i, (unsigned)err_n,
\t\t\t\t    (unsigned)err_ovf);
\t\t\t\tif (w > 0) pos = ((size_t)w < sizeof(dline)) ? (size_t)w : (sizeof(dline) - 1U);
\t\t\t\tfor (uint32_t i = base_i; i < end_i && pos + 20U < sizeof(dline); i++) {
\t\t\t\t\tchar tag = (errs[i].dir == 2U) ? 'L' : 'M';
\t\t\t\t\tw = snprintf(dline + pos, sizeof(dline) - pos, " %c%02x:%04x=%x*%u",
\t\t\t\t\t    tag, (unsigned)errs[i].svc, (unsigned)errs[i].msg_id,
\t\t\t\t\t    (unsigned)errs[i].qmi_err, (unsigned)errs[i].count);
\t\t\t\t\tif (w <= 0) break;
\t\t\t\t\tpos += ((size_t)w < sizeof(dline) - pos) ? (size_t)w : (sizeof(dline) - pos - 1U);
\t\t\t\t}
\t\t\t\tif (pos + 2U < sizeof(dline)) {
\t\t\t\t\tdline[pos++] = '\\n';
\t\t\t\t\tdline[pos] = '\\0';
\t\t\t\t}
\t\t\t\tloader_log_line(dline);
\t\t\t}
\t\t}

\t\tif (tx_n == 0U) {
\t\t\tsnprintf(dline, sizeof(dline), "D96r last_tx phase=%u n=0\\n", phase);
\t\t\tloader_log_line(dline);
\t\t} else {
\t\t\tfor (uint32_t base_i = 0U; base_i < tx_n; base_i += 8U) {
\t\t\t\tuint32_t end_i = (base_i + 8U < tx_n) ? (base_i + 8U) : tx_n;
\t\t\t\tpos = 0U;
\t\t\t\tw = snprintf(dline, sizeof(dline), "D96r last_tx phase=%u idx=%u..%u/%u",
\t\t\t\t    phase, (unsigned)(base_i + 1U), (unsigned)end_i, (unsigned)tx_n);
\t\t\t\tif (w > 0) pos = ((size_t)w < sizeof(dline)) ? (size_t)w : (sizeof(dline) - 1U);
\t\t\t\tfor (uint32_t i = base_i; i < end_i && pos + 18U < sizeof(dline); i++) {
\t\t\t\t\tchar tag = (txs[i].dir == 2U) ? 'L' : 'T';
\t\t\t\t\tif (txs[i].qmi_err != 0U) {
\t\t\t\t\t\tw = snprintf(dline + pos, sizeof(dline) - pos, " %c%02x:%04x=%x",
\t\t\t\t\t\t    tag, (unsigned)txs[i].svc, (unsigned)txs[i].msg_id,
\t\t\t\t\t\t    (unsigned)txs[i].qmi_err);
\t\t\t\t\t} else {
\t\t\t\t\t\tw = snprintf(dline + pos, sizeof(dline) - pos, " %c%02x:%04x",
\t\t\t\t\t\t    tag, (unsigned)txs[i].svc, (unsigned)txs[i].msg_id);
\t\t\t\t\t}
\t\t\t\t\tif (w <= 0) break;
\t\t\t\t\tpos += ((size_t)w < sizeof(dline) - pos) ? (size_t)w : (sizeof(dline) - pos - 1U);
\t\t\t\t}
\t\t\t\tif (pos + 2U < sizeof(dline)) {
\t\t\t\t\tdline[pos++] = '\\n';
\t\t\t\t\tdline[pos] = '\\0';
\t\t\t\t}
\t\t\t\tloader_log_line(dline);
\t\t\t}
\t\t}
\t}
}
'''
    return base.replace_once(
        source,
        '\t\t\tsnprintf(rline, sizeof(rline), "D96m radio phase=%u %s\\n", phase, rst);\n'
        '\t\t\tloader_log_line(rline);\n'
        '\t\t}\n'
        '\t}\n'
        '}\n',
        snap_diag,
    )


def ssr_uim_modem_source(source):
    source = kp.modem_source(source)
    source = base.replace_once(
        source,
        '/* One-shot: mark attempted BEFORE sending (and persist across SSR) so failure is NEVER retried */',
        '/* Latch before sending. Only a confirmed session is eligible for recovery across SSR. */',
    )
    restart = '\t\t\tif (can_restart) {\n'
    stats = '\t\t\t\tmpss_m1_sync_stats(ctx, "ssr_restarting",'
    recovery = (
        '\t\t\t\tif (ctx->d97i.enabled) {\n'
        '\t\t\t\t\tconst struct mpss_m2_uim_state *uim = &ctx->m2.uim;\n'
        '\t\t\t\t\tif (uim->prov_resp_rx && uim->prov_res == 0 && uim->prov_err == 0) {\n'
        '\t\t\t\t\t\tctx->m2_prov_attempted_ever = false;\n'
        '\t\t\t\t\t\tsay("D97i SSR UIM session recovery armed\\n");\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\tmemset(&ctx->d97i, 0, sizeof(ctx->d97i));\n'
        '\t\t\t\t}\n'
    )
    return base.replace_once(source, restart + stats, restart + recovery + stats)


def bsp_prov_qmux_source(source, *, ap_ims=False):
    """Apply Wave 76 QMUX alignment on top of the NAS 0x0033 patch."""
    source = patch_source(source)
    source = base.replace_once(
        source,
        'static const char k_dada_wave76_nas_marker[] __attribute__((used)) =\n'
        '    "HakiosBaseband: Wave76 NAS33";\n',
        'static const char k_dada_wave76_nas_marker[] __attribute__((used)) =\n'
        '    "HakiosBaseband: Wave76 NAS33";\n'
        'static const char k_dada_bsp_prov_fix_marker[] __attribute__((used)) =\n'
        f'    "{(AP_BSP_MARKER if ap_ims else BSP_PROV_FIX_MARKER).decode()}";\n',
    )
    # Annibale observed kCardProvisionedStateProvisioned on 23G90 with wire 2
    # for slot one. Keep the legacy build and slot two on their previous mapping.
    primary_status = 'provisioned' if ap_ims else 'card_provisioned'
    source = base.replace_once(
        source,
        '\tuint8_t activated = 0U;     /* bsp::ActivationState::kActivated */\n'
        '\tuint8_t provisioned = 2U;   /* kProvisioned / kCardProvisionedStateProvisioned */\n'
        '\tuint8_t yes = 1U;           /* DsdsAllowed / NrAllowed / SlotIsAccepted */\n'
        '\tuint8_t no = 0U;            /* SlotIsEmbedded / SlotIsBootstrap */\n'
        '\n'
        '\tif (q == NULL || q->act_registered == 0U || out == NULL) {\n'
        '\t\treturn 0U;\n'
        '\t}\n'
        '\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x01U, &activated, 1U);\n'
        '\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x4FU, &provisioned, 1U);\n'
        '\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x50U, &provisioned, 1U);\n'
        '\tif (((q->iccid_valid_mask | q->imsi_valid_mask) & 0x02U) != 0U) {\n'
        '\t\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x51U, &provisioned, 1U);\n'
        '\t}\n',
        '\tuint8_t activated = 0U;         /* bsp::ActivationState::kActivated */\n'
        '\tuint8_t provisioned = 2U;       /* legacy TLV 0x4F: kProvisioned */\n'
        '\tuint8_t card_provisioned = 3U;  /* legacy per-slot mapping */\n'
        '\tuint8_t yes = 1U;               /* DsdsAllowed / NrAllowed / SlotIsAccepted */\n'
        '\tuint8_t no = 0U;                /* SlotIsEmbedded / SlotIsBootstrap */\n'
        '\n'
        '\tif (q == NULL || q->act_registered == 0U || out == NULL) {\n'
        '\t\treturn 0U;\n'
        '\t}\n'
        '\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x01U, &activated, 1U);\n'
        '\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x4FU, &provisioned, 1U);\n'
        f'\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x50U, &{primary_status}, 1U);\n'
        '\tif (((q->iccid_valid_mask | q->imsi_valid_mask) & 0x02U) != 0U) {\n'
        '\t\tw += qmi_tlv_put(tlvs + w, (uint32_t)sizeof(tlvs) - w, 0x51U, &card_provisioned, 1U);\n'
        '\t}\n',
    )
    source = base.replace_once(
        source,
        '\t} else if (service == HAKIOS_BB_SVC_MFSE) {\n'
        '\t\tresp_err = (msg_id == 0x0800U) ? HAKIOS_BB_QMI_ERR_NONE : HAKIOS_BB_QMI_ERR_NOT_SUPPORTED;\n'
        '\t\tl0 = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, msg_id,\n'
        '\t\t    service, cid, resp_err, NULL, 0U, host_buf0, host_room);\n'
        '\t} else {\n',
        '\t} else if (service == HAKIOS_BB_SVC_MFSE) {\n'
        '\t\tresp_err = (msg_id == 0x0800U) ? HAKIOS_BB_QMI_ERR_NONE : HAKIOS_BB_QMI_ERR_NOT_SUPPORTED;\n'
        '\t\tl0 = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, msg_id,\n'
        '\t\t    service, cid, resp_err, NULL, 0U, host_buf0, host_room);\n'
        '\t} else if (service == HAKIOS_BB_SVC_ELQM) {\n'
        '\t\tresp_err = (msg_id == 0x0001U || msg_id == 0x0003U) ?\n'
        '\t\t    HAKIOS_BB_QMI_ERR_NONE : HAKIOS_BB_QMI_ERR_NOT_SUPPORTED;\n'
        '\t\tl0 = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, msg_id,\n'
        '\t\t    service, cid, resp_err, NULL, 0U, host_buf0, host_room);\n'
        '\t} else {\n',
    )
    source = base.replace_once(
        source,
        '\t\tcase 0xA0U: case 0xA1U: case 0xA2U: case 0xA3U:\n'
        '\t\tcase 0xA4U: case 0xA6U: case 0xAFU: case 0xB0U:\n'
        '\t\tcase 0xB2U: case 0xC0U: case 0xD1U: case 0xE0U:\n',
        '\t\tcase 0xA0U: case 0xA1U: case 0xA2U: case 0xA3U:\n'
        '\t\tcase 0xA4U: case 0xA6U: case 0xA8U: case 0xAFU:\n'
        '\t\tcase 0xB0U: case 0xB2U: case 0xC0U: case 0xD0U:\n'
        '\t\tcase 0xD1U: case 0xE0U:\n',
    )
    source = base.replace_once(
        source,
        '\tuint32_t reg0 = __atomic_load_n(&g_bb_radio_obs.reg_state[0], __ATOMIC_ACQUIRE);\n'
        '\tuint32_t srv0 = __atomic_load_n(&g_bb_radio_obs.srv_status[0], __ATOMIC_ACQUIRE);\n',
        '\tuint32_t reg0 = __atomic_load_n(&g_bb_radio_obs.reg_state[0], __ATOMIC_ACQUIRE);\n'
        '\tuint32_t srv0 = __atomic_load_n(&g_bb_radio_obs.srv_status[0], __ATOMIC_ACQUIRE);\n'
        '\tuint32_t dom0 = __atomic_load_n(&g_bb_radio_obs.srv_domain[0], __ATOMIC_ACQUIRE);\n',
    )
    return base.replace_once(
        source,
        '\t    "sub0(reg=%u,srv=%u,rat=%s,endc=%u/%u,obs=%u) "\n'
        '\t    "sub1(reg=%u,srv=%u,rat=%s) "\n'
        '\t    "sig(obs=%u,lte=%s,nr=%s,bars=%u) dms(op=%d,obs=%u)%s%s%s",\n'
        '\t    slots, pres, rdy, uobs,\n'
        '\t    reg0, srv0, qmux_radio_rat_name(rat0), endc0, dcnr0, nobs0,\n',
        '\t    "sub0(reg=%u,srv=%u,dom=%u,rat=%s,endc=%u/%u,obs=%u) "\n'
        '\t    "sub1(reg=%u,srv=%u,rat=%s) "\n'
        '\t    "sig(obs=%u,lte=%s,nr=%s,bars=%u) dms(op=%d,obs=%u)%s%s%s",\n'
        '\t    slots, pres, rdy, uobs,\n'
        '\t    reg0, srv0, dom0, qmux_radio_rat_name(rat0), endc0, dcnr0, nobs0,\n',
    )


def apply_audio_e1_ok(source):
    """Align AUDIO (0xE1) local replies with open-source QcomBaseband (reply OK to all requests)."""
    source = base.replace_once(
        source,
        'static const char k_dada_wave76_nas_marker[] __attribute__((used)) =\n'
        '    "HakiosBaseband: Wave76 NAS33";\n',
        'static const char k_dada_wave76_nas_marker[] __attribute__((used)) =\n'
        '    "HakiosBaseband: Wave76 NAS33";\n'
        'static const char k_dada_audio_e1_ok_marker[] __attribute__((used)) =\n'
        '    "HakiosBaseband: AUDIO-E1-ALL-OK";\n',
    )
    return base.replace_once(
        source,
        '\t} else if (service == HAKIOS_BB_SVC_AUDIO) {\n'
        '\t\tswitch (msg_id) {\n'
        '\t\tcase 0x0038U: /* NotifyIpVersion */\n'
        '\t\tcase 0x0033U: /* SendCallEvent */\n'
        '\t\tcase 0x0034U: /* CodecChangeCbRegister */\n'
        '\t\tcase 0x003BU: /* SetVoiceMute */\n'
        '\t\tcase 0x0023U: /* SetSourceGain */\n'
        '\t\tcase 0x002FU: /* GetVocoderType */\n'
        '\t\t\tl0 = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, msg_id,\n'
        '\t\t\t    service, cid, HAKIOS_BB_QMI_ERR_NONE, NULL, 0U, host_buf0, host_room);\n'
        '\t\t\tbreak;\n'
        '\t\tdefault:\n'
        '\t\t\tresp_err = HAKIOS_BB_QMI_ERR_NOT_SUPPORTED;\n'
        '\t\t\tl0 = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, msg_id,\n'
        '\t\t\t    service, cid, resp_err, NULL, 0U, host_buf0, host_room);\n'
        '\t\t\tbreak;\n'
        '\t\t}\n',
        '\t} else if (service == HAKIOS_BB_SVC_AUDIO) {\n'
        '\t\tl0 = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, msg_id,\n'
        '\t\t    service, cid, HAKIOS_BB_QMI_ERR_NONE, NULL, 0U, host_buf0, host_room);\n',
    )


def apply_ps_cs_domain(source):
    """Bridge PS-only LTE/NR5G NAS service domain to CS_PS on host-bound frames."""
    # LTE System Info is 0x19 in both the response and the indication.
    # 0x18 belongs to WCDMA even when LTE is the registered service.
    source = base.replace_once(
        source,
        'uint8_t dom_tlv = (n_srv == 2U) ? (is_ind ? 0x4DU : 0x4BU) : 0x18U;',
        'uint8_t dom_tlv = (n_srv == 2U) ? (is_ind ? 0x4DU : 0x4BU) :\n'
        '\t\t\t    (l_srv == 2U ? 0x19U : (w_srv == 2U ? 0x18U : 0x17U));',
    )
    source = base.replace_once(
        source,
        'static const char k_dada_wave76_nas_marker[] __attribute__((used)) =\n'
        '    "HakiosBaseband: Wave76 NAS33";\n',
        'static const char k_dada_wave76_nas_marker[] __attribute__((used)) =\n'
        '    "HakiosBaseband: Wave76 NAS33";\n'
        'static const char k_dada_ps_cs_domain_marker[] __attribute__((used)) =\n'
        '    "HakiosBaseband: NAS-PS-CS-DOMAIN";\n'
        'static uint32_t g_bb_ps_cs_patched;\n',
    )
    source = base.replace_once(
        source,
        '\tint n = snprintf(buf, cap,\n',
        '\tuint32_t domp = __atomic_load_n(&g_bb_ps_cs_patched, __ATOMIC_ACQUIRE);\n'
        '\tint n = snprintf(buf, cap,\n',
    )
    source = base.replace_once(
        source,
        '\t    "sig(obs=%u,lte=%s,nr=%s,bars=%u) dms(op=%d,obs=%u)%s%s%s",\n',
        '\t    "sig(obs=%u,lte=%s,nr=%s,bars=%u) dms(op=%d,obs=%u) domp=%u%s%s%s",\n',
    )
    source = base.replace_once(
        source,
        '\t    sobs, lte_s, nr_s, bars, (int)dop, dobs, drp_s, wms_s, jit_s);\n',
        '\t    sobs, lte_s, nr_s, bars, (int)dop, dobs, domp, drp_s, wms_s, jit_s);\n',
    )
    helper = (
        '\n'
        'static uint8_t *\n'
        'qmux_tlv_find_mut(uint8_t *tlvs, uint32_t tlv_len, uint8_t tag, uint16_t *out_len)\n'
        '{\n'
        '\tuint32_t pos = 0U;\n'
        '\twhile (pos + 3U <= tlv_len) {\n'
        '\t\tuint8_t t = tlvs[pos];\n'
        '\t\tuint16_t l = bb_rd16(tlvs + pos + 1U);\n'
        '\t\tif (pos + 3U + (uint32_t)l > tlv_len) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tif (t == tag) {\n'
        '\t\t\tif (out_len != NULL) {\n'
        '\t\t\t\t*out_len = l;\n'
        '\t\t\t}\n'
        '\t\t\treturn tlvs + pos + 3U;\n'
        '\t\t}\n'
        '\t\tpos += 3U + (uint32_t)l;\n'
        '\t}\n'
        '\treturn NULL;\n'
        '}\n'
        '\n'
        'static bool\n'
        'qmux_nas_promote_ps_domain(uint8_t *tlvs, uint32_t tlv_len, uint8_t tag)\n'
        '{\n'
        '\tuint16_t vl = 0U;\n'
        '\tuint8_t *v = qmux_tlv_find_mut(tlvs, tlv_len, tag, &vl);\n'
        '\tif (v != NULL && vl >= 2U && v[0] != 0U && v[1] == 2U) {\n'
        '\t\tv[1] = 3U;\n'
        '\t\treturn true;\n'
        '\t}\n'
        '\treturn false;\n'
        '}\n'
        '\n'
        'static bool\n'
        'qmux_nas_patch_ps_domain_tlvs(uint8_t flags, uint16_t msg_id, uint8_t *tlvs, uint32_t tlv_len)\n'
        '{\n'
        '\tif (tlvs == NULL || !qmi_tlv_stream_valid(tlvs, tlv_len)) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tbool patched = false;\n'
        '\tif (msg_id == QMUX_NAS_MSG_SYS_INFO || msg_id == QMUX_NAS_MSG_SYS_IND) {\n'
        '\t\tbool is_ind = (flags == HAKIOS_BB_QMI_FLAG_IND);\n'
        '\t\tuint16_t vl = 0U;\n'
        '\t\tuint8_t *v;\n'
        '\t\tuint8_t l_srv = 0xFFU, n_srv = 0xFFU;\n'
        '\t\tif ((v = qmux_tlv_find_mut(tlvs, tlv_len, 0x14U, &vl)) != NULL && vl >= 1U) {\n'
        '\t\t\tl_srv = v[0];\n'
        '\t\t}\n'
        '\t\tuint8_t nr_srv_tlv = is_ind ? 0x4CU : 0x4AU;\n'
        '\t\tv = qmux_tlv_find_mut(tlvs, tlv_len, nr_srv_tlv, &vl);\n'
        '\t\tif (v == NULL && msg_id == QMUX_NAS_MSG_SYS_INFO && is_ind) {\n'
        '\t\t\tv = qmux_tlv_find_mut(tlvs, tlv_len, 0x4AU, &vl);\n'
        '\t\t}\n'
        '\t\tif (v != NULL && vl >= 1U) {\n'
        '\t\t\tn_srv = v[0];\n'
        '\t\t}\n'
        '\t\tif (l_srv == 2U) {\n'
        '\t\t\tpatched |= qmux_nas_promote_ps_domain(tlvs, tlv_len, 0x19U);\n'
        '\t\t}\n'
        '\t\tif (n_srv == 2U) {\n'
        '\t\t\tuint8_t nr_dom_tlv = is_ind ? 0x4DU : 0x4BU;\n'
        '\t\t\tbool nr_hit = qmux_nas_promote_ps_domain(tlvs, tlv_len, nr_dom_tlv);\n'
        '\t\t\tif (!nr_hit && msg_id == QMUX_NAS_MSG_SYS_INFO && is_ind) {\n'
        '\t\t\t\tnr_hit = qmux_nas_promote_ps_domain(tlvs, tlv_len, 0x4BU);\n'
        '\t\t\t}\n'
        '\t\t\tpatched |= nr_hit;\n'
        '\t\t}\n'
        '\t} else if (msg_id == QMUX_NAS_MSG_SERVING) {\n'
        '\t\tuint16_t vl = 0U;\n'
        '\t\tuint8_t *v = qmux_tlv_find_mut(tlvs, tlv_len, 0x01U, &vl);\n'
        '\t\tif (v != NULL && vl >= 5U && (uint32_t)vl == 5U + (uint32_t)v[4] &&\n'
        '\t\t    v[0] == 1U && v[1] != 1U && v[2] == 1U) {\n'
        '\t\t\tv[1] = 1U;\n'
        '\t\t\tpatched = true;\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn patched;\n'
        '}\n'
    )
    source = base.replace_once(
        source,
        'uint32_t\nhakios_bb_qmux_nas_ind_targets(',
        helper + '\nuint32_t\nhakios_bb_qmux_nas_ind_targets(',
    )
    source = base.replace_once(
        source,
        '\t\t\t\t\t\t} else if (err == 0x0003U &&\n',
        '\t\t\t\t\t\t} else if ((err == 0x0003U || err == 0x004AU) &&\n',
    )
    source = base.replace_once(
        source,
        '\t\t\t\t\t\t\t\tr.evt_ms_b = 0x83U; /* bit7=synthesized from 0x0003 */\n'
        '\t\t\t\t\t\t\t}\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t}\n',
        '\t\t\t\t\t\t\t\tr.evt_ms_b = 0x83U; /* bit7=synthesized from 0x0003/0x004A */\n'
        '\t\t\t\t\t\t\t}\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t} else if (res == 0U &&\n'
        '\t\t\t\t\t    (sdu_msg == QMUX_NAS_MSG_SYS_INFO || sdu_msg == QMUX_NAS_MSG_SERVING)) {\n'
        '\t\t\t\t\t\tif (qmux_nas_patch_ps_domain_tlvs(sdu_flags, sdu_msg,\n'
        '\t\t\t\t\t\t    host_buf0 + HAKIOS_BB_QMUX_HDR_LEN + HAKIOS_BB_QMI_SDU_HDR_LEN,\n'
        '\t\t\t\t\t\t    sdu_tlen)) {\n'
        '\t\t\t\t\t\t\t__atomic_fetch_add(&g_bb_ps_cs_patched, 1U, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t}\n',
    )
    return base.replace_once(
        source,
        '\t\t\t\t\tr.evt_ms_b = pmask;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n',
        '\t\t\t\t\tr.evt_ms_b = pmask;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else if (tlvs_ok &&\n'
        '\t\t\t    (sdu_msg == QMUX_NAS_MSG_SYS_IND || sdu_msg == QMUX_NAS_MSG_SYS_INFO ||\n'
        '\t\t\t     sdu_msg == QMUX_NAS_MSG_SERVING)) {\n'
        '\t\t\t\tif (qmux_nas_patch_ps_domain_tlvs(sdu_flags, sdu_msg,\n'
        '\t\t\t\t    host_buf0 + HAKIOS_BB_QMUX_HDR_LEN + HAKIOS_BB_QMI_SDU_HDR_LEN,\n'
        '\t\t\t\t    sdu_tlen)) {\n'
        '\t\t\t\t\t__atomic_fetch_add(&g_bb_ps_cs_patched, 1U, __ATOMIC_RELAXED);\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n',
    )


def apply_lic_service(source, qtee=False):
    """Host QMI License service 0x423 (1059) on APPS QRTR."""
    source = base.replace_once(
        source,
        '#define QMI_SVC_TFTP                4096U\n',
        '#define QMI_SVC_TFTP                4096U\n'
        '#define QMI_SVC_LIC                 0x423U      /* 1059: Smart Transmit license service */\n'
        '#define QMI_LIC_INST_WORD           0x00000001U /* ver=1, inst=0 */\n'
        '#define QMI_LIC_REQ_0020            0x0020U\n'
        '#define QMI_LIC_REQ_0021            0x0021U\n',
    )
    source = base.replace_once(
        source,
        '#define QRTR_LOCAL_PORT_SERVREG     0x4014U\n',
        '#define QRTR_LOCAL_PORT_SERVREG     0x4014U\n'
        '#define QRTR_LOCAL_PORT_LIC         0x401CU\n',
    )
    lic_impl = dada_qtee.LIC_ASYNC_IMPL if qtee else '''/* ---- 3b. M1 QMI License server (QRTR svc 0x423 / 1059, v1 inst 0) ---- */

struct mpss_m1_lic {
\tmpss_m1_qmi_tx_fn tx;
\tmpss_m1_log_fn    log;
\tvoid             *ctx;
\tuint32_t          rx_cnt;
\tuint16_t          last_msg;
\tuint16_t          last_len;
\tuint8_t           last_sec;
};

static void
mpss_m1_lic_init(struct mpss_m1_lic *l, mpss_m1_qmi_tx_fn tx, mpss_m1_log_fn log, void *ctx)
{
\tmemset(l, 0, sizeof(*l));
\tl->tx = tx;
\tl->log = log;
\tl->ctx = ctx;
}

static void
mpss_m1_lic_handle_req(struct mpss_m1_lic *l, uint32_t src_node, uint32_t src_port,
    uint16_t txn, uint16_t msg_id, const uint8_t *tlvs, uint32_t tlv_len)
{
\tuint8_t out[64];
\tuint32_t pos = 7U;
\tconst uint8_t *v = NULL;
\tuint16_t vl = 0U;
\tuint16_t tx_id = 0U;
\tuint16_t buf_len = 0U;
\tuint8_t is_sec = 0U;

\tif (l == NULL) {
\t\treturn;
\t}
\tl->rx_cnt++;
\tl->last_msg = msg_id;
\tif (m1_tlv_find(tlvs, tlv_len, 0x02U, &v, &vl) && vl == 2U) {
\t\ttx_id = (uint16_t)v[0] | (uint16_t)((uint16_t)v[1] << 8);
\t}
\tif (m1_tlv_find(tlvs, tlv_len, 0x03U, &v, &vl) && vl == 1U) {
\t\tis_sec = v[0];
\t}
\tif (m1_tlv_find(tlvs, tlv_len, 0x04U, &v, &vl) && vl >= 2U) {
\t\tbuf_len = (uint16_t)v[0] | (uint16_t)((uint16_t)v[1] << 8);
\t}
\tl->last_sec = is_sec;
\tl->last_len = buf_len;
\tif (l->rx_cnt <= 8U) {
\t\tchar lbuf[160];
\t\tsnprintf(lbuf, sizeof(lbuf),
\t\t    "mpss-m1:   lic req#%u msg=0x%x tx=%u sec=%u len=%u\\n",
\t\t    l->rx_cnt, (unsigned)msg_id, (unsigned)tx_id, (unsigned)is_sec, (unsigned)buf_len);
\t\tm1_log_line(l->log, l->ctx, lbuf);
\t}

\tif (msg_id != QMI_LIC_REQ_0020 && msg_id != QMI_LIC_REQ_0021) {
\t\t(void)m1_tlv_put_result(out, sizeof(out), &pos, 1U, 94U);
\t\t(void)m1_send_qmi(l->tx, l->ctx, QRTR_LOCAL_PORT_LIC, src_node, src_port,
\t\t    QMI_FLAG_RESP, txn, msg_id, out, pos);
\t\treturn;
\t}

\t(void)m1_tlv_put_result(out, sizeof(out), &pos, 0U, 0U);
\t(void)m1_tlv_put_u32(out, sizeof(out), &pos, 0x10U, 0U);
\t(void)m1_send_qmi(l->tx, l->ctx, QRTR_LOCAL_PORT_LIC, src_node, src_port,
\t    QMI_FLAG_RESP, txn, msg_id, out, pos);

\tpos = 7U;
\t{
\t\tuint8_t tx_le[2] = { (uint8_t)(tx_id & 0xFFU), (uint8_t)(tx_id >> 8) };
\t\tuint8_t buf_valid = 0U;
\t\tuint8_t empty_len[2] = { 0U, 0U };
\t\t(void)m1_tlv_put_u32(out, sizeof(out), &pos, 0x01U, 0U);
\t\t(void)m1_tlv_put(out, sizeof(out), &pos, 0x02U, tx_le, sizeof(tx_le));
\t\t(void)m1_tlv_put(out, sizeof(out), &pos, 0x03U, &buf_valid, sizeof(buf_valid));
\t\t(void)m1_tlv_put(out, sizeof(out), &pos, 0x04U, empty_len, sizeof(empty_len));
\t}
\t(void)m1_send_qmi(l->tx, l->ctx, QRTR_LOCAL_PORT_LIC, src_node, src_port,
\t    QMI_FLAG_IND, 0U, QMI_LIC_REQ_0020, out, pos);
}

'''
    source = base.replace_once(
        source,
        '/* ---- 4. M1 SERVREG_NOTIF client (QRTR svc 66, v1 inst 180) ---- */\n',
        lic_impl + '\n/* ---- 4. M1 SERVREG_NOTIF client (QRTR svc 66, v1 inst 180) ---- */\n',
    )
    if qtee:
        source = dada_qtee.apply_modem_drain(source)
    source = base.replace_once(
        source,
        '\tstruct mpss_m1_ssreq     ssreq;\n',
        '\tstruct mpss_m1_ssreq     ssreq;\n'
        '\tstruct mpss_m1_lic       lic;\n',
    )
    source = base.replace_once(
        source,
        '\t} core_svcs[4] = {\n'
        '\t\t{ QMI_SVC_PD_MAPPER, QMI_PDMAP_INST_WORD, QRTR_LOCAL_PORT_PDMAP },\n'
        '\t\t{ QMI_SVC_RMTFS,     QMI_RMTFS_INST_WORD, QRTR_LOCAL_PORT_RMTFS },\n'
        '\t\t{ QMI_SVC_DHMS,      QMI_DHMS_INST_WORD,  QRTR_LOCAL_PORT_DHMS  },\n'
        '\t\t{ QMI_SVC_SSREQ,     QMI_SSREQ_INST_WORD, QRTR_LOCAL_PORT_SSREQ },\n'
        '\t};\n'
        '\tuint32_t core_ok = 0U, tftp_ok = 0U, ipa_ok = 0U;\n'
        '\n'
        '\tif (!force && q->servers_announced) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tfor (unsigned i = 0U; i < 4U; i++) {\n',
        '\t} core_svcs[5] = {\n'
        '\t\t{ QMI_SVC_PD_MAPPER, QMI_PDMAP_INST_WORD, QRTR_LOCAL_PORT_PDMAP },\n'
        '\t\t{ QMI_SVC_RMTFS,     QMI_RMTFS_INST_WORD, QRTR_LOCAL_PORT_RMTFS },\n'
        '\t\t{ QMI_SVC_DHMS,      QMI_DHMS_INST_WORD,  QRTR_LOCAL_PORT_DHMS  },\n'
        '\t\t{ QMI_SVC_SSREQ,     QMI_SSREQ_INST_WORD, QRTR_LOCAL_PORT_SSREQ },\n'
        '\t\t{ QMI_SVC_LIC,       QMI_LIC_INST_WORD,   QRTR_LOCAL_PORT_LIC   },\n'
        '\t};\n'
        '\tuint32_t core_ok = 0U, tftp_ok = 0U, ipa_ok = 0U;\n'
        '\n'
        '\tif (!force && q->servers_announced) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tfor (unsigned i = 0U; i < 5U; i++) {\n',
    )
    source = base.replace_once(
        source,
        '\tif (core_ok == 4U && tftp_ok == QRTR_LOCAL_PORT_TFTP_COUNT && (!ctx->ipa_enabled || ipa_ok == 1U)) {\n'
        '\t\tq->servers_announced = true;\n'
        '\t}\n'
        '\tsay("mpss-m1:   QRTR NEW_SERVER -> node %u: core=%u/4 (pd64/rmtfs14/dhms52/ssreq53), tftp4096=%u/16%s\\n",\n',
        '\tif (core_ok == 5U && tftp_ok == QRTR_LOCAL_PORT_TFTP_COUNT && (!ctx->ipa_enabled || ipa_ok == 1U)) {\n'
        '\t\tq->servers_announced = true;\n'
        '\t}\n'
        '\tsay("mpss-m1:   QRTR NEW_SERVER -> node %u: core=%u/5 (pd64/rmtfs14/dhms52/ssreq53/lic1059), tftp4096=%u/16%s\\n",\n',
    )
    source = base.replace_once(
        source,
        '\t\t} else if (h.dst_port == QRTR_LOCAL_PORT_SSREQ && flags == QMI_FLAG_REQ) {\n'
        '\t\t\tmpss_m1_ssreq_handle_req(&ctx->ssreq, h.src_node, h.src_port, txn, msg_id, tlvs, tlv_len);\n',
        '\t\t} else if (h.dst_port == QRTR_LOCAL_PORT_SSREQ && flags == QMI_FLAG_REQ) {\n'
        '\t\t\tmpss_m1_ssreq_handle_req(&ctx->ssreq, h.src_node, h.src_port, txn, msg_id, tlvs, tlv_len);\n'
        '\t\t} else if (h.dst_port == QRTR_LOCAL_PORT_LIC && flags == QMI_FLAG_REQ) {\n'
        '\t\t\tmpss_m1_lic_handle_req(&ctx->lic, h.src_node, h.src_port, txn, msg_id, tlvs, tlv_len);\n',
    )
    source = base.replace_once(
        source,
        '\t\t} else if (svc == QMI_SVC_DHMS) {\n'
        '\t\t\tq->dhms_looked = true;\n'
        '\t\t}\n'
        '\t\tif (q->lookups <= 24U || svc == QMI_SVC_RMTFS || svc == QMI_SVC_PD_MAPPER ||\n'
        '\t\t    svc == QMI_SVC_DHMS || svc == QMI_SVC_SSREQ || svc == QMI_SVC_TFTP) {\n',
        '\t\t} else if (svc == QMI_SVC_DHMS) {\n'
        '\t\t\tq->dhms_looked = true;\n'
        '\t\t} else if (svc == QMI_SVC_LIC) {\n'
        '\t\t\tstruct mpss_qrtr_ctrl ns = {\n'
        '\t\t\t\t.cmd = QRTR_PKT_NEW_SERVER,\n'
        '\t\t\t\t.w = { QMI_SVC_LIC, QMI_LIC_INST_WORD, QRTR_NODE_APPS, QRTR_LOCAL_PORT_LIC },\n'
        '\t\t\t};\n'
        '\t\t\t(void)qrtr_send(g, QRTR_PKT_NEW_SERVER, QRTR_PORT_CTRL, h.src_node, QRTR_PORT_CTRL,\n'
        '\t\t\t    &ns, (uint32_t)sizeof(ns));\n'
        '\t\t}\n'
        '\t\tif (q->lookups <= 24U || svc == QMI_SVC_RMTFS || svc == QMI_SVC_PD_MAPPER ||\n'
        '\t\t    svc == QMI_SVC_DHMS || svc == QMI_SVC_SSREQ || svc == QMI_SVC_TFTP || svc == QMI_SVC_LIC) {\n',
    )
    source = base.replace_once(
        source,
        '\t\tmpss_m1_ssreq_init(&ctx->ssreq, m1_cb_qmi_tx, m1_cb_log, ctx);\n',
        '\t\tmpss_m1_ssreq_init(&ctx->ssreq, m1_cb_qmi_tx, m1_cb_log, ctx);\n'
        '\t\tmpss_m1_lic_init(&ctx->lic, m1_cb_qmi_tx, m1_cb_log, ctx);\n',
    )
    return base.replace_once(
        source,
        '\t\t\t\t\tsay("mpss-m1:   heartbeat +%llus: op_mode=%d(%s) tftp(rrq=%u/%u wrq=%u/%u req=%u) dhms(slabs=%u used=%lluK) rmtfs(r=%u w=%u) servreg(st=0x%x ack=%u)\\n",\n'
        '\t\t\t\t\t    (unsigned long long)((now - t_m1_start) / 1000ULL),\n'
        '\t\t\t\t\t    qmip->dms_op_mode, mpss_m1_dms_op_name(qmip->dms_op_mode),\n'
        '\t\t\t\t\t    ctx->tftp.stats.rrq_cnt, ctx->tftp.stats.rrq_done,\n'
        '\t\t\t\t\t    ctx->tftp.stats.wrq_cnt, ctx->tftp.stats.wrq_done,\n'
        '\t\t\t\t\t    ctx->tftp.stats.requeue_cnt,\n'
        '\t\t\t\t\t    ctx->dhms.active_slabs, (unsigned long long)(ctx->dhms.used_bytes >> 10),\n'
        '\t\t\t\t\t    ctx->rmtfs.rd_ops, ctx->rmtfs.wr_ops,\n'
        '\t\t\t\t\t    ctx->servreg.pd_state, ctx->servreg.ack_cnt);\n',
        '\t\t\t\t\tsay("mpss-m1:   heartbeat +%llus: op_mode=%d(%s) tftp(rrq=%u/%u wrq=%u/%u req=%u) dhms(slabs=%u used=%lluK) rmtfs(r=%u w=%u) servreg(st=0x%x ack=%u) lic=%u\\n",\n'
        '\t\t\t\t\t    (unsigned long long)((now - t_m1_start) / 1000ULL),\n'
        '\t\t\t\t\t    qmip->dms_op_mode, mpss_m1_dms_op_name(qmip->dms_op_mode),\n'
        '\t\t\t\t\t    ctx->tftp.stats.rrq_cnt, ctx->tftp.stats.rrq_done,\n'
        '\t\t\t\t\t    ctx->tftp.stats.wrq_cnt, ctx->tftp.stats.wrq_done,\n'
        '\t\t\t\t\t    ctx->tftp.stats.requeue_cnt,\n'
        '\t\t\t\t\t    ctx->dhms.active_slabs, (unsigned long long)(ctx->dhms.used_bytes >> 10),\n'
        '\t\t\t\t\t    ctx->rmtfs.rd_ops, ctx->rmtfs.wr_ops,\n'
        '\t\t\t\t\t    ctx->servreg.pd_state, ctx->servreg.ack_cnt, ctx->lic.rx_cnt);\n',
    )


def apply_cold_boot_retry(source):
    """Zero DSM1/DSM2 and GLINK SMEM on boot #0 and retry clean cold-boot READY timeouts."""
    source = base.replace_once(source, dr.DSM_OLD, dr.DSM_NEW)
    source = base.replace_once(source, dr.GDESC_OLD, dr.GDESC_NEW)
    source = base.replace_once(
        source,
        '\t/* ---- Bounded SSR boot / resident / recovery loop ---- */\n'
        '\tfor (uint32_t attempt = 0U; ; attempt++) {\n',
        '\t/* ---- Bounded SSR boot / resident / recovery loop ---- */\n'
        '\tuint32_t cold_retries = 0U;\n'
        '\tfor (uint32_t attempt = 0U; ; attempt++) {\n',
    )
    source = base.replace_once(
        source,
        '\t\tctx->proxy_tr.held_mask |= mpss_m1_vote_proxy(attempt == 0U);\n',
        '\t\tctx->proxy_tr.held_mask |= mpss_m1_vote_proxy(attempt == 0U || last_ready_ms < 0);\n',
    )
    return base.replace_once(
        source,
        '\t\t\t\t(void)mpss_m1_wait_ms_leeway(backoff_ms, 0U);\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tbreak;\n'
        '\t}\n'
        '\n'
        'final_cleanup:\n',
        '\t\t\t\t(void)mpss_m1_wait_ms_leeway(backoff_ms, 0U);\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t} else if (ready_ms < 0 && last_ready_ms < 0 && cold_retries < 4U &&\n'
        '\t\t    __atomic_load_n(&mpss_m1_stop_req, __ATOMIC_ACQUIRE) == 0U &&\n'
        '\t\t    shut_core == 0 && shut_dtb == 0 && pas_core_dtb_clear && dsm_unassigned_ok) {\n'
        '\t\t\tcold_retries++;\n'
        '\t\t\tsay("mpss-m1:   cold-boot READY timeout retry %u/4 (shut=%d/%d -> retrying in 800ms)\\n",\n'
        '\t\t\t    cold_retries, shut_core, shut_dtb);\n'
        '\t\t\t(void)mpss_m1_wait_ms_leeway(800U, 0U);\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tbreak;\n'
        '\t}\n'
        '\n'
        'final_cleanup:\n',
    )


def build_modem_transform(*, ssr_uim_recovery=False, lic_service=False, qtee=False, cold_boot_retry=False,
                          cell_en1=False, hs_fix=False, ap_ims=False, pass_ims_pref=False):
    """Compose the requested hakios_nx789j_modem.c source transforms."""
    def transform(source):
        source = ssr_uim_modem_source(source) if ssr_uim_recovery else kp.modem_source(source)
        if lic_service:
            source = apply_lic_service(source, qtee=qtee)
        if cold_boot_retry:
            source = apply_cold_boot_retry(source)
        if cell_en1:
            source = ce.apply_modem(source, base.replace_once, mux=ap.EN1_MUX if ap_ims else 1)
        if hs_fix:
            source = dh.apply_modem(source, base.replace_once)
        if ap_ims:
            source = ap.apply_modem(source, base.replace_once, reserve_en1=cell_en1)
            if pass_ims_pref:
                source = base.replace_once(source, 'uint32_t bb_ims_quiesce = 1U;',
                                           'uint32_t bb_ims_quiesce = 0U;')
        return source
    return transform


def apply_surface_oom_fix(source):
    """Drain kept MiniIOSurface buffers on allocation failure and retry once."""
    drain_helpers = (
        'static uint32_t gSurfaceDrainEvents;\n\n'
        '/* Evict non-busy kept buffers outside gSurfaceKeptLock when shared KVA is tight. */\n'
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
        '}\n\n'
        'static IOBufferMemoryDescriptor *\n'
        'surfaceAllocShared(vm_size_t bytes, IOOptionBits options)\n'
        '{\n'
        '\tIOBufferMemoryDescriptor * memory = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, options, bytes,\n'
        '\t    PAGE_SIZE);\n'
        '\tif (memory == NULL && surfaceMemoryDrainKept() > 0) {\n'
        '\t\tmemory = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, options, bytes, PAGE_SIZE);\n'
        '\t}\n'
        '\treturn memory;\n'
        '}\n\n'
    )
    source = base.replace_once(
        source,
        '/* Memory for a surface: the state page and `bytes` after it, all zeroes. */\n',
        drain_helpers + '/* Memory for a surface: the state page and `bytes` after it, all zeroes. */\n',
    )
    source = base.replace_once(
        source,
        '\t\tmemory = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, kIODirectionInOut | kIOMemoryKernelUserShared, bytes,\n'
        '\t\t    PAGE_SIZE);',
        '\t\tmemory = surfaceAllocShared(bytes, kIODirectionInOut | kIOMemoryKernelUserShared);',
    )
    return base.replace_once(
        source,
        '\t\ts->snapshot = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task,\n'
        '\t\t    kIODirectionInOut | kIOMemoryKernelUserShared | kIOMapWriteCombineCache,\n'
        '\t\t    (vm_size_t) round_page_64((uint64_t) alloc + 4 * (uint64_t) bpr) + PAGE_SIZE, PAGE_SIZE);',
        '\t\ts->snapshot = surfaceAllocShared(\n'
        '\t\t    (vm_size_t) round_page_64((uint64_t) alloc + 4 * (uint64_t) bpr) + PAGE_SIZE,\n'
        '\t\t    kIODirectionInOut | kIOMemoryKernelUserShared | kIOMapWriteCombineCache);',
    )


def apply_compressor_kva_cap(source):
    """Cap in-core VM compressor KVA on 8 GiB+ devices so kmem_data_shared_range stays >2 GiB."""
    return base.replace_once(
        source,
        '\tif (compressor_pool_max_size > max_mem) {\n'
        '\t\tcompressor_pool_max_size = max_mem;\n'
        '\t}\n'
        '\n'
        '\tif (vm_compression_limit == 0) {\n',
        '\tif (compressor_pool_max_size > max_mem) {\n'
        '\t\tcompressor_pool_max_size = max_mem;\n'
        '\t}\n'
        '\n'
        '\t/* Keep in-core compressor KVA bounded (3072 MiB default, 0 disables cap) so shared KVA stays >2 GiB. */\n'
        '\tuint32_t compressor_kva_cap_mb = 3072u;\n'
        '\tPE_parse_boot_argn("vm_compressor_max_mb", &compressor_kva_cap_mb, sizeof(compressor_kva_cap_mb));\n'
        '\tif (compressor_kva_cap_mb >= 512u) {\n'
        '\t\tuint64_t kva_cap_bytes = (uint64_t)compressor_kva_cap_mb << 20;\n'
        '\t\tif (compressor_pool_max_size > kva_cap_bytes) {\n'
        '\t\t\tcompressor_pool_max_size = kva_cap_bytes;\n'
        '\t\t}\n'
        '\t}\n'
        '\n'
        '\tif (vm_compression_limit == 0) {\n',
    )


def apply_ipa_pdp_boot_init(source):
    """Attach pdp_ip0..3 cellular ifnets during bsd_init before launchd/CommCenter start."""
    source = base.replace_once(
        source,
        '#include <sys/redwood_sparse.h>\n',
        '#include <sys/redwood_sparse.h>\n'
        '#include <sys/hakios_ipa_v55.h>\n',
    )
    return base.replace_once(
        source,
        '\t\tredwood_sparse_init();          /* /dev/rsp0, part of an image too big to hold */\n',
        '\t\tredwood_sparse_init();          /* /dev/rsp0, part of an image too big to hold */\n'
        '\t\tstatic const char k_dada_ipa_boot_init_marker[] __attribute__((used)) =\n'
        '\t\t    "Dada bsd_init: hakios_ipa_boot_init";\n'
        '\t\thakios_ipa_boot_init();         /* attach pdp_ip0..3 before launchd/CommCenter */\n',
    )


def build_qmux_transform(*, bsp_prov_fix=False, audio_e1_ok=False, ps_cs_domain=False,
                         cell_en1=False, voice_diag=False, qmi_trace=False, ims_fix=False,
                         ap_ims=False, pass_ims_pref=False):
    """Compose the requested hakios_bb_qmux.c source transforms."""
    if pass_ims_pref and (not ap_ims or ims_fix):
        raise ValueError('--pass-ims-pref requires --ap-ims and conflicts with --ims-fix')

    def transform(source):
        source = bsp_prov_qmux_source(source, ap_ims=ap_ims) if bsp_prov_fix else patch_source(source)
        if audio_e1_ok:
            source = apply_audio_e1_ok(source)
        if ps_cs_domain:
            source = apply_ps_cs_domain(source)
        if cell_en1 or ap_ims:
            source = ce.apply_qmux(source, base.replace_once)
        if voice_diag:
            source = dv.apply_qmux(source, base.replace_once)
        if qmi_trace:
            source = dt.apply_qmux(source, base.replace_once)
        if ims_fix:
            source = di.apply_qmux(source, base.replace_once)
        if ap_ims:
            source = ap.apply_qmux(source, base.replace_once, reserve_en1=cell_en1)
        if pass_ims_pref:
            source = ap.pass_ims_preference(source, base.replace_once)
        return source
    return transform


def build_baseband_transform(*, nas_signal_diag=False, qmi_err_diag=False, ap_ims=False):
    """Compose the requested HakiosBaseband.cpp source transforms."""
    def transform(source):
        source = nas_signal_bridge_source(source) if nas_signal_diag else bridge_source(source)
        if ap_ims:
            source = ap.apply_bridge(source, base.replace_once)
        if qmi_err_diag:
            source = apply_qmi_err_diag(source)
        return source
    return transform


def wifi_rejoin_source(source):
    source = base.replace_once(source, '#include <kern/kalloc.h>', '#include <kern/clock.h>\n#include <kern/kalloc.h>')
    start = source.index('void\nredwood_sta_lost(int error)')
    end = source.index('void\nredwood_sta_refresh_heard', start)
    return source[:start] + r'''void
redwood_sta_lost(int error)
{
    static uint64_t window_start;
    static unsigned retries;
    uint64_t now = mach_absolute_time(), window;
    nanoseconds_to_absolutetime(60ULL * NSEC_PER_SEC, &window);
    lck_mtx_lock(&sta_lock);
    if (!window_start || now - window_start >= window) {
        window_start = now;
        retries = 0;
    }
    /* ev_lost marks the stopped vdev dirty. The normal join worker will
     * refresh the BSS table before attempting the same network again. */
    bool recover = error == ECONNRESET && sta_ops && sta_on && sta_joined &&
        !if_down_suspended && !asked_power && !asked_leave && !asked_join &&
        last_joined.ssid_length && retries < 3;
    sta_joined = false;
    if (recover) {
        retries++;
        asked_join_what = last_joined;
        if_down_rejoin_retry = true;
        asked_join = true;
    }
    lck_mtx_unlock(&sta_lock);
    redwood_apple80211_event(REDWOOD_STA_LINK, error != 0 ? error : ECONNRESET);
    if (recover) {
        redwood_wifi_tell("D130 wifi link lost, rejoining through station worker\n");
        thread_wakeup((event_t)&sta_ops);
    }
}

''' + source[end:]


def rebuild(cache, output, *, ssr_uim_recovery=False, nas_signal_diag=False,
            bsp_prov_fix=False, lic_service=False, qtee=False, cold_boot_retry=False,
            audio_e1_ok=False, qmi_err_diag=False, ps_cs_domain=False,
            surface_oom_fix=False, ipa_pdp_boot_init=False, cell_en1=False,
            hs_fix=False, voice_diag=False, qmi_trace=False, ims_fix=False, native_ims=False,
            call_log=False, ap_ims=False, pass_ims_pref=False, usb_charge=False, panel_idle=False,
            wifi7=False, usb_debug=False, island=False, receiver=False, k90_camera=False):
    if qtee and not lic_service:
        raise ValueError('--qtee requires --lic-service')
    if ap_ims and native_ims:
        raise ValueError('CommCenter and modem IMS cannot both own the IMS connection')
    if ap_ims and not ipa_pdp_boot_init:
        raise ValueError('--ap-ims needs --ipa-pdp-boot-init')
    if call_log and not ipa_pdp_boot_init:
        raise ValueError('--call-log uses the early cellular initialization hook')
    if native_ims and not (cell_en1 and ipa_pdp_boot_init):
        raise ValueError('--native-ims needs the cellular WDS and IPA interface setup')
    if native_ims and ims_fix:
        raise ValueError('Native IMS supplies the primary SIM preference from IMSA')
    xnu = cache / 'xnu-dada-v97i'
    objects = xnu / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
    if sha256((objects / base.KERNEL_NAME).read_bytes()).hexdigest() != base.BASE_KERNEL_SHA:
        raise ValueError('The original V97i build cache does not match')
    if output.exists():
        raise FileExistsError(output)
    tools = cache / 'kernel-build/xnu-deps/host/bin'
    environment = os.environ.copy()
    environment['DADA_XNU_HOST_TOOLS'] = str(tools)
    modem_source = build_modem_transform(
        ssr_uim_recovery=ssr_uim_recovery,
        lic_service=lic_service,
        qtee=qtee,
        cold_boot_retry=cold_boot_retry,
        cell_en1=cell_en1,
        hs_fix=hs_fix,
        ap_ims=ap_ims,
        pass_ims_pref=pass_ims_pref,
    )
    qmux_source = build_qmux_transform(
        bsp_prov_fix=bsp_prov_fix,
        audio_e1_ok=audio_e1_ok,
        ps_cs_domain=ps_cs_domain,
        cell_en1=cell_en1,
        voice_diag=voice_diag,
        qmi_trace=qmi_trace,
        ims_fix=ims_fix,
        ap_ims=ap_ims,
        pass_ims_pref=pass_ims_pref,
    )
    baseband_source = build_baseband_transform(
        nas_signal_diag=nas_signal_diag,
        qmi_err_diag=qmi_err_diag,
        ap_ims=ap_ims,
    )
    with TemporaryDirectory(dir=output.parent, prefix='v97i-radiodiag-') as temp:
        work = Path(temp)
        (work / 'dada_wave76_nas.h').write_bytes(cl.WAVE76_SRC.read_bytes())
        if native_ims:
            native.prepare(work)

        def cellular_init(source):
            if usb_debug:
                source = dada_usb_debug.bsd_init(source)
            if ipa_pdp_boot_init:
                source = apply_ipa_pdp_boot_init(source)
            if call_log:
                header = 'dada_call_log.h'
                (work / header).write_bytes((HERE / header).read_bytes())
                source = base.replace_once(source, 'void\nbsd_init(void)\n{',
                                           '#include "dada_call_log.h"\n\nvoid\nbsd_init(void)\n{')
                source = base.replace_once(source, '\t\thakios_ipa_boot_init();',
                                           '\t\tdada_call_log_init();\n\t\thakios_ipa_boot_init();')
            return source

        def adsp_source(source):
            if usb_charge:
                (work / 'dada_mca_charge.h').write_bytes((HERE / 'dada_mca_charge.h').read_bytes())
            source = dada_charging.adsp_source(source, base.replace_once, usb_telemetry=True,
                                               usb_charge=usb_charge)
            source = dada_cellular.rpmh_source(source, base.replace_once)
            if hs_fix:
                source = dh.apply_adsp(source, base.replace_once)
            return source

        def gauge_source(source):
            source = base.gauge_source(source, True, True)
            if usb_charge:
                source = dada_charging.charge_gauge_source(source, base.replace_once)
            return source

        def torch_source(_source):
            return '#define DADA_TORCH_DEFAULT_MODE 3u\n' + cl.TORCH_SOURCE.read_text()

        def exec_source(source):
            return base.replace_once(
                source, 'static char exec_inject_conf[512];', 'static char exec_inject_conf[4096];')

        def framebuffer_source(source):
            source = base.status_bar_layout_source(source)
            if island:
                source = dada_island.framebuffer(source, (xnu / base.FRAMEBUFFER_SOURCE).parent, work)
            if panel_idle:
                dcs = (xnu / base.FRAMEBUFFER_SOURCE).with_name('MiniFramebufferDCS.inc')
                source = dada_panel_idle.framebuffer_source(source, dcs, work, base.replace_once)
            if usb_debug:
                source = dada_usb_debug.framebuffer(source)
            return source

        if k90_camera:
            k90_camera_source, k90_loader_return_source = dada_camera_k90.prepare_kernel_sources(
                work, base.replace_once)
        def redwood_audio_source(source):
            if receiver:
                source = dada_audio.output(source)
            if k90_camera:
                source = base.replace_once(
                    source,
                    '\tredwood_camera_init();\n',
                    '\t/* Disabled on Dada when K90/OVX9100 camera driver is active. */\n',
                )
            return source

        replacements = [
            (base.SOURCE, base.SOURCE_SHA, base.display_source),
            (base.FRAMEBUFFER_SOURCE, base.FRAMEBUFFER_SHA, framebuffer_source),
            (base.AUDIO_SOURCE, base.AUDIO_SHA, dada_audio.playback if receiver else base.playback_source),
            (base.MODEM_SOURCE, base.MODEM_SHA, modem_source),
            (Path('bsd/dev/redwood_adsp.c'), dada_charging.ADSP_SHA, adsp_source),
            (Path('bsd/dev/hakios_dada_gauge.c'), dada_charging.GAUGE_SHA, gauge_source),
            (base.TORCH_SOURCE, base.TORCH_SHA, torch_source),
            (base.EXEC_SOURCE, base.EXEC_SHA, exec_source),
            (Path('bsd/dev/hakios_dada_camera.c'), dada_camera.CAMERA_SHA,
             k90_camera_source if k90_camera else lambda source: dada_camera.camera_source(source, base.replace_once)),
            (QMUX_SOURCE, QMUX_SOURCE_SHA256, qmux_source),
            (Path('iokit/Kernel/HakiosBaseband.cpp'), BB_SHA, baseband_source),
            (pf.APFS_SOURCE, pf.APFS_SHA, pf.apfs_source),
            (REDWOOD_AUDIO_SOURCE, REDWOOD_AUDIO_SHA, redwood_audio_source),
        ]
        if k90_camera:
            replacements.append((dada_camera_k90.LOADER_RETURN_PATH, dada_camera_k90.LOADER_RETURN_SHA,
                                 k90_loader_return_source))
        if receiver:
            dada_audio.prepare(work)
            replacements.extend(dada_audio.REPLACEMENTS)
        if wifi7:
            replacements.append((Path('bsd/dev/redwood_sta.c'),
                                 '8d9d5cb9f50f288653f4f47bb264b74a89c06933b0ebfdded3a52f3a9bcd9dd7',
                                 wifi_rejoin_source))
        if surface_oom_fix:
            replacements.extend((
                (SURFACE_SOURCE, SURFACE_SHA, apply_surface_oom_fix),
                (COMPRESSOR_SOURCE, COMPRESSOR_SHA, apply_compressor_kva_cap),
            ))
        if usb_debug:
            replacements.extend(dada_usb_debug.REPLACEMENTS)
        if ipa_pdp_boot_init or usb_debug:
            replacements.append((BSD_INIT_SOURCE, BSD_INIT_SHA, cellular_init))
        if cell_en1:
            en1_mux = ap.EN1_MUX if ap_ims else 1
            replacements.append((REDWOOD_NET_SOURCE, REDWOOD_NET_SHA,
                                 lambda source: ce.apply_net(source, base.replace_once, mux=en1_mux)))
        if ap_ims:
            for header in ap.WDS_HEADERS:
                (work / header).write_bytes((HERE / header).read_bytes())
        if cell_en1 or ap_ims:
            def ipa_source(source):
                if cell_en1:
                    source = ce.apply_ipa(source, base.replace_once)
                if ap_ims:
                    source = ap.apply_ipa(source, base.replace_once)
                return source
            replacements.append((IPA_SOURCE, IPA_SHA, ipa_source))
        if native_ims:
            replacements = [(path, digest, native.extend(path, transform, base.replace_once))
                            for path, digest, transform in replacements]

        entries = (objects / 'link.filelist').read_text().splitlines()
        changed = []
        if qtee:
            dada_qtee.prepare_sources(xnu, work)
            replacements.extend((
                (dada_qtee.UFSHC_PATH, dada_qtee.UFSHC_SHA, dada_qtee.ufshc_source),
                (dada_qtee.UFS_PATH, dada_qtee.UFS_SHA, dada_qtee.ufs_source),
            ))
        if usb_debug:
            entries.append(dada_usb_debug.prepare(objects, work, environment))
            changed += ['bsd/dev/redwood_usb_data.c', 'pexpert/qcom_usb_debug.h']
        if qtee:
            entries.append(dada_qtee.compile_object(xnu, objects, work, environment))
            changed += ['bsd/dev/dada_qtee.c', 'bsd/dev/redwood_ufshc.h']
        for relative, digest, transform in replacements:
            old, new = base.compile_replacement(
                xnu, objects, work, relative, digest, transform, environment
            )
            if entries.count(old) != 1:
                raise ValueError(f'Unexpected linker file list for {old}')
            entries[entries.index(old)] = new
            changed.append(str(relative))

        link_list = work / 'link.filelist'
        link_list.write_text('\n'.join(entries) + '\n')
        linker = shlex.split((objects / '.LDFLAGS').read_text().rstrip('\0\n '))
        archives = shlex.split(
            (objects / f'{base.KERNEL_NAME}.link/{base.KERNEL_NAME}.linkarchives').read_text()
        )
        modules = []
        if wifi7:
            index, = [i for i, item in enumerate(archives) if Path(item).name == 'ios26-ath12k-sta-ps.o']
            modules.append(output.parent / 'ios26-ath12k-wifi7.o')
            archives[index] = str(modules[-1])
        if usb_debug:
            modules.append(output.parent / 'libDadaUsbCdc.a')
            archives.append(str(modules[-1]))
        module_hashes = {module.name: sha256(module.read_bytes()).hexdigest() for module in modules}
        auxiliary = ('lastkerneldataconst.o', 'lastkernelconstructor.o', 'nonlto.o', 'version.o')
        linked = work / 'xnu-radiodiag.unstripped'
        subprocess.run(
            [*linker, '-filelist', link_list, *auxiliary, '-o', linked, *archives],
            cwd=objects, env=environment, check=True,
        )
        stripped = work / 'xnu-radiodiag.macho'
        subprocess.run(
            [tools / 'strip', '-S', linked, '-o', stripped],
            cwd=objects, env=environment, check=True,
        )
        assembly = objects / 'osfmk/DEVELOPMENT/machine_routines_asm.o'
        data = base.repair_vectors(stripped.read_bytes(), assembly.read_bytes())

        markers = (
            b'D97c preboot standalone check',
            b'D97c preboot link installed',
            b'D96k qmi phase=%u %s',
            b'D96m radio phase=%u %s',
            b'hakios_bb_qmux_format_radio_stats',
            b'Dada CommCenter bridge bound after MPSS READY',
            KERNEL_MARKER,
        )
        if ssr_uim_recovery:
            markers += (SSR_UIM_RECOVERY_MARKER,)
        if nas_signal_diag:
            markers += (NAS_SIGNAL_DIAG_MARKER, IMS_QUEUE_MARKER)
        if bsp_prov_fix:
            markers += (AP_BSP_MARKER if ap_ims else BSP_PROV_FIX_MARKER, RADIO_DOM_MARKER)
        if lic_service:
            markers += (LIC_ANNOUNCE_MARKER, LIC_REQ_MARKER)
        if qtee:
            markers += dada_qtee.QTEE_MARKERS
        if cold_boot_retry:
            markers += ((b'cold-boot READY timeout retry %u/6' if hs_fix else COLD_RETRY_MARKER),
                        DSM_ZERO_MARKER)
        if hs_fix:
            markers += (dh.HS_MARKER, dh.HS_ITEMS_MARKER, dh.HS_AOP_MARKER, dh.HS_KICK_MARKER)
        if voice_diag:
            markers += (dv.VOICE_REQ_MARKER, dv.VOICE_RSP_MARKER)
        if qmi_trace:
            markers += (dt.TRACE_REQ_MARKER, dt.TRACE_RSP_MARKER, dt.IMS_STATUS_MARKER)
        if audio_e1_ok:
            markers += (AUDIO_E1_OK_MARKER,)
        if qmi_err_diag:
            markers += (QMI_ERR_DIAG_MARKER, CTL_BAD_DIAG_MARKER, LAST_TX_DIAG_MARKER)
        if ps_cs_domain:
            markers += (PS_CS_DOMAIN_MARKER, RADIO_DOMP_MARKER)
        if surface_oom_fix:
            markers += (SURFACE_DRAIN_MARKER, COMPRESSOR_CAP_MARKER)
        if ipa_pdp_boot_init:
            markers += (IPA_PDP_BOOT_MARKER,)
        if cell_en1:
            markers += (CELL_EN1_MARKER,)
        if native_ims:
            markers += native.MARKERS
            changed.extend(native.HEADERS)
        if ap_ims:
            markers += ap.MARKERS
            changed.extend(ap.WDS_HEADERS)
            if cell_en1:
                markers += (f'mux={ap.EN1_MUX} qmap=v%u'.encode(), b'D106 BSP primary')
        if pass_ims_pref:
            markers += (ap.PREFERENCE_MARKER,)
        if receiver:
            markers += (b'D128 route', b'D128 output')
        if k90_camera:
            markers += dada_camera_k90.MARKERS
        if wifi7:
            markers += (b'D124 qdss etb_lp', b'D124 wifi7', b'D124 ADDBA', b'D124 HE BA window=',
                        b'D125 wifi queues ready', b'D125 wifi M2', b'D125 wifi encap=')
        if usb_debug:
            markers += dada_usb_debug.USB_MARKERS
        if panel_idle:
            markers += (b'D123 panel dark=',)
            changed.append('iokit/Kernel/MiniFramebufferDCS.inc')
        if usb_charge:
            markers += (b'D115 MCA held', b'D116 MCA applied', b'D116 MCA write failed',
                        b'D116 MCA stop confirmed=', b'D118 MCA thermal', b'D120 MCA initial profile')
            changed.append('dada_mca_charge.h')
        if call_log:
            markers += (b'D100 telephony log ready', b'D107 cc pdp=', b'D110 cc event=',
                        b'ipt_disconnected', b'D112 SIP method=%s status=', b'D112 SIP method=%s kind=',
                        b'D121 callservicesd disconnect', b'sip_bye_cseq')
            changed.append('dada_call_log.h')
        missing = [m for m in markers if m not in data]
        if missing:
            raise ValueError(f'Compiled kernel is missing markers: {missing!r}')
        with output.open('xb') as stream:
            stream.write(data)
        digest = sha256(data).hexdigest()
        output.with_suffix(output.suffix + '.json').write_text(json.dumps({
            'kernel_sha256': digest,
            'kernel_size': len(data),
            'base_kernel': 'xnu-dada-v97i-keep-prov',
            'changed_sources': changed,
            **({'modules': module_hashes} if modules else {}),
            'markers': [m.decode('ascii', errors='replace') for m in markers],
        }, indent=2) + '\n', encoding='utf-8')
    print(f'{output} SHA-256 {digest}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('cache', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--ssr-uim-recovery', action='store_true')
    parser.add_argument('--nas-signal-diag', action='store_true')
    parser.add_argument('--bsp-prov-fix', action='store_true')
    parser.add_argument('--lic-service', action='store_true')
    parser.add_argument('--qtee', action='store_true', help='Port K90 QTEE (ShmBridge, SMCInvoke, listeners, CPFM, RPMB) for svc 0x423')
    parser.add_argument('--cold-boot-retry', action='store_true')
    parser.add_argument('--audio-e1-ok', action='store_true')
    parser.add_argument('--qmi-err-diag', action='store_true')
    parser.add_argument('--ps-cs-domain', action='store_true')
    parser.add_argument('--surface-oom-fix', action='store_true')
    parser.add_argument('--ipa-pdp-boot-init', action='store_true')
    parser.add_argument('--cell-en1', action='store_true')
    parser.add_argument('--usb-charge', action='store_true', help='Apply Dada 5V USB input limits via MCA')
    parser.add_argument('--panel-idle', action='store_true', help='Enable Dada blank and resume on brightness zero')
    parser.add_argument('--wifi7', action='store_true', help='Link the QCC2072 HE160 station module')
    parser.add_argument('--island', action='store_true', help='Use the Dada SpringBoard sensor inset for scanout')
    parser.add_argument('--receiver', action='store_true', help='Enable Dada earpiece routing and fractional clock conversion')
    parser.add_argument('--k90-camera', action='store_true', help='Port K90 SM8750 camera pipeline for Dada OVX9100')
    parser.add_argument('--usb-debug', action='store_true', help='Enable Dual-CDC on V92 USB handoff')
    parser.add_argument('--hs-fix', action='store_true')
    parser.add_argument('--voice-diag', action='store_true')
    parser.add_argument('--qmi-trace', action='store_true')
    parser.add_argument('--call-log', action='store_true', help='Enable filtered telephony stderr devices')
    parser.add_argument('--ims-fix', action='store_true')
    parser.add_argument('--native-ims', action='store_true',
                        help='Host the modem IMS data and RTP services for the primary SIM')
    parser.add_argument('--ap-ims', action='store_true',
                        help='CommCenter WDS and Skywalk IMS. With --cell-en1, reserve mux 4 for en1')
    parser.add_argument('--pass-ims-pref', action='store_true',
                        help='Preserve the modem IMS setting by default and pass NAS preferences to CommCenter')
    args = parser.parse_args()
    rebuild(args.cache.resolve(), args.output.resolve(),
            ssr_uim_recovery=args.ssr_uim_recovery, nas_signal_diag=args.nas_signal_diag,
            bsp_prov_fix=args.bsp_prov_fix, lic_service=args.lic_service, qtee=args.qtee,
            cold_boot_retry=args.cold_boot_retry, audio_e1_ok=args.audio_e1_ok,
            qmi_err_diag=args.qmi_err_diag, ps_cs_domain=args.ps_cs_domain,
            surface_oom_fix=args.surface_oom_fix,
            ipa_pdp_boot_init=args.ipa_pdp_boot_init,
            cell_en1=args.cell_en1, hs_fix=args.hs_fix, voice_diag=args.voice_diag,
            qmi_trace=args.qmi_trace, ims_fix=args.ims_fix, native_ims=args.native_ims,
            call_log=args.call_log, ap_ims=args.ap_ims, pass_ims_pref=args.pass_ims_pref,
            usb_charge=args.usb_charge, panel_idle=args.panel_idle,
            wifi7=args.wifi7, usb_debug=args.usb_debug, island=args.island, receiver=args.receiver,
            k90_camera=args.k90_camera)
