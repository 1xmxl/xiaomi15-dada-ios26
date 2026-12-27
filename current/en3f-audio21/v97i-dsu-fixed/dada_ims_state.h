/* Private to the MPSS worker. QRTR ports 0x4020..2f belong to TFTP. */
#define DADA_IMS_DCM_PORT  0x401dU
#define DADA_IMS_RTP_PORT  0x401eU
#define DADA_IMS_WDS_PORT  0x401fU
#define DADA_IMS_IPA_PORT  0x4031U
#define DADA_IMS_NAS_PORT  0x4032U
#define DADA_NAS_BIND      0x0045U
#define DADA_NAS_GET_MODE  0x0034U
#define DADA_NAS_SET_MODE  0x0033U
#define DADA_MODE_LTE      0x0010U
#define DADA_MODE_NR       0x0040U
#define DADA_IMS_DCM       0x302U
#define DADA_IMS_RTP       0x028U
#define DADA_IMS_HANDLE    0x15U
#define DADA_IMS_PROFILE   0x002bU
#define DADA_IMS_IND_REG   0x0022U

struct dada_ims_request {
	uint16_t message;
	uint16_t txn;
	uint64_t deadline;
};

struct dada_ims_selection {
	struct dada_ims_request request;
	uint32_t peer;
	uint32_t host_epoch;
	uint16_t saved;
	uint8_t refusals;
	bool bound;
	bool tried;
	bool temporary;
	bool restoring;
	bool refresh;
	uint64_t restore_ms;
};

struct dada_ims_state {
	bool enabled;
	bool wanted;
	bool up;
	bool nd_active;
	bool cancelled;
	struct dada_ims_selection selection;
	bool imsa_bound;
	bool indications_sent;
	bool settings_read;
	bool settings_bound;
	uint16_t next_txn;
	uint16_t indication;
	uint16_t filter_txn;
	uint32_t client;
	uint32_t sequence;
	uint32_t handle;
	uint32_t mtu;
	uint32_t wds_peer;
	uint32_t imsa_peer;
	uint32_t imss_peer;
	uint64_t poll_ms;
	uint64_t settings_ms;
	uint64_t claim_ms;
	uint64_t wait_ms;
	uint64_t status_ms;
	uint64_t handover_deadline;
	uint8_t address[16];
	uint8_t published_mask;
	uint8_t published_rat;
	struct dada_ims_request wds;
	struct dada_ims_request imsa;
	struct dada_ims_request imss;
	struct mpss_imsa_status status;
};

extern int dada_ims_nd_begin(const uint8_t address[16]);
extern int dada_ims_nd_poll(void);
extern void dada_ims_nd_end(void);
extern uint8_t dada_ims_radio_mode(void);
extern void dada_ims_store_pref(uint8_t rat, uint8_t mask);
extern uint32_t dada_ims_host_epoch(void);
extern uint32_t dada_ims_publish_lte(const uint8_t *tlvs, uint16_t len, uint8_t mask);
extern uint32_t dada_ims_publish(uint8_t rat, uint8_t mask);
