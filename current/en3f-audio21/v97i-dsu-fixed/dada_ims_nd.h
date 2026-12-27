/* IPv6 neighbour discovery on the modem's IMS link. The MPSS thread owns
 * transmission. The IPA receive path only records replies under ipa_rx_lock. */
int dada_ims_nd_begin(const uint8_t address[16]);
int dada_ims_nd_poll(void);
void dada_ims_nd_end(void);

static struct {
	bool active;
	bool conflict;
	uint8_t address[2][16];
	bool pending[2];
	uint8_t peer[2][16];
} ims_nd;

static uint16_t
ims_icmp6_checksum(const uint8_t *packet, size_t size)
{
	uint32_t sum = (uint32_t)(size - 40U) + 58U;
	for (size_t i = 8; i < size; i += 2) {
		sum += (uint32_t)packet[i] << 8;
		if (i + 1 < size) sum += packet[i + 1];
	}
	while (sum >> 16) sum = (sum & 0xffffU) + (sum >> 16);
	return (uint16_t)~sum;
}

static int
ims_nd_send(uint8_t type, const uint8_t *src, const uint8_t *dst, const uint8_t *target)
{
	uint8_t packet[64] = { 0x60 };
	size_t len = target == NULL ? 48U : 64U;
	packet[5] = (uint8_t)(len - 40U);
	packet[6] = 58U;
	packet[7] = 255U;
	memcpy(packet + 8, src, 16);
	memcpy(packet + 24, dst, 16);
	packet[40] = type;
	if (type == 136U) packet[44] = dst[0] == 0xffU ? 0x20U : 0x60U;
	if (target != NULL) memcpy(packet + 48, target, 16);
	wr_be16(packet + 42, ims_icmp6_checksum(packet, len));

	/* These on-link packets must reach the modem. The ifnet DAD completion
	 * callback is for addresses configured by an AP WDS client only. */
	ipa_tx_lock();
	int rc = ipa_data_send_locked(2U, packet, len);
	ipa_tx_unlock();
	if (rc == 0 || rc == ENOBUFS) ipa_notify_tx_wake_unlocked();
	return rc;
}

static void
ims_solicited_node(const uint8_t *address, uint8_t *dst)
{
	static const uint8_t prefix[13] = { 0xff, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0xff };
	memcpy(dst, prefix, 13);
	memcpy(dst + 13, address + 13, 3);
}

int
dada_ims_nd_begin(const uint8_t address[16])
{
	static const uint8_t none[16] = { 0 };
	static const uint8_t routers[16] = { 0xff, 2, [15] = 2 };
	uint8_t local[16] = { 0xfe, 0x80 }, dst[16];
	memcpy(local + 8, address + 8, 8);
	ipa_rx_lock();
	memset(&ims_nd, 0, sizeof(ims_nd));
	memcpy(ims_nd.address[0], local, 16);
	memcpy(ims_nd.address[1], address, 16);
	ims_nd.active = true;
	ipa_rx_unlock();
	ims_solicited_node(local, dst);
	int rc = ims_nd_send(135U, none, dst, local);
	if (rc == 0) rc = ims_nd_send(133U, local, routers, NULL);
	if (rc == 0) rc = ims_nd_send(135U, none, dst, address);
	return rc;
}

void
dada_ims_nd_end(void)
{
	ipa_rx_lock();
	memset(&ims_nd, 0, sizeof(ims_nd));
	ipa_rx_unlock();
}

static bool
dada_ims_nd_receive_locked(const uint8_t *p, size_t size)
{
	static const uint8_t none[16] = { 0 };
	static const uint8_t nodes[16] = { 0xff, 2, [15] = 1 };
	if (!ims_nd.active || size < 64U || p[6] != 58U || p[7] != 255U ||
	    (p[40] != 135U && p[40] != 136U) || p[41] != 0 || p[8] == 0xffU) return false;
	size_t len = 40U + rd_be16(p + 4);
	if (len < 64U || len > size || ims_icmp6_checksum(p, len) != 0) return false;
	for (unsigned i = 0; i < 2; i++) {
		if (memcmp(p + 48, ims_nd.address[i], 16) != 0) continue;
		if (p[40] == 136U) {
			ims_nd.conflict = true;
			return true;
		}
		bool dad = memcmp(p + 8, none, 16) == 0;
		uint8_t group[16];
		ims_solicited_node(p + 48, group);
		if (memcmp(p + 24, group, 16) != 0 &&
		    (dad || memcmp(p + 24, p + 48, 16) != 0)) return false;
		memcpy(ims_nd.peer[i], dad ? nodes : p + 8, 16);
		ims_nd.pending[i] = true;
		return true;
	}
	return false;
}

int
dada_ims_nd_poll(void)
{
	uint8_t address[16], peer[16];
	for (unsigned i = 0; i < 2; i++) {
		ipa_rx_lock();
		bool conflict = ims_nd.conflict;
		bool pending = ims_nd.pending[i];
		if (pending) {
			memcpy(address, ims_nd.address[i], 16);
			memcpy(peer, ims_nd.peer[i], 16);
			ims_nd.pending[i] = false;
		}
		ipa_rx_unlock();
		if (conflict) return EADDRINUSE;
		if (pending) {
			int rc = ims_nd_send(136U, address, peer, address);
			if (rc != 0) return rc;
		}
	}
	return 0;
}
