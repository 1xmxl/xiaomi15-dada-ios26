"""Port K90 SM8750 QTEE (ShmBridge, SMCInvoke, listeners, CPFM, RPMB) to Dada."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from rebuild_display_kernel import replace_once

K90_ANNIBALE = (
    Path(__file__).resolve().parents[1]
    / 'hackios-redmi-k90-annibale/hackios-xnu-kernel/xnu/files/bsd/dev/annibale'
)
UFSHC_H_PATH = Path('bsd/dev/redwood_ufshc.h')
UFSHC_H_SHA = '866a4d7932e4d8a6de976c997236f272573e6f273369afc434c41259f87d74d6'
UFSHC_PATH = Path('bsd/dev/redwood_ufshc.c')
UFSHC_SHA = 'c3884d7d23ce2ae1304aa643b057daad161ace4c823212db4a518eee12a049e3'
UFS_PATH = Path('bsd/dev/redwood_ufs.c')
UFS_SHA = '707e4bdfbd7a6a9bd2bf5c763d130017906236fb0882fb44091a037e443430d5'

QTEE_MARKERS = (
    b'qtee: shmbridge enable',
    b'qtee: clientEnv opened',
    b'qtee: listener %s (lid=%#x) registered',
    b'qtee: embedded qwes TA loaded',
    b'qtee: CPFM (UID 119) ready',
    b'qtee: seeded VFS from persist ext4',
    b'qtee: rpmb transport unavailable',
    b'qteels txn=',
    b'ufs: native: RPMB info:',
    b'ufs: native: armed for QTEE RPMB',
)

RPMB_WAIT_OLD = '''\tif ((hc_read(UFSHC_UTRLDBR) & bit) != 0) {
\t\tlck_mtx_lock(&hc_lock);
\t\thc_sleeps++;
\t\tos_atomic_inc(&hc_sync_waiters, relaxed);
\t\tstruct timespec wait_ts = { 0, 1 * 1000 * 1000 };
\t\twhile ((hc_read(UFSHC_UTRLDBR) & bit) != 0) {
\t\t\twait_result_t wr = msleep(&hc_sync_event, &hc_lock, PRIBIO, "ufshc-rpmb", &wait_ts);
\t\t\tif (wr == THREAD_TIMED_OUT && hc_us_since(started) > TIMEOUT_MS * 1000ULL) {
\t\t\t\tbreak;
\t\t\t}
\t\t}
\t\tos_atomic_dec(&hc_sync_waiters, relaxed);
\t\tlck_mtx_unlock(&hc_lock);
\t}
\tif ((hc_read(UFSHC_UTRLDBR) & bit) != 0) {
\t\thc_say("ufs: native: slot %u (%s) timed out (DBR %08x IS %08x)\\n",
\t\t    s->number, what, hc_read(UFSHC_UTRLDBR), hc_read(UFSHC_IS));
\t\thc_off();
\t\treturn ETIMEDOUT;
\t}'''

RPMB_WAIT_NEW = '''\tif ((hc_read(UFSHC_UTRLDBR) & bit) != 0) {
\t\tstruct timespec wait_ts = { 1, 0 };

\t\tlck_mtx_lock(&hc_lock);
\t\thc_sleeps++;
\t\thc_waiting |= bit;
\t\tif (hc_poller_asleep) {
\t\t\twakeup((void *)&hc_waiting);
\t\t}
\t\twhile ((hc_done & bit) == 0) {
\t\t\t(void)msleep(s, &hc_lock, PRIBIO, "ufshc-rpmb", &wait_ts);
\t\t\tif ((hc_done & bit) == 0 && hc_us_since(started) > TIMEOUT_MS * 1000ULL) {
\t\t\t\thc_waiting &= ~bit;
\t\t\t\tlck_mtx_unlock(&hc_lock);
\t\t\t\thc_say("ufs: native: slot %u (%s) timed out (DBR %08x IS %08x)\\n",
\t\t\t\t    s->number, what, hc_read(UFSHC_UTRLDBR), hc_read(UFSHC_IS));
\t\t\t\thc_off();
\t\t\t\treturn ETIMEDOUT;
\t\t\t}
\t\t}
\t\thc_done &= ~bit;
\t\tlck_mtx_unlock(&hc_lock);
\t}'''

RPMB_WRAPPER = '''
static void
qtee_listener_dispatch_rpmb(uint8_t *buf, size_t buf_len)
{
\tstatic bool warned;
\tbool held;

\tif (buf_len < 64u) {
\t\treturn;
\t}
\theld = (redwood_ufs_rpmb_begin() == 0);
\tif (!held && !warned) {
\t\twarned = true;
\t\tprintf("qtee: rpmb transport unavailable (pass ufs_native=2 in boot args)\\n");
\t}
\tqtee_listener_dispatch_rpmb_locked(buf, buf_len);
\tif (held) {
\t\tredwood_ufs_rpmb_end();
\t}
}
'''

LIC_ASYNC_IMPL = '''/* ---- 3b. M1 QMI License server (QRTR svc 0x423 / 1059, v1 inst 0) -> QTEE CPFM ---- */

extern int dada_qtee_init(void);
extern bool dada_qtee_ready(void);
extern int dada_qtee_pfm_check(bool is_secure, const uint8_t *req, size_t req_len,
    uint8_t *resp_out, size_t resp_cap, size_t *resp_len_out);

#define QMI_QTEELS_MAX_DATA     1024U
#define QTEELS_QUEUE_DEPTH      8U

struct dada_qteels_req {
\tbool used;
\tuint32_t src_node;
\tuint32_t src_port;
\tuint16_t tx_id;
\tuint8_t is_sec;
\tuint16_t req_len;
\tuint8_t req_data[QMI_QTEELS_MAX_DATA];
};

struct dada_qteels_ind {
\tbool used;
\tuint32_t dst_node;
\tuint32_t dst_port;
\tuint32_t status;
\tuint16_t tx_id;
\tuint8_t is_sec;
\tuint16_t resp_len;
\tuint8_t resp_data[QMI_QTEELS_MAX_DATA];
};

static LCK_GRP_DECLARE(dada_qteels_lck_grp, "dada-qteels");
static LCK_MTX_DECLARE(dada_qteels_lock, &dada_qteels_lck_grp);
static bool dada_qteels_worker_started;
static struct dada_qteels_req dada_qteels_rx_q[QTEELS_QUEUE_DEPTH];
static uint32_t dada_qteels_rx_head, dada_qteels_rx_tail, dada_qteels_rx_count;
static struct dada_qteels_ind dada_qteels_tx_q[QTEELS_QUEUE_DEPTH];
static uint32_t dada_qteels_tx_head, dada_qteels_tx_tail, dada_qteels_tx_count;
static uint16_t dada_qteels_ind_txn = 1U;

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
dada_qteels_worker(__unused void *arg, __unused wait_result_t wr)
{
\tuint8_t *resp_buf = kalloc_data(QMI_QTEELS_MAX_DATA, Z_WAITOK);

\t(void)dada_qtee_init();
\tif (resp_buf == NULL) {
\t\tprintf("mpss-m1:   qteels worker OOM\\n");
\t\treturn;
\t}
\tfor (;;) {
\t\tstruct dada_qteels_req item;
\t\tbool have = false;
\t\tsize_t resp_len = 0U;
\t\tuint32_t ind_status;
\t\tint rc;

\t\tlck_mtx_lock(&dada_qteels_lock);
\t\twhile (dada_qteels_rx_count == 0U) {
\t\t\t(void)msleep(&dada_qteels_rx_count, &dada_qteels_lock, PZERO, "qteels-w", NULL);
\t\t}
\t\titem = dada_qteels_rx_q[dada_qteels_rx_head];
\t\tdada_qteels_rx_q[dada_qteels_rx_head].used = false;
\t\tdada_qteels_rx_head = (dada_qteels_rx_head + 1U) % QTEELS_QUEUE_DEPTH;
\t\tdada_qteels_rx_count--;
\t\thave = item.used;
\t\tlck_mtx_unlock(&dada_qteels_lock);
\t\tif (!have) {
\t\t\tcontinue;
\t\t}

\t\tbzero(resp_buf, QMI_QTEELS_MAX_DATA);
\t\trc = dada_qtee_pfm_check(item.is_sec != 0U, item.req_data, item.req_len,
\t\t    resp_buf, QMI_QTEELS_MAX_DATA, &resp_len);
\t\tif (rc == 0) {
\t\t\tind_status = 0U;
\t\t} else if (!dada_qtee_ready()) {
\t\t\tind_status = 5U; /* no LicenseManager */
\t\t} else {
\t\t\tind_status = 6U; /* QTEE check error */
\t\t}

\t\tlck_mtx_lock(&dada_qteels_lock);
\t\tif (dada_qteels_tx_count < QTEELS_QUEUE_DEPTH) {
\t\t\tstruct dada_qteels_ind *ind = &dada_qteels_tx_q[dada_qteels_tx_tail];
\t\t\tind->used = true;
\t\t\tind->dst_node = item.src_node;
\t\t\tind->dst_port = item.src_port;
\t\t\tind->status = ind_status;
\t\t\tind->tx_id = item.tx_id;
\t\t\tind->is_sec = item.is_sec;
\t\t\tind->resp_len = (uint16_t)(resp_len <= QMI_QTEELS_MAX_DATA ? resp_len : 0U);
\t\t\tif (ind->resp_len > 0U) {
\t\t\t\tmemcpy(ind->resp_data, resp_buf, ind->resp_len);
\t\t\t}
\t\t\tdada_qteels_tx_tail = (dada_qteels_tx_tail + 1U) % QTEELS_QUEUE_DEPTH;
\t\t\tdada_qteels_tx_count++;
\t\t}
\t\tlck_mtx_unlock(&dada_qteels_lock);
\t\tprintf("mpss-m1:   qteels txn=%u sec=%u req=%uB -> rc=%d status=%u resp=%zuB\\n",
\t\t    (unsigned)item.tx_id, (unsigned)item.is_sec, (unsigned)item.req_len,
\t\t    rc, (unsigned)ind_status, resp_len);
\t}
}

static void
mpss_m1_lic_init(struct mpss_m1_lic *l, mpss_m1_qmi_tx_fn tx, mpss_m1_log_fn log, void *ctx)
{
\tmemset(l, 0, sizeof(*l));
\tl->tx = tx;
\tl->log = log;
\tl->ctx = ctx;
\tlck_mtx_lock(&dada_qteels_lock);
\tif (!dada_qteels_worker_started) {
\t\tthread_t th = THREAD_NULL;
\t\tif (kernel_thread_start(dada_qteels_worker, NULL, &th) == KERN_SUCCESS) {
\t\t\tdada_qteels_worker_started = true;
\t\t\tthread_deallocate(th);
\t\t}
\t}
\tlck_mtx_unlock(&dada_qteels_lock);
}

static void
mpss_m1_lic_drain_tx(struct mpss_m1_lic *l)
{
\tif (l == NULL || l->tx == NULL) {
\t\treturn;
\t}
\tfor (;;) {
\t\tstruct dada_qteels_ind ind;
\t\tuint8_t *out;
\t\tuint32_t pos = 7U;
\t\tuint16_t ind_txn;
\t\tuint8_t tx_le[2];

\t\tlck_mtx_lock(&dada_qteels_lock);
\t\tif (dada_qteels_tx_count == 0U) {
\t\t\tlck_mtx_unlock(&dada_qteels_lock);
\t\t\treturn;
\t\t}
\t\tind = dada_qteels_tx_q[dada_qteels_tx_head];
\t\tdada_qteels_tx_q[dada_qteels_tx_head].used = false;
\t\tdada_qteels_tx_head = (dada_qteels_tx_head + 1U) % QTEELS_QUEUE_DEPTH;
\t\tdada_qteels_tx_count--;
\t\tind_txn = dada_qteels_ind_txn++;
\t\tif (dada_qteels_ind_txn == 0U) {
\t\t\tdada_qteels_ind_txn = 1U;
\t\t}
\t\tlck_mtx_unlock(&dada_qteels_lock);

\t\tif (!ind.used) {
\t\t\tcontinue;
\t\t}
\t\tout = kalloc_data(1280U, Z_WAITOK);
\t\tif (out == NULL) {
\t\t\tcontinue;
\t\t}
\t\ttx_le[0] = (uint8_t)(ind.tx_id & 0xFFU);
\t\ttx_le[1] = (uint8_t)(ind.tx_id >> 8);
\t\t(void)m1_tlv_put_u32(out, 1280U, &pos, 0x01U, ind.status);
\t\t(void)m1_tlv_put(out, 1280U, &pos, 0x02U, tx_le, sizeof(tx_le));
\t\t(void)m1_tlv_put(out, 1280U, &pos, 0x03U, &ind.is_sec, 1U);
\t\t/* TLV 0x04: QMI_IDL var-len u8 array [u16 len LE][u8 data[len]]. */
\t\tif (pos + 5U + ind.resp_len <= 1280U) {
\t\t\tuint16_t tlv_len = (uint16_t)(2U + ind.resp_len);
\t\t\tout[pos + 0] = 0x04U;
\t\t\tout[pos + 1] = (uint8_t)(tlv_len & 0xFFU);
\t\t\tout[pos + 2] = (uint8_t)(tlv_len >> 8);
\t\t\tout[pos + 3] = (uint8_t)(ind.resp_len & 0xFFU);
\t\t\tout[pos + 4] = (uint8_t)(ind.resp_len >> 8);
\t\t\tif (ind.resp_len > 0U) {
\t\t\t\tmemcpy(out + pos + 5U, ind.resp_data, ind.resp_len);
\t\t\t}
\t\t\tpos += 5U + ind.resp_len;
\t\t}
\t\t(void)m1_send_qmi(l->tx, l->ctx, QRTR_LOCAL_PORT_LIC, ind.dst_node, ind.dst_port,
\t\t    QMI_FLAG_IND, ind_txn, QMI_LIC_REQ_0020, out, pos);
\t\tkfree_data(out, 1280U);
\t}
}

static void
mpss_m1_lic_handle_req(struct mpss_m1_lic *l, uint32_t src_node, uint32_t src_port,
    uint16_t txn, uint16_t msg_id, const uint8_t *tlvs, uint32_t tlv_len)
{
\tuint8_t out[64];
\tuint32_t pos = 7U;
\tconst uint8_t *v_tid = NULL, *v_sec = NULL, *v_dat = NULL;
\tuint16_t l_tid = 0U, l_sec = 0U, l_dat = 0U;
\tuint16_t tx_id = 0U, buf_len = 0U;
\tuint8_t is_sec = 0U;
\tuint32_t q_status = 3U;

\tif (l == NULL) {
\t\treturn;
\t}
\tl->rx_cnt++;
\tl->last_msg = msg_id;
\tif (m1_tlv_find(tlvs, tlv_len, 0x02U, &v_tid, &l_tid) && l_tid >= 2U) {
\t\ttx_id = (uint16_t)v_tid[0] | (uint16_t)((uint16_t)v_tid[1] << 8);
\t}
\tif (m1_tlv_find(tlvs, tlv_len, 0x03U, &v_sec, &l_sec) && l_sec >= 1U) {
\t\tis_sec = v_sec[0];
\t}
\tif (m1_tlv_find(tlvs, tlv_len, 0x04U, &v_dat, &l_dat) && l_dat >= 2U) {
\t\tbuf_len = (uint16_t)v_dat[0] | (uint16_t)((uint16_t)v_dat[1] << 8);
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

\tif (v_tid != NULL && l_tid >= 2U && v_sec != NULL && l_sec >= 1U &&
\t    v_dat != NULL && l_dat >= 2U && buf_len <= QMI_QTEELS_MAX_DATA &&
\t    (uint32_t)buf_len + 2U <= l_dat) {
\t\tlck_mtx_lock(&dada_qteels_lock);
\t\tif (dada_qteels_rx_count < QTEELS_QUEUE_DEPTH) {
\t\t\tstruct dada_qteels_req *it = &dada_qteels_rx_q[dada_qteels_rx_tail];
\t\t\tit->used = true;
\t\t\tit->src_node = src_node;
\t\t\tit->src_port = src_port;
\t\t\tit->tx_id = tx_id;
\t\t\tit->is_sec = is_sec;
\t\t\tit->req_len = buf_len;
\t\t\tif (buf_len > 0U) {
\t\t\t\tmemcpy(it->req_data, v_dat + 2U, buf_len);
\t\t\t}
\t\t\tdada_qteels_rx_tail = (dada_qteels_rx_tail + 1U) % QTEELS_QUEUE_DEPTH;
\t\t\tdada_qteels_rx_count++;
\t\t\tq_status = 0U;
\t\t\twakeup(&dada_qteels_rx_count);
\t\t} else {
\t\t\tq_status = 1U; /* queue full */
\t\t}
\t\tlck_mtx_unlock(&dada_qteels_lock);
\t}

\t(void)m1_tlv_put_result(out, sizeof(out), &pos, 0U, 0U);
\t(void)m1_tlv_put_u32(out, sizeof(out), &pos, 0x10U, q_status);
\t(void)m1_send_qmi(l->tx, l->ctx, QRTR_LOCAL_PORT_LIC, src_node, src_port,
\t    QMI_FLAG_RESP, txn, msg_id, out, pos);
}
'''


def prepare_sources(xnu, work):
    """Stage adapted K90 QTEE headers, listener include, and RPMB include into work."""
    header_bytes = (xnu / UFSHC_H_PATH).read_bytes()
    if sha256(header_bytes).hexdigest() != UFSHC_H_SHA:
        raise ValueError(f'Unexpected revision of {UFSHC_H_PATH}')
    ufshc_h = header_bytes.decode('utf-8')
    ufshc_h = replace_once(
        ufshc_h,
        'int ufshc_switch_in(bool prove);\n',
        'int ufshc_switch_in(bool prove);\n'
        'int ufshc_switch_in_ex(bool prove, bool enable_h8);\n'
        'int ufshc_rpmb_get_info(uint32_t *size_mult_out, uint32_t *rel_wr_out);\n'
        'int ufshc_rpmb_spo(const uint8_t *buf, uint32_t len);\n'
        'int ufshc_rpmb_spi(uint8_t *buf, uint32_t len);\n'
        'int redwood_ufs_rpmb_begin(void);\n'
        'void redwood_ufs_rpmb_end(void);\n',
    )
    (work / 'redwood_ufshc.h').write_text(ufshc_h, encoding='utf-8')

    qtee_h = (K90_ANNIBALE / 'annibale_qtee.h').read_text(encoding='utf-8')
    qtee_h = qtee_h.replace('_ANNIBALE_QTEE_H_', '_DADA_QTEE_H_').replace('annibale_qtee_', 'dada_qtee_')
    (work / 'dada_qtee.h').write_text(qtee_h, encoding='utf-8')

    qtee_fs = (K90_ANNIBALE / 'annibale_qtee_fs.inc').read_text(encoding='utf-8')
    qtee_fs = qtee_fs.replace('_ANNIBALE_QTEE_FS_INC_', '_DADA_QTEE_FS_INC_')
    qtee_fs = qtee_fs.replace('annibale_ufs_part_read', 'redwood_ufs_read_named')
    qtee_fs = replace_once(
        qtee_fs,
        'static void\nqtee_listener_dispatch_rpmb(uint8_t *buf, size_t buf_len)',
        'static void\nqtee_listener_dispatch_rpmb_locked(uint8_t *buf, size_t buf_len)',
    )
    qtee_fs = replace_once(
        qtee_fs,
        '\tdefault:\n\t\tprintf("qtee: rpmb listener unhandled cmd=%u\\n", cmd);\n'
        '\t\tqtee_wr_i32(buf + 4, -1);\n\t\treturn;\n\t}\n}\n',
        '\tdefault:\n\t\tprintf("qtee: rpmb listener unhandled cmd=%u\\n", cmd);\n'
        '\t\tqtee_wr_i32(buf + 4, -1);\n\t\treturn;\n\t}\n}\n' + RPMB_WRAPPER,
    )
    (work / 'dada_qtee_fs.inc').write_text(qtee_fs, encoding='utf-8')

    rpmb_inc = (K90_ANNIBALE / 'annibale_ufshc_rpmb.inc').read_text(encoding='utf-8')
    rpmb_inc = rpmb_inc.replace('_ANNIBALE_UFSHC_RPMB_INC_', '_DADA_UFSHC_RPMB_INC_')
    rpmb_inc = replace_once(rpmb_inc, RPMB_WAIT_OLD, RPMB_WAIT_NEW)
    rpmb_inc = rpmb_inc.replace(' | UTRD_INT', '')
    # redwood_ufshc.c acquires hc_lock inside hc_give(), unlike K90's caller-locked variant.
    locked_give_count = 0
    for indent in ('\t\t', '\t\t\t'):
        old = f'{indent}lck_mtx_lock(&hc_lock);\n{indent}hc_give(s);\n{indent}lck_mtx_unlock(&hc_lock);\n'
        new = f'{indent}hc_give(s);\n'
        found = rpmb_inc.count(old)
        rpmb_inc = rpmb_inc.replace(old, new)
        locked_give_count += found
    if locked_give_count != 3:
        raise ValueError(f'Expected 3 caller-locked hc_give(s) sites in annibale_ufshc_rpmb.inc, found {locked_give_count}')
    (work / 'dada_ufshc_rpmb.inc').write_text(rpmb_inc, encoding='utf-8')

    qtee_c = (K90_ANNIBALE / 'annibale_qtee.c').read_text(encoding='utf-8')
    qtee_c = replace_once(
        qtee_c,
        '#include <vm/vm_kern.h>\n',
        '#include <vm/vm_kern.h>\n#include <vm/vm_kern_xnu.h>\n',
    )
    qtee_c = qtee_c.replace('"annibale_qtee.h"', '"dada_qtee.h"')
    qtee_c = qtee_c.replace('"annibale_ufshc.h"', '"redwood_ufshc.h"')
    qtee_c = qtee_c.replace('"annibale_qtee_fs.inc"', '"dada_qtee_fs.inc"')
    qtee_c = qtee_c.replace('annibale_ufs_part_read', 'redwood_ufs_read_named')
    qtee_c = qtee_c.replace('annibale_qtee_', 'dada_qtee_')
    qtee_c = qtee_c.replace('_kern_annibale', '_kern_redwood')
    qtee_c = qtee_c.replace('"annibale-qtee"', '"dada-qtee"')
    (work / 'dada_qtee.c').write_text(qtee_c, encoding='utf-8')


def compile_object(xnu, objects, work, environment):
    """Compile dada_qtee.c using the cached redwood_ufshc compilation flags."""
    record = json.loads(
        (objects / 'bsd/DEVELOPMENT/redwood_ufshc.o.json').read_text().strip().removesuffix(',')
    )
    source = work / 'dada_qtee.c'
    obj = work / 'dada_qtee.o'
    args = list(record['arguments'])
    args[args.index(record['file'])] = str(source)
    args[args.index('-o') + 1] = str(obj)
    args.extend(('-iquote', str(work), '-iquote', str(xnu / 'bsd/dev')))
    subprocess.run(args, cwd=record['directory'], env=environment, check=True)
    return str(obj)


def ufshc_source(source):
    """Wire K90 W-LUN 0xC4 RPMB and read-only Query Read Descriptor into redwood_ufshc.c."""
    source = replace_once(
        source,
        'static bool\nufshc_permitted(const uint8_t *upiu, uint32_t dw0)\n{\n\tconst char *why;\n\n',
        '#define UPIU_QUERY_REQUEST 0x16u\n'
        '#define UFS_WLUN_RPMB      0xc4u\n'
        'static const char *hc_refusal_rpmb_or_query(const uint8_t *upiu, uint32_t dw0);\n\n'
        'static bool\nufshc_permitted(const uint8_t *upiu, uint32_t dw0)\n{\n\tconst char *why;\n\n',
    )
    source = replace_once(
        source,
        '\tif (upiu[16] == 0x2a && (dw0 & UTRD_DD_MASK) == UTRD_DD_OUT) {\n',
        '\tif ((upiu[0] & 0x3fu) == UPIU_QUERY_REQUEST ||\n'
        '\t    ((upiu[0] & 0x3fu) == UPIU_COMMAND && upiu[2] == UFS_WLUN_RPMB)) {\n'
        '\t\twhy = hc_refusal_rpmb_or_query(upiu, dw0);\n'
        '\t} else if (upiu[16] == 0x2a && (dw0 & UTRD_DD_MASK) == UTRD_DD_OUT) {\n',
    )
    source = replace_once(
        source,
        '/* ---- the proof, and the switches ---- */\n',
        '#include "dada_ufshc_rpmb.inc"\n\n/* ---- the proof, and the switches ---- */\n',
    )
    source = replace_once(
        source,
        'int\nufshc_switch_in(bool prove)\n{',
        'int\nufshc_switch_in_ex(bool prove, bool enable_h8)\n{',
    )
    source = replace_once(
        source,
        '\tlck_mtx_lock(&hc_lock);\n\thc_enable_auto_hibern8();\n\tlck_mtx_unlock(&hc_lock);\n\treturn 0;\n}',
        '\tif (enable_h8) {\n\t\tlck_mtx_lock(&hc_lock);\n\t\thc_enable_auto_hibern8();\n\t\tlck_mtx_unlock(&hc_lock);\n\t}\n\treturn 0;\n}\n\n'
        'int\nufshc_switch_in(bool prove)\n{\n\treturn ufshc_switch_in_ex(prove, true);\n}',
    )
    return source


def ufs_source(source):
    """Arm ufshc on ufs_native=2 and expose serialized RPMB begin/end switching."""
    source = replace_once(
        source,
        'static volatile bool ufs_native_on;\n',
        'static volatile bool ufs_native_on;\nstatic bool ufs_rpmb_switched;\n',
    )
    source = replace_once(
        source,
        '\t\tif (!ufshc_probe(&offer, mode == 2)) {\n'
        '\t\t\tif (mode != 2) {\n'
        '\t\t\t\tprintf("ufs: this kernel\'s own UFS driver is not used: through the loader\\n");\n'
        '\t\t\t}\n'
        '\t\t} else if (mode == 3) {\n',
        '\t\tif (mode == 2) {\n'
        '\t\t\tif (ufshc_probe(&offer, false)) {\n'
        '\t\t\t\tprintf("ufs: native: armed for QTEE RPMB (ordinary reads remain on loader mailbox)\\n");\n'
        '\t\t\t}\n'
        '\t\t} else if (!ufshc_probe(&offer, false)) {\n'
        '\t\t\tprintf("ufs: this kernel\'s own UFS driver is not used: through the loader\\n");\n'
        '\t\t} else if (mode == 3) {\n',
    )
    return source + '''
int
redwood_ufs_rpmb_begin(void)
{
\tint error;

\tif (!ufs_ready || ufs_page == NULL || !ufshc_available()) {
\t\treturn ENXIO;
\t}
\tlck_mtx_lock(&ufs_lock);
\tif (ufs_dead) {
\t\tlck_mtx_unlock(&ufs_lock);
\t\treturn EIO;
\t}
\tif (ufshc_list_in()) {
\t\tufs_rpmb_switched = false;
\t\treturn 0;
\t}
\terror = ufshc_switch_in_ex(false, false);
\tif (error != 0) {
\t\tlck_mtx_unlock(&ufs_lock);
\t\treturn error;
\t}
\tufs_rpmb_switched = true;
\treturn 0;
}

void
redwood_ufs_rpmb_end(void)
{
\tif (ufs_rpmb_switched) {
\t\tufs_rpmb_switched = false;
\t\t(void)ufshc_switch_out("after RPMB");
\t}
\tlck_mtx_unlock(&ufs_lock);
}
'''


def apply_modem_drain(source):
    """Drain completed QTEE license indications from the M1 resident loop."""
    return replace_once(
        source,
        '\t\t\t\t/* Sync live sysctl every 1 s (+ reap abandoned GLINK fragments); print concise heartbeat every 300 s */\n',
        '\t\t\t\tmpss_m1_lic_drain_tx(&ctx->lic);\n\n'
        '\t\t\t\t/* Sync live sysctl every 1 s (+ reap abandoned GLINK fragments); print concise heartbeat every 300 s */\n',
    )
