/* Shared ABI for hakios_bb_qmux.c and HakiosBaseband.cpp. */
#pragma once
#define DADA_WDS_BIND_SUBSCRIPTION 0x00AFU
#define DADA_WDS_BIND_RETRIES 40U
#define DADA_WDS_BIND_TIMEOUT_MS 3000U

struct dada_wds_subscription {
	uint64_t generation;
	uint64_t deadline;
	uint32_t node, port;
	uint16_t txn;
	uint8_t retries;
	bool inflight;
};

struct dada_wds_tx {
	uint64_t generation;
	uint32_t slot, node, port;
	uint16_t txn;
	uint8_t request[14];
	uint8_t reply[HAKIOS_BB_QMUX_HDR_LEN + 14];
	uint32_t reply_len;
	uint8_t channel;
};

#ifdef __cplusplus
extern "C" {
#endif
void dada_wds_set_ready(bool ready);
struct hakios_bb_qmux_result hakios_bb_qmux_from_modem_ex(struct hakios_bb_qmux *,
    uint32_t, uint32_t, uint32_t, const uint8_t *, uint32_t, uint8_t *, uint8_t *, uint32_t);
bool dada_wds_poll(struct hakios_bb_qmux *, uint64_t, struct dada_wds_tx *);
bool dada_wds_tx_failed(struct hakios_bb_qmux *, struct dada_wds_tx *, bool);
#ifdef __cplusplus
}
#endif
