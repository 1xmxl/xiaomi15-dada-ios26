/*
 * en0: a network interface that is Ethernet as far as the rest of the kernel and iOS can tell.
 *
 * iOS expects its interfaces from IONetworkingFamily, which this kernel does not have; the BSD
 * half of the kernel does not need it. The interface is made with the kernel's own interface
 * KPI, the way bsd/net/if_fake.c makes its "feth": family Ethernet, the stock Ethernet framing
 * and demultiplexing, one function that is given a frame to send and one call to hand a frame
 * that has arrived to the stack. What iOS's user space makes of an interface that has no
 * IOKit object behind it is another matter: see userland/src/net_test.m.
 *
 * What carries the frames is a link driver's business; sys/redwood_net.h is all that the two
 * know of each other. The first link is QEMU's virtio network device (redwood_virtio_net.c).
 */
#include <kern/clock.h>
#include <kern/locks.h>
#include <kern/thread.h>
#include <libkern/libkern.h>
#include <mach/mach_types.h>
#include <net/bpf.h>
#include <net/ethernet.h>
#include <net/if.h>
#include <net/if_ether.h>
#include <net/if_media.h>
#include <net/if_types.h>
#include <net/kpi_interface.h>
#include <netinet/in.h>
#include <pexpert/pexpert.h>
#include <sys/kern_event.h>
#include <sys/kpi_mbuf.h>
#include <sys/proc.h>
#include <sys/redwood_net.h>
#include <sys/redwood_sta.h>
#include <sys/hakios_ipa_v55.h>
#include <net/route.h>
#include <netinet/in_var.h>
extern int rtrequest(int, struct sockaddr *, struct sockaddr *, struct sockaddr *, int, struct rtentry **);
extern void rtfree(struct rtentry *);
extern void redwood_cell_attach(void);
#include <sys/sockio.h>
#include <sys/systm.h>

extern void RedwoodWLANStart(const char *interface, const uint8_t *address);  /* iokit/Kernel/RedwoodWLAN.cpp */

static LCK_GRP_DECLARE(net_lck_grp, "redwood-net");
static LCK_MTX_DECLARE(net_tx_lock, &net_lck_grp);
static LCK_MTX_DECLARE(net_rx_batch_lock, &net_lck_grp);
static const struct redwood_net_link *net_link;
static bool net_link_up;
static bool net_if_up;
static ifnet_t net_ifp;
static mbuf_t net_rx_batch_head, net_rx_batch_tail;
static uint32_t net_rx_batch_pkts, net_rx_batch_bytes;
#define REDWOOD_NET_RX_BATCH_MAX 64u

/* What has gone through: said once a minute while anything moves. */
static struct {
	uint64_t sent, received, sent_bytes, received_bytes, dropped_out, dropped_in;
} net_count;

/*
 * Boot-arg net_trace=N: a line in the log for each of the first N frames, either way.
 * Boot-arg net_names=1: a line for every name asked of a DNS server and for every TCP connection
 * begun from here -- which is how to see what a system that has just been given a network does
 * with it (up to NAMES_MAX lines).
 */
#define NAMES_MAX       3000
static uint32_t net_trace, net_names;

static void
trace_frame(const char *way, const uint8_t *frame, size_t length, size_t whole)
{
	static uint32_t said, names;
	const uint8_t *end = frame + length, *ip = frame + ETHER_HDR_LEN, *l4;
	uint16_t type;
	bool ports;

	if (length < ETHER_HDR_LEN + 28 || (said >= net_trace && (!net_names || names >= NAMES_MAX))) {
		return;
	}
	type = (uint16_t)(frame[12] << 8 | frame[13]);
	l4 = ip + 4 * (ip[0] & 0xf);
	ports = type == ETHERTYPE_IP && (ip[9] == IPPROTO_TCP || ip[9] == IPPROTO_UDP) && l4 + 4 <= end;
	if (net_names && names < NAMES_MAX && ports && way[0] == 'o') {
		if (ip[9] == IPPROTO_UDP && (l4[2] << 8 | l4[3]) == 53 && l4 + 8 + 12 < end) {
			char name[128];
			const uint8_t *label = l4 + 8 + 12;
			size_t n = 0;

			/* the question: lengths and labels, up to a zero */
			while (label < end && *label != 0 && *label < 64 && label + 1 + *label < end && n + *label + 2 < sizeof(name)) {
				memcpy(name + n, label + 1, *label);
				n += *label;
				name[n++] = '.';
				label += 1 + *label;
			}
			name[n ? n - 1 : 0] = 0;
			names++;
			printf("net: asks for the name %s (type %u)\n", name, label + 2 < end ? label[1] << 8 | label[2] : 0);
		} else if (ip[9] == IPPROTO_TCP && l4 + 14 <= end && (l4[13] & 0x12) == 0x02) {
			names++;
			printf("net: connects to %u.%u.%u.%u port %u\n", ip[16], ip[17], ip[18], ip[19], l4[2] << 8 | l4[3]);
		}
	}
	if (said >= net_trace) {
		return;
	}
	said++;
	if (type == ETHERTYPE_IP) {
		printf("net: %s %zu bytes: IPv4 %s %u.%u.%u.%u:%u -> %u.%u.%u.%u:%u%s\n", way, whole, ip[9] == IPPROTO_TCP ? "TCP" :
		    ip[9] == IPPROTO_UDP ? "UDP" : ip[9] == IPPROTO_ICMP ? "ICMP" : "protocol?", ip[12], ip[13], ip[14], ip[15],
		    ports ? l4[0] << 8 | l4[1] : 0, ip[16], ip[17], ip[18], ip[19], ports ? l4[2] << 8 | l4[3] : 0,
		    ip[9] == IPPROTO_TCP && ports && l4 + 14 <= end ? (l4[13] & 2 ? " SYN" : l4[13] & 1 ? " FIN" : l4[13] & 4 ? " RST" : "") : "");
	} else {
		printf("net: %s %zu bytes: %s (type %#x) to %02x:%02x:%02x:%02x:%02x:%02x\n", way, whole, type == ETHERTYPE_ARP ? "ARP" :
		    type == ETHERTYPE_IPV6 ? "IPv6" : "?", type, frame[0], frame[1], frame[2], frame[3], frame[4], frame[5]);
	}
}

/* ... of a frame on its way out: the start of it is enough */
static void
trace_packet(mbuf_t packet, size_t length)
{
	uint8_t start[192];
	size_t have = length < sizeof(start) ? length : sizeof(start);

	if ((net_trace || net_names) && mbuf_copydata(packet, 0, have, start) == 0) {
		trace_frame("out", start, have, length);
	}
}

/* ---- the interface -------------------------------------------------------------------------------- */

/* The stack has a frame to send (a chain of mbufs that starts with the Ethernet header). */
static errno_t
net_output(ifnet_t ifp, mbuf_t packet)
{
	size_t length = mbuf_pkthdr_len(packet);
	bool sent = false;

	if (length <= REDWOOD_NET_FRAME_MAX && net_link_up) {
		bpf_tap_out(ifp, DLT_EN10MB, packet, NULL, 0);
		trace_packet(packet, length);
		lck_mtx_lock(&net_tx_lock);
		sent = net_link->transmit(packet, length);
		lck_mtx_unlock(&net_tx_lock);
	}
	if (sent) {
		net_count.sent++;
		net_count.sent_bytes += length;
		ifnet_stat_increment_out(ifp, 1, (uint32_t)length, 0);
	} else {
		net_count.dropped_out++;
		ifnet_stat_increment_out(ifp, 0, 0, 1);
	}
	mbuf_freem(packet);
	return 0;
}

/* Build an Ethernet RX mbuf ready for ifnet_input(). */
static mbuf_t
net_build_rx_mbuf(const uint8_t *frame, size_t length)
{
	unsigned int chunks = 1;
	mbuf_t packet = NULL;
	char *header;

	trace_frame("in ", frame, length, length);
	if (net_ifp == NULL || length < ETHER_HDR_LEN || length > REDWOOD_NET_FRAME_MAX ||
	    mbuf_allocpacket(MBUF_DONTWAIT, length, &chunks, &packet) != 0) {
		net_count.dropped_in++;
		return NULL;
	}
	if (mbuf_copyback(packet, 0, length, frame, MBUF_DONTWAIT) != 0) {
		mbuf_freem(packet);
		net_count.dropped_in++;
		return NULL;
	}
	/* as every Ethernet driver hands a frame up: the header noted and stepped over */
	header = mbuf_data(packet);
	mbuf_pkthdr_setrcvif(packet, net_ifp);
	mbuf_pkthdr_setheader(packet, header);
	mbuf_pkthdr_adjustlen(packet, -ETHER_HDR_LEN);
	mbuf_setdata(packet, header + ETHER_HDR_LEN, length - ETHER_HDR_LEN);
	mbuf_setnextpkt(packet, NULL);
	bpf_tap_in(net_ifp, DLT_EN10MB, packet, header, ETHER_HDR_LEN);
	net_count.received++;
	net_count.received_bytes += length;
	return packet;
}

static void
net_free_rx_chain(mbuf_t head)
{
	while (head != NULL) {
		mbuf_t next = mbuf_nextpkt(head);
		mbuf_setnextpkt(head, NULL);
		mbuf_freem(head);
		head = next;
	}
}

/* A frame has arrived. */
void
redwood_net_input(const uint8_t *frame, size_t length)
{
	struct ifnet_stat_increment_param stats = { .packets_in = 1, .bytes_in = (uint32_t)length };
	mbuf_t packet = net_build_rx_mbuf(frame, length);

	if (packet != NULL) {
		ifnet_input(net_ifp, packet, &stats);
	}
}

void
redwood_net_input_flush(void)
{
	mbuf_t head;
	struct ifnet_stat_increment_param stats;

	lck_mtx_lock(&net_rx_batch_lock);
	head = net_rx_batch_head;
	if (head == NULL) {
		lck_mtx_unlock(&net_rx_batch_lock);
		return;
	}
	bzero(&stats, sizeof(stats));
	stats.packets_in = net_rx_batch_pkts;
	stats.bytes_in = net_rx_batch_bytes;
	net_rx_batch_head = NULL;
	net_rx_batch_tail = NULL;
	net_rx_batch_pkts = 0;
	net_rx_batch_bytes = 0;
	lck_mtx_unlock(&net_rx_batch_lock);

	if (net_ifp != NULL) {
		ifnet_input(net_ifp, head, &stats);
	} else {
		net_free_rx_chain(head);
	}
}

void
redwood_net_input_queue(const uint8_t *frame, size_t length)
{
	mbuf_t packet = net_build_rx_mbuf(frame, length);
	mbuf_t flush_head = NULL;
	struct ifnet_stat_increment_param stats;

	if (packet == NULL) {
		return;
	}
	lck_mtx_lock(&net_rx_batch_lock);
	if (net_rx_batch_tail != NULL) {
		mbuf_setnextpkt(net_rx_batch_tail, packet);
	} else {
		net_rx_batch_head = packet;
	}
	net_rx_batch_tail = packet;
	net_rx_batch_pkts++;
	net_rx_batch_bytes += (uint32_t)length;
	if (net_rx_batch_pkts >= REDWOOD_NET_RX_BATCH_MAX) {
		flush_head = net_rx_batch_head;
		bzero(&stats, sizeof(stats));
		stats.packets_in = net_rx_batch_pkts;
		stats.bytes_in = net_rx_batch_bytes;
		net_rx_batch_head = NULL;
		net_rx_batch_tail = NULL;
		net_rx_batch_pkts = 0;
		net_rx_batch_bytes = 0;
	}
	lck_mtx_unlock(&net_rx_batch_lock);

	if (flush_head != NULL) {
		if (net_ifp != NULL) {
			ifnet_input(net_ifp, flush_head, &stats);
		} else {
			net_free_rx_chain(flush_head);
		}
	}
}

static unsigned net_ioctls_said;

static errno_t
net_ioctl(ifnet_t ifp, u_long command, void *data)
{
	/* (a radio says it is one here too: IO80211.framework lists the interfaces whose media is 802.11) */
	const int media[] = { (net_link->wireless ? IFM_IEEE80211 : IFM_ETHER) | IFM_AUTO };
	struct ifreq *request = data;
	struct ifmediareq *media_request = data;
	user_addr_t list;
	errno_t error = 0;

	if (net_link->wireless && net_ioctls_said < 80) {
		char who[32] = "?";

		/* (while iOS's Wi-Fi side is being got to talk to this: who asks the interface what) */
		proc_selfname(who, sizeof(who));
		if (strcmp(who, "configd") != 0) {
			net_ioctls_said++;
			printf("net: en0 is asked %#lx by %s\n", command, who);
		}
	}
	switch (command) {
	case SIOCSIFADDR:
		ifnet_set_flags(ifp, IFF_UP, IFF_UP);
		if (net_link->wireless && !net_if_up) {
			net_if_up = true;
			redwood_sta_if_flags(true);
		}
		break;
	case SIOCSIFFLAGS: {
		bool is_up = (ifnet_flags(ifp) & IFF_UP) != 0;

		/* running whenever it is up: notify the station boundary when wireless IFF_UP toggles */
		ifnet_set_flags(ifp, is_up ? IFF_RUNNING : 0, IFF_RUNNING);
		if (net_link->wireless && is_up != net_if_up) {
			printf("net: en0 IFF_UP %d -> %d\n", net_if_up ? 1 : 0, is_up ? 1 : 0);
			net_if_up = is_up;
			redwood_sta_if_flags(is_up);
		}
		break;
	}
	case SIOCGIFMEDIA32:
	case SIOCGIFMEDIA64:
		/* what configd asks to learn whether the cable is in */
		list = command == SIOCGIFMEDIA64 ? ((struct ifmediareq64 *)media_request)->ifmu_ulist :
		    CAST_USER_ADDR_T(((struct ifmediareq32 *)media_request)->ifmu_ulist);
		media_request->ifm_active = media_request->ifm_current = media[0];
		media_request->ifm_mask = 0;
		media_request->ifm_status = IFM_AVALID | (net_link_up ? IFM_ACTIVE : 0);
		if (list != USER_ADDR_NULL && media_request->ifm_count > 0) {
			error = copyout(media, list, sizeof(media));
		}
		media_request->ifm_count = 1;
		break;
	case SIOCGIFDEVMTU:
		request->ifr_devmtu.ifdm_current = ifnet_mtu(ifp);
		request->ifr_devmtu.ifdm_max = ETHERMTU;
		request->ifr_devmtu.ifdm_min = IF_MINMTU;
		break;
	case SIOCSIFMTU:
		error = request->ifr_mtu > ETHERMTU || request->ifr_mtu < IF_MINMTU ? EINVAL : ifnet_set_mtu(ifp, request->ifr_mtu);
		break;
	case SIOCADDMULTI:
	case SIOCDELMULTI:
		break;                          /* the link hands us everything anyway */
	default:
		/* what iOS's Wi-Fi side asks of a radio's interface: bsd/dev/redwood_apple80211.c */
		error = net_link->wireless ? redwood_apple80211_ioctl(command, data) : EOPNOTSUPP;
		break;
	}
	return error;
}

/* Tell whoever listens for kernel events (configd does) that the link is up, or down. */
static void
net_link_event(ifnet_t ifp, uint32_t code)
{
	_Alignas(struct kern_event_msg) char message[sizeof(struct kern_event_msg) + sizeof(struct net_event_data)] = { 0 };
	struct kern_event_msg *header = (struct kern_event_msg *)message;
	struct net_event_data *about = (struct net_event_data *)(header + 1);

	header->total_size = sizeof(message);
	header->vendor_code = KEV_VENDOR_APPLE;
	header->kev_class = KEV_NETWORK_CLASS;
	header->kev_subclass = KEV_DL_SUBCLASS;
	header->event_code = code;
	about->if_family = ifnet_family(ifp);
	about->if_unit = ifnet_unit(ifp);
	strlcpy(about->if_name, ifnet_name(ifp), IFNAMSIZ);
	ifnet_event(ifp, header);
}

void
redwood_net_link_state(bool up)
{
	if (net_ifp == NULL || up == net_link_up) {
		return;
	}
	if (!up) {
		redwood_net_input_flush();
	}
	net_link_up = up;
	printf("net: the link (%s) is %s\n", net_link->name, up ? "up" : "down");
	net_link_event(net_ifp, up ? KEV_DL_LINK_ON : KEV_DL_LINK_OFF);
}

/* The interface's own thread: for a link that wants to be asked, and for the minute's line in the log. */
static void
net_thread(__unused void *parameter, __unused wait_result_t result)
{
	uint64_t said = 0, total;
	unsigned quiet = 0;

	for (unsigned tick = 1;; tick++) {
		if (net_link->poll == NULL) {
			delay_for_interval(1000, NSEC_PER_MSEC);
			total = net_count.sent + net_count.received + net_count.dropped_out + net_count.dropped_in;
			if (tick % 60 == 0 && total != said) {
				said = total;
				printf("net: so far %llu frames sent (%llu bytes), %llu received (%llu bytes); dropped: %llu out, %llu in\n",
				    net_count.sent, net_count.sent_bytes, net_count.received, net_count.received_bytes,
				    net_count.dropped_out, net_count.dropped_in);
			}
			continue;
		}
		quiet = net_link->poll() ? 0 : quiet + 1;
		/* about once a minute, if anything has moved since */
		total = net_count.sent + net_count.received + net_count.dropped_out + net_count.dropped_in;
		if (tick % 8192 == 0 && total != said) {
			said = total;
			printf("net: so far %llu frames sent (%llu bytes), %llu received (%llu bytes); dropped: %llu out, %llu in\n",
			    net_count.sent, net_count.sent_bytes, net_count.received, net_count.received_bytes,
			    net_count.dropped_out, net_count.dropped_in);
		}
		delay_for_interval(quiet < 100 ? 2 : 10, NSEC_PER_MSEC);
	}
}

bool
redwood_net_attach(const struct redwood_net_link *link)
{
	struct ifnet_init_eparams init = {
		.ver = IFNET_INIT_CURRENT_VERSION,
		.len = sizeof(init),
		/*
		 * The simple model: every frame straight to net_output(). And no Skywalk "nexus" made for
		 * the interface by itself: sockets are all that is asked of it so far.
		 */
		.flags = IFNET_INIT_LEGACY | IFNET_INIT_NX_NOAUTO,
		.uniqueid = "redwood-en0",
		.uniqueid_len = 11,
		.name = "en",
		.unit = 0,
		.family = IFNET_FAMILY_ETHERNET,
		.subfamily = link->wireless ? IFNET_SUBFAMILY_WIFI : IFNET_SUBFAMILY_ANY,
		.type = IFT_ETHER,
		.output = net_output,
		.demux = ether_demux,
		.add_proto = ether_add_proto,
		.del_proto = ether_del_proto,
		.check_multi = ether_check_multi,
		.framer_extended = ether_frameout_extended,
		.ioctl = net_ioctl,
		.broadcast_addr = etherbroadcastaddr,
		.broadcast_len = ETHER_ADDR_LEN,
	};
	const uint8_t *address = link->address;
	ifnet_t ifp = NULL;
	thread_t thread;
	errno_t error;

	if (net_link != NULL) {
		printf("net: en0 is on %s already; %s is not attached\n", net_link->name, link->name);
		return false;
	}
	net_link = link;
	net_link_up = link->up;
	net_if_up = false;
	error = ifnet_allocate_extended(&init, &ifp);
	if (error != 0) {
		printf("net: the interface cannot be made: error %d\n", error);
		net_link = NULL;
		return false;
	}
	ifnet_set_capabilities_enabled(ifp, 0, -1);
	ifnet_set_addrlen(ifp, ETHER_ADDR_LEN);
	ifnet_set_baudrate(ifp, link->wireless ? 866ULL * 1000 * 1000 : 100ULL * 1000 * 1000);
	ifnet_set_mtu(ifp, ETHERMTU);
	ifnet_set_flags(ifp, IFF_BROADCAST | IFF_MULTICAST | IFF_SIMPLEX, 0xffff);
	ifnet_set_hdrlen(ifp, ETHER_HDR_LEN);
	ifnet_set_offload(ifp, 0);
	error = ifnet_attach(ifp, NULL);
	if (error != 0) {
		printf("net: the interface cannot be attached: error %d\n", error);
		ifnet_release(ifp);
		net_link = NULL;
		return false;
	}
	ifnet_set_lladdr(ifp, address, ETHER_ADDR_LEN);
	bpfattach(ifp, DLT_EN10MB, ETHER_HDR_LEN);
	net_ifp = ifp;
	if (net_link_up) {
		net_link_event(ifp, KEV_DL_LINK_ON);
	}
	if (link->wireless) {
		/* (a radio's address is the phone's own: not for the log; and iOS's Wi-Fi side finds the interface by a service) */
		printf("net: en0 attached on %s (a radio), link %s\n", link->name, net_link_up ? "up" : "down");
		RedwoodWLANStart("en0", address);
	} else {
		printf("net: en0 attached on %s, address %02x:%02x:%02x:%02x:%02x:%02x, link %s\n", link->name, address[0],
		    address[1], address[2], address[3], address[4], address[5], net_link_up ? "up" : "down");
	}
	if (kernel_thread_start(net_thread, NULL, &thread) == KERN_SUCCESS) {
		thread_deallocate(thread);
	}
	return true;
}

void
redwood_net_init(void)
{
	PE_parse_boot_argn("net_trace", &net_trace, sizeof(net_trace));
	PE_parse_boot_argn("net_names", &net_names, sizeof(net_names));
	redwood_virtio_net_init();
	redwood_cell_attach();
}

/* ---- Wave 27: en1, the modem's IPv4 data session (QMAP mux 1) as an Ethernet interface ----
 * Modelled on ios-hyper's cell.c: the interface looks like a USB Ethernet adapter to configd,
 * which runs DHCP on it. ARP for any address and DHCP are answered in the kernel from the WDS
 * session settings; routed IPv4 frames go to IPA mux 1 and come back as frames from "the router".
 */
#define CELL_UNIT               1
#define CELL_MUX                4
#define CELL_DHCP_DISCOVER      1
#define CELL_DHCP_OFFER         2
#define CELL_DHCP_REQUEST       3
#define CELL_DHCP_ACK           5
#define CELL_DHCP_NAK           6

extern void loader_log_putc(char c);

static int
cell_log(const char *fmt, ...)
{
	char line[320];
	va_list ap;
	int n;

	va_start(ap, fmt);
	n = vsnprintf(line, sizeof(line), fmt, ap);
	va_end(ap);
	for (const char *c = line; *c != '\0'; c++) {
		loader_log_putc(*c);
	}
	printf("%s", line);
	return n;
}

static const uint8_t cell_mac[6] = { 0x02, 0x68, 0x61, 0x6b, 0x69, 0x01 };
static const uint8_t cell_router_mac[6] = { 0x02, 0x68, 0x61, 0x6b, 0x69, 0xfe };
static LCK_MTX_DECLARE(cell_lock, &net_lck_grp);
static ifnet_t cell_ifp;
static bool cell_attached;
static bool cell_link_up;
static struct {
	bool     up;
	uint32_t address, mask, router, dns1, dns2, mtu;
} cell_session;
static struct {
	uint64_t arp, dhcp, to_modem, from_modem, dropped_out, dropped_in, not_ip4;
	uint64_t seen_arp, seen_dhcp, seen_ip;
	uint64_t ioctl_media, ioctl_sifflags, ioctl_sifaddr, ioctl_other;
} cell_count;

static inline uint32_t
cell_get32(const uint8_t *p)
{
	return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static inline void
cell_put32(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v;
}

static inline void
cell_put16(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v;
}

static uint16_t
cell_checksum(const uint8_t *data, size_t length)
{
	uint32_t sum = 0;

	for (size_t i = 0; i + 1 < length; i += 2) {
		sum += (uint32_t)data[i] << 8 | data[i + 1];
	}
	if (length & 1) {
		sum += (uint32_t)data[length - 1] << 8;
	}
	while (sum >> 16) {
		sum = (sum & 0xffff) + (sum >> 16);
	}
	return (uint16_t)~sum;
}

static uint32_t
cell_mask(uint32_t address)
{
	for (unsigned bits = 24; bits >= 8; bits--) {
		uint32_t mask = 0xffffffffu << (32 - bits), host = address & ~mask;

		if (host != 0 && host != ~mask) {
			return mask;
		}
	}
	return 0xffffff00u;
}

static void
cell_input_frame(const uint8_t *frame, size_t length)
{
	ifnet_t ifp = cell_ifp;
	unsigned int chunks = 1;
	mbuf_t packet = NULL;
	char *header;
	struct ifnet_stat_increment_param stats;

	if (ifp == NULL || length < ETHER_HDR_LEN || length > REDWOOD_NET_FRAME_MAX ||
	    mbuf_allocpacket(MBUF_DONTWAIT, length, &chunks, &packet) != 0) {
		cell_count.dropped_in++;
		return;
	}
	if (mbuf_copyback(packet, 0, length, frame, MBUF_DONTWAIT) != 0) {
		mbuf_freem(packet);
		cell_count.dropped_in++;
		return;
	}
	header = mbuf_data(packet);
	mbuf_pkthdr_setrcvif(packet, ifp);
	mbuf_pkthdr_setheader(packet, header);
	mbuf_pkthdr_adjustlen(packet, -ETHER_HDR_LEN);
	mbuf_setdata(packet, header + ETHER_HDR_LEN, length - ETHER_HDR_LEN);
	mbuf_setnextpkt(packet, NULL);
	bpf_tap_in(ifp, DLT_EN10MB, packet, header, ETHER_HDR_LEN);
	bzero(&stats, sizeof(stats));
	stats.packets_in = 1;
	stats.bytes_in = (uint32_t)length;
	ifnet_input(ifp, packet, &stats);
}

static bool
cell_arp_answer(const uint8_t *frame, size_t length, uint8_t *reply, size_t cap, size_t *reply_len)
{
	const uint8_t *arp = frame + ETHER_HDR_LEN;

	if (cap < 42U || length < 42U || cell_get32(arp) != 0x00010800 || arp[4] != 6 || arp[5] != 4 ||
	    arp[7] != 1 || cell_get32(arp + 24) == cell_session.address ||
	    (cell_get32(arp + 14) != cell_session.address && cell_get32(arp + 14) != 0)) {
		return false;
	}
	memcpy(reply, frame + 6, 6);
	memcpy(reply + 6, cell_router_mac, 6);
	cell_put16(reply + 12, 0x0806);
	cell_put32(reply + 14, 0x00010800);
	reply[18] = 6; reply[19] = 4;
	cell_put16(reply + 20, 2);
	memcpy(reply + 22, cell_router_mac, 6);
	memcpy(reply + 28, arp + 24, 4);
	memcpy(reply + 32, arp + 8, 10);
	*reply_len = 42U;
	cell_count.arp++;
	return true;
}

static bool
cell_dhcp_request(const uint8_t *frame, size_t length, const uint8_t **udp)
{
	const uint8_t *ip = frame + ETHER_HDR_LEN;
	uint32_t to;
	size_t ihl;

	if (length < ETHER_HDR_LEN + 20 + 8 + 240 || (ip[0] >> 4) != 4 || ip[9] != 17 ||
	    (ip[6] & 0x3f) != 0 || ip[7] != 0) {
		return false;
	}
	ihl = 4 * (ip[0] & 0xf);
	to = cell_get32(ip + 16);
	if (ihl < 20 || ETHER_HDR_LEN + ihl + 8 + 240 > length ||
	    (to != 0xffffffffu && to != cell_session.router)) {
		return false;
	}
	*udp = ip + ihl;
	return ((*udp)[0] << 8 | (*udp)[1]) == 68 && ((*udp)[2] << 8 | (*udp)[3]) == 67;
}

static bool
cell_dhcp_answer(const uint8_t *frame, size_t length, const uint8_t *udp,
    uint8_t *reply, size_t cap, size_t *reply_len)
{
	const uint8_t *request = udp + 8, *end = frame + length, *option;
	uint8_t *ip = reply + ETHER_HDR_LEN, *rudp = ip + 20, *bootp = rudp + 8, *o;
	uint32_t type = 0, wanted = 0, kind;
	size_t size;

	if (cap < ETHER_HDR_LEN + 20U + 8U + 300U) {
		return false;
	}
	if (request[0] != 1 || request[1] != 1 || request[2] != 6 || cell_get32(request + 236) != 0x63825363) {
		return false;
	}
	for (option = request + 240; option + 2 <= end && *option != 255;
	    option += option[0] == 0 ? 1 : 2 + option[1]) {
		if (option[0] == 0) {
			continue;
		}
		if (option + 2 + option[1] > end) {
			break;
		}
		if (option[0] == 53 && option[1] == 1) {
			type = option[2];
		} else if (option[0] == 50 && option[1] == 4) {
			wanted = cell_get32(option + 2);
		}
	}
	if (type != CELL_DHCP_DISCOVER && type != CELL_DHCP_REQUEST) {
		return false;
	}
	kind = type == CELL_DHCP_DISCOVER ? CELL_DHCP_OFFER :
	    (wanted != 0 && wanted != cell_session.address ? CELL_DHCP_NAK : CELL_DHCP_ACK);
	bzero(reply, cap);
	bootp[0] = 2; bootp[1] = 1; bootp[2] = 6;
	memcpy(bootp + 4, request + 4, 4);
	memcpy(bootp + 10, request + 10, 2);
	if (kind != CELL_DHCP_NAK) {
		cell_put32(bootp + 16, cell_session.address);
		cell_put32(bootp + 20, cell_session.router);
	}
	memcpy(bootp + 28, request + 28, 16);
	cell_put32(bootp + 236, 0x63825363);
	o = bootp + 240;
	*o++ = 53; *o++ = 1; *o++ = (uint8_t)kind;
	*o++ = 54; *o++ = 4; cell_put32(o, cell_session.router); o += 4;
	if (kind != CELL_DHCP_NAK) {
		*o++ = 51; *o++ = 4; cell_put32(o, 86400); o += 4;
		*o++ = 1; *o++ = 4; cell_put32(o, cell_session.mask); o += 4;
		*o++ = 3; *o++ = 4; cell_put32(o, cell_session.router); o += 4;
		if (cell_session.dns1 != 0 || cell_session.dns2 != 0) {
			*o++ = 6; *o++ = (uint8_t)(4 * ((cell_session.dns1 != 0) + (cell_session.dns2 != 0)));
			if (cell_session.dns1 != 0) { cell_put32(o, cell_session.dns1); o += 4; }
			if (cell_session.dns2 != 0) { cell_put32(o, cell_session.dns2); o += 4; }
		}
		if (cell_session.mtu >= 576 && cell_session.mtu <= 1500) {
			*o++ = 26; *o++ = 2; cell_put16(o, cell_session.mtu); o += 2;
		}
	}
	*o++ = 255;
	size = (size_t)(o - bootp);
	if (size < 300) {
		size = 300;
	}
	cell_put16(rudp, 67); cell_put16(rudp + 2, 68);
	cell_put16(rudp + 4, (uint32_t)(8 + size)); cell_put16(rudp + 6, 0);
	ip[0] = 0x45; ip[1] = 0;
	cell_put16(ip + 2, (uint32_t)(20 + 8 + size));
	cell_put16(ip + 4, 0); cell_put16(ip + 6, 0);
	ip[8] = 64; ip[9] = 17;
	cell_put32(ip + 12, cell_session.router);
	cell_put32(ip + 16, 0xffffffffu);
	cell_put16(ip + 10, cell_checksum(ip, 20));
	memcpy(reply, request + 28, 6);
	memcpy(reply + 6, cell_router_mac, 6);
	cell_put16(reply + 12, 0x0800);
	*reply_len = ETHER_HDR_LEN + 20U + 8U + size;
	cell_count.dhcp++;
	cell_log("cell: DHCP %s answered with %s: %u.%u.%u.%u/%u.%u.%u.%u, router %u.%u.%u.%u, DNS %u.%u.%u.%u %u.%u.%u.%u, MTU %u\n",
	    type == CELL_DHCP_DISCOVER ? "discover" : "request",
	    kind == CELL_DHCP_OFFER ? "an offer" : kind == CELL_DHCP_ACK ? "an acknowledgement" : "a refusal",
	    cell_session.address >> 24, (cell_session.address >> 16) & 0xff, (cell_session.address >> 8) & 0xff, cell_session.address & 0xff,
	    cell_session.mask >> 24, (cell_session.mask >> 16) & 0xff, (cell_session.mask >> 8) & 0xff, cell_session.mask & 0xff,
	    cell_session.router >> 24, (cell_session.router >> 16) & 0xff, (cell_session.router >> 8) & 0xff, cell_session.router & 0xff,
	    cell_session.dns1 >> 24, (cell_session.dns1 >> 16) & 0xff, (cell_session.dns1 >> 8) & 0xff, cell_session.dns1 & 0xff,
	    cell_session.dns2 >> 24, (cell_session.dns2 >> 16) & 0xff, (cell_session.dns2 >> 8) & 0xff, cell_session.dns2 & 0xff, cell_session.mtu);
	return true;
}

static bool
cell_routed(const uint8_t *frame, size_t length)
{
	uint32_t to;

	if (length < ETHER_HDR_LEN + 20 || memcmp(frame, cell_router_mac, 6) != 0) {
		return false;
	}
	to = cell_get32(frame + ETHER_HDR_LEN + 16);
	return (to >> 28) != 0xe && to != 0xffffffffu && to != (cell_session.address | ~cell_session.mask);
}

static errno_t
cell_output(ifnet_t ifp, mbuf_t packet)
{
	uint8_t frame[REDWOOD_NET_FRAME_MAX];
	uint8_t reply[512];
	size_t reply_len = 0;
	size_t length = mbuf_pkthdr_len(packet);
	const uint8_t *udp = NULL;
	uint32_t type;
	bool ok = false;

	if (length < ETHER_HDR_LEN || length > sizeof(frame) ||
	    mbuf_copydata(packet, 0, length, frame) != 0) {
		cell_count.dropped_out++;
		ifnet_stat_increment_out(ifp, 0, 0, 1);
		mbuf_freem(packet);
		return 0;
	}
	bpf_tap_out(ifp, DLT_EN10MB, packet, NULL, 0);
	type = (uint32_t)frame[12] << 8 | frame[13];
	if (type == 0x0806) {
		cell_count.seen_arp++;
	} else if (type == 0x0800) {
		cell_count.seen_ip++;
	}
	lck_mtx_lock(&cell_lock);
	if (type == 0x0806) {
		ok = cell_arp_answer(frame, length, reply, sizeof(reply), &reply_len);
		if (!ok) {
			cell_count.dropped_out++;
		}
	} else if (type == 0x0800 && cell_dhcp_request(frame, length, &udp)) {
		cell_count.seen_dhcp++;
		ok = cell_session.up && cell_dhcp_answer(frame, length, udp, reply, sizeof(reply), &reply_len);
		if (!ok) {
			cell_count.dropped_out++;
		}
	} else if (type == 0x0800) {
		ok = cell_session.up && cell_routed(frame, length) &&
		    hakios_ipa_data_send(CELL_MUX, frame + ETHER_HDR_LEN, length - ETHER_HDR_LEN) == 0;
		if (ok) {
			cell_count.to_modem++;
		} else {
			cell_count.dropped_out++;
		}
	} else {
		cell_count.not_ip4++;
		cell_count.dropped_out++;
	}
	lck_mtx_unlock(&cell_lock);
	if (ok) {
		ifnet_stat_increment_out(ifp, 1, (uint32_t)length, 0);
	} else {
		ifnet_stat_increment_out(ifp, 0, 0, 1);
	}
	if (reply_len > 0) {
		cell_input_frame(reply, reply_len);
	}
	mbuf_freem(packet);
	return 0;
}

/* A packet from the modem on mux 1: an Ethernet frame from "the router". */
static void
cell_rx_cb(__unused void *ctx, uint8_t mux_id, uint8_t ip_ver,
    const uint8_t *payload, size_t length, __unused bool csum_valid)
{
	uint8_t frame[REDWOOD_NET_FRAME_MAX];

	if (mux_id != CELL_MUX) {
		return;
	}
	if (ip_ver != 4U || length < 20U || length + ETHER_HDR_LEN > sizeof(frame)) {
		cell_count.dropped_in++;
		return;
	}
	{
		static uint32_t rx_log_n;
		if (rx_log_n < 8u) {
			const uint8_t *p = payload;
			unsigned proto = p[9];
			unsigned l4 = (unsigned)(p[0] & 0x0fu) * 4u;
			unsigned sp = 0u, dp = 0u;
			uint32_t seq = rx_log_n++;
			if ((proto == 6u || proto == 17u) && l4 >= 20u && length >= (size_t)l4 + 4u) {
				sp = ((unsigned)p[l4] << 8) | p[l4 + 1];
				dp = ((unsigned)p[l4 + 2] << 8) | p[l4 + 3];
			}
			cell_log("cell: rx #%u proto=%u %u.%u.%u.%u:%u -> %u.%u.%u.%u:%u len=%zu\n",
			    seq, proto,
			    p[12], p[13], p[14], p[15], sp,
			    p[16], p[17], p[18], p[19], dp, length);
		}
	}
	memcpy(frame, cell_mac, 6);
	memcpy(frame + 6, cell_router_mac, 6);
	cell_put16(frame + 12, 0x0800);
	memcpy(frame + ETHER_HDR_LEN, payload, length);
	cell_count.from_modem++;
	cell_input_frame(frame, ETHER_HDR_LEN + length);
}

static errno_t
cell_ioctl(ifnet_t ifp, u_long command, void *data)
{
	const int media[] = { IFM_ETHER | IFM_AUTO };
	struct ifreq *request = data;
	struct ifmediareq *media_request = data;
	user_addr_t list;
	errno_t error = 0;

	switch (command) {
	case SIOCSIFADDR:
		cell_count.ioctl_sifaddr++;
		cell_log("cell: ioctl SIOCSIFADDR data=%s link=%u\n", request != NULL ? "ifr" : "null", cell_link_up ? 1U : 0U);
		break;
	case SIOCSIFFLAGS: {
		bool is_up = (ifnet_flags(ifp) & IFF_UP) != 0;

		cell_count.ioctl_sifflags++;
		cell_log("cell: ioctl SIOCSIFFLAGS data=%s ifr=0x%x up=%u\n",
		    request != NULL ? "ifr" : "null",
		    request != NULL ? (unsigned)request->ifr_flags : 0U, is_up ? 1U : 0U);
		ifnet_set_flags(ifp, is_up ? IFF_RUNNING : 0, IFF_RUNNING);
		break;
	}
	case SIOCGIFMEDIA32:
	case SIOCGIFMEDIA64:
		cell_count.ioctl_media++;
		if (cell_count.ioctl_media <= 2ULL || (cell_count.ioctl_media % 20ULL) == 0ULL) {
			cell_log("cell: ioctl SIOCGIFMEDIA #%llu link=%u flags=0x%x\n",
			    cell_count.ioctl_media, cell_link_up ? 1U : 0U, (unsigned)ifnet_flags(ifp));
		}
		list = command == SIOCGIFMEDIA64 ? ((struct ifmediareq64 *)media_request)->ifmu_ulist :
		    CAST_USER_ADDR_T(((struct ifmediareq32 *)media_request)->ifmu_ulist);
		media_request->ifm_active = media_request->ifm_current = media[0];
		media_request->ifm_mask = 0;
		media_request->ifm_status = IFM_AVALID | (cell_link_up ? IFM_ACTIVE : 0);
		if (list != USER_ADDR_NULL && media_request->ifm_count > 0) {
			error = copyout(media, list, sizeof(media));
		}
		media_request->ifm_count = 1;
		break;
	case SIOCGIFDEVMTU:
		cell_count.ioctl_other++;
		if (request == NULL) {
			error = EINVAL;
			break;
		}
		request->ifr_devmtu.ifdm_current = ifnet_mtu(ifp);
		request->ifr_devmtu.ifdm_max = ETHERMTU;
		request->ifr_devmtu.ifdm_min = IF_MINMTU;
		break;
	case SIOCSIFMTU:
		cell_count.ioctl_other++;
		if (request == NULL) {
			error = EINVAL;
			break;
		}
		error = request->ifr_mtu > ETHERMTU || request->ifr_mtu < IF_MINMTU ? EINVAL : ifnet_set_mtu(ifp, request->ifr_mtu);
		break;
	case SIOCADDMULTI:
	case SIOCDELMULTI:
		break;
	default:
		cell_count.ioctl_other++;
		if (cell_count.ioctl_other <= 4ULL) {
			cell_log("cell: ioctl unknown 0x%lx\n", (unsigned long)command);
		}
		error = EOPNOTSUPP;
		break;
	}
	return error;
}

void
redwood_cell_stats(void)
{
	uint32_t flags;

	if (!cell_attached || cell_ifp == NULL) {
		return;
	}
	flags = ifnet_flags(cell_ifp);
	cell_log("cell: stats up=%u link=%u flags=0x%x upbit=%u runbit=%u arp=%llu dhcp=%llu to_modem=%llu from_modem=%llu drop_out=%llu drop_in=%llu not_ip4=%llu seen(arp=%llu dhcp=%llu ip=%llu) ioctl(media=%llu sifflags=%llu sifaddr=%llu other=%llu)\n",
	    cell_session.up ? 1U : 0U, cell_link_up ? 1U : 0U, (unsigned)flags,
	    (flags & IFF_UP) ? 1U : 0U, (flags & IFF_RUNNING) ? 1U : 0U,
	    cell_count.arp, cell_count.dhcp, cell_count.to_modem, cell_count.from_modem,
	    cell_count.dropped_out, cell_count.dropped_in, cell_count.not_ip4,
	    cell_count.seen_arp, cell_count.seen_dhcp, cell_count.seen_ip,
	    cell_count.ioctl_media, cell_count.ioctl_sifflags, cell_count.ioctl_sifaddr, cell_count.ioctl_other);
	if (cell_session.up) {
		extern void hakios_ipa55_cell_fix_bitmap(uint32_t *before_out, uint32_t *after_out);
		extern uint32_t hakios_ipa55_cell_read_bitmaps(uint32_t *out4);
		extern uint32_t hakios_ipa55_cell_read_words(uint32_t off, uint32_t *out, uint32_t n);
		extern size_t hakios_ipa_format_stats(char *buf, size_t cap);
		static bool cell_bitmap_fixed;
		static bool cell_tbl_logged;
		uint32_t bm[4] = { 0, 0, 0, 0 };

		/* hakios_ipa_init() memsets g_ipa (wiping the rx_cb set at boot attach) -- re-arm it */
		hakios_ipa_set_rx_cb(cell_rx_cb, NULL);
		if (!cell_bitmap_fixed) {
			uint32_t before = 0, after = 0;

			cell_bitmap_fixed = true;
			hakios_ipa55_cell_fix_bitmap(&before, &after);
			(void)hakios_ipa55_cell_read_bitmaps(bm);
			cell_log("cell: IPA filter bitmap kept %x -> %x (tables %x %x %x %x)\n",
			    before, after, bm[0], bm[1], bm[2], bm[3]);
		}
		if (!cell_tbl_logged) {
			uint32_t flt[12] = { 0 }, rt[12] = { 0 };

			cell_tbl_logged = true;
			(void)hakios_ipa55_cell_read_words(0x1308u, flt, 12u);
			(void)hakios_ipa55_cell_read_words(0x1528u, rt, 12u);
			cell_log("cell: ipa v4 flt %x %x %x %x %x %x %x %x %x %x %x %x\n",
			    flt[0], flt[1], flt[2], flt[3], flt[4], flt[5],
			    flt[6], flt[7], flt[8], flt[9], flt[10], flt[11]);
			cell_log("cell: ipa v4 rt %x %x %x %x %x %x %x %x %x %x %x %x\n",
			    rt[0], rt[1], rt[2], rt[3], rt[4], rt[5],
			    rt[6], rt[7], rt[8], rt[9], rt[10], rt[11]);
		}
		{
			uint32_t drp[8] = { 0 };

			(void)hakios_ipa55_cell_read_words(0x3910u, drp, 8u);
			cell_log("cell: ipa hw drop %x %x %x %x %x %x %x %x\n",
			    drp[0], drp[1], drp[2], drp[3], drp[4], drp[5], drp[6], drp[7]);
		}
		char ipabuf[768];
		size_t ipan = hakios_ipa_format_stats(ipabuf, sizeof(ipabuf));

		for (size_t off = 0; off < ipan; off += 240) {
			size_t chunk = (ipan - off) > 240 ? 240 : (ipan - off);
			cell_log("cell: ipa %.*s\n", (int)chunk, ipabuf + off);
		}
	}
}

void
redwood_cell_attach(void)
{
	cell_log("cell: attach called (already=%u)\n", cell_attached ? 1U : 0U);
	struct ifnet_init_eparams init = {
		.ver = IFNET_INIT_CURRENT_VERSION,
		.len = sizeof(init),
		.flags = IFNET_INIT_LEGACY | IFNET_INIT_NX_NOAUTO,
		.uniqueid = "hakios-cell-en1",
		.uniqueid_len = 15,
		.name = "en",
		.unit = CELL_UNIT,
		.family = IFNET_FAMILY_ETHERNET,
		.subfamily = IFNET_SUBFAMILY_ANY,
		.type = IFT_ETHER,
		.output = cell_output,
		.demux = ether_demux,
		.add_proto = ether_add_proto,
		.del_proto = ether_del_proto,
		.check_multi = ether_check_multi,
		.framer_extended = ether_frameout_extended,
		.ioctl = cell_ioctl,
		.broadcast_addr = etherbroadcastaddr,
		.broadcast_len = ETHER_ADDR_LEN,
	};
	ifnet_t ifp = NULL;
	errno_t error;

	if (cell_attached) {
		return;
	}
	error = ifnet_allocate_extended(&init, &ifp);
	if (error != 0) {
		cell_log("cell: en1 cannot be made: error %d\n", error);
		return;
	}
	ifnet_set_capabilities_enabled(ifp, 0, -1);
	ifnet_set_addrlen(ifp, ETHER_ADDR_LEN);
	ifnet_set_baudrate(ifp, 1000ULL * 1000 * 1000);
	ifnet_set_mtu(ifp, ETHERMTU);
	ifnet_set_flags(ifp, IFF_BROADCAST | IFF_MULTICAST | IFF_SIMPLEX, 0xffff);
	ifnet_set_hdrlen(ifp, ETHER_HDR_LEN);
	ifnet_set_offload(ifp, 0);
	error = ifnet_attach(ifp, NULL);
	if (error != 0) {
		cell_log("cell: en1 cannot be attached: error %d\n", error);
		ifnet_release(ifp);
		return;
	}
	ifnet_set_lladdr(ifp, cell_mac, ETHER_ADDR_LEN);
	bpfattach(ifp, DLT_EN10MB, ETHER_HDR_LEN);
	cell_ifp = ifp;
	cell_attached = true;
	hakios_ipa_set_rx_cb(cell_rx_cb, NULL);
	cell_log("cell: en1 attached for IPA mux %u\n", (unsigned)CELL_MUX);
	if (cell_session.up) {
		cell_link_up = true;
		net_link_event(ifp, KEV_DL_LINK_ON);
	}
}

void
redwood_cell_session(bool up, uint32_t address, uint32_t mask, uint32_t gateway,
    uint32_t dns1, uint32_t dns2, uint32_t mtu)
{
	bool was_up, now_up, changed;
	uint32_t router;

	if (mtu < 576U || mtu > 1500U) {
		mtu = 1500U;
	}
	lck_mtx_lock(&cell_lock);
	was_up = cell_session.up;
	mask = cell_mask(address);
	router = (address & mask) | 1U;
	if (router == address) {
		router = (address & mask) | 2U;
	}
	changed = cell_session.address != address || cell_session.dns1 != dns1 ||
	    cell_session.dns2 != dns2 || cell_session.mtu != mtu;
	cell_session.address = address;
	cell_session.mask = mask;
	cell_session.router = router;
	cell_session.dns1 = dns1;
	cell_session.dns2 = dns2;
	cell_session.mtu = mtu;
	cell_session.up = up && address != 0U;
	now_up = cell_session.up;
	lck_mtx_unlock(&cell_lock);
	cell_log("cell: session %s: %u.%u.%u.%u (modem mask %u.%u.%u.%u gw %u.%u.%u.%u; en1 /%u router %u.%u.%u.%u), DNS %u.%u.%u.%u %u.%u.%u.%u, MTU %u\n",
	    now_up ? "UP" : "down",
	    address >> 24, (address >> 16) & 0xff, (address >> 8) & 0xff, address & 0xff,
	    mask >> 24, (mask >> 16) & 0xff, (mask >> 8) & 0xff, mask & 0xff,
	    gateway >> 24, (gateway >> 16) & 0xff, (gateway >> 8) & 0xff, gateway & 0xff,
	    (unsigned)__builtin_popcount(mask),
	    router >> 24, (router >> 16) & 0xff, (router >> 8) & 0xff, router & 0xff,
	    dns1 >> 24, (dns1 >> 16) & 0xff, (dns1 >> 8) & 0xff, dns1 & 0xff,
	    dns2 >> 24, (dns2 >> 16) & 0xff, (dns2 >> 8) & 0xff, dns2 & 0xff, mtu);
	if (cell_attached && cell_ifp != NULL) {
		if (was_up && now_up && changed) {
			cell_link_up = false;
			net_link_event(cell_ifp, KEV_DL_LINK_OFF);
		}
		if (now_up != cell_link_up) {
			cell_link_up = now_up;
			net_link_event(cell_ifp, now_up ? KEV_DL_LINK_ON : KEV_DL_LINK_OFF);
			cell_log("cell: KEV_DL_LINK_%s sent (flags=0x%x)\n", now_up ? "ON" : "OFF", (unsigned)ifnet_flags(cell_ifp));
		}
	}
}
