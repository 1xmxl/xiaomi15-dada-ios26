/*
 * The Xiaomi 15's (dada, SM8750) CPU clocks. The CPUCP firmware sets them; Android asks it over SCMI (Arm's System
 * Control and Management Interface, performance protocol 0x13) on the "cpucp" mailbox: dada's device tree
 * qcom,scmi (mboxes cpucp channel 0 to send), the request area cpu_scp_lpri at 0x17b4e000 (arm,scmi-shmem), the
 * doorbell in cpucp's "tx" registers at 0x17830000 (Linux qcom-cpucp-mbox.c: 0x100 + channel * 8). Nobody asks
 * when this kernel runs, so the cores stay at whatever the boot loader left them at.
 *
 * Done as Data A Live does it for SM8850 (ShueiTsuki/data-a-live wsl/pandora_cpu.c, the same firmware family):
 *   dadacpu=1  a look: the protocol, its domains, their levels and limits, the level now, and each domain's clock
 *              as measured on its first running CPU (a chain of dependent adds)
 *   dadacpu=2  ... and every domain set to its sustained level (the highest that is not a boost level), measured
 *              again: the system's speed until there is a governor
 *   dadacpu=3  ... and the governor (governor_thread below): each domain follows its busiest CPU, the 3D core
 *              follows its own work, and both are held down when the SoC is hot
 *   dadamemlat=1  (with any of these, or alone) CPUCP's own memory governor configured from dada's tree and started
 *              before the governor: DDR, LLCC and DDR's QoS level follow the CPUs (memlat_start below); off by default
 */
#include <kern/clock.h>
#include <kern/processor.h>
#include <kern/thread.h>
#include <libkern/libkern.h>
#include <mach/mach_types.h>
#include <pexpert/pexpert.h>
#include <sys/systm.h>
#include <vm/vm_kern.h>
#include <vm/vm_kern_xnu.h>

#define say(...) redwood_tl("dcpu: " __VA_ARGS__)
extern void redwood_tl(const char *format, ...) __printflike(1, 2);
extern vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern processor_t thread_bind(processor_t processor);
extern processor_t cpu_to_processor(int cpu);
extern unsigned int ml_get_cpu_count(void);
extern wait_result_t thread_block(thread_continue_t continuation);
extern wait_result_t assert_wait_timeout(event_t event, wait_interrupt_t interruptible, uint32_t interval, uint32_t scale_factor);
extern kern_return_t clear_wait(thread_t thread, wait_result_t result);
extern kern_return_t thread_wakeup(event_t event);

static volatile bool     g_gov_running;
static uint32_t          g_gov_wake_event;
static volatile uint32_t g_gov_touch_pending;
static volatile uint32_t g_gov_boost_armed;
static volatile uint64_t g_stat_touch_wakes;

void hakios_dada_cpu_touch_hint(void);
void
hakios_dada_cpu_touch_hint(void)
{
	extern void hakios_psci_set_interactive(bool interactive, bool dark) __attribute__((weak));
	if (!__atomic_load_n(&g_gov_running, __ATOMIC_ACQUIRE)) {
		return;
	}
	/* Keep cores in sub-1us WFI immediately on touch arrival before governor runs. */
	if (hakios_psci_set_interactive != NULL) {
		hakios_psci_set_interactive(true, false);
	}
	if (!__atomic_load_n(&g_gov_boost_armed, __ATOMIC_ACQUIRE)) {
		return;
	}
	if (__atomic_exchange_n(&g_gov_touch_pending, 1u, __ATOMIC_ACQ_REL) == 0u) {
		thread_wakeup((event_t)&g_gov_wake_event);
	}
}

#define CPUCP_TX_PHYS           0x17830000UL
#define SCMI_SHMEM_PHYS         0x17b4e000UL
#define SCMI_PERF_LIMITS_GET    0x06u
#define SCMI_PERF               0x13u
#define SCMI_QCOM               0x80u           /* Qualcomm's generic vendor protocol: dt qcom,scmi protocol@80 */

static vm_offset_t mbox, shmem;
static uint32_t token;

static inline uint32_t
rd(vm_offset_t a)
{
	return *(volatile uint32_t *)a;
}

static inline void
wr(vm_offset_t a, uint32_t v)
{
	*(volatile uint32_t *)a = v;
}

/*
 * one SCMI command to protocol proto, polled (shared memory: status +4, flags +0x10, length +0x14, header +0x18,
 * payload +0x1c). Every protocol shares the one channel (dt: protocol@80 has no shmem or mboxes of its own), and
 * only cpu_thread -- which becomes the governor -- ever calls this, so commands never overlap.
 */
static int
scmi(uint32_t proto, uint32_t msg, const uint32_t *in, uint32_t nin, uint32_t *out, uint32_t maxout, uint32_t *nout)
{
	uint64_t deadline;
	uint32_t t, len, words;

	*nout = 0;
	clock_interval_to_deadline(30, NSEC_PER_MSEC, &deadline);
	while (!(rd(shmem + 4) & 1)) {
		if (mach_absolute_time() > deadline) {
			return -1;
		}
	}
	t = (++token) & 0x3ff;
	wr(shmem + 4, 0);
	wr(shmem + 0x10, 0);
	wr(shmem + 0x14, 4 + nin * 4);
	wr(shmem + 0x18, (msg & 0xff) | (proto & 0xff) << 10 | t << 18);
	for (uint32_t i = 0; i < nin; i++) {
		wr(shmem + 0x1c + i * 4, in[i]);
	}
	__builtin_arm_dsb(0xf);
	wr(mbox + 0x100 + 4, t | 1);
	wr(mbox + 0x100, t | 1);
	clock_interval_to_deadline(50, NSEC_PER_MSEC, &deadline);
	for (;;) {
		uint32_t st = rd(shmem + 4);

		if ((st & 3) && ((rd(shmem + 0x18) >> 18) & 0x3ff) == t) {
			if (st & 2) {
				return -3;
			}
			break;
		}
		if (mach_absolute_time() > deadline) {
			return -2;
		}
	}
	len = rd(shmem + 0x14);
	words = len >= 4 ? (len - 4) / 4 : 0;
	words = MIN(words, (0x200u - 0x1c) / 4);
	for (uint32_t i = 0; i < words && i < maxout; i++) {
		out[i] = rd(shmem + 0x1c + i * 4);
	}
	*nout = MIN(words, maxout);
	return 0;
}

/*
 * MEMLAT (boot-arg dadamemlat=1). Nothing scales the memory while this kernel runs: DDR, the last-level cache (LLCC) and
 * DDR's QoS level stay where the boot left them, or at the one static vote further down (dadaddr). Linux (Sibi Sankar's
 * "QCOM SCMI Generic Vendor Extensions": PATCH V4 for x1e80100, RFC v7 for Glymur/Hamoa, June 2026) hands that job to
 * CPUCP instead: through Qualcomm's generic vendor protocol (0x80) it describes, once, the memory groups, which CPUs each
 * monitor watches and a CPU-clock -> memory-clock table per monitor, then starts the "MEMLAT" algorithm; from then on
 * CPUCP samples the CPUs' counters every few ms and votes DDR / LLCC / DDR_QOS itself. No thread or polling here.
 *
 * Every vendor command is ext_id (0), the algorithm string "MEMLAT" (0x4d454d4c4154: low word, high word), a param_id
 * and that parameter's payload; the answer is an SCMI status (and for GET_PARAM the value after it). The sequence and
 * the payloads are the reference client's (qcom_scmi_memlat_client.c in V4, scmi-qcom-memlat-devfreq.c in v7):
 *   SET_PARAM 18 COMMON_EV_MAP   { 5 events, hw 0xff, instructions, cycles, const cycles, fe stall, be stall }
 *   for each group:
 *     SET_PARAM 16 SET_MEM_GROUP { CPUs 0xff, hw, 0, 0, name[20] all 0 }
 *     SET_PARAM 19 GRP_EV_MAP    { 3 events, hw, miss, writeback, access, 0, 0 }
 *     for each monitor:
 *       SET_PARAM 17 SET_MONITOR { CPUs, hw, type (1: compute), index, name[20] }
 *       SET_PARAM 23 IPM_CEIL    { hw, index, ceiling }
 *       SET_PARAM 32 MON_FREQ_MAP { hw, index, rows, 10 x (u16 CPU MHz | u16 memory MHz or QoS level << 16) }
 *       SET_PARAM 33/34 SET_MIN_FREQ / SET_MAX_FREQ { hw, index, kHz or level }
 *   SET_PARAM 31 SAMPLE_MS { 4 }, SET_PARAM 39 EFFECTIVE_FREQ_METHOD { 1: cycles over the window }
 *   START_ACTIVITY 36 START_TIMER (no payload)
 * (V4 put kHz in the map's u16 memory column, which cannot hold 547000; v7 sends MHz, and its 10-row map: Hamoa's
 * firmware took both V4's 7 rows and v7's 10, so it reads the row count, not the length.)
 *
 * The groups, monitors, CPU lists and tables are dada's own device tree (qcom,memlat: ddr, llcc, ddrqos; the floors and
 * ceilings are the first and last entries of qcom,dcvs's ddr/llcc/ddrqos freq tables). The counter numbers are CPUCP's:
 * dt qcom,pmu qcom,pmu-events-tbl's fourth column -- ARM event 0x08 instructions -> 2, 0x11 cycles -> 0, 0x17 L2 refill
 * -> 4, Qualcomm's 0x1000 -> 8 -- which is Linux's numbering too (EV_CPU_CYCLES 0, EV_INST_RETIRED 2).
 *
 * What dada's tree does NOT give (Android runs memlat on its own CPUs here: every monitor is "qcom,sampling-enabled"),
 * so taken from Linux's x1e80100/Hamoa values: the IPM ceiling, instructions per miss at or under which a CPU counts as
 * waiting on memory -- 20000000, so in practice every CPU counts and the memory follows the CPUs' clocks through the
 * tables (boot-arg dadamlipm=); the sampling period, 4 ms (dadamlms=); DDR_QOS's hw_type, 2 in the protocol's
 * documentation but 3 in dada's qcom,dcvs (dcvs-hw-type: DDR 0, LLCC 1, L3 2, DDRQOS 3) -- 2 first, 3 if 2 is refused.
 */
#define MEMLAT_ALGO             0x4d454d4c4154ull       /* "MEMLAT" */
#define QCOM_SET_PARAM          0x10u
#define QCOM_GET_PARAM          0x11u
#define QCOM_START_ACTIVITY     0x12u
#define ML_SET_MEM_GROUP        16u
#define ML_SET_MONITOR          17u
#define ML_SET_COMMON_EV_MAP    18u
#define ML_SET_GRP_EV_MAP       19u
#define ML_IPM_CEIL             23u
#define ML_SAMPLE_MS            31u
#define ML_MON_FREQ_MAP         32u
#define ML_SET_MIN_FREQ         33u
#define ML_SET_MAX_FREQ         34u
#define ML_GET_CUR_FREQ         35u
#define ML_START_TIMER          36u
#define ML_EFFECTIVE_FREQ       39u
#define ML_MAP_ROWS             14u             /* SM8750 sun memlat.c MAX_MAP_ENTRIES = 14 */
#define ML_NONE                 0xffu           /* no counter */
#define ML_GROUPS               3u

static const struct ml_group {
	const char *name;
	uint32_t hw_type, miss_ev, min, max, mons;
	struct ml_mon {
		const char *name;
		uint32_t cpus;          /* bit n: cpu n (qcom,cpulist phandles 0x10..0x17 are cpu@0..7: cluster0 0-5, cluster1 6-7) */
		uint32_t compute;       /* qcom,compute-mon */
		uint32_t rows;
		uint32_t khz[7][2];     /* qcom,cpufreq-memfreq-tbl: CPU kHz, memory kHz (DDR_QOS: level) */
	} mon[4];
} ml_group[ML_GROUPS] = {
	{ "DDR", 0, 8, 547000, 4761000, 4, {
		  { "gold", 0x3f, 0, 6, { { 748800, 547000 }, { 960000, 1353000 }, { 1363200, 1555000 }, { 1785600, 2092000 },
			{ 2572800, 3187000 }, { 3072000, 3686000 } } },
		  { "prime", 0xc0, 0, 7, { { 614400, 547000 }, { 1017600, 1353000 }, { 1689600, 2092000 }, { 2246400, 3187000 },
			{ 2841600, 3686000 }, { 3513600, 4224000 }, { 4185600, 4761000 } } },
		  { "gold-compute", 0xff, 1, 2, { { 2227200, 547000 }, { 4185600, 2092000 } } },
		  { "prime-latfloor", 0xc0, 0, 2, { { 2841600, 547000 }, { 4185600, 4224000 } } } } },
	{ "LLCC", 1, 4, 350000, 1211000, 3, {
		  { "gold", 0x3f, 0, 4, { { 960000, 350000 }, { 1785600, 533000 }, { 2572800, 806000 }, { 3072000, 933000 } } },
		  { "prime", 0xc0, 0, 6, { { 1017600, 350000 }, { 1689600, 533000 }, { 2246400, 806000 }, { 2841600, 933000 },
			{ 3513600, 1066000 }, { 4185600, 1211000 } } },
		  { "gold-compute", 0xff, 1, 2, { { 2227200, 350000 }, { 4185600, 533000 } } } } },
	{ "DDR_QOS", 2, 8, 0, 1, 3, {
		  { "gold", 0xff, 0, 2, { { 2227200, 0 }, { 4185600, 1 } } },
		  { "prime", 0xc0, 0, 2, { { 1689600, 0 }, { 4185600, 1 } } },
		  { "prime-latfloor", 0xc0, 0, 2, { { 2246400, 0 }, { 4185600, 1 } } } } },
};

static uint32_t memlat_on;                      /* boot-arg dadamemlat */
static bool memlat_running, memlat_readback;
static uint32_t ml_hw[ML_GROUPS];               /* the hw_type CPUCP took for each group */
static bool ml_ok[ML_GROUPS];

/* scmi()'s own failures (-1 channel never free, -2 no answer, -3 channel error) and an empty answer, as statuses */
#define ML_NO_ANSWER(r)         (-100 + (r))
#define ML_EMPTY                (-104)

static const char *
scmi_status(int32_t s)
{
	static const char *const names[] = { "SUCCESS", "NOT_SUPPORTED", "INVALID_PARAMETERS", "DENIED", "NOT_FOUND",
		                             "OUT_OF_RANGE", "BUSY", "COMMS_ERROR", "GENERIC_ERROR", "HARDWARE_ERROR", "PROTOCOL_ERROR" };

	if (s <= 0 && s >= -10) {
		return names[-s];
	}
	switch (s) {
	case ML_NO_ANSWER(-1):
		return "no answer (the channel never came free)";
	case ML_NO_ANSWER(-2):
		return "no answer (timed out)";
	case ML_NO_ANSWER(-3):
		return "channel error";
	case ML_EMPTY:
		return "empty answer";
	default:
		return "unknown status";
	}
}

/* one vendor command for "MEMLAT": its status, and the first word after it in *value */
static int32_t
memlat_cmd(uint32_t msg, uint32_t param, const uint32_t *buf, uint32_t n, uint32_t *value)
{
	uint32_t in[4 + 20], out[4], got = 0;
	int r;

	n = MIN(n, 20u);
	in[0] = 0;                                      /* ext_id */
	in[1] = (uint32_t)MEMLAT_ALGO;
	in[2] = (uint32_t)(MEMLAT_ALGO >> 32);
	in[3] = param;
	for (uint32_t i = 0; i < n; i++) {
		in[4 + i] = buf[i];
	}
	r = scmi(SCMI_QCOM, msg, in, 4 + n, out, 4, &got);
	if (r) {
		return ML_NO_ANSWER(r);
	}
	if (got < 1) {
		return ML_EMPTY;
	}
	if (value) {
		*value = got > 1 ? out[1] : 0;
	}
	return (int32_t)out[0];
}

/* SET_PARAM, logged with its payload */
static int32_t
memlat_set(const char *what, uint32_t param, const uint32_t *buf, uint32_t n)
{
	int32_t s = memlat_cmd(QCOM_SET_PARAM, param, buf, n, NULL);
	char words[160];
	int at = 0;

	words[0] = 0;
	for (uint32_t i = 0; i < n && at < (int)sizeof(words) - 12; i++) {
		at += snprintf(words + at, sizeof(words) - (size_t)at, " %x", buf[i]);
	}
	say("memlat: SET_PARAM %u %s {%s }: %s\n", param, what, words, scmi_status(s));
	return s;
}

/* each configured monitor's vote as CPUCP has it now (GET_PARAM 35 GET_CUR_FREQ { hw, index, 0 }), in one line */
static void
memlat_votes(const char *when)
{
	char line[240];
	int at = 0;

	line[0] = 0;
	for (uint32_t g = 0; g < ML_GROUPS; g++) {
		if (!ml_ok[g] || at >= (int)sizeof(line) - 24) {
			continue;
		}
		at += snprintf(line + at, sizeof(line) - (size_t)at, " %s", ml_group[g].name);
		for (uint32_t m = 0; m < ml_group[g].mons && at < (int)sizeof(line) - 16; m++) {
			uint32_t buf[3] = { ml_hw[g], m, 0 }, v = 0;
			int32_t s = memlat_cmd(QCOM_GET_PARAM, ML_GET_CUR_FREQ, buf, 3, &v);

			if (s == 0) {
				at += snprintf(line + at, sizeof(line) - (size_t)at, " %u", ml_group[g].max > 1 ? v / 1000 : v);
			} else {
				at += snprintf(line + at, sizeof(line) - (size_t)at, " (%d)", s);
				if (s <= ML_NO_ANSWER(0)) {
					memlat_readback = false;        /* (a silent channel would hold the governor up 80 ms a call) */
				}
			}
		}
	}
	say("memlat: votes %s, per monitor (MHz; DDR_QOS level):%s\n", when, line);
}

/* configure CPUCP's memlat from dada's tree and start it; once, from cpu_thread, before the governor */
static void
memlat_start(void)
{
	uint32_t out[4], n = 0, in[1], buf[20], ipm = 20000000, sample_ms = 4, groups = 0, version, method = 1;
	const char *msgs[4] = { "?", "?", "?", "?" };
	char what[48];
	int32_t s;
	int r;

	PE_parse_boot_argn("dadamlipm", &ipm, sizeof(ipm));
	PE_parse_boot_argn("dadamlms", &sample_ms, sizeof(sample_ms));

	/* the protocol: there at all, and which of its commands this firmware has */
	r = scmi(SCMI_QCOM, 0, NULL, 0, out, 4, &n);
	if (r || n < 2 || out[0] != 0) {
		say("memlat: vendor protocol 0x80: no version (%d, %u words, status %s); memlat not started\n", r, n,
		    n ? scmi_status((int32_t)out[0]) : "-");
		return;
	}
	version = out[1];
	r = scmi(SCMI_QCOM, 1, NULL, 0, out, 4, &n);
	say("memlat: vendor protocol 0x80 version %#x (Linux knows 0x10000), attributes %#x (%d, status %s: %u algorithm "
	    "strings, %u agents)\n", version, n > 1 ? out[1] : 0, r, n ? scmi_status((int32_t)out[0]) : "-",
	    n > 1 ? out[1] & 0xff : 0, n > 1 ? (out[1] >> 8) & 0xff : 0);
	for (uint32_t m = 0; m < 4; m++) {
		in[0] = QCOM_SET_PARAM + m;
		r = scmi(SCMI_QCOM, 2, in, 1, out, 4, &n);
		msgs[m] = r ? scmi_status(ML_NO_ANSWER(r)) : n ? scmi_status((int32_t)out[0]) : "empty answer";
	}
	say("memlat: PROTOCOL_MESSAGE_ATTRIBUTES: SET_PARAM %s, GET_PARAM %s, START_ACTIVITY %s, STOP_ACTIVITY %s\n",
	    msgs[0], msgs[1], msgs[2], msgs[3]);

	/* SM8750 (sun) struct ev_map_msg: { u32 num_evs, u32 hw_type, u8 cid[4] } = 3 words (12 B). */
	buf[0] = 4;
	buf[1] = ML_NONE;
	buf[2] = 2u | (0u << 8) | (ML_NONE << 16) | (ML_NONE << 24);
	if (memlat_set("COMMON_EV_MAP(3w)", ML_SET_COMMON_EV_MAP, buf, 3) != 0) {
		buf[0] = 5;
		buf[1] = ML_NONE;
		buf[2] = 2;
		buf[3] = 0;
		buf[4] = buf[5] = buf[6] = ML_NONE;
		if (memlat_set("COMMON_EV_MAP(7w)", ML_SET_COMMON_EV_MAP, buf, 7) != 0) {
			say("memlat: CPUCP took no common events; memlat not started\n");
			return;
		}
	}

	for (uint32_t g = 0; g < ML_GROUPS; g++) {
		const struct ml_group *grp = &ml_group[g];

		ml_hw[g] = grp->hw_type;
		for (;;) {
			memset(buf, 0, sizeof(buf));
			buf[0] = 0xff;                  /* every CPU may feed the group (v7: cpu_possible_mask) */
			buf[1] = ml_hw[g];
			snprintf(what, sizeof(what), "SET_MEM_GROUP %s hw %u", grp->name, ml_hw[g]);
			s = memlat_set(what, ML_SET_MEM_GROUP, buf, 9);
			if (s != 0 && g == 2 && ml_hw[g] == 2) {
				ml_hw[g] = 3;           /* (dada's dcvs-hw-type for DDRQOS) */
				continue;
			}
			break;
		}
		if (s != 0) {
			continue;
		}
		buf[0] = 3;
		buf[1] = ml_hw[g];
		buf[2] = (grp->miss_ev & 0xffu) | (ML_NONE << 8) | (ML_NONE << 16) | (ML_NONE << 24);
		snprintf(what, sizeof(what), "GRP_EV_MAP %s", grp->name);
		if (memlat_set(what, ML_SET_GRP_EV_MAP, buf, 3) != 0) {
			continue;                       /* (a group without its miss counter cannot vote) */
		}
		ml_ok[g] = true;
		groups++;
		for (uint32_t m = 0; m < grp->mons; m++) {
			const struct ml_mon *mon = &grp->mon[m];
			char name[20] = { 0 };

			buf[0] = mon->cpus;
			buf[1] = ml_hw[g];
			buf[2] = mon->compute;
			buf[3] = m;
			strlcpy(name, mon->name, sizeof(name));
			memcpy(&buf[4], name, sizeof(name));
			snprintf(what, sizeof(what), "SET_MONITOR %s %s", grp->name, mon->name);
			if (memlat_set(what, ML_SET_MONITOR, buf, 9) != 0) {
				continue;
			}
			buf[0] = ml_hw[g];
			buf[1] = m;
			buf[2] = mon->compute ? 0 : ipm;
			snprintf(what, sizeof(what), "IPM_CEIL %s %s", grp->name, mon->name);
			(void)memlat_set(what, ML_IPM_CEIL, buf, 3);
			memset(buf, 0, sizeof(buf));
			buf[0] = ml_hw[g];
			buf[1] = m;
			buf[2] = mon->rows;
			for (uint32_t i = 0; i < mon->rows && i < ML_MAP_ROWS; i++) {
				uint32_t mem = grp->max > 1 ? mon->khz[i][1] / 1000 : mon->khz[i][1];

				buf[3 + i] = (mon->khz[i][0] / 1000) | mem << 16;
			}
			snprintf(what, sizeof(what), "MON_FREQ_MAP %s %s", grp->name, mon->name);
			(void)memlat_set(what, ML_MON_FREQ_MAP, buf, 3 + ML_MAP_ROWS);
			buf[0] = ml_hw[g];
			buf[1] = m;
			buf[2] = grp->min;
			snprintf(what, sizeof(what), "SET_MIN_FREQ %s %s", grp->name, mon->name);
			(void)memlat_set(what, ML_SET_MIN_FREQ, buf, 3);
			buf[2] = grp->max;
			snprintf(what, sizeof(what), "SET_MAX_FREQ %s %s", grp->name, mon->name);
			(void)memlat_set(what, ML_SET_MAX_FREQ, buf, 3);
		}
	}
	if (groups == 0) {
		say("memlat: CPUCP took no memory group; memlat not started\n");
		return;
	}
	(void)memlat_set("SAMPLE_MS", ML_SAMPLE_MS, &sample_ms, 1);
	(void)memlat_set("EFFECTIVE_FREQ_METHOD", ML_EFFECTIVE_FREQ, &method, 1);
	s = memlat_cmd(QCOM_START_ACTIVITY, ML_START_TIMER, NULL, 0, NULL);
	say("memlat: START_ACTIVITY %u START_TIMER: %s; %u of %u groups configured\n", ML_START_TIMER, scmi_status(s),
	    groups, ML_GROUPS);
	memlat_running = s == 0;
	if (memlat_running) {
		memlat_readback = true;
		delay_for_interval(1000, NSEC_PER_MSEC);
		memlat_votes("1 s after the start");
	}
}

static uint32_t
clock_here_mhz(void)
{
	uint64_t span, start, now, x = 1, rounds = 0, ns;

	nanoseconds_to_absolutetime(10 * NSEC_PER_MSEC, &span);
	start = mach_absolute_time();
	do {
		for (int i = 0; i < 1000; i++) {
			__asm__ volatile ("add %0, %0, #1\n add %0, %0, #1\n add %0, %0, #1\n add %0, %0, #1\n"
                                          "add %0, %0, #1\n add %0, %0, #1\n add %0, %0, #1\n add %0, %0, #1\n"
                                          "add %0, %0, #1\n add %0, %0, #1\n add %0, %0, #1\n add %0, %0, #1\n"
                                          "add %0, %0, #1\n add %0, %0, #1\n add %0, %0, #1\n add %0, %0, #1\n" : "+r"(x));
		}
		rounds += 1000;
		now = mach_absolute_time();
	} while (now - start < span);
	absolutetime_to_nanoseconds(now - start, &ns);
	return ns ? (uint32_t)(rounds * 16 * 1000 / ns) : 0;
}

static uint32_t
clock_on(int cpu)
{
	processor_t p = cpu_to_processor(cpu);
	uint32_t mhz;

	if (p == PROCESSOR_NULL) {
		return 0;
	}
	thread_bind(p);
	thread_block(THREAD_CONTINUE_NULL);
	mhz = clock_here_mhz();
	thread_bind(PROCESSOR_NULL);
	thread_block(THREAD_CONTINUE_NULL);
	return mhz;
}

static struct {
	uint32_t levels, sustained_khz, top_sustained, now;
	uint32_t khz[64];
} dom[4];
static uint32_t domains;

static void
clocks(const char *when)
{
	char line[200];
	int at = 0;

	for (unsigned c = 0; c < (unsigned)ml_get_cpu_count() && c < 8; c++) {
		at += snprintf(line + at, sizeof(line) - (size_t)at, " cpu%u %u", c, clock_on((int)c));
	}
	line[at] = 0;
	say("%s: MHz (dependent adds, about the clock):%s\n", when, line);
}

static uint64_t
ssb_bench_ns(void)
{
	/* Interleaved non-aliasing store + load loop: stalls heavily when PSTATE.SSBS == 0. */
	static volatile uint64_t buf[64] __attribute__((aligned(64)));
	uint64_t t0 = mach_absolute_time(), ns = 0, sum = 0;
	for (uint32_t i = 0; i < 200000u; i++) {
		uint32_t s = i & 15u;
		uint32_t l = (i + 17u) & 31u;
		buf[s] = i;
		sum += buf[32u + l];
		buf[s + 16u] = sum;
		sum += buf[32u + ((l + 5u) & 31u)];
	}
	absolutetime_to_nanoseconds(mach_absolute_time() - t0, &ns);
	__asm__ volatile ("" :: "r"(sum));
	return ns;
}

static void
enable_ssbs_all_cpus(void)
{
	uint64_t pfr1 = 0;
	__asm__ volatile ("mrs %0, ID_AA64PFR1_EL1" : "=r"(pfr1));
	uint32_t ssbs_feat = (uint32_t)((pfr1 >> 4) & 0xfu);
	if (ssbs_feat == 0u) {
		say("ssbs: ID_AA64PFR1_EL1=%#llx (not supported)\n", pfr1);
		return;
	}
	unsigned ncpus = ml_get_cpu_count();
	uint64_t sctlr_was = 0, sctlr_now = 0, ssbs_was = 0, ssbs_now = 0;
	uint64_t ns_before = 0, ns_after = 0;
	for (unsigned c = 0; c < ncpus && c < 8; c++) {
		processor_t p = cpu_to_processor((int)c);
		if (p == PROCESSOR_NULL) {
			continue;
		}
		thread_bind(p);
		thread_block(THREAD_CONTINUE_NULL);
		uint64_t sctlr = 0, ssbs = 0;
		__asm__ volatile ("mrs %0, SCTLR_EL1" : "=r"(sctlr));
		__asm__ volatile ("mrs %0, S3_3_C4_C2_6" : "=r"(ssbs));
		if (c == ncpus - 1) {
			sctlr_was = sctlr;
			ssbs_was = ssbs;
			ns_before = ssb_bench_ns();
		}
		sctlr |= (1ull << 44); /* SCTLR_EL1.DSSBS = 1: preserve SSBS=1 on exception entry */
		uint64_t ssbs_one = (1ull << 12);
		__asm__ volatile ("msr SCTLR_EL1, %0\n isb\n msr S3_3_C4_C2_6, %1\n isb" :: "r"(sctlr), "r"(ssbs_one));
		if (c == ncpus - 1) {
			__asm__ volatile ("mrs %0, SCTLR_EL1" : "=r"(sctlr_now));
			__asm__ volatile ("mrs %0, S3_3_C4_C2_6" : "=r"(ssbs_now));
			ns_after = ssb_bench_ns();
		}
		thread_bind(PROCESSOR_NULL);
		thread_block(THREAD_CONTINUE_NULL);
	}
	say("ssbs: feat=%u cpus=%u SCTLR %#llx->%#llx SSBS %#llx->%#llx; ssb_bench %llu->%llu us\n",
	    ssbs_feat, ncpus, sctlr_was, sctlr_now, ssbs_was, ssbs_now, ns_before / 1000ull, ns_after / 1000ull);
}

static void
membench_once(const char *when)
{
	const vm_size_t sz = 16u << 20;
	vm_offset_t va = 0;
	unsigned cpu = ml_get_cpu_count() > 0 ? ml_get_cpu_count() - 1 : 0;
	processor_t p = cpu_to_processor((int)cpu);

	if (p == PROCESSOR_NULL) {
		return;
	}
	if (kmem_alloc(kernel_map, &va, sz, (kma_flags_t)(KMA_DATA | KMA_ZERO), VM_KERN_MEMORY_OSFMK) != KERN_SUCCESS) {
		say("membench %s: kmem_alloc 16M failed\n", when);
		return;
	}
	thread_bind(p);
	thread_block(THREAD_CONTINUE_NULL);

	/* 1. Sequential write (3 x 16 MiB = 48 MiB) */
	volatile uint64_t *wptr = (volatile uint64_t *)va;
	const size_t n64 = sz / sizeof(uint64_t);
	uint64_t t0 = mach_absolute_time(), ns_wr = 0, ns_rd = 0, ns_l1 = 0, ns_16m = 0;
	for (uint32_t pass = 0; pass < 3; pass++) {
		uint64_t v = 0x5a5a5a5a00000000ull | pass;
		for (size_t i = 0; i < n64; i += 4) {
			wptr[i] = v;
			wptr[i + 1] = v;
			wptr[i + 2] = v;
			wptr[i + 3] = v;
		}
	}
	absolutetime_to_nanoseconds(mach_absolute_time() - t0, &ns_wr);

	/* 2. Sequential read (3 x 16 MiB = 48 MiB) */
	const uint64_t *rptr = (const uint64_t *)va;
	uint64_t acc0 = 0, acc1 = 0, acc2 = 0, acc3 = 0;
	t0 = mach_absolute_time();
	for (uint32_t pass = 0; pass < 3; pass++) {
		for (size_t i = 0; i < n64; i += 4) {
			acc0 += rptr[i];
			acc1 += rptr[i + 1];
			acc2 += rptr[i + 2];
			acc3 += rptr[i + 3];
		}
	}
	absolutetime_to_nanoseconds(mach_absolute_time() - t0, &ns_rd);
	__asm__ volatile ("" :: "r"(acc0 + acc1 + acc2 + acc3));

	/* 3. L1 pointer chase: 16 KiB (256 x 64B lines), 65536 hops */
	uint32_t *p32 = (uint32_t *)va;
	for (uint32_t i = 0; i < 256; i++) {
		uint32_t next = (i + 37u) & 255u;
		p32[i * 16u] = next * 16u;
	}
	uint32_t idx = 0;
	t0 = mach_absolute_time();
	for (uint32_t hop = 0; hop < 65536u; hop++) {
		idx = p32[idx];
	}
	absolutetime_to_nanoseconds(mach_absolute_time() - t0, &ns_l1);
	__asm__ volatile ("" :: "r"(idx));

	/* 4. 16 MiB DRAM/LLCC pointer chase: 65536 x 256B nodes, coprime stride 13109 -> full 65536-node cycle */
	const uint32_t nodes = 65536u;
	for (uint32_t i = 0; i < nodes; i++) {
		uint32_t next = (i + 13109u) & (nodes - 1u);
		p32[i * 64u] = next * 64u;
	}
	idx = 0;
	t0 = mach_absolute_time();
	for (uint32_t hop = 0; hop < nodes; hop++) {
		idx = p32[idx];
	}
	absolutetime_to_nanoseconds(mach_absolute_time() - t0, &ns_16m);
	__asm__ volatile ("" :: "r"(idx));

	thread_bind(PROCESSOR_NULL);
	thread_block(THREAD_CONTINUE_NULL);
	kmem_free(kernel_map, va, sz);

	uint64_t wr_mbps = ns_wr ? (48ull * 1000000000ull / ns_wr) : 0;
	uint64_t rd_mbps = ns_rd ? (48ull * 1000000000ull / ns_rd) : 0;
	uint64_t l1_d10 = (ns_l1 * 10ull) / 65536ull;
	uint64_t d16m_ns = ns_16m / nodes;
	say("membench %s (cpu%u): wr %llu MB/s, rd %llu MB/s, lat_16K %llu.%llu ns, lat_16M %llu ns\n",
	    when, cpu, wr_mbps, rd_mbps, l1_d10 / 10ull, l1_d10 % 10ull, d16m_ns);
}

extern bool hakios_rpmh_write(const char *name, uint32_t value);
extern bool hakios_dada_cpu_bcm_vote(const char *name, uint32_t khz, uint32_t *value);

enum cpu_memory_level {
	CPU_MEMORY_IDLE,
	CPU_MEMORY_ACTIVE,
	CPU_MEMORY_HEAVY,
	CPU_MEMORY_LEVELS,
};

/* Selected DDR and LLCC OPPs from the Xiaomi SM8750 device tree, in kHz. */
static const uint32_t cpu_memory_khz[CPU_MEMORY_LEVELS][2] = {
	[CPU_MEMORY_IDLE] = { 547000, 350000 },
	[CPU_MEMORY_ACTIVE] = { 2092000, 806000 },
	[CPU_MEMORY_HEAVY] = { 4761000, 1211000 },
};
static uint32_t cpu_memory_bcm[CPU_MEMORY_LEVELS][2];
static uint32_t cpu_memory_mc0_bcm[CPU_MEMORY_LEVELS][2];
static enum cpu_memory_level cpu_memory_level = CPU_MEMORY_LEVELS;
static bool cpu_memory_native;

static bool
cpu_memory_set(enum cpu_memory_level level)
{
	static int32_t vote_mc0 = -1;
	if (vote_mc0 < 0) {
		uint32_t v = 0;
		vote_mc0 = (PE_parse_boot_argn("dadaddr_mc0", &v, sizeof(v)) && v != 0) ? 1 : 0;
	}
	bool mc0 = false, sh0 = false, qos = false;
	if (vote_mc0 > 0) {
		const uint32_t acv = (1u << 30) | (1u << 29) | (level != CPU_MEMORY_IDLE ? (1u << 2) : 0u);
		mc0 = hakios_rpmh_write("MC0", cpu_memory_mc0_bcm[level][0]);
		sh0 = hakios_rpmh_write("SH0", cpu_memory_mc0_bcm[level][1]);
		qos = hakios_rpmh_write("ACV", acv);
	}
	const bool ddr = hakios_rpmh_write("MC4", cpu_memory_bcm[level][0]);
	const bool llcc = hakios_rpmh_write("SH5", cpu_memory_bcm[level][1]);
	if (!ddr || !llcc) {
		return false;
	}
	static bool mem_logged_once;
	static int32_t mem_log_verbose = -1;
	if (mem_log_verbose < 0) {
		uint32_t v = 0;
		mem_log_verbose = (PE_parse_boot_argn("dadacpu_log", &v, sizeof(v)) && v != 0) ? 1 : 0;
	}
	cpu_memory_level = level;
	if (!mem_logged_once || mem_log_verbose > 0) {
		mem_logged_once = true;
		say("memory bandwidth: requested DDR %u MHz (MC4 %#x), LLCC %u MHz (SH5 %#x) mc0=%u (%u%u%u)\n",
		    cpu_memory_khz[level][0] / 1000, cpu_memory_bcm[level][0],
		    cpu_memory_khz[level][1] / 1000, cpu_memory_bcm[level][1],
		    (uint32_t)(vote_mc0 > 0), mc0, sh0, qos);
	}
	return true;
}

static bool
cpu_memory_start(void)
{
	for (unsigned level = 0; level < CPU_MEMORY_LEVELS; level++) {
		if (!hakios_dada_cpu_bcm_vote("MC4", cpu_memory_khz[level][0], &cpu_memory_bcm[level][0]) ||
		    !hakios_dada_cpu_bcm_vote("SH5", cpu_memory_khz[level][1], &cpu_memory_bcm[level][1])) {
			return false;
		}
		if (!hakios_dada_cpu_bcm_vote("MC0", cpu_memory_khz[level][0], &cpu_memory_mc0_bcm[level][0])) {
			cpu_memory_mc0_bcm[level][0] = cpu_memory_bcm[level][0];
		}
		if (!hakios_dada_cpu_bcm_vote("SH0", cpu_memory_khz[level][1], &cpu_memory_mc0_bcm[level][1])) {
			cpu_memory_mc0_bcm[level][1] = cpu_memory_bcm[level][1];
		}
	}
	return cpu_memory_set(CPU_MEMORY_HEAVY);
}

static void
cpu_memory_legacy_vote(uint32_t ib, bool active)
{
	const uint32_t vote = (1u << 30) | (1u << 29) | ((ib & 0x3fffu) << 14) | (ib & 0x3fffu);
	const uint32_t acv = (1u << 30) | (1u << 29) | (active ? 1u << 2 : 0u);
	const bool mc0 = hakios_rpmh_write("MC0", vote);
	const bool sh0 = hakios_rpmh_write("SH0", vote);
	const bool mc4 = hakios_rpmh_write("MC4", vote);
	const bool sh5 = hakios_rpmh_write("SH5", vote);
	const bool qos = hakios_rpmh_write("ACV", acv);
	say("memory bandwidth: legacy vote %#x accepted MC0/SH0/MC4/SH5/ACV %u%u%u%u%u\n",
	    vote, mc0, sh0, mc4, sh5, qos);
}

static void governor_thread(void *arg, wait_result_t w);

static void
cpu_thread(void *arg, wait_result_t w __unused)
{
	uint32_t stage = (uint32_t)(uintptr_t)arg, out[64], n = 0, in[3], version;
	int r;

	delay_for_interval(15000, NSEC_PER_MSEC);
	mbox = ml_io_map(CPUCP_TX_PHYS, 0x1000);
	shmem = ml_io_map(SCMI_SHMEM_PHYS, 0x1000);
	if (stage == 0) {
		memlat_start();                                 /* (dadamemlat=1 alone: memlat and nothing else) */
		return;
	}
	clocks("as the boot left them");
	r = scmi(SCMI_PERF, 0, NULL, 0, out, 64, &n);
	if (r || n < 2) {
		say("SCMI performance protocol: no answer (%d, %u words; channel status %#x)\n", r, n, rd(shmem + 4));
		return;
	}
	version = out[1];
	r = scmi(SCMI_PERF, 1, NULL, 0, out, 64, &n);
	domains = (!r && n >= 2) ? MIN(out[1] & 0xffff, 4u) : 0;
	say("SCMI performance protocol %#x: %u domains\n", version, domains);
	for (uint32_t d = 0; d < domains; d++) {
		uint32_t index = 0, entry = (version >> 16) >= 4 ? 5 : 3;
		char name[17] = { 0 };

		in[0] = d;
		r = scmi(SCMI_PERF, 3, in, 1, out, 64, &n);
		if (!r && n >= 9) {
			memcpy(name, &out[5], 16);
		}
		dom[d].sustained_khz = n > 3 ? out[3] : 0;
		for (int guard = 0; guard < 64; guard++) {
			in[0] = d;
			in[1] = index;
			r = scmi(SCMI_PERF, 4, in, 2, out, 64, &n);
			if (r || n < 2 || out[0] != 0) {
				break;
			}
			uint32_t got = out[1] & 0xfff, left = out[1] >> 16;

			for (uint32_t i = 0; i < got && 2 + (i + 1) * entry <= n && index + i < 64; i++) {
				const uint32_t *e = &out[2 + i * entry];

				dom[d].khz[index + i] = entry == 5 ? e[3] : e[0];
			}
			index += got;
			if (!left || !got) {
				break;
			}
		}
		dom[d].levels = MIN(index, 64u);
		dom[d].top_sustained = 0;
		{
			uint32_t turbo = 1;
			PE_parse_boot_argn("dadacpu_turbo", &turbo, sizeof(turbo));
			for (uint32_t l = 0; l < dom[d].levels; l++) {
				if (turbo != 0u || dom[d].khz[l] <= dom[d].sustained_khz || dom[d].sustained_khz == 0) {
					dom[d].top_sustained = l;
				}
			}
		}
		in[0] = d;
		r = scmi(SCMI_PERF, 8, in, 1, out, 64, &n);
		dom[d].now = (!r && n > 1 && out[0] == 0) ? out[1] : ~0u;
		say("domain %u '%s': %u levels, %u .. %u kHz, sustained %u kHz (level %u), level now %d\n", d, name,
		    dom[d].levels, dom[d].khz[0], dom[d].levels ? dom[d].khz[dom[d].levels - 1] : 0, dom[d].sustained_khz,
		    dom[d].top_sustained, (int)dom[d].now);

		r = scmi(SCMI_PERF, SCMI_PERF_LIMITS_GET, in, 1, out, 64, &n);
		if (!r && n >= 3 && out[0] == 0) {
			say("domain %u firmware limits: max %u min %u (SCMI performance units)\n", d, out[1], out[2]);
		} else {
			say("domain %u firmware limits unavailable: transport %d, status %d, %u words\n",
			    d, r, n ? (int)out[0] : 0, n);
		}
	}
	if (stage < 2) {
		if (memlat_on) {
			memlat_start();
		}
		return;
	}
	/* Apply the boot ceiling before the first SCMI performance vote. */
	uint32_t boot_cpu_khz = 2400000;
	PE_parse_boot_argn("dadacpu_khz", &boot_cpu_khz, sizeof(boot_cpu_khz));
	for (uint32_t d = 0; d < domains; d++) {
		while (boot_cpu_khz != 0 && dom[d].top_sustained > 0 &&
		    dom[d].khz[dom[d].top_sustained] > boot_cpu_khz) {
			dom[d].top_sustained--;
		}
		in[0] = d;
		in[1] = dom[d].top_sustained;
		r = scmi(SCMI_PERF, 7, in, 2, out, 8, &n);
		in[0] = d;
		(void)scmi(SCMI_PERF, 8, in, 1, out + 4, 4, &n);
		say("domain %u asked for level %u (%u kHz): %d/%d, level now %d\n", d, dom[d].top_sustained,
		    dom[d].khz[dom[d].top_sustained], r, (int)out[0], (int)out[5]);
	}
	delay_for_interval(50, NSEC_PER_MSEC);
	clocks("at the sustained levels");
	enable_ssbs_all_cpus();
	membench_once("before-memlat");
	if (memlat_on) {
		memlat_start();
	}
	/*
	 * Xiaomi's native device tree uses host sampling for DDR and LLCC.
	 * Keep the old floor available if the board cannot accept separate votes.
	 */
	uint32_t bandwidth = 0x1000, native_votes = 1, force_floor = 0;
	PE_parse_boot_argn("dadaddr", &bandwidth, sizeof(bandwidth));
	PE_parse_boot_argn("dadaddr_native", &native_votes, sizeof(native_votes));
	PE_parse_boot_argn("dadaddr_floor", &force_floor, sizeof(force_floor));
	if (!memlat_running && native_votes != 0 && force_floor == 0 && bandwidth != 0) {
		cpu_memory_native = cpu_memory_start();
	}
	if (!cpu_memory_native && bandwidth != 0 && (!memlat_running || force_floor != 0)) {
		cpu_memory_legacy_vote(bandwidth, true);
	}
	delay_for_interval(20, NSEC_PER_MSEC);
	membench_once(cpu_memory_native ? "with-native-memory-vote" : "after-memory-init");
	if (stage >= 3) {
		governor_thread(NULL, THREAD_AWAKENED);         /* (this thread becomes the governor) */
	}
}

/*
 * THE GOVERNOR (dadacpu=3). With every core at its top sustained level and the 3D core at 734 MHz for good (dadacpu=2),
 * the phone ran hot in the hand. As Data A Live does it for SM8850 (pandora_cpu.c, patches 0201-0213), which is
 * Linux's schedutil:
 *
 *   CPU   every 20 ms, each domain's busiest CPU (idle time from the scheduler's own stamps: hakios_cpu_idle.c), and
 *         the lowest level that gives 1.25 x what it used at the clock it ran at; nearly always busy (over 85 %), at
 *         least twice that clock. Up at once, down when four windows in a row want less. Never above the sustained
 *         level (the boost levels are left alone) nor the thermal cap.
 *   GPU   every 20 ms the share of the window the 3D core spent on submissions (hakios_dada_gpu.c); over 75 % a speed
 *         up, under 35 % for ten windows a speed down; between 342 MHz and 832 MHz, and the thermal cap.
 *   heat  every 100 ms the hottest of the SoC's 47 sensors (qcom,tsens-v2: four controllers, DT tsens0-3; sensor S's
 *         reading at TM + 0xa0 + 4 S, bits 0-11 signed tenths of a degree, bit 21 valid). Over 85 C every cap one level
 *         down, under 75 C one back up; over 95 C every cap straight to half. Android's own trips are near 95-105 C;
 *         these are lower, for a phone that is held.
 *
 * Every 2 s: each domain's level and clock, its busiest CPU, the GPU's speed and busyness, the hottest sensor, the caps.
 */
extern uint64_t hakios_cpu_idle_at(int cpu, uint64_t now);
extern void hakios_prime_sched_stats(uint64_t *, uint64_t *, uint64_t *);
extern int hakios_cpu_cluster(int cpu);
extern uint64_t hakios_dada_gpu_busy_us(void);
extern bool hakios_dada_gpu_has_pending_work(void);
extern bool hakios_dada_gpu_hw_busy_ticks(uint64_t *ticks);
extern uint32_t hakios_dada_gpu_speeds(uint32_t *mhz, uint32_t max);
extern bool hakios_dada_gpu_set_speed(uint32_t index);

#define WINDOW_MS               10              /* YC uperf: baseSampleTime = 0.01 s */
#define MAX_CPUS                8
#define GPU_LOW                 3               /* v46: ~342 MHz idle floor cuts idle GPU heat vs 525 MHz */
#define GPU_HIGH                10              /* 832 MHz (dadatherm=0; split: the table's fastest, gpu_high) */
#define HOT                     850             /* tenths of a degree */
#define COOL                    750
#define TOO_HOT                 950
/*
 * ... unless boot-args dadahot=, dadacool=, dadatoohot= (tenths of a degree) say otherwise: the hottest of 47 sensors is a
 * core's junction, at 80-90 C whenever the phone works, so with 85/75 the GPU sat at 342-443 MHz through most of a run
 * (g2k34). hot_where says which sensor it was (controller * 100 + sensor), in the 2 s line.
 */
static int32_t hot = HOT, cool = COOL, too_hot = TOO_HOT;
static uint32_t hot_where;
/*
 * dadatherm=1 (the default): each domain by its own sensors and at the limits Qualcomm's device tree gives this SoC (dt
 * thermal-zones, thermal-hal-config): the 3D core by gpuss-0..7 (tsens2 sensors 1-8), passive from 95 C; the CPU domains by
 * their cores' and cluster's sensors (tsens0 1-14: the six, tsens1 1-6: the two), passive from 120 C there -- here from 105,
 * the hardware's own limits (LMh) act on the CPUs too. Over 110 C anywhere every cap halves, as before. The thresholds of
 * the 3D core use a passive threshold 5 C above dadahot in split mode, capped at dadatoohot.
 * dadatherm=0: the hottest of all the sensors for everything, at 85/75/95 C (before 29 October).
 */
static uint32_t therm_split = 1;
/*
 * dadaboost=MS (default 1500): for that long after a finger touches the screen, the 3D core is kept at gpu_boost (default 9,
 * 734 MHz) or above and every CPU domain at its top sustained level -- within the heat caps. The governor otherwise climbs one
 * speed per 20 ms window once the GPU is busy, and the first frames of a swipe met it at 342-443 MHz: the stutter as a finger
 * starts to move (Android's touch boost does the same). 0: off.
 */
extern uint64_t redwood_touch_last;
static uint32_t touch_boost_ms = 1500, gpu_boost = 13; /* v49: 1.5s touch/CC snap to 1100 MHz GPU (fits 120Hz 8.3ms budget), 342 MHz cool idle */
static int32_t any_too_hot = 1180;  /* v51: 118 C SM8750 junction ceiling (DT passive 115-120 C; hardware LMh active) */
#define ANY_TOO_HOT             any_too_hot

/* the hottest valid sensor of controller c, sensors from..to, in tenths of a degree, or INT32_MIN */
static int32_t hottest_of(unsigned c, uint32_t from, uint32_t to);

static const uint64_t tsens_tm[] = { 0x0c228000, 0x0c229000, 0x0c22a000, 0x0c22b000 };
static const uint32_t tsens_count[] = { 15, 7, 16, 9 };
static vm_offset_t tsens_va[4];

static int32_t
hottest_of(unsigned c, uint32_t from, uint32_t to)
{
	int32_t best = INT32_MIN;

	if (tsens_va[c] == 0) {
		tsens_va[c] = ml_io_map(tsens_tm[c], 0x1000);
	}
	for (uint32_t s = from; tsens_va[c] != 0 && s <= to && s < tsens_count[c]; s++) {
		uint32_t v = rd(tsens_va[c] + 0xa0 + 4 * s);
		int32_t t = (int32_t)(v << 20) >> 20;

		if ((v & (1u << 21)) && t > best && t < 1500) {
			best = t;
		}
	}
	return best;
}

/* the hottest valid sensor, in tenths of a degree, or INT32_MIN */
static int32_t
hottest(void)
{
	int32_t best = INT32_MIN;

	for (unsigned c = 0; c < 4; c++) {
		if (tsens_va[c] == 0) {
			tsens_va[c] = ml_io_map(tsens_tm[c], 0x1000);
		}
		for (uint32_t s = 0; tsens_va[c] != 0 && s < tsens_count[c]; s++) {
			uint32_t v = rd(tsens_va[c] + 0xa0 + 4 * s);
			int32_t t = (int32_t)(v << 20) >> 20;

			if ((v & (1u << 21)) && t > best && t < 1500) {
				best = t;
				hot_where = c * 100 + s;
			}
		}
	}
	return best;
}

static bool
set_level(uint32_t d, uint32_t level)
{
	uint32_t in[2] = { d, level }, out[4], n = 0;

	return scmi(SCMI_PERF, 7, in, 2, out, 4, &n) == 0 && n >= 1 && out[0] == 0;
}

/*
 * YC uperf v3 "performance" profile frequency target (integer-only):
 *   - latencyTime = 0.0 (immediate upward response)
 *   - margin = 0.4 steady (1.4x), 0.8 interactive/touch/gesture (1.8x)
 *   - junk/heavy burst = 0.5 (+50% of domain top_sustained when eff_busy >= 70% or gpu_busy >= 45%)
 */
static inline uint64_t
dada_cpu_yc_perf_target_khz(uint32_t domain, uint32_t cur_khz, uint32_t max_khz,
    uint32_t eff_busy, uint32_t busy_sum, uint32_t gpu_busy, bool interactive)
{
	const uint64_t margin_pct = interactive ? 160ull : 125ull;
	uint64_t want_khz = (uint64_t)cur_khz * (uint64_t)eff_busy * margin_pct / 100000ull;

	/* Only burst +max/2 on interactive load or real sustained heavy load (ewma >= 75%). */
	if ((interactive && (eff_busy >= 700u || gpu_busy >= 450u)) || eff_busy >= 750u) {
		uint64_t burst_khz = (uint64_t)cur_khz + ((uint64_t)max_khz / 2ull);
		if (burst_khz > want_khz) {
			want_khz = burst_khz;
		}
	}
	if (domain == 0u) {
		if (eff_busy >= 650u && want_khz < 2227200ull) want_khz = 2227200ull;
		else if (eff_busy >= 400u && want_khz < 1555200ull) want_khz = 1555200ull;
		if (busy_sum >= 1200u && want_khz < 1785600ull) want_khz = 1785600ull;
	} else {
		if ((eff_busy >= 550u || busy_sum >= 950u) && want_khz < 2841600ull) want_khz = 2841600ull;
		else if ((eff_busy >= 350u || busy_sum >= 650u) && want_khz < 2246400ull) want_khz = 2246400ull;
	}
	return want_khz;
}

static uint32_t
dada_gpu_next_level(bool boosted, bool touch_warm, uint32_t gpu, uint32_t gpu_busy,
    uint32_t gpu_low, uint32_t gpu_cap, uint32_t gpu_boost_lvl, uint32_t gpu_speeds, uint32_t *gpu_down)
{
	uint32_t want = gpu;
	uint32_t fast = gpu_boost_lvl < gpu_speeds ? gpu_boost_lvl : gpu_cap;
	if (gpu_busy >= 750u && gpu < gpu_cap) {
		want = MIN(MAX(gpu + 4u, fast), gpu_cap);
		*gpu_down = 0;
	} else if (gpu_busy > 500u && gpu < gpu_cap) {
		want = MIN(MAX(gpu + 2u, fast), gpu_cap);
		*gpu_down = 0;
	} else if (gpu_busy > 300u && gpu < gpu_cap) {
		want = gpu + 1u;
		*gpu_down = 0;
	} else if (gpu_busy < 200u && gpu > gpu_low) {
		uint32_t hold = (gpu_busy == 0u) ? 12u : (touch_warm ? 24u : 18u);
		if (++(*gpu_down) >= hold) {
			want = gpu - 1u;
			*gpu_down = 0;
		}
	} else {
		*gpu_down = 0;
	}
	if (boosted && want < gpu_boost_lvl && gpu_boost_lvl < gpu_speeds) {
		want = gpu_boost_lvl;
		*gpu_down = 0;
	}
	return MIN(want, gpu_cap);
}

static void
governor_thread(void *arg __unused, wait_result_t w __unused)
{
	uint64_t idle_was[MAX_CPUS] = { 0 }, at_was, gpu_was, window;
	uint32_t level[4], cap[4], down[4] = { 0 }, ewma_busy[4] = { 0 }, ewma_sum[4] = { 0 };
	uint32_t cpus = MIN(ml_get_cpu_count(), (unsigned)MAX_CPUS);
	uint32_t gpu_mhz[16] = { 0 }, gpu_speeds = hakios_dada_gpu_speeds(gpu_mhz, 16), gpu = 9, gpu_cap = GPU_HIGH;
	uint64_t gpu_hw_was = 0, gpu_hold_until = 0, gpu_hold_duration;
	uint32_t gpu_busy_at_low = 0, gpu_heat_limited = 0;
	bool gpu_hw_baseline = false;
	uint32_t gpu_pending_windows = 0, gpu_queued_samples = 0, gpu_hw_samples = 0;
	uint32_t cpu_burst[4] = { 0 };
	uint32_t perf_only = 0, both_hot = 0;
	uint32_t limited[2] = {0}, top_req[2] = {0}, heavy = 0, gpu_sum = 0;
	int32_t peak_temp = INT32_MIN;
	uint32_t first_top[4] = {0};
	uint32_t gpu_down = 0, ticks = 0, busy_shown[4] = { 0 }, gpu_busy_shown = 0, cpu_busy_sum[MAX_CPUS] = { 0 };
	int cluster[MAX_CPUS];
	int32_t temp = INT32_MIN, gpu_temp = INT32_MIN;
	uint32_t ddr_active_ib = 0x1000u, ddr_idle_ib = 0x600u, ddr_quiet = 0, cur_ddr_ib = 0, memory_decay = 0;
	bool ddr_dynamic = false;
	extern void hakios_psci_set_interactive(bool interactive, bool dark) __attribute__((weak));
	extern volatile uint32_t hakios_dada_wifi_init_active __attribute__((weak));
	uint32_t gpu_high = GPU_HIGH;
	uint32_t cpu_dynamic = 1, gpu_dynamic = 1;

	PE_parse_boot_argn("dadacpu_dynamic", &cpu_dynamic, sizeof(cpu_dynamic));
	PE_parse_boot_argn("dadagpu_dynamic", &gpu_dynamic, sizeof(gpu_dynamic));
	nanoseconds_to_absolutetime((uint64_t)WINDOW_MS * NSEC_PER_MSEC, &window);
	nanoseconds_to_absolutetime(220ull * NSEC_PER_MSEC, &gpu_hold_duration);
	PE_parse_boot_argn("dadatherm", &therm_split, sizeof(therm_split));
	PE_parse_boot_argn("dadaboost", &touch_boost_ms, sizeof(touch_boost_ms));
	PE_parse_boot_argn("dadaboost_gpu", &gpu_boost, sizeof(gpu_boost));
	if (!memlat_running) {
		uint32_t wifi_on = 0;
		bool idle_explicit;
		PE_parse_boot_argn("dadawifi", &wifi_on, sizeof(wifi_on));
		PE_parse_boot_argn("dadaddr", &ddr_active_ib, sizeof(ddr_active_ib));
		idle_explicit = PE_parse_boot_argn("dadaddr_idle", &ddr_idle_ib, sizeof(ddr_idle_ib));
		if (wifi_on != 0 && ddr_idle_ib < 0x600u) {
			ddr_idle_ib = 0x600u;
		} else if (wifi_on == 0 && !idle_explicit) {
			ddr_idle_ib = 0x200u;
		}
		ddr_dynamic = (ddr_active_ib != 0u && ddr_idle_ib < ddr_active_ib);
		if (ddr_dynamic) {
			cur_ddr_ib = ddr_active_ib;
			say("the governor: dynamic DDR/LLCC floor %#x -> %#x at idle (dadaddr/dadaddr_idle)\n",
			    ddr_active_ib, ddr_idle_ib);
		}
	}
	if (therm_split) {
		gpu_high = gpu_speeds > 1 ? gpu_speeds - 1 : GPU_HIGH;
		gpu_cap = gpu_high;
		hot = 750;              /* the GPU's; the CPU domains' are 10 C higher (the phone ran too hot at 95/105, 30 Oct) */
		cool = 700;
		too_hot = 850;
	}
	bool any_hot_explicit = PE_parse_boot_argn("dadaanyhot", &any_too_hot, sizeof(any_too_hot));
	PE_parse_boot_argn("dadahot", &hot, sizeof(hot));
	PE_parse_boot_argn("dadacool", &cool, sizeof(cool));
	PE_parse_boot_argn("dadatoohot", &too_hot, sizeof(too_hot));
	if (therm_split && !any_hot_explicit && any_too_hot < too_hot + 100) {
		any_too_hot = too_hot + 100;
	}
	for (uint32_t c = 0; c < cpus; c++) {
		cluster[c] = hakios_cpu_cluster((int)c);
	}
	/* frequency ceilings, for heat: every CPU domain at most dadacpu_khz (0: none), the GPU at most dadagpu_mhz */
	{
		uint32_t max_khz = 2400000, max_mhz = 660;

		PE_parse_boot_argn("dadacpu_khz", &max_khz, sizeof(max_khz));
		PE_parse_boot_argn("dadagpu_mhz", &max_mhz, sizeof(max_mhz));
		if (max_mhz == 0 && gpu_speeds > 1) {
			gpu_high = gpu_speeds - 1;
			gpu_cap = gpu_high;
		}
		for (uint32_t d = 0; max_khz != 0 && d < domains; d++) {
			while (dom[d].top_sustained > 0 && dom[d].khz[dom[d].top_sustained] > max_khz) {
				dom[d].top_sustained--;
			}
		}
		while (max_mhz != 0 && gpu_high > GPU_LOW && gpu_mhz[gpu_high] > max_mhz) {
			gpu_high--;
		}
		gpu_cap = MIN(gpu_cap, gpu_high);
		gpu = gpu_dynamic ? MIN(gpu, gpu_cap) : gpu_cap;
		(void)hakios_dada_gpu_set_speed(gpu);  /* (a dadagpu_speed= start may be above the ceiling) */
		say("the governor: ceilings: CPU %u kHz, GPU %u MHz (dadacpu_khz, dadagpu_mhz)\n", max_khz, gpu_mhz[gpu_high]);
	}
	for (uint32_t d = 0; d < domains; d++) {
		level[d] = dom[d].top_sustained;
		cap[d] = dom[d].top_sustained;
		/* Preserve first-match semantics even for duplicate OPPs. */
		while (first_top[d] < cap[d] && dom[d].khz[first_top[d]] < dom[d].khz[cap[d]]) first_top[d]++;
	}
	say("governor policy: CPU dynamic %u, GPU dynamic %u\n", cpu_dynamic != 0, gpu_dynamic != 0);
	say("governor profile: YC uperf performance (10 ms window, margin 1.4x/1.8x, smooth step-down)\n");
	__atomic_store_n(&g_gov_running, true, __ATOMIC_RELEASE);
	at_was = mach_absolute_time();
	for (uint32_t c = 0; c < cpus; c++) idle_was[c] = hakios_cpu_idle_at((int)c, at_was);
	gpu_was = hakios_dada_gpu_busy_us();
	const int32_t gpu_hot = therm_split ? MIN(hot + 50, too_hot) : hot;
	say("the governor: GPU heat cap over %d, back under %d, emergency over %d (tenths of a degree)\n",
	    gpu_hot, cool, too_hot);
	say("the governor: %u CPUs (clusters %d %d %d %d %d %d %d %d), %u domains, GPU %u speeds\n", cpus, cluster[0],
	    cluster[1], cluster[2], cluster[3], cluster[4], cluster[5], cluster[6], cluster[7], domains, gpu_speeds);
	for (;;) {
		uint64_t now, elapsed, gpu_now;
		uint32_t busy[4] = { 0 }, busy_sum[4] = { 0 }, gpu_busy = 0;

		if (!__atomic_load_n(&g_gov_touch_pending, __ATOMIC_ACQUIRE)) {
			assert_wait_timeout((event_t)&g_gov_wake_event, THREAD_UNINT, WINDOW_MS, NSEC_PER_MSEC);
			if (__atomic_load_n(&g_gov_touch_pending, __ATOMIC_ACQUIRE)) {
				clear_wait(current_thread(), THREAD_AWAKENED);
			} else {
				thread_block(THREAD_CONTINUE_NULL);
			}
		}
		const bool touch_woken = (__atomic_exchange_n(&g_gov_touch_pending, 0u, __ATOMIC_ACQ_REL) != 0u);
		if (touch_woken) {
			__atomic_add_fetch(&g_stat_touch_wakes, 1ull, __ATOMIC_RELAXED);
		}
		now = mach_absolute_time();
		elapsed = now - at_was;
		const bool short_sample = (elapsed < window / 2);
		if (short_sample && !touch_woken) {
			continue;
		}
		if (!short_sample) {
			/* each domain's busiest CPU and aggregate busy, in thousandths */
			for (uint32_t c = 0; c < cpus; c++) {
				uint64_t idle = hakios_cpu_idle_at((int)c, now);
				/* Do not turn a regressed cumulative value into an unsigned
				 * full-window idle sample, nor charge the same idle time twice. */
				if (__improbable(idle < idle_was[c])) idle = idle_was[c];
				uint64_t spent = idle - idle_was[c];
				uint32_t b = spent >= elapsed ? 0 : (uint32_t)((elapsed - spent) * 1000 / elapsed);

				idle_was[c] = idle;
				cpu_busy_sum[c] += b;
				if (cluster[c] >= 0 && (uint32_t)cluster[c] < domains) {
					busy_sum[cluster[c]] += b;
					if (b > busy[cluster[c]]) {
						busy[cluster[c]] = b;
					}
				}
			}
			gpu_now = hakios_dada_gpu_busy_us();
			{
				uint64_t ns;

				absolutetime_to_nanoseconds(elapsed, &ns);
				gpu_busy = ns ? (uint32_t)MIN((gpu_now - gpu_was) * 1000000 / ns, 1000ull) : 0;
				uint64_t hw_now;
				const bool hw_read = hakios_dada_gpu_hw_busy_ticks(&hw_now);
				const uint64_t window_ticks = ns * 192 / 10000;
				if (hw_read && gpu_hw_baseline && hw_now >= gpu_hw_was && window_ticks != 0) {
					const uint64_t delta = hw_now - gpu_hw_was;
					if (delta <= window_ticks + window_ticks / 10) {
						gpu_busy = (uint32_t)MIN(delta * 1000 / window_ticks, 1000ull);
						gpu_hw_samples++;
					}
				}
				if (hw_read) {
					gpu_hw_was = hw_now;
				}
				gpu_hw_baseline = hw_read;
			}
			gpu_was = gpu_now;
			gpu_pending_windows = hakios_dada_gpu_has_pending_work() ? MIN(gpu_pending_windows + 1, 3u) : 0;
			at_was = now;
		}

		/* heat: emergency too_hot checked every 100 ms (10 ticks @ 10 ms); gradual hot/cool stepping every 500 ms */
		if (!short_sample && ticks % 10 == 0) {
			const bool step_tick = (ticks % 50 == 0);
			temp = hottest();
			for (uint32_t d = 0; d < domains; d++) {
				/* (split: the six by tsens0 1-14, the two by tsens1 1-6; more domains go by everything) */
				int32_t t = !therm_split ? temp : d == 0 ? hottest_of(0, 1, 14) : d == 1 ? hottest_of(1, 1, 6) : temp;
				int32_t h = therm_split ? hot + 150 : hot, k = therm_split ? cool + 120 : cool;
				int32_t th = therm_split ? too_hot + 120 : too_hot;

				if (t > th || (therm_split && temp > ANY_TOO_HOT)) {
					uint32_t floor_cap = dom[d].top_sustained / 2;
					cap[d] = (cap[d] > floor_cap + 2u) ? (cap[d] - 2u) : floor_cap;
				} else if (step_tick && t > h && cap[d] > 0) {
					cap[d]--;
				} else if (t < k && cap[d] < dom[d].top_sustained) {
					cap[d]++;
				}
			}
			gpu_temp = therm_split ? hottest_of(2, 1, 8) : temp;
			if (gpu_temp > too_hot) {
				uint32_t gpu_floor = MAX(GPU_LOW, gpu_high / 2);
				gpu_cap = (gpu_cap > gpu_floor + 2u) ? (gpu_cap - 2u) : gpu_floor;
			} else if (therm_split && temp > ANY_TOO_HOT) {
				gpu_cap = MIN(gpu_cap, MAX(GPU_LOW, gpu_high / 2));
			} else if (step_tick && gpu_temp > gpu_hot && gpu_cap > GPU_LOW) {
				gpu_cap--;
			} else if (gpu_temp < cool && gpu_cap < gpu_high) {
				gpu_cap++;
			}
		}

		/* touch boost (dadaboost) + 6s interactive warm floor + WCN7880 init floor */
		const bool wifi_init = (&hakios_dada_wifi_init_active != NULL &&
		    __atomic_load_n(&hakios_dada_wifi_init_active, __ATOMIC_ACQUIRE) != 0u);
		bool boosted = false;
		bool touch_warm = false;
			if (touch_boost_ms != 0 && redwood_touch_last != 0) {
				uint64_t since;

				absolutetime_to_nanoseconds(now - redwood_touch_last, &since);
				boosted = since < (uint64_t)touch_boost_ms * NSEC_PER_MSEC;
				touch_warm = since < 2000ull * NSEC_PER_MSEC;
			}

			/* the CPU domains (YC uperf daily balanced-performance DVFS: 40 ms EWMA at idle, 10 ms snap on touch) */
			for (uint32_t d = 0; d < domains; d++) {
				const bool interactive = boosted || touch_warm || wifi_init;
				if (!short_sample) {
					/* Asymmetric EWMA: fast 20ms attack on real load bursts, 40ms smooth decay at idle. */
					ewma_busy[d] = (busy[d] > ewma_busy[d])
					    ? (ewma_busy[d] + busy[d] + 1u) / 2u
					    : (ewma_busy[d] * 3u + busy[d] + 2u) / 4u;
					ewma_sum[d] = (busy_sum[d] > ewma_sum[d])
					    ? (ewma_sum[d] + busy_sum[d] + 1u) / 2u
					    : (ewma_sum[d] * 3u + busy_sum[d] + 2u) / 4u;
				}
				const uint32_t eff_busy = boosted ? MAX(ewma_busy[d], busy[d]) : ewma_busy[d];
				const uint32_t eff_sum = boosted ? MAX(ewma_sum[d], busy_sum[d]) : ewma_sum[d];
				uint64_t want_khz = dada_cpu_yc_perf_target_khz(d, dom[d].khz[level[d]],
				    dom[d].khz[dom[d].top_sustained], eff_busy, eff_sum, gpu_busy, interactive);
				if (!short_sample) {
					/* v71: restore v61 60 ms compute burst hold so sustained benchmarks avoid thermal creep. */
					if (busy[d] >= 900u || (busy[d] >= 750u && eff_busy >= 650u) ||
					    (busy[d] >= 650u && eff_sum >= 1800u)) {
						cpu_burst[d] = 6;
					} else if (cpu_burst[d] != 0) {
						cpu_burst[d]--;
					}
				}
				if (cpu_burst[d] != 0) {
					want_khz = dom[d].khz[dom[d].top_sustained];
				}
				uint32_t want = 0;

				if (boosted || wifi_init) {
					uint64_t floor_khz = d == 0 ? 2227200ull : 2841600ull;
					if (want_khz < floor_khz) want_khz = floor_khz;
				} else if (gpu_busy >= 400u) {
					uint64_t floor_khz = d == 0 ? 1555200ull : 2246400ull;
					if (want_khz < floor_khz) want_khz = floor_khz;
				} else if (touch_warm) {
					uint64_t floor_khz = d == 0 ? 1363200ull : 1689600ull;
					if (want_khz < floor_khz) want_khz = floor_khz;
				} else {
					/* Cool idle floor: lets SM8750 drop cleanly at rest while YC 10 ms ramp snaps back on load. */
					uint64_t floor_khz = d == 0 ? 768000ull : 1017600ull;
					if (want_khz < floor_khz) want_khz = floor_khz;
				}
				if (want_khz == dom[d].khz[dom[d].top_sustained]) {
					want = first_top[d];
				} else while (want < dom[d].top_sustained && dom[d].khz[want] < want_khz) {
					want++;
				}
				if (!cpu_dynamic) {
					want = dom[d].top_sustained;
				}
				want = MIN(want, cap[d]);
				if (short_sample) {
					if (want < level[d]) {
						want = level[d];
					}
					if (want > level[d]) {
						down[d] = 0;
					}
				} else if (want > level[d] || level[d] > cap[d]) {
					down[d] = 0;
				} else if (want == level[d]) {
					down[d] = 0;
				} else if (++down[d] >= ((interactive || level[d] > 6u) ? 6u : 4u)) {
					/* Step down cleanly: 1 OPP/60ms when interactive or high clock, 2 OPP/40ms down to cool idle. */
					uint32_t step = (interactive || level[d] > 6u) ? 1u : 2u;
					if (level[d] > step && want < level[d] - step) {
						want = level[d] - step;
					}
					down[d] = 0;
				} else {
					want = level[d];
				}
			if (want != level[d] && set_level(d, want)) {
				level[d] = want;
			}
			busy_shown[d] = MAX(busy_shown[d], busy[d]);
		}

			/* the 3D core (v49: instant 1100 MHz touch/CC snap within thermal cap, 342 MHz cool idle) */
			{
				const bool gpu_backlogged = gpu_pending_windows >= 2;
				const uint32_t gpu_demand = gpu_backlogged ? MAX(gpu_busy, 750u) : gpu_busy;
				uint32_t eff_gpu_boost = MIN(gpu_boost, gpu_cap);
				if (gpu_temp >= 880 && !gpu_backlogged) {
					eff_gpu_boost = MIN(eff_gpu_boost, 10u);
				}
				if (!short_sample && gpu_backlogged) {
					gpu_queued_samples++;
				}
				uint32_t want = gpu_dynamic ?
				    (short_sample ? (boosted && eff_gpu_boost < gpu_speeds ? MIN(MAX(gpu, eff_gpu_boost), gpu_cap) : gpu) :
				    dada_gpu_next_level(boosted, touch_warm, gpu, gpu_demand, GPU_LOW, gpu_cap, eff_gpu_boost, gpu_speeds, &gpu_down)) :
				    gpu_cap;
				if (!short_sample && gpu_dynamic) {
					if (gpu_demand >= 750u) {
						/* Prefer the current safe ceiling when work is already waiting. */
						want = gpu_cap;
						gpu_down = 0;
						gpu_hold_until = now + gpu_hold_duration;
					} else if (now < gpu_hold_until && want < gpu) {
						want = MIN(gpu, gpu_cap);
						gpu_down = 0;
					}
					gpu_busy_at_low += gpu_demand >= 750u && gpu < gpu_cap;
					gpu_heat_limited += gpu_cap < gpu_high;
				}
				want = MIN(want, gpu_cap);
			if (want > gpu) {
				gpu_down = 0;
			}
			if (want != gpu && hakios_dada_gpu_set_speed(want)) {
				gpu = want;
			}
			gpu_busy_shown = MAX(gpu_busy_shown, gpu_busy);
		}

		if (hakios_psci_set_interactive != NULL) {
			bool interactive = boosted || wifi_init || gpu_busy > 150u || busy[0] > 500u ||
			    (domains > 1 && busy[1] > 400u);
			hakios_psci_set_interactive(interactive, false);
		}

		const bool memory_active = boosted || wifi_init || gpu_busy > 150u || gpu_pending_windows != 0 ||
		    busy[0] > 500u || ewma_sum[0] > 750u ||
		    (domains > 1 && (busy[1] > 400u || ewma_sum[1] > 650u));
		if (cpu_memory_native) {
			/* v71: restore v61 heavy DDR/LLCC trigger with 1.5 s hold. */
			const bool heavy = busy[0] >= 850u || busy_sum[0] >= 1600u ||
			    (domains > 1 && busy[1] >= 800u) ||
			    (gpu_pending_windows >= 2 && gpu_busy >= 750u);
			const enum cpu_memory_level want = heavy ? CPU_MEMORY_HEAVY :
			    (memory_active ? CPU_MEMORY_ACTIVE : CPU_MEMORY_IDLE);
			if (want >= cpu_memory_level) {
				memory_decay = 0;
			}
			if (want > cpu_memory_level ||
			    (want < cpu_memory_level && !short_sample && ++memory_decay >= 1500u / WINDOW_MS)) {
				memory_decay = 0;
				if (!cpu_memory_set(want)) {
					cpu_memory_native = false;
					cur_ddr_ib = ddr_active_ib;
					cpu_memory_legacy_vote(cur_ddr_ib, true);
				}
			}
		} else if (ddr_dynamic && memory_active) {
			ddr_quiet = 0;
			if (cur_ddr_ib != ddr_active_ib) {
				cur_ddr_ib = ddr_active_ib;
				cpu_memory_legacy_vote(cur_ddr_ib, true);
			}
		} else if (ddr_dynamic && !short_sample && cur_ddr_ib != ddr_idle_ib &&
		    ++ddr_quiet >= 5000u / WINDOW_MS) {
			cur_ddr_ib = ddr_idle_ib;
			cpu_memory_legacy_vote(cur_ddr_ib, false);
		}

		/* Arm instant touch-boost wakeup whenever CPU, GPU, or DDR is below the active boost floor. */
		{
			bool cpu_below_boost = false;
			for (uint32_t d = 0; d < domains; d++) {
				uint64_t floor_khz = d == 0 ? 2438400ull : 3129600ull;
				if (level[d] < cap[d] && dom[d].khz[level[d]] < floor_khz) {
					cpu_below_boost = true;
				}
			}
			const bool gpu_below_boost = (gpu_speeds > 0 && gpu < MIN(gpu_boost, gpu_cap));
			const bool ddr_below_boost = cpu_memory_native ? cpu_memory_level == CPU_MEMORY_IDLE :
			    ddr_dynamic && cur_ddr_ib < ddr_active_ib;
			const bool need_wake = (touch_boost_ms != 0) && (cpu_below_boost || gpu_below_boost || ddr_below_boost);
			__atomic_store_n(&g_gov_boost_armed, need_wake ? 1u : 0u, __ATOMIC_RELEASE);
		}

		if (!short_sample) {
			for (uint32_t i = 0; i < domains && i < 2; i++) {
				limited[i] += cap[i] < dom[i].top_sustained;
				top_req[i] += dom[i].khz[level[i]] == dom[i].khz[dom[i].top_sustained];
			}
			if (domains > 1 && busy[0] >= 900u) {
				perf_only += busy[1] <= 100u;
				both_hot += busy[1] >= 900u;
			}
			heavy += cpu_memory_native && cpu_memory_level == CPU_MEMORY_HEAVY;
			gpu_sum += gpu_busy;
			peak_temp = MAX(peak_temp, temp);
		}
		if (!short_sample && ++ticks % (2000 / WINDOW_MS) == 0) {
			uint64_t timestamp;

			absolutetime_to_nanoseconds(now, &timestamp);
			uint64_t prime_choices, perf_choices, overrides;
			hakios_prime_sched_stats(&prime_choices, &perf_choices, &overrides);
			say("v75 dispatch us=%llu n=%u prime=%llu perf=%llu hint=%llu perf_only=%u both_hot=%u\n",
			    timestamp / NSEC_PER_USEC, (unsigned)(2000 / WINDOW_MS), prime_choices, perf_choices, overrides,
			    perf_only, both_hot);
			perf_only = both_hot = 0;
			say("v73 cpu us=%llu n=%u cap0=%u cap1=%u top0=%u top1=%u mem=%u heavy=%u gpu=%u gcap=%u temp10=%d\n",
			    timestamp / NSEC_PER_USEC, (unsigned)(2000 / WINDOW_MS), limited[0], limited[1], top_req[0], top_req[1],
			    (unsigned)cpu_memory_native, heavy, gpu_sum / (2000 / WINDOW_MS), gpu_heat_limited, peak_temp);
			limited[0] = limited[1] = top_req[0] = top_req[1] = heavy = gpu_sum = 0;
			peak_temp = INT32_MIN;
			say("governor: cpu %u kHz (level %u/%u, busiest %u%%) prime %u kHz (level %u/%u, busiest %u%%); GPU %u MHz "
			    "(cap %u MHz, busiest %u%%, %u queued, %u hardware samples); hottest %d.%d C (sensor %u), the GPU's %d C at_us=%llu\n", dom[0].khz[level[0]], level[0], cap[0],
			    busy_shown[0] / 10, domains > 1 ? dom[1].khz[level[1]] : 0, domains > 1 ? level[1] : 0,
			    domains > 1 ? cap[1] : 0, busy_shown[1] / 10, gpu_mhz[gpu], gpu_mhz[gpu_cap], gpu_busy_shown / 10,
			    gpu_queued_samples, gpu_hw_samples, temp / 10, (temp < 0 ? -temp : temp) % 10, hot_where, gpu_temp / 10, timestamp / NSEC_PER_USEC);
			{
				char each[96];
				int at = 0;

				for (uint32_t c = 0; c < cpus; c++) {
					at += snprintf(each + at, sizeof(each) - (size_t)at, " %u", cpu_busy_sum[c] / (2000 / WINDOW_MS) / 10);
					cpu_busy_sum[c] = 0;
				}
				say("governor: each CPU busy %% over 2 s:%s\n", each);
			}
			if (memlat_running && memlat_readback) {
				memlat_votes("now");
			}
			busy_shown[0] = busy_shown[1] = busy_shown[2] = busy_shown[3] = 0;
			say("gpu DVFS: busy below cap %u samples, reduced thermal cap %u samples\n",
			    gpu_busy_at_low, gpu_heat_limited);
			gpu_busy_at_low = 0;
			gpu_heat_limited = 0;
			gpu_busy_shown = 0;
			gpu_queued_samples = 0;
			gpu_hw_samples = 0;
		}
	}
}

void hakios_dada_cpu_init(void);

void
hakios_dada_cpu_init(void)
{
	uint32_t stage = 0;
	thread_t thread;

	(void)PE_parse_boot_argn("dadacpu", &stage, sizeof(stage));
	(void)PE_parse_boot_argn("dadamemlat", &memlat_on, sizeof(memlat_on));
	if (stage == 0 && memlat_on == 0) {
		return;
	}
	if (kernel_thread_start(cpu_thread, (void *)(uintptr_t)stage, &thread) == KERN_SUCCESS) {
		thread_deallocate(thread);
	}
}
