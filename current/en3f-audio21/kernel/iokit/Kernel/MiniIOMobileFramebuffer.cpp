/*
 * MiniIOMobileFramebuffer: a stand-in for Apple's display driver family, as seen by
 * IOMobileFramebuffer.framework (and through it by CoreAnimation's window server).
 *
 * The display is the framebuffer the boot loader left us (the one the kernel's text console
 * draws on). There is no hardware behind it that we drive: a "swap" copies the pixels of the
 * surfaces of its layers into that memory, and "vsync" is a timer.
 *
 * The protocol (selectors and the layout of the swap request) was worked out from the
 * user-space side of iOS 16.5. Everything not implemented is logged once.
 */

#include <IOKit/IOLib.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IOKitKeys.h>
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include <IOKit/IODeviceTreeSupport.h>
#include <libkern/c++/OSData.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSArray.h>
#include <libkern/c++/OSBoolean.h>
#include <libkern/c++/OSString.h>
#include <libkern/c++/OSSymbol.h>
#include <libkern/c++/OSCollectionIterator.h>
#include <kern/thread_call.h>
#include <kern/thread.h>
#include <kern/clock.h>
#include <kern/recount.h>
#include <pexpert/pexpert.h>
#include <sys/systm.h>
#include <sys/proc.h>

extern "C" {
#include <console/video_console.h>
extern struct vc_info vinfo;            /* the boot framebuffer, as the text console knows it */
}

#include <IOKit/IOBufferMemoryDescriptor.h>

#include "MiniIOSurface.h"
#include "MiniFramebufferIsland.h"

extern "C" void redwood_tl(const char * format, ...) __printflike(1, 2);
/* dada: the display controller showing the frames from buffers of its own (bsd/dev/hakios_dada_dpu.c, dadascan=1) */
extern "C" {
int hakios_dada_scanout_init(uint64_t fb, uint32_t panel_w, uint32_t panel_h, uint32_t row_bytes, uint32_t frame_bytes);
uint8_t * hakios_dada_scanout_buffer(uint32_t bytes);
bool hakios_dada_scanout_show(uint32_t stride, uint32_t w, uint32_t h);
bool hakios_dada_scanout_panel(void);
bool hakios_dada_scanout_hold_panel(void);
void hakios_dada_scanout_cancel_panel(void);
void hakios_dada_scanout_end(uint8_t * fb, uint32_t row_bytes);
bool hakios_dada_scanout_present_slot(int slot, uint32_t stride, uint32_t w, uint32_t h);
bool hakios_dada_scanout_wait_latch(uint32_t limit_us);
uint32_t hakios_dada_scanout_zc_slot_count(void);
bool hakios_dada_scanout_pending(void);
uint64_t kvtophys(vm_offset_t va);
}
/* hakios: once user space owns the console the kernel's IOLog reaches no log we can read: say it in the loader's */
#define IOLog(...) redwood_tl(__VA_ARGS__)


/* IOConnectCallMethod selectors of the framebuffer user client (iOS 16.5) */
enum {
	kFBMethodGetLayerDefaultSurface = 3,
	kFBMethodSwapBegin              = 4,
	kFBMethodSwapEnd                = 5,
	kFBMethodSwapWait               = 6,
	kFBMethodGetID                  = 7,
	kFBMethodGetDisplaySize         = 8,
	kFBMethodRequestPowerChange     = 12,
	kFBMethodSwapSignal             = 20,
	kFBMethodGetDigitalOutState     = 25,
	kFBMethodGetDotPitch            = 28,
	kFBMethodGetDisplayArea         = 29,
	kFBMethodSwapCancel             = 52,
	kFBMethodGetColorRemapMode      = 57,
	kFBMethodNotifications          = 72,
	kFBMethodChangeFrameInfo        = 73,
	kFBMethodSupportedFrameInfo     = 74,
	kFBMethodGetCurrentAbsoluteTime = 77,
	kFBMethodGetBlock               = 79,
	kFBMethodSwapCancelAll          = 81,
	kFBMethodGetProtectionOptions   = 82,
};

/* The swap request (IOMobileFramebufferSwapEnd): 0x46c bytes, of which we read these. */
#define SWAP_SIZE               0x46c
#define SWAP_ID                 0x50
#define SWAP_SURFACE(layer)     (0x54 + 4 * (layer))    /* surface number, 0 = none */
#define SWAP_SOURCE(layer)      (0x64 + 16 * (layer))   /* x, y, width, height in the surface */
#define SWAP_ENABLED(layer)     (0xa4 + 4 * (layer))
#define SWAP_DEST(layer)        (0xc4 + 16 * (layer))   /* x, y, width, height on the display */
#define SWAP_LAYERS_SET         0x104                   /* bit per layer given in this swap */
#define SWAP_LAYERS_CLEARED     0x108
#define SWAP26_SIZE             0x588                   /* iOS 26's request ... */
#define SWAP26_SHIFT            0x48                    /* ... with these fields that much further on */
#define SWAP_LAYERS             4

#define kFBNotifyVSync          5
#define kFBNotifyTypes          8
#define kFBRefreshHz            60                      /* unless boot-arg fb_hz says otherwise */

#define FRAME_TIMES             64                      /* milliseconds told apart between two frames */
#define FRAME_PAUSE             90                      /* from so many on, nothing was moving: not a slow frame */
#define SWAP_GPU_MS             500                     /* keep the last complete frame on a timeout */
#define SWAP_NEW_MS             33                      /* ... and one not yet given to the GPU at all is waited for this long (show()) */
#define SHOWN_SLOTS             8                       /* the surfaces whose last shown submission is kept (fShown) */
#define SWAP_HELD_MS            700                     /* a swap that cannot be taken by then is not shown at all */

#define FOURCC(a, b, c, d) ((uint32_t)(a) << 24 | (uint32_t)(b) << 16 | (uint32_t)(c) << 8 | (uint32_t)(d))

static uint64_t gFBLogged[2];           /* selectors already reported */
static uint8_t  gFBCalls[128];          /* how many calls of each selector were traced */

/*
 * The display user space is told about. The system carries the identity of the iPhone X
 * (see the loader), and iOS knows what screen that phone has: with any other size
 * MobileGestalt reports an unknown screen class and the user interface has no layout for it.
 * So the display is always the iPhone's, and a swap scales the picture to the panel that is
 * really there (in QEMU the loader makes the panel exactly this size and nothing is scaled).
 * Boot-args fbwidth= and fbheight= change the size reported.
 */
#define kFBDefaultWidth         1125
#define kFBDefaultHeight        2436
#define kFBDotsPerInch          458

static TUNABLE(uint32_t, gFBWidth, "fbwidth", kFBDefaultWidth);
static TUNABLE(uint32_t, gFBHeight, "fbheight", kFBDefaultHeight);
/*
 * Boot-arg fbscale=2: the same 375 x 812 points drawn at two pixels a point instead of three.
 * Everything that is drawn is drawn by the processor, and this is 2.25 times fewer pixels to
 * draw; the picture is then enlarged to the panel and is that much less sharp.
 */
#define kFBPointsWide           375
#define kFBPointsHigh           812
#define kFBDefaultScale         3
static TUNABLE(uint32_t, gFBScale, "fbscale", 0);
/* Boot-arg fbtrace=N: log the first N calls of every selector (default 3). */
#define ACTIVE_TOUCH_WINDOW_MS  1200u                   /* frames within 1.2 s of last touch feed active-touch histogram */
#define GESTURE_TOUCH_WINDOW_MS 500u                    /* frames within 500 ms of last touch (excludes idle 30 Hz clock icon) */
static TUNABLE(uint32_t, gFBTrace, "fbtrace", 0);
static volatile uint32_t gFBOpenedCount, gFBUnimplCount;
/* ---- Pure v58-w29 FB serial noise budget helpers (host-testable, FP_ARITH=0) ----------------- */
/*
 * Wave-29 COM6 serial noise compression for MiniIOMobileFramebuffer (104 -> ~10 lines on cold boot):
 *   - Default gFBTrace=0 silences per-selector call traces (47 lines), benign unimplemented iOS 26
 *     selector probes (16 lines), repeat client open / notification port lines (11 lines), redundant
 *     first-8 swap / CPU-copy / layer-change traces (13 lines), and verbose 5 s raw swap-header dumps
 *     (6 lines), while 100% preserving display geometry, scanout confirmation, zero-copy flip stats,
 *     5 s FPS/latency/jitter/active-touch/gesture-active histograms, and every error/warning print.
 *   - Passing existing boot-arg fbtrace=3 restores full legacy bring-up verbosity (0 new boot-args).
 */
static inline bool
fb_log_selector_call_w29(uint32_t selector, uint8_t calls_so_far, uint32_t fbtrace)
{
	return selector < 128u && calls_so_far < fbtrace;
}

static inline bool
fb_log_unimpl_selector_w29(uint32_t selector, bool already_logged, uint32_t fbtrace)
{
	return fbtrace != 0u && selector < 128u && !already_logged;
}

static inline bool
fb_log_client_open_w29(uint32_t open_idx, uint32_t fbtrace)
{
	return fbtrace != 0u || open_idx == 0u;
}

static inline bool
fb_log_notify_port_w29(uint32_t fbtrace)
{
	return fbtrace != 0u;
}

static inline bool
fb_log_swap_detail_w29(uint32_t swaps_shown, uint32_t fbtrace)
{
	return swaps_shown < (fbtrace != 0u ? 8u : 1u);
}

static inline bool
fb_log_cpu_copy_w29(uint32_t copy_idx, uint32_t fbtrace)
{
	return copy_idx < (fbtrace != 0u ? 4u : 1u);
}

static inline bool
fb_log_layer_change_w29(uint32_t prev_layers, uint32_t new_layers, uint32_t fbtrace)
{
	return prev_layers != new_layers && (fbtrace != 0u || prev_layers == 0u);
}

static inline bool
fb_log_verbose_5s_detail_w29(uint32_t fbtrace)
{
	return fbtrace != 0u;
}
/* ---- End pure v58-w29 FB serial noise budget helpers ----------------------------------------- */
static inline bool
fb_frame_is_active_touch(uint64_t now_abs, uint64_t touch_abs, uint64_t window_abs)
{
	return touch_abs != 0u && now_abs >= touch_abs && (now_abs - touch_abs) <= window_abs;
}


/*
 * A recording of the screen, for a machine one cannot look at while it runs (the phone is
 * reached only through the boot loader, before and after the kernel).
 * Boot-args rec_secs=N [rec_start=S] [rec_mb=M]: from S seconds after the first frame, for N
 * seconds, every frame that is shown is also kept -- one pixel of every REC_STEP in each
 * direction, three bytes a pixel -- in a piece of memory of M megabytes (default 480, which
 * is 520 frames) that is left in place when the kernel returns to the loader. The loader
 * hands it to the host ("xl recording"), where tools/recording.py makes a video of it.
 *
 *   struct rec_header, then per frame: struct rec_frame, width * height pixels (R, G, B)
 *
 * Boot-arg rec_ring=1: when the memory is full the recording does not stop but goes on over its
 * oldest frames, so that what it holds at the end is the last of the run: for something that
 * happens once in a long session, the run is ended right after it (five fingers) and the frames
 * before it are there. The header ("RWREC003") says where the oldest frame is (frames are all
 * the same size, one after the other) and when the recording began, in the kernel's time, for the
 * frames to be matched with what the window server's per-frame lines (glframes=1,
 * userland/src/eagl.c) say. rec_step=N (2 to 8, default 3) keeps one pixel of every N instead of 3:
 * N = 4 holds 1.8 times as many frames, 6 four times. The memory is taken from the system's for the
 * whole run: 640 MB of it under a long session of applications had iOS killing processes for
 * memory, SpringBoard and the window server among them (two respring in one run); 256 did not.
 */
static TUNABLE(uint32_t, gRecSeconds, "rec_secs", 0);
static TUNABLE(uint32_t, gRecStart, "rec_start", 0);
static TUNABLE(uint32_t, gRecMegabytes, "rec_mb", 480);
static TUNABLE(uint32_t, gRecRing, "rec_ring", 0);
static TUNABLE(uint32_t, gRecStep, "rec_step", 3);
/* Optional minimum time between recorded composition samples. */
static TUNABLE(uint32_t, gRecIntervalMs, "rec_interval_ms", 0);
static TUNABLE(uint32_t, gDiff, "fb_diff", 0);
/*
 * Boot-arg fb_filter=0: the picture is scaled to the panel nearest neighbour, as it once was. The
 * iPhone's 1125 x 2436 on this panel's 1080 x 2400 is 45 columns and 36 rows fewer: nearest
 * neighbour leaves out every 25th column and every 67th row, and where one of them goes through a
 * letter or a slanting line, that is a step in it or a stroke a pixel thinner -- text and lines a
 * little crooked, here and there and never in the same places twice. By default every pixel of the
 * panel is worked out from the four of the picture around where it falls (bilinear).
 */
static TUNABLE(uint32_t, gFilter, "fb_filter", 1);
static TUNABLE(uint32_t, gRefreshHz, "fb_hz", kFBRefreshHz);
static TUNABLE(uint32_t, gOnTheBeat, "fb_beat", 1);
static TUNABLE(uint32_t, gVSyncTrace, "fb_vsync_trace", 0);
static TUNABLE(uint32_t, gSwapCpuTrace, "fb_swap_cpu_trace", 0);
static TUNABLE(uint32_t, gVsyncIdleHz, "fb_vsync_idle_hz", 30);
static TUNABLE(uint32_t, gFBWakeFastVsync, "fb_wake_fast_vsync", 1);
static volatile uint64_t gFBLastPresentAbs;     /* mach time of the latest SwapEnd (present()) */
static volatile uint32_t gFBVsyncSlowed;        /* 1 while some client's VSync runs below the panel rate */
static volatile uint64_t gFBVsyncSlowArms, gFBVsyncKicks;
static thread_call_t gFBKickCall;
static void fbVsyncKickAsync(void);
extern "C" uint64_t redwood_touch_last;
extern "C" bool hakios_dada_panel_is_off(void);
extern "C" uint64_t redwood_touch_activity;
/*
 * Boot-arg fb_threads=N (1 to 8): so many processors scale a frame onto the panel together (see
 * drawRows()). Three by default: a frame is in the panel's memory 3 ms after its turn instead of 9
 * to 10 (the phone, 15 October; fb_threads=1 is how it was).
 */
static TUNABLE(uint32_t, gThreads, "fb_threads", 3);
static TUNABLE(uint32_t, gScanOverlapInv, "fb_scan_overlap_inv", 1);
static TUNABLE(uint32_t, gParallelScanout, "fb_scanout_parallel", 0);
static TUNABLE(uint32_t, gScanoutChangedRows, "fb_scanout_changed_rows", 1);
/*
 * RedMagic v58-w34: advertise single-layer RGB-only capability when DPU scanout is active so
 * 23G90 QuartzCore composites overlays/video on Adreno 830 straight into the 3-slot zero-copy
 * swapchain instead of detaching onto CPU copy fallback (fb_hw_layers=4 restores legacy behavior).
 */
static TUNABLE(uint32_t, gFBHwLayers, "fb_hw_layers", 1);
/*
 * RedMagic dadascan_zc_pipe=2 (default auto): offload zero-copy DPU wait_latch + previous-surface
 * release onto dedicated latchReaper thread whenever >= 3 splash slots are available.
 * 0 = synchronous wait_latch; 1 = force async latchReaper.
 */
static TUNABLE(uint32_t, gClearOnPresent, "fb_clear_on_present", 0);
static TUNABLE(uint32_t, gScanZcPipe, "dadascan_zc_pipe", 2);
/* K90 geometry on the logical canvas. Dada zero-copy stores. */
static TUNABLE(uint32_t, gFBIsland, "fb_island", 1);
#define SWAP_QUEUE              2                       /* frames that may wait for the panel at most (fb_queue) */
static TUNABLE(uint32_t, gQueue, "fb_queue", 2);
static inline unsigned
swapQueue(void)
{
	return gQueue >= 1 && gQueue <= SWAP_QUEUE ? gQueue : 1;
}
/*
 * Boot-arg touch_lat=1: a line for every swap handed over ("tl: s ID at US") and for every frame
 * put on the panel ("tl: v ID ready US shown US done US": the GPU done with it, its beat come, the
 * pixels in the panel's memory), in microseconds of mach_absolute_time, for measuring how long a
 * touch takes to show (tools/latency.py; the touch's own lines: bsd/dev/redwood_input.c).
 */
static TUNABLE(uint32_t, gTouchLat, "touch_lat", 0);

static inline uint64_t
micros(uint64_t absolute)
{
	uint64_t ns;

	absolutetime_to_nanoseconds(absolute, &ns);
	return ns / 1000;
}

static inline uint32_t
refreshHz(void)
{
	return gRefreshHz >= 1 && gRefreshHz <= 240 ? gRefreshHz : kFBRefreshHz;
}
static inline uint32_t
recStep(void)
{
	return gRecStep >= 2 && gRecStep <= 8 ? gRecStep : 3;
}
#define REC_STEP        recStep()

struct rec_header {
	char     magic[8];              /* "RWREC003" */
	uint32_t width, height;
	uint32_t frames;
	uint32_t oldest;                /* the place of the oldest frame (rec_ring; 0 until the memory has once been full) */
	uint64_t began;                 /* when the first frame was recorded, in nanoseconds of the kernel's time */
};
struct rec_frame {
	uint64_t nanoseconds;           /* since the first frame of the recording */
};

extern "C" uint64_t loader_recording[3];        /* { physical address, bytes, kernel address }: osfmk/arm64/loader_return.c */

static uint32_t
swapWord(const uint8_t * swap, unsigned offset)
{
	uint32_t value;

	memcpy(&value, swap + offset, sizeof(value));
	return value;
}

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

struct fb_comp_layer;
struct RowJob;

static inline bool
fb_swap_id_gt(uint32_t a, uint32_t b)
{
	return (int32_t) (a - b) > 0;
}

static inline void
fb_swap_id_advance_atomic(uint32_t * slot, uint32_t candidate)
{
	uint32_t cur = __atomic_load_n(slot, __ATOMIC_ACQUIRE);

	while (candidate != 0u && (cur == 0u || fb_swap_id_gt(candidate, cur))) {
		if (__atomic_compare_exchange_n(slot, &cur, candidate, true, __ATOMIC_RELEASE, __ATOMIC_ACQUIRE)) {
			break;
		}
	}
}

static inline bool
fb_swap_wait_is_pending(uint32_t swap_id, uint32_t latched_id, uint32_t presented_id,
    uint32_t zc_slots, int32_t enabled, bool panel_off, bool shutting_down)
{
	if (enabled == 0 || zc_slots < 2u || (zc_slots == 2u && gScanZcPipe != 1u) || panel_off || shutting_down || swap_id == 0u) {
		return false;
	}
	/* Never stall on orphan/unsubmitted swap_ids (SwapBegin without SwapEnd). */
	if (fb_swap_id_gt(swap_id, presented_id)) {
		return false;
	}
	return fb_swap_id_gt(swap_id, latched_id);
}

#define FB_SWAPWAIT_NONBLOCK 0x80000000u
#define FB_SWAPWAIT_SYNC_MAX_MS 12u
static volatile int32_t gFBSwapWaitEnabled = 1;
enum fb_layer_action {
	FB_LAYER_RETAIN = 0,
	FB_LAYER_UPDATE = 1,
	FB_LAYER_CLEAR  = 2,
};

struct fb_layer_geom {
	uint32_t sid;
	int32_t  src[4];
	int32_t  dst[4];
};

static inline enum fb_layer_action
fb_layer_state_decide(uint32_t set_mask, uint32_t cleared_mask, uint32_t sid, unsigned layer)
{
	if (layer >= SWAP_LAYERS) {
		return FB_LAYER_CLEAR;
	}
	uint32_t bit = 1u << layer;
	if ((cleared_mask & bit) != 0u || ((set_mask & bit) != 0u && sid == 0u)) {
		return FB_LAYER_CLEAR;
	}
	if (sid != 0u) {
		return FB_LAYER_UPDATE;
	}
	return FB_LAYER_RETAIN;
}

static inline void
fb_resolve_swap_layers(uint32_t set_mask, uint32_t cleared_mask,
    const struct fb_layer_geom in_layers[SWAP_LAYERS],
    struct fb_layer_geom committed[SWAP_LAYERS],
    struct fb_layer_geom out_layers[SWAP_LAYERS],
    uint32_t * out_updated_mask, uint32_t * out_retained_mask, uint32_t * out_cleared_mask)
{
	uint32_t updated = 0u, retained = 0u, cleared = 0u;

	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		enum fb_layer_action act = fb_layer_state_decide(set_mask, cleared_mask, in_layers[layer].sid, layer);
		uint32_t bit = 1u << layer;

		if (act == FB_LAYER_CLEAR) {
			bzero(&committed[layer], sizeof(committed[layer]));
			bzero(&out_layers[layer], sizeof(out_layers[layer]));
			cleared |= bit;
		} else if (act == FB_LAYER_UPDATE) {
			committed[layer] = in_layers[layer];
			out_layers[layer] = in_layers[layer];
			updated |= bit;
		} else {
			out_layers[layer] = committed[layer];
			if (committed[layer].sid != 0u) {
				retained |= bit;
			}
		}
	}
	if (out_updated_mask != NULL) {
		*out_updated_mask = updated;
	}
	if (out_retained_mask != NULL) {
		*out_retained_mask = retained;
	}
	if (out_cleared_mask != NULL) {
		*out_cleared_mask = cleared;
	}
}

static inline int
fb_find_single_active_layer_w33(const uint32_t sids[SWAP_LAYERS], const bool has_surface[SWAP_LAYERS])
{
	int singleIdx = -1;
	unsigned activeCount = 0u;

	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		if (sids[layer] != 0u) {
			activeCount++;
			singleIdx = (int) layer;
		}
	}
	if (activeCount != 1u || singleIdx < 0 || !has_surface[singleIdx]) {
		return -1;
	}
	return singleIdx;
}

static inline bool
fb_rect_is_fullscreen_w33(const int32_t src[4], const int32_t dst[4],
    uint32_t surf_w, uint32_t surf_h, uint32_t disp_w, uint32_t disp_h)
{
	if (surf_w == 0u || surf_h == 0u || disp_w == 0u || disp_h == 0u) {
		return false;
	}
	if (src[2] > 0 && src[3] > 0) {
		if (src[0] != 0 || src[1] != 0 || (uint32_t) src[2] != surf_w || (uint32_t) src[3] != surf_h) {
			return false;
		}
	}
	if (dst[2] > 0 && dst[3] > 0) {
		if (dst[0] != 0 || dst[1] != 0 || (uint32_t) dst[2] != disp_w || (uint32_t) dst[3] != disp_h) {
			return false;
		}
	}
	return true;
}

static inline bool
fb_should_flush_layer_w33(uint32_t cached_sid, uint32_t cached_drawn, uint32_t cached_d0, uint32_t cached_d1,
    uint32_t cur_sid, uint32_t cur_drawn, uint32_t cur_d0, uint32_t cur_d1)
{
	if (cur_drawn == 0u) {
		return false;
	}
	return cached_sid != cur_sid || cached_drawn != cur_drawn || cached_d0 != cur_d0 || cached_d1 != cur_d1;
}
static inline bool
fb_should_wait_stale_w33(uint32_t updated_mask, unsigned layer)
{
	return layer < SWAP_LAYERS && ((updated_mask & (1u << layer)) != 0u);
}
struct fb_client_handoff_plan {
	bool clear_committed;
	bool advance_latched;
	bool kick_vsync_full_rate;
};

static inline struct fb_client_handoff_plan
fb_handoff_on_claim_w35(uint32_t prev_owner_gen, bool panel_off)
{
	struct fb_client_handoff_plan p;

	/*
	 * When a respawned backboardd claims swap/VSync ownership while a prior client existed
	 * (often hundreds of ms BEFORE the dead backboardd finishes clientClose()), immediately
	 * purge dead committed layers, advance stale unlatched swap IDs, and refresh VSync grace
	 * so the new display server starts cleanly at full panel Hz.
	 */
	p.clear_committed = (prev_owner_gen != 0u);
	p.advance_latched = (prev_owner_gen != 0u);
	p.kick_vsync_full_rate = !panel_off;
	return p;
}

static inline struct fb_client_handoff_plan
fb_handoff_on_close_w35(bool used_swap_or_vsync, uint32_t client_gen,
    uint32_t owner_gen, uint32_t remaining_clients)
{
	struct fb_client_handoff_plan p;

	/*
	 * Never leave an unlatched swap ID when a display server client dies.
	 * Clear committed layers ONLY if no newer swap client has already taken over
	 * (or zero clients remain), preventing a late-closing dead backboardd from wiping
	 * the respawned backboardd's active committed layer table.
	 */
	p.clear_committed = (remaining_clients == 0u) ||
	    (used_swap_or_vsync && client_gen != 0u && client_gen == owner_gen);
	p.advance_latched = used_swap_or_vsync || (remaining_clients == 0u);
	p.kick_vsync_full_rate = false;
	return p;
}
/* ---- End pure v58-w35 overlapping backboardd crash-respawn handoff helpers --------------------------- */

static inline void
writeSwapWord(uint8_t * swap, unsigned offset, uint32_t value)
{
	memcpy(swap + offset, &value, sizeof(value));
}
static inline MiniIOSurface *
fbAcquireSurfaceUse(uint32_t sid)
{
	if (sid == 0u) {
		return NULL;
	}
	MiniIOSurface * s = MiniIOSurfaceCopy(sid);
	if (s != NULL) {
		MiniIOSurfaceSetKernelUse(s, 1);
	}
	return s;
}
static inline void
fbReleaseSurfaceUse(MiniIOSurface * s)
{
	if (s != NULL) {
		MiniIOSurfaceSetKernelUse(s, -1);
		MiniIOSurfaceDrop(s);
	}
}
class IOMobileFramebuffer : public IOService
{
	OSDeclareDefaultStructors(IOMobileFramebuffer);

public:
	IOLock *        fLock;
	uint32_t        fPanelBusy;
	uint8_t *       fBase;                  /* the boot framebuffer: the panel */
	uint32_t        fPanelWidth, fPanelHeight, fRowBytes;
	uint32_t        fWidth, fHeight;        /* the display as user space sees it */
	bool fDadaStatusBarLayout;
	MiniIOSurface * fDefaultSurface;
	uint32_t fLastPresentedSwapID, fLastLatchedSwapID, fRetiringID;
	uint32_t fStatSwapWaitBusy, fStatSwapWaitSync, fStatSwapWaitSyncTimeout;
	void markSwapLatched(uint32_t swapID);
	void advanceSwapLatchedToCurrent(void);
	IOReturn swapWait(uint32_t swapID, uint32_t flags);
	uint32_t fSwapClientGen;
	void clearCommittedLayers(void);
	uint32_t        fSwapID;
	uint32_t        fSwapsShown;
	uint32_t        fLayersShown;           /* which layers the last swap had a surface in */
	bool            fGraphics;              /* the text console has been told to stop */
	/*
	 * A frame goes to the panel when the GPU is done with it: a thread of ours waits for that
	 * and copies it there, and whoever made the frame is back at the next one meanwhile. One
	 * frame waits at a time: the swap after it is held, in SwapEnd, until this one is being
	 * copied to the panel. Whoever draws is so at most two frames ahead of the panel, and
	 * needs a third surface to be that: CoreAnimation makes itself a new one for every frame.
	 * By default two frames may wait (boot-arg fb_queue=1: one, as before): CoreAnimation draws on a
	 * clock of its own, and a SwapEnd held past its next tick makes that tick late, the clock going
	 * on from there (rc.jobs.fps: 28% of the frames over 16.7 ms with two, 33% with one).
	 */
	IOLock *        fSwapLock;              /* around the next five */
	uint8_t         fSwap[SWAP_QUEUE][SWAP_SIZE];   /* the swaps on their way to the panel (fb_queue), from fSwapFirst on */
	MiniIOSurface * fSwapSurfaces[SWAP_QUEUE][SWAP_LAYERS]; /* ... their surfaces, held from SwapEnd on: their maker may let go of them */
	unsigned        fSwapFirst, fSwapsWaiting;
	/*
	 * ... and not whenever the GPU happens to be done, but on a beat of the refresh rate
	 * (boot-arg fb_beat=0: at once): frames then follow each other at an even pace whatever
	 * each took to draw, as long as there is one for every beat. The beat is this driver's own.
	 * (CoreAnimation does not go by the refresh notifications of this driver -- it never asks
	 * for them -- but by a clock of its own at the rate it reads here; and where the panel's
	 * scan is nobody can read: the display block's register clock is off.) It starts with a
	 * frame that comes later than a beat and a half after the one before -- the first after a
	 * pause, or every one of a renderer that does not keep up, the software one: such a frame
	 * is shown at once, a beat would only make it later still -- and gives way by an eighth of
	 * what a frame is early or late, so that frames are ready some six milliseconds before
	 * their beat: neither a slow one nor a quick one then lands on the wrong side of it.
	 */
	uint64_t        fBeat;                  /* the beat the last frame was shown on */
	uint64_t        fReady;                 /* when the last frame was ready to be shown */
	uint32_t        fStatOnBeat;            /* frames that waited for a refresh, and for how long together */
	uint64_t        fStatBeatWait;
	uint32_t        fStatSurfaces[8];       /* the first different surfaces the bottom layer was given */
	uint32_t        fStatHeld, fStatLost;   /* swaps that waited for the one before; that gave up waiting */
	uint64_t        fSwapTime;              /* when the last swap was handed over */
	uint32_t        fStatSwapsLate;         /* swaps that came more than a refresh and a quarter after the one before (and no pause) */
	uint64_t        fStatWaiting;           /* how long frames waited for the GPU here */
	struct {
		uint32_t sid, drawn;
		uint8_t  staleStreak;
	}               fShown[SHOWN_SLOTS];    /* show(): the GPU submission each surface was last shown after */
	unsigned        fShownNext;
	uint32_t        fStatStale, fStatStaleShown; /* swaps of a surface not drawn again since shown; still not after SWAP_NEW_MS */
	/* how the display is doing: frames and time spent drawing them here since fStatSince */
	uint32_t        fStatFrames;
	uint64_t        fStatSince, fStatDrawing;
	/* ... and how evenly: the time from each frame to the next, counted by the millisecond (the last count: longer) */
	uint64_t        fLastFrame;
	uint32_t        fFrameTimes[FRAME_TIMES + 1], fFramePauses, fFrameLongest;
	/* companion histogram restricted to frames within ACTIVE_TOUCH_WINDOW_MS (1.2 s) of redwood_touch_last */
	uint32_t        fActiveFrameTimes[FRAME_TIMES + 1], fActiveFramePauses, fActiveFrameLongest;
	/* tight gesture-active histogram restricted to frames within GESTURE_TOUCH_WINDOW_MS (500 ms) of redwood_touch_last */
	uint32_t        fGestureFrameTimes[FRAME_TIMES + 1], fGestureFramePauses, fGestureFrameLongest;

	/* boot-arg fb_diff=1: which pixels of the panel each frame changed (it costs: the panel's memory is slow to read) */
	bool            fDiff;
	uint64_t        fDiffPixels;
	uint32_t        fDiffLeft, fDiffTop, fDiffRight, fDiffBottom;
	/* the screen recording, if one was asked for */
	uint32_t *      fColumn;                /* drawLayer(): source column for every panel column */
	uint16_t *      fColumnWeight;          /* ... with fb_filter: how much of the column after it, of 256 */
	uint32_t *      fBlendRow;              /* ... and a row of the picture blended from two (fBlendRowSize pixels) */
	uint32_t        fBlendRowSize;
	uint8_t *       fRecBase;
	uint64_t        fRecSize, fRecUsed;
	uint64_t        fRecLastSample;      /* nanoseconds since the first sample */
	uint64_t        fFirstFrame, fRecFirst; /* when the first frame was shown, and the first recorded */
	bool            fRecDone;
	bool            fRecWrapped;            /* (rec_ring) the memory has been full once: frames go over the oldest */

	virtual bool start(IOService * provider) APPLE_KEXT_OVERRIDE;
	void publishModes(void);
	MiniIOSurface * defaultSurface(void);
	void present(const uint8_t * swap);
	void show(const uint8_t * swap, MiniIOSurface ** surfaces, uint32_t updatedMask, bool *pending);
	void presenter(void);
	static void presenterMain(void * self, wait_result_t result);
	void reportFrameTimes(void);
	uint32_t *      fCompRow;               /* cached row buffer for multi-layer/YUV panel compositing */
	uint32_t *      fHelperCompRow[7];      /* v58-w33: per-helper cached row buffers for parallel multi-layer compositing */
	struct {
		uint32_t sid;
		uint32_t drawn;
		uint32_t drawnOn[2];
	}               fFlushed[SWAP_LAYERS];  /* v58-w33: presenter-only cache of last D-cache-flushed GPU fences */
	uint32_t        fLayerDrawnOkMask;      /* v58-w33: presenter-only bitmask of layers where MiniIOSurfaceDrawn succeeded */
	bool showLayers(const uint8_t * swap, MiniIOSurface ** surfaces, uint32_t set,
	    bool report, uint32_t * layersOut, MiniIOSurface ** recordedOut);
	void compositeRows(const struct RowJob * job, uint32_t stripeIdx, uint32_t stripeCount, uint32_t * compRow);
	void drawLayer(MiniIOSurface * s, const int32_t * src, const int32_t * dst);
	void drawRows(const struct RowJob * job, int32_t y0, int32_t y1, uint32_t * blendRow);
	bool runRows(const struct RowJob &job);
	static void helperMain(void * self, wait_result_t result);
	/* the scaling shared out (fb_threads): fThreads drawers, the presenter and fThreads - 1 helpers */
	unsigned        fThreads;
	IOLock *        fHelperLock;
	const struct RowJob * fHelperJob;
	uint64_t        fHelperGeneration;
	unsigned        fHelpersBusy, fHelpersStarted;
	uint32_t *      fHelperBlend[7];
	void record(MiniIOSurface * s);
	/*
	 * dada (dadascan=1): a frame that is one surface of the whole display is copied as it is, row for row, into a
	 * buffer of the display controller's, which then shows it -- no scaling here, and the panel's memory untouched.
	 */
	bool            fScan;
	uint32_t        fScanShown, fScanCopied, fScanZcShown, fScanZcPipeFlips;
	MiniIOSurface * fScanLiveSurface;
	MiniIOSurface * fScanRetiringSurface;
	MiniIOSurface * fScanDeferred;
	uint32_t        fScanDeferredCount;
	IOLock *        fRetireLock;
	bool            fRetireStarted;
	uint64_t        fRetireGen, fRetireDoneGen;
	uint64_t        fScanZcLatchWait, fScanZcPipeWait;
	uint32_t        fScanParallel;
	uint32_t        fScanRowTrials, fScanRowHot, fScanRowCooldown;
	uint64_t        fScanRowsWritten;
	uint64_t        fScanCopying;
	uint32_t        fSwapUpdatedMask[SWAP_QUEUE];   /* v58-w33: bitmask of layers updated by this swap (retained layers clear) */
	struct {
		struct fb_layer_geom geom;
		MiniIOSurface *      surface;   /* owns (holders +1, kernelUse +1); NEVER acquired/dropped under fSwapLock */
	}               fCommitted[SWAP_LAYERS];        /* v58-w33: persistent incremental IOMFB layer table */
	uint32_t        fCommittedSid[SWAP_LAYERS];     /* lock-free mirror of fCommitted[l].geom.sid for pre-lock copy */

	struct fb_island_mask fIsland, fPanelIsland;
	void initIslandMask(void);
	void latchReaper(void);
	static void latchReaperMain(void * self, wait_result_t result);
	bool drainScanRetire(void);
	int scanout(MiniIOSurface * s, const int32_t * src, const int32_t * dst, uint32_t swapID, bool *pending);
};

OSDefineMetaClassAndStructors(IOMobileFramebuffer, IOService);

static IOMobileFramebuffer * gFramebuffer;      /* (for MiniIOMobileFramebufferEnd) */

#include "MiniFramebufferDCS.inc"

static void
setNumber(OSDictionary * dict, const char * key, uint64_t value)
{
	OSNumber * n = OSNumber::withNumber(value, 32);

	if (n != NULL) {
		dict->setObject(key, n);
		n->release();
	}
}

/*
 * The modes of the display, the way CoreAnimation reads them (the properties TimingElements
 * and ColorElements; without a mode it draws nothing). One timing, the panel's size at
 * 60 Hz (boot-arg fb_hz=N: at N), with one colour mode, 8-bit RGB. The identifiers are what "the current mode"
 * (block 0x40) answers with.
 */
#define kFBTimingID     1
#define kFBColorID      1

void
IOMobileFramebuffer::publishModes(void)
{
	/*
	 * iOS 26 takes the modes the way a real phone's display driver lays them out (an M1's AppleCLCD2,
	 * read with ioreg, is the model here): besides the attributes, each element carries its binary
	 * description (ElementData), and the timing says it is the preferred one. With only the attributes
	 * iOS 16.5 was content; iOS 26 found no preferred mode ("preferred mode (0 x 0)", current mode
	 * 16383 x 16383) and never drew. The porches are made up, the pixel clock follows from them.
	 */
	const uint32_t hz = refreshHz();
	const uint32_t hSync = 32, hBack = 42, hFront = 8, vSync = 8, vBack = 42, vFront = 32;
	const uint32_t hTotal = fWidth + hSync + hBack + hFront, vTotal = fHeight + vSync + vBack + vFront;
	const uint64_t pixelClock = (uint64_t) hTotal * vTotal * hz;
	const uint32_t lineRate = (uint32_t) (((pixelClock << 16) / hTotal) / 1000);     /* kHz, 16.16 */
	const uint32_t frameRate = hz << 16;                                            /* Hz, 16.16 */
	uint32_t timingData[20] = {
		0, hTotal, fWidth, hSync, hBack, hFront, lineRate, 1, 0,
		vTotal, fHeight, vSync, vBack, vFront, frameRate, 1, 0,
		(uint32_t) pixelClock, 13, 0,
	};
	uint8_t colorData[32] = { 8 };
	OSDictionary * timing = OSDictionary::withCapacity(24);
	OSDictionary * horizontal = OSDictionary::withCapacity(9);
	OSDictionary * vertical = OSDictionary::withCapacity(9);
	OSDictionary * color = OSDictionary::withCapacity(12);
	OSDictionary * refresh = OSDictionary::withCapacity(6);
	OSDictionary * attributes = OSDictionary::withCapacity(1);
	OSDictionary * product = OSDictionary::withCapacity(1);
	OSArray * timings = OSArray::withCapacity(1);
	OSArray * colors = OSArray::withCapacity(1);
	OSArray * none = OSArray::withCapacity(1);
	OSData * data;
	uint64_t frameTicks;

	if (timing == NULL || horizontal == NULL || vertical == NULL || color == NULL || refresh == NULL ||
	    attributes == NULL || product == NULL || timings == NULL || colors == NULL || none == NULL) {
		return;
	}
	colorData[12] = 16;                                     /* colorimetry */
	setNumber(color, "ID", kFBColorID);
	setNumber(color, "ElementType", 1);
	setNumber(color, "StandardType", 0);
	setNumber(color, "PixelEncoding", 0);                   /* RGB 4:4:4 */
	setNumber(color, "Depth", 8);
	setNumber(color, "Colorimetry", 16);
	setNumber(color, "EOTF", 0);
	setNumber(color, "DynamicRange", 0);
	setNumber(color, "SupportsDSC", 0);
	setNumber(color, "Score", 240999);
	color->setObject("IsVirtual", kOSBooleanFalse);
	if ((data = OSData::withBytes(colorData, sizeof(colorData))) != NULL) {
		color->setObject("ElementData", data);
		data->release();
	}
	colors->setObject(color);

	setNumber(horizontal, "Active", fWidth);
	setNumber(horizontal, "Total", hTotal);
	setNumber(horizontal, "SyncWidth", hSync);
	setNumber(horizontal, "BackPorch", hBack);
	setNumber(horizontal, "FrontPorch", hFront);
	setNumber(horizontal, "SyncPolarity", 1);
	setNumber(horizontal, "PixelRepetition", 0);
	setNumber(horizontal, "SyncRate", lineRate);
	setNumber(horizontal, "PreciseSyncRate", lineRate);
	setNumber(vertical, "Active", fHeight);
	setNumber(vertical, "Total", vTotal);
	setNumber(vertical, "SyncWidth", vSync);
	setNumber(vertical, "BackPorch", vBack);
	setNumber(vertical, "FrontPorch", vFront);
	setNumber(vertical, "SyncPolarity", 1);
	setNumber(vertical, "PixelRepetition", 0);
	setNumber(vertical, "SyncRate", frameRate);
	setNumber(vertical, "PreciseSyncRate", frameRate);
	setNumber(timing, "ID", kFBTimingID);
	setNumber(timing, "ElementType", 0);
	setNumber(timing, "StandardType", 0);
	setNumber(timing, "TimingType", 3);
	setNumber(timing, "ScanInformation", 0);
	setNumber(timing, "Score", 16346);
	setNumber(timing, "AspectRatio", 13);
	setNumber(timing, "PreciseAspectRatio", (uint64_t) fWidth * 65536 / fHeight);
	setNumber(timing, "ValidPixelEncodings", 1);
	setNumber(timing, "MinimumVariableRefreshRate", 0);
	setNumber(timing, "MaximumVariableRefreshRate", 0);
	timing->setObject("IsPreferred", kOSBooleanTrue);
	timing->setObject("IsVirtual", kOSBooleanFalse);
	timing->setObject("IsOverscanned", kOSBooleanFalse);
	timing->setObject("IsInterlaced", kOSBooleanFalse);
	timing->setObject("IsSplit", kOSBooleanFalse);
	timing->setObject("IsPromoted", kOSBooleanFalse);
	timing->setObject("HorizontalAttributes", horizontal);
	timing->setObject("VerticalAttributes", vertical);
	timing->setObject("ColorModes", colors);
	timing->setObject("DiscreteMediaRefreshRates", none);
	timing->setObject("UnsafeColorElementIDs", none);
	timing->setObject("DSCRequiredColorElementIDs", none);
	if ((data = OSData::withBytes(timingData, sizeof(timingData))) != NULL) {
		timing->setObject("ElementData", data);
		data->release();
	}
	timings->setObject(timing);

	setProperty("TimingElements", timings);
	setProperty("ColorElements", colors);
	setProperty("DPTimingModeId", kFBTimingID, 32);
	setProperty("DisplayWidth", fWidth, 32);
	setProperty("DisplayHeight", fHeight, 32);
	setProperty("PixelClock", pixelClock, 64);
	attributes->setObject("ProductAttributes", product);
	setProperty("DisplayAttributes", attributes);
	nanoseconds_to_absolutetime(NSEC_PER_SEC / hz, &frameTicks);
	setNumber(refresh, "displayMinRefreshInterval", (1ULL << 32) / hz);
	setNumber(refresh, "displayMaxRefreshInterval", (1ULL << 32) / hz);
	setNumber(refresh, "displayMinRefreshIntervalMachTime", frameTicks);
	setNumber(refresh, "displayMaxRefreshIntervalMachTime", frameTicks);
	setNumber(refresh, "displayRefreshStep", 0);
	setNumber(refresh, "displayRefreshStepMachTime", 0);
	setProperty("IOMFBDisplayRefresh", refresh);
	if (fScan && gFBHwLayers <= 1u) {
		OSDictionary * numLayers = OSDictionary::withCapacity(1);

		if (numLayers != NULL) {
			setNumber(numLayers, "MaxNumLayers", 1);
			setProperty("IOMFBNumLayers", numLayers);
			numLayers->release();
		}
		setProperty("IOMFBRGBMultiPlaneSupportKey", kOSBooleanFalse);
		setProperty("IOMFBYUVSupportKey", kOSBooleanFalse);
		IOLog("MiniIOMobileFramebuffer: single-layer GPU-composite mode enabled (fb_hw_layers=%u)\n", gFBHwLayers);
	}
	OSSafeReleaseNULL(timings);
	OSSafeReleaseNULL(colors);
	OSSafeReleaseNULL(none);
	OSSafeReleaseNULL(timing);
	OSSafeReleaseNULL(horizontal);
	OSSafeReleaseNULL(vertical);
	OSSafeReleaseNULL(color);
	OSSafeReleaseNULL(refresh);
	OSSafeReleaseNULL(attributes);
	OSSafeReleaseNULL(product);
}

bool
IOMobileFramebuffer::start(IOService * provider)
{
	thread_t thread;

	if (!IOService::start(provider)) {
		return false;
	}
	if (vinfo.v_baseaddr == 0 || vinfo.v_width == 0 || vinfo.v_height == 0 || vinfo.v_depth != 32) {
		IOLog("MiniIOMobileFramebuffer: no usable boot framebuffer (%ux%u, depth %u)\n", vinfo.v_width, vinfo.v_height,
		    vinfo.v_depth);
		return false;
	}
	fLock = IOLockAlloc();
	fSwapLock = IOLockAlloc();
	fRetireLock = IOLockAlloc();
	if (kernel_thread_start(&IOMobileFramebuffer::presenterMain, this, &thread) != KERN_SUCCESS) {
		IOLog("MiniIOMobileFramebuffer: no thread to put frames on the panel with\n");
		return false;
	}
	thread_set_thread_name(thread, "frames to the panel");
	thread_deallocate(thread);
	if (fRetireLock != NULL && kernel_thread_start(&IOMobileFramebuffer::latchReaperMain, this, &thread) == KERN_SUCCESS) {
		fRetireStarted = true;
		thread_set_thread_name(thread, "frames to the panel: latch reaper");
		thread_deallocate(thread);
	}
	fThreads = gThreads >= 1 && gThreads <= 8 ? gThreads : 1;
	fHelperLock = IOLockAlloc();
	for (unsigned i = 0; i + 1 < fThreads; i++) {
		if (kernel_thread_start(&IOMobileFramebuffer::helperMain, this, &thread) != KERN_SUCCESS) {
			fThreads = i + 1;
			break;
		}
		thread_set_thread_name(thread, "frames to the panel: a helper");
		thread_deallocate(thread);
	}
	fPanelBusy = 0u;
	fBase = (uint8_t *) vinfo.v_baseaddr;
	fPanelWidth = vinfo.v_width;
	fPanelHeight = vinfo.v_height;
	fRowBytes = vinfo.v_rowbytes;
	fWidth = gFBWidth ? gFBWidth : fPanelWidth;
	fHeight = gFBHeight ? gFBHeight : fPanelHeight;
	if (gFBScale != 0 && gFBScale != kFBDefaultScale) {
		static const char * const places[][2] = { { "/chosen", "display-scale" }, { "/product", "artwork-scale-factor" } };
		uint32_t scale = gFBScale;

		fWidth = kFBPointsWide * scale;
		fHeight = kFBPointsHigh * scale;
		/* what the loader's device tree says about the scale is where MobileGestalt has it from */
		for (unsigned i = 0; i < sizeof(places) / sizeof(places[0]); i++) {
			IORegistryEntry * node = IORegistryEntry::fromPath(places[i][0], gIODTPlane);

			if (node != NULL) {
				node->setProperty(places[i][1], &scale, sizeof(scale));
				node->release();
			}
		}
	}
	fDadaStatusBarLayout = fPanelWidth == 1200 && fPanelHeight == 2670 &&
	    fWidth == 1206 && fHeight == 2622;
	if (fDadaStatusBarLayout) {
		IOLog("MiniIOMobileFramebuffer: Dada display: 1206x2622 at 460 ppi\n");
	}
	fColumn = IONewZero(uint32_t, fPanelWidth);
	fColumnWeight = IONewZero(uint16_t, fPanelWidth);
	fCompRow = IONewZero(uint32_t, fPanelWidth);
	for (unsigned i = 0; i + 1 < fThreads && i < 7u; i++) {
		fHelperCompRow[i] = IONewZero(uint32_t, fPanelWidth);
	}
	if (fCompRow == NULL || fColumn == NULL || fColumnWeight == NULL) return false;
	fDiff = gDiff != 0;
	fDiffLeft = fDiffTop = ~0u;
	IOLog("MiniIOMobileFramebuffer: display %ux%u on a panel of %ux%u (%u bytes per row)\n", fWidth, fHeight,
	    fPanelWidth, fPanelHeight, fRowBytes);
	initIslandMask();
	/* (the frame: rows of 4 bytes a pixel, padded to 64 bytes as IOSurface pads them, and a little to spare) */
	fScan = hakios_dada_scanout_init(kvtophys((vm_offset_t) vinfo.v_baseaddr), fPanelWidth, fPanelHeight, fRowBytes,
	    ((fWidth * 4 + 255) & ~255u) * fHeight) == 0;
	if (fScan) {
		IOLog("MiniIOMobileFramebuffer: the display controller shows the frames from buffers of its own\n");
	}
	gFramebuffer = this;

	if (gRecSeconds != 0) {
		/* one piece of physical memory: the loader will send it over USB as it lies */
		IOBufferMemoryDescriptor * memory = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(kernel_task,
		    kIODirectionInOut | kIOMemoryPhysicallyContiguous, (mach_vm_size_t) gRecMegabytes << 20, ~0ULL);

		if (memory != NULL) {
			struct rec_header * header = (struct rec_header *) memory->getBytesNoCopy();

			fRecBase = (uint8_t *) header;
			fRecSize = (uint64_t) gRecMegabytes << 20;
			fRecUsed = sizeof(*header);
			bzero(header, sizeof(*header));
			memcpy(header->magic, "RWREC003", 8);
			header->width = fWidth / REC_STEP;
			header->height = fHeight / REC_STEP;
			loader_recording[0] = memory->getPhysicalSegment(0, NULL);
			loader_recording[1] = fRecUsed;
			loader_recording[2] = (uint64_t) (uintptr_t) fRecBase;
			IOLog("MiniIOMobileFramebuffer: recording %u s of the screen at %ux%u from second %u, into %u MB at %#llx%s\n",
			    gRecSeconds, header->width, header->height, gRecStart, gRecMegabytes, loader_recording[0],
			    gRecRing ? ", the last of it kept (rec_ring)" : "");
		} else {
			IOLog("MiniIOMobileFramebuffer: no memory for a recording of %u MB\n", gRecMegabytes);
		}
	}

	setProperty(kIOUserClientClassKey, "IOMobileFramebufferUserClient");
	/* for who draws with the GPU (userland/src/eagl.c): a frame need not be waited for before it is handed over */
	setProperty("RedwoodWaitsForGPU", kOSBooleanTrue);
	publishModes();
	setName("disp0");
	registerService();
	return true;
}

/* Keep a small copy of the frame that is about to be shown (the surface is the whole screen). */
void
IOMobileFramebuffer::record(MiniIOSurface * s)
{
	struct rec_header * header = (struct rec_header *) fRecBase;
	uint64_t now = mach_absolute_time(), since_first, since_start = 0, frame_size;
	struct rec_frame * frame;
	uint8_t * to;

	if (fFirstFrame == 0) {
		fFirstFrame = now;
	}
	if (fRecBase == NULL || fRecDone || s->info.width < fWidth || s->info.height < fHeight) {
		return;
	}
	absolutetime_to_nanoseconds(now - fFirstFrame, &since_first);
	if (since_first < (uint64_t) gRecStart * NSEC_PER_SEC) {
		return;
	}
	if (fRecFirst == 0) {
		uint64_t began;

		fRecFirst = now;
		absolutetime_to_nanoseconds(now, &began);
		header->began = began;
		IOLog("MiniIOMobileFramebuffer: the recording begins at %llu.%03llu s of the kernel's time (mach_absolute_time)\n",
		    began / NSEC_PER_SEC, began / NSEC_PER_MSEC % 1000);
	}
	absolutetime_to_nanoseconds(now - fRecFirst, &since_start);
	frame_size = sizeof(*frame) + (uint64_t) header->width * header->height * 3;
	if (since_start > (uint64_t) gRecSeconds * NSEC_PER_SEC || (fRecUsed + frame_size > fRecSize && !gRecRing)) {
		fRecDone = true;
		IOLog("MiniIOMobileFramebuffer: recording finished: %u frames, %llu MB\n", header->frames, fRecUsed >> 20);
		return;
	}
	if (gRecIntervalMs != 0 && header->frames != 0 &&
	    since_start - fRecLastSample < (uint64_t) gRecIntervalMs * NSEC_PER_MSEC) {
		return;
	}
	fRecLastSample = since_start;
	if (fRecUsed + frame_size > fRecSize) {
		/* (rec_ring) round again: over the oldest, which is the next one */
		fRecUsed = sizeof(*header);
		fRecWrapped = true;
	}
	frame = (struct rec_frame *) (fRecBase + fRecUsed);
	/*
	 * (dada: the surface it came from and the low bits of its last GPU submission ride in the time's top bits -- a run is far
	 * shorter than 2^40 ns -- for telling which buffer a frame that flickers was: tools/recording.py writes them to tags.txt)
	 */
	frame->nanoseconds = (since_start & ((1ull << 40) - 1)) | (uint64_t) (s->sid & 0xffff) << 40 | (uint64_t) (s->drawn & 0xff) << 56;
	to = (uint8_t *) (frame + 1);
	for (uint32_t y = 0; y < header->height; y++) {
		const uint32_t * from = (const uint32_t *) (s->pixels() + (size_t) (y * REC_STEP + 1) * s->info.bytesPerRow);

		for (uint32_t x = 0; x < header->width; x++) {
			uint32_t pixel = from[x * REC_STEP + 1];        /* B G R A in memory */

			*to++ = (uint8_t) (pixel >> 16);
			*to++ = (uint8_t) (pixel >> 8);
			*to++ = (uint8_t) pixel;
		}
	}
	fRecUsed += frame_size;
	if (!fRecWrapped) {
		header->frames++;
		loader_recording[1] = fRecUsed;
	} else {
		/* the memory full of frames: all of them are handed over, from the one after this */
		header->oldest = (uint32_t) ((fRecUsed - sizeof(*header)) / frame_size);
		if (header->oldest >= header->frames) {
			header->oldest = 0;
		}
		loader_recording[1] = sizeof(*header) + (uint64_t) header->frames * frame_size;
	}
}

MiniIOSurface *
IOMobileFramebuffer::defaultSurface(void)
{
	IOLockLock(fLock);
	if (fDefaultSurface == NULL) {
		fDefaultSurface = MiniIOSurfaceCreateSimple(fWidth, fHeight, FOURCC('B', 'G', 'R', 'A'));
	}
	IOLockUnlock(fLock);
	return fDefaultSurface;
}

/*
 * Two pixels mixed: `w` of 256 of the second. Two of the four channels at a time, in one word.
 */
static inline uint32_t
blend(uint32_t a, uint32_t b, uint32_t w)
{
	uint32_t rb = ((a & 0xff00ff) * (256 - w) + (b & 0xff00ff) * w) >> 8 & 0xff00ff;
	uint32_t ga = ((a >> 8 & 0xff00ff) * (256 - w) + (b >> 8 & 0xff00ff) * w) & 0xff00ff00;

	return rb | ga;
}

/*
 * Where the middle of the `i`th of `out` pixels falls among `in` of them, in 256ths of a pixel,
 * kept within the first and the last.
 */
static inline int64_t
sample_at(int64_t i, int64_t in, int64_t out)
{
	int64_t at = ((2 * i + 1) * in - out) * 128 / out;

	return at < 0 ? 0 : at > (in - 1) * 256 ? (in - 1) * 256 : at;
}

/*
 * The rows of one layer, from `y0` to `y1` (panel rows), as drawLayer() has worked them out:
 * scaling a whole frame takes one processor some 9 ms, so with boot-arg fb_threads=N it is shared
 * out between N of them, each with rows of its own and a row of blending of its own.
 */
// One record per hardware buffer. A buffer can be several frames behind.
static constexpr uint32_t kScanoutRowLimit = 2688;
struct ScanoutRowFingerprint {
	uint64_t low, high;
};
struct ScanoutRowHistory {
	uint8_t *buffer;
	uint32_t stride, height, format;
	ScanoutRowFingerprint rows[kScanoutRowLimit];
};
static ScanoutRowHistory gScanoutRows[2];

static ScanoutRowFingerprint
scanoutRowFingerprint(const uint8_t *bytes, size_t length)
{
	constexpr uint64_t prime = 0x100000001b3ULL;
	uint64_t lanes[4] = {0xcbf29ce484222325ULL, 1, 2, 3};
	// The opt-in path only handles rows aligned to a 64-byte cache line.
	for (size_t offset = 0; offset < length; offset += 64) {
		uint64_t words[8];
		__builtin_memcpy(words, bytes + offset, sizeof(words));
		for (unsigned lane = 0; lane < 4; ++lane) {
			lanes[lane] = ((lanes[lane] ^ words[lane]) * prime ^ words[lane + 4]) * prime;
		}
	}
	return {lanes[0] ^ lanes[1] * 3, lanes[2] ^ lanes[3] * 5};
}

static inline void
fbScanoutStreamCopy(uint8_t * dst, const uint8_t * src, size_t len)
{
#if defined(__aarch64__)
	if (len >= 64u && ((((uintptr_t) dst) | ((uintptr_t) src)) & 15u) == 0u) {
		size_t n = len & ~(size_t) 63u;
		const uint8_t * s = src;
		uint8_t * d = dst;

		while (n != 0u) {
			uint64_t r0, r1, r2, r3, r4, r5, r6, r7;
			__asm__ volatile (
				"ldnp %0, %1, [%8]\n\t"
				"ldnp %2, %3, [%8, #16]\n\t"
				"ldnp %4, %5, [%8, #32]\n\t"
				"ldnp %6, %7, [%8, #48]\n\t"
				"stnp %0, %1, [%9]\n\t"
				"stnp %2, %3, [%9, #16]\n\t"
				"stnp %4, %5, [%9, #32]\n\t"
				"stnp %6, %7, [%9, #48]"
				: "=&r" (r0), "=&r" (r1), "=&r" (r2), "=&r" (r3),
				  "=&r" (r4), "=&r" (r5), "=&r" (r6), "=&r" (r7)
				: "r" (s), "r" (d)
				: "memory"
			);
			s += 64;
			d += 64;
			n -= 64;
		}
		size_t rem = len & 63u;
		if (rem != 0u) {
			memcpy(d, s, rem);
		}
		return;
	}
#endif
	memcpy(dst, src, len);
}

struct RowJob {
	uint8_t scanout_mode;
	const struct fb_comp_layer *comp_layers;
	uint32_t comp_count;
	uint8_t *      scanout;
	ScanoutRowHistory *scanoutHistory;
	uint32_t *scanoutCopiedRows;
	bool scanoutRowsKnown;
	const uint8_t * pixels;
	uint32_t        stride;
	int32_t         sx, sy, sw, sh, px0, py0, px1, py1, cx0, cx1;
	bool            filter, unscaled;
};

void
IOMobileFramebuffer::drawRows(const RowJob * job, int32_t y0, int32_t y1, uint32_t * blendRow)
{
	const uint8_t * pixels = job->pixels;
	uint32_t stride = job->stride;
	int32_t sx = job->sx, sy = job->sy, sw = job->sw, sh = job->sh;
	int32_t px0 = job->px0, py0 = job->py0, px1 = job->px1, py1 = job->py1, cx0 = job->cx0, cx1 = job->cx1;
	bool filter = job->filter;

	if (job->scanout != NULL || job->scanout_mode == 1u) {
		const size_t offset = (size_t)y0 * stride;
		const size_t length = (size_t)(y1 - y0) * stride;
		const uint8_t *from = pixels + offset;

		if (job->scanout_mode != 2u) {
			/* Scanout slices start on cache lines. Flush this slice on its copying CPU. */
			for (uintptr_t line = (uintptr_t)from; line < (uintptr_t)from + length; line += 64) {
				__asm__ volatile ("dc civac, %0" : : "r" (line) : "memory");
			}
			__asm__ volatile ("dsb sy" ::: "memory");
		}
		if (job->scanout_mode == 1u) return;
		if (ScanoutRowHistory *history = job->scanoutHistory) {
			uint32_t copied = 0;
			int32_t first = y0;
			for (int32_t row = y0; row < y1; ++row) {
				const size_t at = (size_t)row * stride;
				const ScanoutRowFingerprint next = scanoutRowFingerprint(pixels + at, stride);
				const ScanoutRowFingerprint previous = history->rows[row];
				history->rows[row] = next;
				if ((row >= fIsland.y0 && row < fIsland.y0 + fIsland.h) || !job->scanoutRowsKnown || previous.low != next.low || previous.high != next.high) {
					continue;
				}
				const uint32_t dirty = (uint32_t)(row - first);
				if (dirty) {
					const size_t start = (size_t)first * stride;
					fbScanoutStreamCopy(job->scanout + start, pixels + start, (size_t)dirty * stride);
					copied += dirty;
				}
				first = row + 1;
			}
			if (first < y1) {
				const size_t start = (size_t)first * stride;
				fbScanoutStreamCopy(job->scanout + start, pixels + start, (size_t)(y1 - first) * stride);
				copied += (uint32_t)(y1 - first);
			}
			__atomic_fetch_add(job->scanoutCopiedRows, copied, __ATOMIC_RELAXED);
		} else {
			fbScanoutStreamCopy(job->scanout + offset, from, length);
		}
		/* Each CPU must finish its writes to the write-combining DPU buffer. */
		__asm__ volatile ("dsb sy" ::: "memory");
		return;
	}

	for (int32_t y = y0; y < y1; y++) {
		const uint32_t * from;
		uint32_t * to;

		if (y < 0 || (uint32_t) y >= fPanelHeight) {
			continue;
		}
		to = (uint32_t *) (fBase + (size_t) y * fRowBytes);
		if (job->unscaled) {
			/* not scaled at all */
			memcpy(to + px0, pixels + (size_t) (sy + y - py0) * stride + (size_t) sx * 4, (size_t) sw * 4);
			continue;
		}
		if (filter) {
			int64_t at = sample_at(y - py0, sh, py1 - py0);
			uint32_t row = (uint32_t) (at >> 8), weight = (uint32_t) (at & 255);
			const uint32_t * upper = (const uint32_t *) (pixels + (size_t) (sy + row) * stride) + sx;

			if (weight == 0 || row + 1 >= (uint32_t) sh) {
				from = upper;
			} else {
				const uint32_t * lower = (const uint32_t *) (pixels + (size_t) (sy + row + 1) * stride) + sx;
				uint32_t first = fColumn[cx0], last = fColumn[cx1 - 1] + 1 < (uint32_t) sw ? fColumn[cx1 - 1] + 1 : fColumn[cx1 - 1];

				uint32_t * __restrict mixed = blendRow;

				for (uint32_t c = first; c <= last; c++) {
					uint32_t a = upper[c], b = lower[c];

					mixed[c] = a == b ? a : blend(a, b, weight);           /* (most of a screen is the same as next to it) */
				}
				from = blendRow;
			}
		} else {
			from = (const uint32_t *) (pixels + (size_t) (sy + (int64_t) (y - py0) * sh / (py1 - py0)) * stride);
		}
		if (fDiff) {
			for (int32_t x = cx0; x < cx1; x++) {
				uint32_t value = filter ? blend(from[fColumn[x]], from[fColumn[x] + (fColumnWeight[x] != 0)], fColumnWeight[x]) :
				    from[fColumn[x]];

				if (to[x] != value) {
					fDiffPixels++;
					fDiffLeft = (uint32_t) x < fDiffLeft ? (uint32_t) x : fDiffLeft;
					fDiffRight = (uint32_t) x > fDiffRight ? (uint32_t) x : fDiffRight;
					fDiffTop = (uint32_t) y < fDiffTop ? (uint32_t) y : fDiffTop;
					fDiffBottom = (uint32_t) y > fDiffBottom ? (uint32_t) y : fDiffBottom;
				}
			}
		}
		if (filter) {
			const uint32_t * __restrict column = fColumn + cx0;
			const uint16_t * __restrict weights = fColumnWeight + cx0;
			uint32_t * __restrict out = to + cx0;

			for (uint32_t i = 0, n = (uint32_t) (cx1 - cx0); i < n; i++) {
				uint32_t c = column[i], w = weights[i], a = from[c];

				out[i] = w == 0 || a == from[c + 1] ? a : blend(a, from[c + 1], w);
			}
		} else {
			for (int32_t x = cx0; x < cx1; x++) {
				to[x] = from[fColumn[x]];
			}
		}
	}
}

/* A helper of the scaling (fb_threads): waits for rows to do, does them, says so. */
void
IOMobileFramebuffer::helperMain(void * self, wait_result_t result __unused)
{
	IOMobileFramebuffer * fb = (IOMobileFramebuffer *) self;
	unsigned index;
	uint64_t done = 0;

	IOLockLock(fb->fHelperLock);
	index = fb->fHelpersStarted++;
	IOLockUnlock(fb->fHelperLock);
	for (;;) {
		const RowJob * job;
		int32_t rows, y0, y1;
		uint32_t * blend;

		IOLockLock(fb->fHelperLock);
		while (fb->fHelperGeneration == done) {
			IOLockSleep(fb->fHelperLock, &fb->fHelperGeneration, THREAD_UNINT);
		}
		done = fb->fHelperGeneration;
		job = fb->fHelperJob;
		IOLockUnlock(fb->fHelperLock);
		if (job->scanout_mode == 3u) {
			fb->compositeRows(job, index + 1u, fb->fThreads, fb->fHelperCompRow[index]);
		} else {
			/* share index + 1 of fThreads (the presenter takes share 0) */
			rows = job->py1 - job->py0;
			y0 = job->py0 + (int32_t) ((int64_t) rows * (index + 1) / fb->fThreads);
			y1 = job->py0 + (int32_t) ((int64_t) rows * (index + 2) / fb->fThreads);
			blend = fb->fHelperBlend[index];
			fb->drawRows(job, y0, y1, blend);
		}
		IOLockLock(fb->fHelperLock);
		fb->fHelpersBusy--;
		if (fb->fHelpersBusy == 0) {
			IOLockWakeup(fb->fHelperLock, &fb->fHelpersBusy, true);
		}
		IOLockUnlock(fb->fHelperLock);
	}
}

/*
 * Put a rectangle of a 32-bit surface on the screen. `dst` is in display coordinates; the
 * panel may be of another size, and the layer itself may be scaled: both are done in one
 * step, bilinear (or nearest neighbour: fb_filter=0).
 */
void
IOMobileFramebuffer::drawLayer(MiniIOSurface * s, const int32_t * src, const int32_t * dst)
{
	int32_t sx = src[0], sy = src[1], sw = src[2], sh = src[3];
	int32_t dx = dst[0], dy = dst[1], dw = dst[2], dh = dst[3];
	int32_t px0, py0, px1, py1, cx0, cx1;
	bool filter = gFilter != 0;
	RowJob job = {};

	if (sw <= 0 || sh <= 0) {
		sx = sy = 0;
		sw = (int32_t) s->info.width;
		sh = (int32_t) s->info.height;
	}
	if (dw <= 0 || dh <= 0) {
		dx = dy = 0;
		dw = (int32_t) fWidth;
		dh = (int32_t) fHeight;
	}
	if (sx < 0 || sy < 0 || (uint32_t) (sx + sw) > s->info.width || (uint32_t) (sy + sh) > s->info.height) {
		return;
	}
	/* the rectangle on the panel */
	px0 = (int32_t) ((int64_t) dx * fPanelWidth / fWidth);
	py0 = (int32_t) ((int64_t) dy * fPanelHeight / fHeight);
	px1 = (int32_t) ((int64_t) (dx + dw) * fPanelWidth / fWidth);
	py1 = (int32_t) ((int64_t) (dy + dh) * fPanelHeight / fHeight);
	if (px1 <= px0 || py1 <= py0) {
		return;
	}
	/* (blending, a row of the picture mixed from two: room for it, for every one who draws rows) */
	if (filter && fBlendRowSize < (uint32_t) sw) {
		if (fBlendRow != NULL) {
			IODelete(fBlendRow, uint32_t, fBlendRowSize);
		}
		for (unsigned i = 0; i + 1 < fThreads; i++) {
			if (fHelperBlend[i] != NULL) {
				IODelete(fHelperBlend[i], uint32_t, fBlendRowSize);
			}
		}
		fBlendRowSize = (uint32_t) sw;
		fBlendRow = IONew(uint32_t, fBlendRowSize);
		for (unsigned i = 0; i + 1 < fThreads; i++) {
			fHelperBlend[i] = IONew(uint32_t, fBlendRowSize);
			if (fHelperBlend[i] == NULL && fBlendRow != NULL) {
				IODelete(fBlendRow, uint32_t, fBlendRowSize);
				fBlendRow = NULL;
			}
		}
		if (fBlendRow == NULL) {
			fBlendRowSize = 0;
		}
	}
	filter = filter && fBlendRow != NULL;
	/* which pixel of a source row each pixel of a panel row takes: worked out once, not 2.6 million times */
	cx0 = px0 < 0 ? 0 : px0;
	cx1 = (uint32_t) px1 > fPanelWidth ? (int32_t) fPanelWidth : px1;
	for (int32_t x = cx0; x < cx1; x++) {
		if (filter) {
			int64_t at = sample_at(x - px0, sw, px1 - px0);

			fColumn[x] = (uint32_t) (at >> 8);              /* (in the blended row: from sx on) */
			fColumnWeight[x] = (uint16_t) (fColumn[x] + 1 < (uint32_t) sw ? at & 255 : 0);
		} else {
			fColumn[x] = (uint32_t) (sx + (int64_t) (x - px0) * sw / (px1 - px0));
		}
	}
	job.scanout = NULL;
	job.pixels = s->pixels();
	job.stride = s->info.bytesPerRow;
	job.sx = sx;
	job.sy = sy;
	job.sw = sw;
	job.sh = sh;
	job.px0 = px0;
	job.py0 = py0;
	job.px1 = px1;
	job.py1 = py1;
	job.cx0 = cx0;
	job.cx1 = cx1;
	job.filter = filter;
	job.unscaled = px1 - px0 == sw && py1 - py0 == sh && px0 >= 0 && (uint32_t) px1 <= fPanelWidth;
	runRows(job);
}

bool
IOMobileFramebuffer::runRows(const RowJob &job)
{
	const int32_t py0 = job.py0, py1 = job.py1;

	if (fThreads <= 1 || fDiff) {
		drawRows(&job, py0, py1, fBlendRow);
		return false;
	}

	/* The helpers read a stack job only until all their slices have completed. */
	IOLockLock(fHelperLock);
	if (fHelpersStarted + 1 < fThreads) {
		IOLockUnlock(fHelperLock);
		drawRows(&job, py0, py1, fBlendRow);
		return false;
	}
	fHelperJob = &job;
	fHelpersBusy = fThreads - 1;
	fHelperGeneration++;
	IOLockWakeup(fHelperLock, &fHelperGeneration, false);
	IOLockUnlock(fHelperLock);
	drawRows(&job, py0, py0 + (int32_t) ((int64_t) (py1 - py0) / fThreads), fBlendRow);
	IOLockLock(fHelperLock);
	while (fHelpersBusy != 0) {
		IOLockSleep(fHelperLock, &fHelpersBusy, THREAD_UNINT);
	}
	fHelperJob = NULL;
	IOLockUnlock(fHelperLock);
	return true;
}

/*
 * How evenly the frames of the last seconds came: how many followed the one before within the
 * time of one refresh at 120, 60, 40 and 30 a second, and the times half and 95 in 100 of them
 * stayed under. With the lock held.
 */
void
IOMobileFramebuffer::reportFrameTimes(void)
{
	static const uint32_t limits[] = { 10, 18, 26, 35, FRAME_TIMES + 1 };
	uint32_t within[sizeof(limits) / sizeof(limits[0])] = { 0 }, total = 0, sum = 0, half = 0, most = 0;
	uint32_t aWithin[sizeof(limits) / sizeof(limits[0])] = { 0 }, aTotal = 0, aSum = 0, aHalf = 0, aMost = 0;
	uint32_t gWithin[sizeof(limits) / sizeof(limits[0])] = { 0 }, gTotal = 0, gSum = 0, gHalf = 0, gMost = 0;

	for (uint32_t ms = 0; ms <= FRAME_TIMES; ms++) {
		for (uint32_t i = 0; i < sizeof(limits) / sizeof(limits[0]); i++) {
			if (ms < limits[i]) {
				within[i] += fFrameTimes[ms];
				aWithin[i] += fActiveFrameTimes[ms];
				gWithin[i] += fGestureFrameTimes[ms];
				break;
			}
		}
		total += fFrameTimes[ms];
		aTotal += fActiveFrameTimes[ms];
		gTotal += fGestureFrameTimes[ms];
	}
	for (uint32_t ms = 0; ms <= FRAME_TIMES && total != 0; ms++) {
		sum += fFrameTimes[ms];
		if (half == 0 && 2 * sum >= total) {
			half = ms + 1;
		}
		if (most == 0 && 100 * sum >= 95 * total) {
			most = ms + 1;
		}
	}
	for (uint32_t ms = 0; ms <= FRAME_TIMES && aTotal != 0; ms++) {
		aSum += fActiveFrameTimes[ms];
		if (aHalf == 0 && 2 * aSum >= aTotal) {
			aHalf = ms + 1;
		}
		if (aMost == 0 && 100 * aSum >= 95 * aTotal) {
			aMost = ms + 1;
		}
	}
	for (uint32_t ms = 0; ms <= FRAME_TIMES && gTotal != 0; ms++) {
		gSum += fGestureFrameTimes[ms];
		if (gHalf == 0 && 2 * gSum >= gTotal) {
			gHalf = ms + 1;
		}
		if (gMost == 0 && 100 * gSum >= 95 * gTotal) {
			gMost = ms + 1;
		}
	}
	if (total != 0) {
		IOLog("MiniIOMobileFramebuffer: from one frame to the next: %u times under 10 ms, %u under 18, %u under 26, %u under 35, "
		    "%u longer (the longest %u ms); half under %u ms, 95 in 100 under %u ms; %u pauses\n", within[0], within[1],
		    within[2], within[3], within[4], fFrameLongest, half, most, fFramePauses);
	}
	if (aTotal != 0) {
		IOLog("MiniIOMobileFramebuffer: active-touch frame intervals: %u times under 10 ms, %u under 18, %u under 26, %u under 35, "
		    "%u longer (the longest %u ms); half under %u ms, 95 in 100 under %u ms; %u pauses\n", aWithin[0], aWithin[1],
		    aWithin[2], aWithin[3], aWithin[4], fActiveFrameLongest, aHalf, aMost, fActiveFramePauses);
	}
	if (gTotal != 0) {
		IOLog("MiniIOMobileFramebuffer: gesture-active frame intervals: %u times under 10 ms, %u under 18, %u under 26, %u under 35, "
		    "%u longer (the longest %u ms); half under %u ms, 95 in 100 under %u ms; %u pauses\n", gWithin[0], gWithin[1],
		    gWithin[2], gWithin[3], gWithin[4], fGestureFrameLongest, gHalf, gMost, fGestureFramePauses);
	}
	bzero(fFrameTimes, sizeof(fFrameTimes));
	fFramePauses = fFrameLongest = 0;
	bzero(fActiveFrameTimes, sizeof(fActiveFrameTimes));
	fActiveFramePauses = fActiveFrameLongest = 0;
	bzero(fGestureFrameTimes, sizeof(fGestureFrameTimes));
	fGestureFramePauses = fGestureFrameLongest = 0;
}

static bool traceTouch(uint64_t now);

static bool
traceSwapCpu(const char *phase, uint32_t swap_id, uint64_t now)
{
	if (!gSwapCpuTrace) {
		return false;
	}
	uint64_t touch = __atomic_load_n(&redwood_touch_activity, __ATOMIC_RELAXED);
	if (touch == 0 || touch > now || micros(now - touch) > 2000000) {
		return false;
	}
	boolean_t interrupt_state = ml_set_interrupts_enabled(FALSE);
	uint64_t cpu_time = recount_current_thread_time_mach();
	ml_set_interrupts_enabled(interrupt_state);
	redwood_tl("tl: swapcpu %s %u at %llu pid %d tid %llu cpu %llu\n",
	    phase, swap_id, micros(now), proc_selfpid(), thread_tid(current_thread()), micros(cpu_time));
	return true;
}

/* SwapEnd: the swap is handed to the thread that puts frames on the panel, as soon as that has no other waiting. */
void
IOMobileFramebuffer::markSwapLatched(uint32_t swapID)
{
	if (swapID == 0u) {
		return;
	}
	if (fRetireLock != NULL) {
		IOLockLock(fRetireLock);
		fb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);
		IOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);
		IOLockUnlock(fRetireLock);
	} else {
		fb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);
	}
}

void
IOMobileFramebuffer::advanceSwapLatchedToCurrent(void)
{
	uint32_t cur = __atomic_load_n(&fSwapID, __ATOMIC_ACQUIRE);
	uint32_t pres = __atomic_load_n(&fLastPresentedSwapID, __ATOMIC_ACQUIRE);
	uint32_t target = fb_swap_id_gt(pres, cur) ? pres : cur;

	if (target != 0u) {
		markSwapLatched(target);
	} else if (fRetireLock != NULL) {
		IOLockLock(fRetireLock);
		IOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);
		IOLockUnlock(fRetireLock);
	}
}

IOReturn
IOMobileFramebuffer::swapWait(uint32_t swapID, uint32_t flags)
{
	uint32_t zcSlots = fScan ? hakios_dada_scanout_zc_slot_count() : 0u;
	int32_t en = __atomic_load_n(&gFBSwapWaitEnabled, __ATOMIC_RELAXED);
	if (zcSlots == 2u && (!fRetireStarted || fRetireLock == NULL)) en = 0;
	bool panelOff = hakios_dada_panel_is_off();
	bool shuttingDown = false;
	uint32_t latched = __atomic_load_n(&fLastLatchedSwapID, __ATOMIC_ACQUIRE);
	uint32_t presented = __atomic_load_n(&fLastPresentedSwapID, __ATOMIC_ACQUIRE);

	if (!fb_swap_wait_is_pending(swapID, latched, presented, zcSlots, en, panelOff, shuttingDown)) {
		return kIOReturnSuccess;
	}
	if ((flags & FB_SWAPWAIT_NONBLOCK) != 0u) {
		__atomic_fetch_add(&fStatSwapWaitBusy, 1u, __ATOMIC_RELAXED);
		return kIOReturnBusy;
	}
	if (fRetireLock == NULL || !fRetireStarted) {
		return kIOReturnSuccess;
	}
	__atomic_fetch_add(&fStatSwapWaitSync, 1u, __ATOMIC_RELAXED);
	AbsoluteTime deadline;
	clock_interval_to_deadline(FB_SWAPWAIT_SYNC_MAX_MS, kMillisecondScale, &deadline);
	IOLockLock(fRetireLock);
	while (fb_swap_wait_is_pending(swapID,
	    __atomic_load_n(&fLastLatchedSwapID, __ATOMIC_ACQUIRE),
	    __atomic_load_n(&fLastPresentedSwapID, __ATOMIC_ACQUIRE),
	    zcSlots, __atomic_load_n(&gFBSwapWaitEnabled, __ATOMIC_RELAXED),
	    hakios_dada_panel_is_off(), false)) {
		if (IOLockSleepDeadline(fRetireLock, &fLastLatchedSwapID, deadline, THREAD_UNINT) == THREAD_TIMED_OUT) {
			__atomic_fetch_add(&fStatSwapWaitSyncTimeout, 1u, __ATOMIC_RELAXED);
			break;
		}
	}
	IOLockUnlock(fRetireLock);
	return kIOReturnSuccess;
}

void
IOMobileFramebuffer::clearCommittedLayers(void)
{
	MiniIOSurface * old[SWAP_LAYERS];
	unsigned nOld = 0;

	if (fSwapLock == NULL) {
		return;
	}
	IOLockLock(fSwapLock);
	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		if (fCommitted[layer].surface != NULL) {
			old[nOld++] = fCommitted[layer].surface;
		}
		bzero(&fCommitted[layer], sizeof(fCommitted[layer]));
		__atomic_store_n(&fCommittedSid[layer], 0u, __ATOMIC_RELEASE);
	}
	IOLockUnlock(fSwapLock);
	for (unsigned i = 0; i < nOld; i++) {
		fbReleaseSurfaceUse(old[i]);
	}
}

/* SwapEnd: the swap is handed to the thread that puts frames on the panel, as soon as that has no other waiting. */
void
IOMobileFramebuffer::present(const uint8_t * swap)
{
	AbsoluteTime deadline;
	uint32_t swapID = swapWord(swap, SWAP_ID);

	if (fScan && hakios_dada_panel_is_off()) {
		clearCommittedLayers();
		markSwapLatched(swapID);
		return;
	}
	uint64_t now = mach_absolute_time(), period, pause;
	uint32_t origSet = swapWord(swap, SWAP_LAYERS_SET);
	uint32_t origCleared = swapWord(swap, SWAP_LAYERS_CLEARED);
	struct fb_layer_geom inGeom[SWAP_LAYERS];
	enum fb_layer_action actions[SWAP_LAYERS];
	MiniIOSurface * inCommit[SWAP_LAYERS] = { NULL, NULL, NULL, NULL };
	MiniIOSurface * inQueue[SWAP_LAYERS] = { NULL, NULL, NULL, NULL };
	MiniIOSurface * retQueue[SWAP_LAYERS] = { NULL, NULL, NULL, NULL };
	MiniIOSurface * dropSurf[SWAP_LAYERS] = { NULL, NULL, NULL, NULL };
	uint32_t retSid[SWAP_LAYERS] = { 0, 0, 0, 0 };
	unsigned nDrop = 0;
	bool queued = false;

	/* Acquire all incoming & retained surface references strictly OUTSIDE fSwapLock (no fSwapLock -> gSurfaceLock). */
	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		inGeom[layer].sid = swapWord(swap, SWAP_SURFACE(layer));
		memcpy(inGeom[layer].src, swap + SWAP_SOURCE(layer), sizeof(inGeom[layer].src));
		memcpy(inGeom[layer].dst, swap + SWAP_DEST(layer), sizeof(inGeom[layer].dst));
		actions[layer] = fb_layer_state_decide(origSet, origCleared, inGeom[layer].sid, layer);
		if (actions[layer] == FB_LAYER_UPDATE) {
			inCommit[layer] = fbAcquireSurfaceUse(inGeom[layer].sid);
			if (inCommit[layer] != NULL) {
				inQueue[layer] = fbAcquireSurfaceUse(inGeom[layer].sid);
			}
		} else if (actions[layer] == FB_LAYER_RETAIN) {
			retSid[layer] = __atomic_load_n(&fCommittedSid[layer], __ATOMIC_ACQUIRE);
			if (retSid[layer] != 0u) {
				retQueue[layer] = fbAcquireSurfaceUse(retSid[layer]);
			}
		}
	}

	/* (a frame that is late on the panel was late here already, or it was not: for telling whose it is) */
	nanoseconds_to_absolutetime(NSEC_PER_SEC / refreshHz() * 5 / 4, &period);
	nanoseconds_to_absolutetime(FRAME_PAUSE * NSEC_PER_MSEC, &pause);
	clock_interval_to_deadline(SWAP_HELD_MS, kMillisecondScale, &deadline);
	if (gTouchLat) {
		redwood_tl("tl: s %u at %llu\n", swapID, micros(now));
	}

	bool timedOut = false;
	bool statsRecorded = false;
	for (unsigned attempt = 0; attempt < 4u && !queued && !timedOut; attempt++) {
		uint32_t needRetSid[SWAP_LAYERS] = { 0, 0, 0, 0 };
		bool needRefresh = false;

		IOLockLock(fSwapLock);
		if (!statsRecorded) {
			fStatSwapsLate += fSwapTime != 0 && now - fSwapTime > period && now - fSwapTime < pause;
			fSwapTime = now;
			fStatHeld += fSwapsWaiting >= swapQueue();
			statsRecorded = true;
		}
		while (fSwapsWaiting >= swapQueue()) {
			if (IOLockSleepDeadline(fSwapLock, &fSwapsWaiting, deadline, THREAD_UNINT) == THREAD_TIMED_OUT &&
			    fSwapsWaiting >= swapQueue()) {
				fStatLost++;            /* (the GPU has stopped answering: the frame before is waiting for it) */
				timedOut = true;
				break;
			}
		}
		if (!timedOut) {
			for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
				if (actions[layer] == FB_LAYER_RETAIN && fCommitted[layer].geom.sid != retSid[layer]) {
					needRetSid[layer] = fCommitted[layer].geom.sid;
					needRefresh = true;
				} else {
					needRetSid[layer] = retSid[layer];
				}
			}
			if (!needRefresh || attempt == 3u) {
				unsigned slot = (fSwapFirst + fSwapsWaiting) % SWAP_QUEUE;
				struct fb_layer_geom committedGeom[SWAP_LAYERS];
				struct fb_layer_geom resolvedGeom[SWAP_LAYERS];
				uint32_t updatedMask = 0u;

				for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
					committedGeom[layer] = fCommitted[layer].geom;
				}
				fb_resolve_swap_layers(origSet, origCleared, inGeom, committedGeom, resolvedGeom,
				    &updatedMask, NULL, NULL);
				memcpy(fSwap[slot], swap, SWAP_SIZE);
				fSwapUpdatedMask[slot] = updatedMask;

				for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
					if (actions[layer] == FB_LAYER_CLEAR) {
						if (fCommitted[layer].surface != NULL) {
							dropSurf[nDrop++] = fCommitted[layer].surface;
						}
						bzero(&fCommitted[layer], sizeof(fCommitted[layer]));
						__atomic_store_n(&fCommittedSid[layer], 0u, __ATOMIC_RELEASE);
						fSwapSurfaces[slot][layer] = NULL;
						writeSwapWord(fSwap[slot], SWAP_SURFACE(layer), 0u);
						bzero(fSwap[slot] + SWAP_SOURCE(layer), 16);
						bzero(fSwap[slot] + SWAP_DEST(layer), 16);
					} else if (actions[layer] == FB_LAYER_UPDATE) {
						if (fCommitted[layer].surface != NULL) {
							dropSurf[nDrop++] = fCommitted[layer].surface;
						}
						if (inCommit[layer] != NULL) {
							fCommitted[layer].geom = committedGeom[layer];
							fCommitted[layer].surface = inCommit[layer];
							inCommit[layer] = NULL;
							__atomic_store_n(&fCommittedSid[layer], committedGeom[layer].sid, __ATOMIC_RELEASE);
						} else {
							bzero(&fCommitted[layer], sizeof(fCommitted[layer]));
							__atomic_store_n(&fCommittedSid[layer], 0u, __ATOMIC_RELEASE);
						}
						fSwapSurfaces[slot][layer] = inQueue[layer];
						inQueue[layer] = NULL;
					} else {
						/* FB_LAYER_RETAIN: carry committed surface & rects into this queued frame. */
						bool match = (fCommitted[layer].geom.sid == retSid[layer]) && (retQueue[layer] != NULL);
						if (match && resolvedGeom[layer].sid != 0u) {
							fSwapSurfaces[slot][layer] = retQueue[layer];
							retQueue[layer] = NULL;
							writeSwapWord(fSwap[slot], SWAP_SURFACE(layer), resolvedGeom[layer].sid);
							memcpy(fSwap[slot] + SWAP_SOURCE(layer), resolvedGeom[layer].src, sizeof(resolvedGeom[layer].src));
							memcpy(fSwap[slot] + SWAP_DEST(layer), resolvedGeom[layer].dst, sizeof(resolvedGeom[layer].dst));
						} else {
							fSwapSurfaces[slot][layer] = NULL;
							writeSwapWord(fSwap[slot], SWAP_SURFACE(layer), 0u);
							bzero(fSwap[slot] + SWAP_SOURCE(layer), 16);
							bzero(fSwap[slot] + SWAP_DEST(layer), 16);
						}
					}
				}
				if (swapID != 0u) {
					fb_swap_id_advance_atomic(&fLastPresentedSwapID, swapID);
				}
				fSwapsWaiting++;
				IOLockWakeup(fSwapLock, fSwap, true);
				queued = true;
			}
		}
		IOLockUnlock(fSwapLock);

		if (needRefresh && !queued && !timedOut) {
			for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
				if (actions[layer] == FB_LAYER_RETAIN && needRetSid[layer] != retSid[layer]) {
					fbReleaseSurfaceUse(retQueue[layer]);
					retQueue[layer] = NULL;
					retSid[layer] = needRetSid[layer];
					if (retSid[layer] != 0u) {
						retQueue[layer] = fbAcquireSurfaceUse(retSid[layer]);
					}
				}
			}
		}
	}

	/* Release replaced committed surfaces & any unused temporary refs strictly AFTER unlocking fSwapLock. */
	for (unsigned i = 0; i < nDrop; i++) {
		fbReleaseSurfaceUse(dropSurf[i]);
	}
	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		fbReleaseSurfaceUse(inCommit[layer]);
		fbReleaseSurfaceUse(inQueue[layer]);
		fbReleaseSurfaceUse(retQueue[layer]);
	}
	if (!queued) {
		markSwapLatched(swapID);
		return;
	}
	/* v54: something moves again: the VSync clock back to the panel rate if it was slowed down */
	__atomic_store_n(&gFBLastPresentAbs, now, __ATOMIC_RELAXED);
	if (__atomic_load_n(&gFBVsyncSlowed, __ATOMIC_ACQUIRE) != 0u) {
		fbVsyncKickAsync();
	}
}

void
IOMobileFramebuffer::presenterMain(void * self, wait_result_t result __unused)
{
	((IOMobileFramebuffer *) self)->presenter();
}

void
IOMobileFramebuffer::presenter(void)
{
	static uint8_t swap[SWAP_SIZE];         /* (one thread) */
	MiniIOSurface * surfaces[SWAP_LAYERS];

	for (;;) {
		IOLockLock(fSwapLock);
		while (fSwapsWaiting == 0) {
			IOLockSleep(fSwapLock, fSwap, THREAD_UNINT);
		}
		memcpy(swap, fSwap[fSwapFirst], SWAP_SIZE);
		memcpy(surfaces, fSwapSurfaces[fSwapFirst], sizeof(surfaces));
		uint32_t updatedMask = fSwapUpdatedMask[fSwapFirst];
		IOLockUnlock(fSwapLock);
		bool pending = false;
		show(swap, surfaces, updatedMask, &pending);
		if (!pending) markSwapLatched(swapWord(swap, SWAP_ID));
		for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
			if (surfaces[layer] != NULL) {
				MiniIOSurfaceSetKernelUse(surfaces[layer], -1);
				MiniIOSurfaceDrop(surfaces[layer]);
			}
		}
		/* Release the swap slot only after scanout()/drawLayer() has finished reading the surfaces. */
		bool moreWaiting;
		IOLockLock(fSwapLock);
		fSwapFirst = (fSwapFirst + 1) % SWAP_QUEUE;
		fSwapsWaiting--;
		moreWaiting = (fSwapsWaiting != 0);
		IOLockWakeup(fSwapLock, &fSwapsWaiting, true);
		IOLockUnlock(fSwapLock);
		if (gClearOnPresent != 0 && !moreWaiting) {
			MiniIOSurfaceClearKept();       /* defer pool cleanup when another swap is already queued */
		}
	}
}

void
IOMobileFramebuffer::initIslandMask(void)
{
	struct fb_island_shape shape;
	int32_t x0 = 0, y0 = 0, w = 0, h = 0;

	bzero(&fPanelIsland, sizeof(fPanelIsland));
	bzero(&fIsland, sizeof(fIsland));
	if (gFBIsland == 0u) {
		return;
	}
	if (!fb_island_shape_for_display(fWidth, fHeight, &shape) ||
	    !fb_island_box(&shape, fWidth, fHeight, fWidth, fHeight, &x0, &y0, &w, &h)) {
		return;
	}
	uint64_t * store = IONew(uint64_t, (fb_island_bytes(w, h) + 7u) / 8u);
	if (store == NULL) {
		return;
	}
	fb_island_build(&fIsland, &shape, fWidth, fHeight, fWidth, fHeight, x0, y0, w, h, (uint8_t *) (void *) store);
	if (fb_island_box(&shape, fWidth, fHeight, fPanelWidth, fPanelHeight, &x0, &y0, &w, &h)) {
		uint64_t *panelStore = IONew(uint64_t, (fb_island_bytes(w, h) + 7u) / 8u);
		if (panelStore != NULL) {
			fb_island_build(&fPanelIsland, &shape, fWidth, fHeight, fPanelWidth, fPanelHeight,
			    x0, y0, w, h, (uint8_t *)(void *)panelStore);
		}
	}
	IOLog("MiniIOMobileFramebuffer: resting Dynamic Island mask %dx%d at %d,%d (fb_island=%u)\n",
	    fIsland.w, fIsland.h, fIsland.x0, fIsland.y0, gFBIsland);
}

void
IOMobileFramebuffer::latchReaperMain(void * self, wait_result_t result __unused)
{
	((IOMobileFramebuffer *) self)->latchReaper();
}

void
IOMobileFramebuffer::latchReaper(void)
{
	uint64_t seenGen = 0;

	for (;;) {
		IOLockLock(fRetireLock);
		while (fRetireGen == seenGen) {
			IOLockSleep(fRetireLock, &fRetireGen, THREAD_UNINT);
		}
		uint32_t targetSwapID = fRetiringID;
		uint64_t targetGen = fRetireGen;
		MiniIOSurface * old = fScanRetiringSurface;
		fScanRetiringSurface = NULL;
		IOLockUnlock(fRetireLock);

		uint64_t latchBegan = mach_absolute_time();
		bool latched = hakios_dada_scanout_wait_latch(12000);
		__atomic_fetch_add(&fScanZcLatchWait, mach_absolute_time() - latchBegan, __ATOMIC_RELAXED);
		/* Publish the deferred reference through fRetireDoneGen under fRetireLock. */
		if (!latched && old != NULL) {
			fScanDeferred = old;
		} else if (old != NULL) {
			MiniIOSurfaceSetKernelUse(old, -1);
			MiniIOSurfaceDrop(old);
		}

		IOLockLock(fRetireLock);
		seenGen = targetGen;
		/* Bound waiting on missed flips as in the donor. The deferred buffer
		 * is still held until scanout_wait_latch confirms safe reuse. */
		fb_swap_id_advance_atomic(&fLastLatchedSwapID, targetSwapID);
		IOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);
		fRetireDoneGen = targetGen;
		IOLockWakeup(fRetireLock, &fRetireDoneGen, false);
		IOLockUnlock(fRetireLock);
	}
}

bool
IOMobileFramebuffer::drainScanRetire(void)
{
	/* The presenter owns fLock. Retire at most one outstanding generation. */
	if (fRetireStarted && fRetireLock != NULL) {
		IOLockLock(fRetireLock);
		if (fRetireDoneGen != fRetireGen) {
			uint64_t waitBegan = mach_absolute_time();
			while (fRetireDoneGen != fRetireGen) {
				IOLockSleep(fRetireLock, &fRetireDoneGen, THREAD_UNINT);
			}
			fScanZcPipeWait += mach_absolute_time() - waitBegan;
		}
		IOLockUnlock(fRetireLock);
	}
	if (fScanDeferred != NULL) {
		const bool done = hakios_dada_scanout_wait_latch(20000);
		if (++fScanDeferredCount <= 4 || fScanDeferredCount % 64 == 0)
			redwood_tl("v74 retire retries=%u done=%u sid=%u\n", fScanDeferredCount, (unsigned)done, fScanDeferred->sid);
		if (!done) return false;
		MiniIOSurfaceSetKernelUse(fScanDeferred, -1);
		MiniIOSurfaceDrop(fScanDeferred);
		fScanDeferred = NULL;
	}
	return true;
}

/*
 * dada: the surface shown by the display controller from a buffer of its own, if it can be: 32 bits a pixel, one
 * plane, of the display's whole size. False: it is drawn onto the panel as before.
 */
int
IOMobileFramebuffer::scanout(MiniIOSurface * s, const int32_t * src, const int32_t * dst, uint32_t swapID, bool *pending)
{
	uint32_t bytes = s->info.bytesPerRow * s->info.height;
	uint64_t began = mach_absolute_time(), nanos;
	uint8_t * buffer;

	(void) src;
	(void) dst;
	if (s->info.bytesPerElement != 4 || s->info.planeCount != 0 || s->info.width != fWidth || s->info.height != fHeight) return false;
	if (s->splashSlot >= 0) {
		const bool pipeWanted = (gScanZcPipe == 1u) || (gScanZcPipe >= 2u && hakios_dada_scanout_zc_slot_count() >= 3u);
		const bool usePipe = fRetireStarted && pipeWanted;

		if (!drainScanRetire()) return -1;
		uint64_t flipBegan = mach_absolute_time();
		if (fIsland.h != 0 && s->pixels() != NULL &&
		    s->info.height >= (uint32_t)(fIsland.y0 + fIsland.h) &&
		    s->info.width >= (uint32_t)(fIsland.x0 + fIsland.w) &&
		    s->info.bytesPerRow >= (uint32_t) (fIsland.x0 + fIsland.w) * 4u) {
			const bool l10r = (s->info.pixelFormat == 0x6c313072u);
			uint8_t * base = s->pixels();
			for (int32_t y = fIsland.y0; y < fIsland.y0 + fIsland.h; y++) {
				fb_island_row_zc(&fIsland, y, (uint32_t *) (void *) (base + (size_t) y * s->info.bytesPerRow), l10r);
			}
			__asm__ volatile ("dsb sy" ::: "memory");
		}
		MiniIOSurface * held = NULL;
		if (fScanLiveSurface != s) {
			held = MiniIOSurfaceCopy(s->sid);
			if (held != s) {
				if (held != NULL) MiniIOSurfaceDrop(held);
				return -1;
			}
			MiniIOSurfaceSetKernelUse(held, 1);
		}
		if (!fGraphics) {
			PE_initialize_console(NULL, kPEGraphicsMode);
			fGraphics = true;
		}
		if (!hakios_dada_scanout_present_slot(s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height)) {
			if (held != NULL) {
				MiniIOSurfaceSetKernelUse(held, -1);
				MiniIOSurfaceDrop(held);
			}
			return -1;
		}
		fScanCopying += mach_absolute_time() - flipBegan;
		MiniIOSurface * prev = NULL;
		if (held != NULL) {
			prev = fScanLiveSurface;
			fScanLiveSurface = held;
		}
		if (usePipe) {
			IOLockLock(fRetireLock);
			fScanRetiringSurface = prev;
			fRetiringID = swapID;
			*pending = true;
			fRetireGen++;
			IOLockWakeup(fRetireLock, &fRetireGen, true);
			IOLockUnlock(fRetireLock);
			fScanZcPipeFlips++;
		} else if (prev != NULL) {
			uint64_t latchBegan = mach_absolute_time();
			bool latched = hakios_dada_scanout_wait_latch(12000);
			__atomic_fetch_add(&fScanZcLatchWait, mach_absolute_time() - latchBegan, __ATOMIC_RELAXED);
			if (latched) {
				MiniIOSurfaceSetKernelUse(prev, -1);
				MiniIOSurfaceDrop(prev);
			} else {
				fScanDeferred = prev;
			}
		}
		for (auto &slot : gScanoutRows) slot.height = 0;
		fScanZcShown++;
		if (++fScanShown % 600 == 1) {
			uint64_t latchNanos = 0, pipeWaitNanos = 0;
			absolutetime_to_nanoseconds(fScanCopying, &nanos);
			absolutetime_to_nanoseconds(__atomic_load_n(&fScanZcLatchWait, __ATOMIC_RELAXED), &latchNanos);
			absolutetime_to_nanoseconds(fScanZcPipeWait, &pipeWaitNanos);
			IOLog("MiniIOMobileFramebuffer: %u frames shown (%u zero-copy, pipe %u), %llu us avg (latch %llu us, pipe_wait %llu us, surface %u, %u bytes/row)\n",
			    fScanShown, fScanZcShown, fScanZcPipeFlips, nanos / fScanShown / NSEC_PER_USEC,
			    fScanZcShown != 0 ? latchNanos / fScanZcShown / NSEC_PER_USEC : 0ULL,
			    fScanZcPipeFlips != 0 ? pipeWaitNanos / fScanZcPipeFlips / NSEC_PER_USEC : 0ULL,
			    s->sid, s->info.bytesPerRow);
		}
		return true;
	}
	bool preInvalidated = false;
	if (s->kpixels == NULL || s->info.bytesPerRow < fWidth * 4u ||
	    (uint64_t)s->info.offset + (uint64_t)s->info.bytesPerRow * s->info.height > s->info.allocSize) return 0;
	if (gScanOverlapInv && gParallelScanout && fThreads > 1 &&
	    !(s->info.bytesPerRow & 63) && !((uintptr_t)s->pixels() & 63) && hakios_dada_scanout_pending()) {
		RowJob inv = {};
		inv.scanout_mode = 1u;
		inv.pixels = s->pixels();
		inv.stride = s->info.bytesPerRow;
		inv.py1 = (int32_t)s->info.height;
		runRows(inv);
		preInvalidated = true;
	}
	if (!drainScanRetire()) return -1;
	if ((buffer = hakios_dada_scanout_buffer(bytes)) == NULL) return hakios_dada_scanout_pending() ? -1 : 0;
	/*
	 * What the GPU drew is in memory and not in this processor's cache, which may still hold lines of the surface
	 * from before -- the zeros it was made with, or the last frame copied out of it -- and a copy would read those:
	 * black or stale blocks that come and go as the lines do. Out of the cache first (clean and invalidate).
	 */
	ScanoutRowHistory *history = NULL;
	uint32_t copiedRows = 0;
	if (gScanoutChangedRows && gParallelScanout && fThreads > 1 && (s->info.bytesPerRow & 63) == 0 &&
	    ((uintptr_t)s->pixels() & 63) == 0 && s->info.height <= kScanoutRowLimit &&
	    s->info.pixelFormat == 0x42475241) {    // BGRA
		ScanoutRowHistory *slot = &gScanoutRows[0];
		if (slot->buffer != NULL && slot->buffer != buffer) {
			slot = &gScanoutRows[1];
		}
		if (fScanRowCooldown) {
			// Full-motion workloads periodically recheck for savings.
			--fScanRowCooldown;
			slot->height = 0;
		} else {
			history = slot;
		}
	} else if (gScanoutChangedRows) {
		for (auto &slot : gScanoutRows) {
			if (slot.buffer == buffer) slot.height = 0;
		}
	}
	if (gParallelScanout && fThreads > 1 && (s->info.bytesPerRow & 63) == 0 &&
	    ((uintptr_t)s->pixels() & 63) == 0) {
		RowJob job = {};
		job.scanout = buffer;
		job.scanout_mode = preInvalidated ? 2u : 0u;
		job.scanoutHistory = history;
		job.scanoutCopiedRows = &copiedRows;
		job.scanoutRowsKnown = history && history->buffer == buffer &&
		    history->stride == s->info.bytesPerRow && history->height == s->info.height &&
		    history->format == s->info.pixelFormat;
		const bool rowsKnown = job.scanoutRowsKnown;
		job.pixels = s->pixels();
		job.stride = s->info.bytesPerRow;
		job.py1 = (int32_t)s->info.height;
		if (runRows(job) && ++fScanParallel % 600 == 1) {
			IOLog("MiniIOMobileFramebuffer: %u parallel display copies (%u workers)\n", fScanParallel, fThreads);
		}
		if (history) {
			history->buffer = buffer;
			history->stride = s->info.bytesPerRow;
			history->height = s->info.height;
			history->format = s->info.pixelFormat;
			fScanRowsWritten += copiedRows;
			if (++fScanRowTrials % 300 == 1) {
				IOLog("DADA_SCANOUT_ROWS trials=%u rows_written=%llu last=%u/%u\n",
				    fScanRowTrials, (unsigned long long)fScanRowsWritten, copiedRows, history->height);
			}
			if (rowsKnown) {
				fScanRowHot = copiedRows * 10 >= history->height * 9 ? fScanRowHot + 1 : 0;
				if (fScanRowHot >= 3) {
					fScanRowHot = 0;
					fScanRowCooldown = 12;
				}
			}
		}
	} else {
		for (uintptr_t line = (uintptr_t) s->pixels() & ~(uintptr_t) 63;
		    line < (uintptr_t) s->pixels() + bytes; line += 64) {
			__asm__ volatile ("dc civac, %0" : : "r" (line) : "memory");
		}
		__asm__ volatile ("dsb sy" ::: "memory");
		fbScanoutStreamCopy(buffer, s->pixels(), bytes);
		__asm__ volatile ("dsb sy" ::: "memory");
	}
	fScanCopying += mach_absolute_time() - began;
	if (!fGraphics) {
		PE_initialize_console(NULL, kPEGraphicsMode);
		fGraphics = true;
	}
	if (fIsland.h > 0) {
		for (int32_t y = fIsland.y0; y < fIsland.y0 + fIsland.h; ++y) {
			fb_island_row_zc(&fIsland, y, (uint32_t *)(void *)(buffer + (size_t)y * s->info.bytesPerRow),
			    s->info.pixelFormat == 0x6c313072u);
		}
		__asm__ volatile ("dsb sy" ::: "memory");
	}
	if (!hakios_dada_scanout_show(s->info.bytesPerRow, s->info.width, s->info.height)) {
		return -1;
	}
	if (fScanLiveSurface != NULL) {
		fScanDeferred = fScanLiveSurface;
		fScanLiveSurface = NULL;
	}
	if (++fScanShown % 600 == 1) {
		absolutetime_to_nanoseconds(fScanCopying, &nanos);
		IOLog("MiniIOMobileFramebuffer: %u frames shown from the display's buffers, %llu us a copy (surface %u, %u bytes a "
		    "row)\n", fScanShown, nanos / fScanShown / NSEC_PER_USEC, s->sid, s->info.bytesPerRow);
	}
	return true;
}

/* A swap's surfaces onto the panel, once the GPU is done with them. */
static void
surfaceMemoryWriteBack(const void * from, vm_size_t bytes)
{
	for (uintptr_t line = (uintptr_t) from & ~(uintptr_t) 63; line < (uintptr_t) from + bytes; line += 64) {
		__asm__ volatile ("dc civac, %0" : : "r" (line) : "memory");
	}
	__asm__ volatile ("dsb sy" ::: "memory");
}

static void
MiniIOSurfaceFlushPixels(MiniIOSurface * surface)
{
	if (surface != NULL && surface->client == NULL && surface->splashMem == NULL && surface->kpixels != NULL &&
	    surface->info.allocSize != 0) {
		surfaceMemoryWriteBack(surface->kpixels, surface->info.allocSize);
	}
}

#include "MiniFramebufferYuv.inc"

void
IOMobileFramebuffer::compositeRows(const RowJob * job, uint32_t stripeIdx, uint32_t stripeCount, uint32_t * compRow)
{
	if (job == NULL || job->comp_layers == NULL || job->comp_count == 0u || compRow == NULL) {
		return;
	}
	fbCompositeLayersStripe(fBase, fPanelWidth, fPanelHeight, fRowBytes, compRow,
	    job->comp_layers, job->comp_count, stripeIdx, stripeCount);
}


static inline uint32_t
fb_stale_wait_budget_ms(uint32_t hz, uint32_t stale_streak)
{
	uint32_t base_ms = hz >= 110u ? 12u : (hz >= 55u ? 24u : 33u);
	if (stale_streak >= 2u) {
		return 2u;
	}
	if (stale_streak == 1u) {
		return base_ms / 2u;
	}
	return base_ms;
}

void
IOMobileFramebuffer::show(const uint8_t * swap, MiniIOSurface ** surfaces, uint32_t updatedMask, bool *pending)
{
	uint32_t set = swapWord(swap, SWAP_LAYERS_SET);
	uint64_t began = mach_absolute_time(), nanos, ready, shown, drawn;
	const uint64_t traceStart = gVSyncTrace && traceTouch(began) ? began : 0;
	uint32_t layers = 0;
	MiniIOSurface * recorded = NULL;
	bool report;

	/*
	 * dada: a swap can come before the GPU work that draws its surface has reached the kernel (the render server swaps once its
	 * command buffer is scheduled, and the runtime or Turnip may hand it over later): the surface's last submission is then the one
	 * of its frame two or three swaps ago, long done, and that old picture went on the panel -- the flicker of everything that moves
	 * (still frames are the same picture). A surface whose last submission has not changed since it was last shown is waited for, up
	 * to SWAP_NEW_MS, to be named by a newer one; then for the GPU, as before.
	 */
	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		MiniIOSurface * s = surfaces[layer];
		unsigned slot;
		uint32_t curDrawn;

		if (s == NULL || !fb_should_wait_stale_w33(updatedMask,layer)) {
			continue;
		}
		for (slot = 0; slot < SHOWN_SLOTS && fShown[slot].sid != s->sid; slot++) {
		}
		curDrawn = __atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE);
		if (slot < SHOWN_SLOTS && fShown[slot].drawn == curDrawn && curDrawn != 0) {
			uint32_t budgetMs = fb_stale_wait_budget_ms(refreshHz(), fShown[slot].staleStreak);
			uint32_t fineSteps = budgetMs < 2u ? budgetMs * 4u : 8u;
			uint64_t fineStepAbs = 0;

			nanoseconds_to_absolutetime(250u * NSEC_PER_USEC, &fineStepAbs);
			for (uint32_t step = 0; step < fineSteps && curDrawn == fShown[slot].drawn; step++) {
				clock_delay_until(mach_absolute_time() + fineStepAbs);
				curDrawn = __atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE);
			}
			for (uint32_t waited = fineSteps / 4u; waited < budgetMs && curDrawn == fShown[slot].drawn; waited++) {
				IOSleep(1);
				curDrawn = __atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE);
			}
			fStatStale++;
			if (curDrawn == fShown[slot].drawn) {
				fStatStaleShown++;
				if (fShown[slot].staleStreak < 255u) {
					fShown[slot].staleStreak++;
				}
			} else {
				fShown[slot].staleStreak = 0;
			}
		} else if (slot < SHOWN_SLOTS) {
			fShown[slot].staleStreak = 0;
		}
		if (slot == SHOWN_SLOTS) {
			slot = fShownNext++ % SHOWN_SLOTS;
			fShown[slot].sid = s->sid;
			fShown[slot].staleStreak = 0;
		}
		fShown[slot].drawn = curDrawn;
	}
	const uint64_t traceStale = traceStart != 0 ? mach_absolute_time() : 0;
	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		if (surfaces[layer] != NULL && !MiniIOSurfaceDrawn(surfaces[layer], SWAP_GPU_MS)) {
			IOLog("MiniIOMobileFramebuffer: swap %u: the GPU is not done with surface %u after %u ms; keeping previous frame\n",
			    swapWord(swap, SWAP_ID), swapWord(swap, SWAP_SURFACE(layer)), SWAP_GPU_MS);
			return;
		}
	}
	ready = mach_absolute_time();
	fStatWaiting += ready - began;
	began = ready;
	if (traceStart != 0) {
		redwood_tl("tl: w %u start %llu stale %llu fence %llu\n", swapWord(swap, SWAP_ID),
		    micros(traceStart), micros(traceStale), micros(ready));
	}
	if (gOnTheBeat && !fScan) {        /* (scanning out, the display's own refresh paces the frames) */
		uint64_t period, aim, next;

		nanoseconds_to_absolutetime(NSEC_PER_SEC / refreshHz(), &period);
		aim = period * 3 / 8;
		next = fReady;
		fReady = began;
		if (fBeat == 0 || began - next > period * 3 / 2) {
			fBeat = began;
		} else {
			for (next = fBeat + period; next < began; next += period) {
			}
			if (next - began > aim) {
				next -= (next - began - aim) / 8;
			} else {
				next += (aim - (next - began)) / 8;
			}
			clock_delay_until(next);
			fBeat = next;
			fStatOnBeat++;
			fStatBeatWait += mach_absolute_time() - began;
			began = mach_absolute_time();
		}
	}
	shown = began;
	IOLockLock(fLock);
	if (fLastFrame != 0) {
		uint64_t lastTouch = __atomic_load_n(&redwood_touch_activity, __ATOMIC_RELAXED);
		uint64_t touchWinAbs = 0;
		uint64_t gestureWinAbs = 0;
		bool activeTouch = false;
		bool gestureTouch = false;

		if (lastTouch != 0) {
			nanoseconds_to_absolutetime((uint64_t) ACTIVE_TOUCH_WINDOW_MS * NSEC_PER_MSEC, &touchWinAbs);
			nanoseconds_to_absolutetime((uint64_t) GESTURE_TOUCH_WINDOW_MS * NSEC_PER_MSEC, &gestureWinAbs);
			activeTouch = fb_frame_is_active_touch(began, lastTouch, touchWinAbs);
			gestureTouch = fb_frame_is_active_touch(began, lastTouch, gestureWinAbs);
		}
		absolutetime_to_nanoseconds(began - fLastFrame, &nanos);
		nanos /= NSEC_PER_MSEC;
		if (nanos >= FRAME_PAUSE) {
			fFramePauses++;
			if (activeTouch) {
				fActiveFramePauses++;
			}
			if (gestureTouch) {
				fGestureFramePauses++;
			}
		} else {
			uint32_t bucket = nanos < FRAME_TIMES ? (uint32_t) nanos : FRAME_TIMES;
			fFrameTimes[bucket]++;
			fFrameLongest = nanos > fFrameLongest ? (uint32_t) nanos : fFrameLongest;
			if (activeTouch) {
				fActiveFrameTimes[bucket]++;
				fActiveFrameLongest = nanos > fActiveFrameLongest ? (uint32_t) nanos : fActiveFrameLongest;
			}
			if (gestureTouch) {
				fGestureFrameTimes[bucket]++;
				fGestureFrameLongest = nanos > fGestureFrameLongest ? (uint32_t) nanos : fGestureFrameLongest;
			}
		}
	}
	fLastFrame = began;
	uint32_t cleared = swapWord(swap, SWAP_LAYERS_CLEARED);
	report = fb_log_swap_detail_w29(fSwapsShown, gFBTrace);
	if (report) {
		IOLog("MiniIOMobileFramebuffer: swap %u (#%u): surfaces %u %u %u %u, layers set 0x%x cleared 0x%x\n",
		    swapWord(swap, SWAP_ID), fSwapsShown, swapWord(swap, SWAP_SURFACE(0)), swapWord(swap, SWAP_SURFACE(1)),
		    swapWord(swap, SWAP_SURFACE(2)), swapWord(swap, SWAP_SURFACE(3)), set, cleared);
	}
	if (fScan && hakios_dada_panel_is_off()) {
		fStatLost++;
		IOLockUnlock(fLock);
		return;
	}
	uint32_t ids[SWAP_LAYERS];
	bool has[SWAP_LAYERS];
	for (unsigned l = 0; l < SWAP_LAYERS; ++l) {
		ids[l] = swapWord(swap, SWAP_SURFACE(l));
		has[l] = surfaces[l] != NULL;
		if (ids[l] != 0 && !has[l]) {
			IOLockUnlock(fLock);
			return;
		}
	}
	const int singleIdx = fb_find_single_active_layer_w33(ids, has);
	bool scanned = false;
	if (fScan && singleIdx >= 0 && !fDadaStatusBarLayout) {
		MiniIOSurface *s = surfaces[singleIdx];
		int32_t src[4], dst[4];
		memcpy(src, swap + SWAP_SOURCE(singleIdx), sizeof(src));
		memcpy(dst, swap + SWAP_DEST(singleIdx), sizeof(dst));
		if (fb_rect_is_fullscreen_w33(src, dst, s->info.width, s->info.height, fWidth, fHeight)) {
			int status = scanout(s, src, dst, swapWord(swap, SWAP_ID), pending);
			if (status < 0 && !hakios_dada_panel_is_off()) {
				IOLockUnlock(fLock);
				IOLockLock(fSwapLock);
				bool superseded = fSwapsWaiting > 1;
				IOLockUnlock(fSwapLock);
				IOLockLock(fLock);
				if (!superseded && fScan && !hakios_dada_panel_is_off()) {
					status = scanout(s, src, dst, swapWord(swap, SWAP_ID), pending);
				}
			}
			if (status < 0) {
				fStatLost++;
				IOLockUnlock(fLock);
				return;
			}
			scanned = status > 0;
		}
	}
	if (scanned) {
		layers = 1u << singleIdx;
		recorded = surfaces[singleIdx];
		bzero(fFlushed, sizeof(fFlushed));
	} else {
		if (fScan && (!drainScanRetire() || !hakios_dada_scanout_wait_latch(12000))) {
			IOLockUnlock(fLock);
			return;
		}
		if (fScan && !hakios_dada_scanout_hold_panel()) {
			/* Never compose over a live IOSurface. Single-plane mode normally submits a full frame. */
			if (++fPanelBusy == 1u || (fPanelBusy & 127u) == 0u)
				IOLog("D93 panel_busy=%u keeping previous frame\n", fPanelBusy);
			fStatLost++;
			IOLockUnlock(fLock);
			return;
		}
		if (fScan && fb_log_cpu_copy_w29(fScanCopied++, gFBTrace)) {
			IOLog("MiniIOMobileFramebuffer: swap %u is copied by the CPU (surfaces %u %u %u %u)\n",
			    swapWord(swap, SWAP_ID), ids[0], ids[1], ids[2], ids[3]);
		}
		/* Each referenced surface passed MiniIOSurfaceDrawn above. */
		fLayerDrawnOkMask = 0u;
		for (unsigned l = 0; l < SWAP_LAYERS; ++l) if (has[l]) fLayerDrawnOkMask |= 1u << l;
		if (!showLayers(swap, surfaces, set | (cleared & 1u), report, &layers, &recorded)) {
			if (fScan) hakios_dada_scanout_cancel_panel();
			IOLockUnlock(fLock);
			return;
		}
		if (fPanelIsland.h > 0 && fRowBytes >= fPanelWidth * 4u) {
			for (int32_t y = fPanelIsland.y0; y < fPanelIsland.y0 + fPanelIsland.h; ++y) {
				fb_island_row_zc(&fPanelIsland, y, (uint32_t *)(void *)(fBase + (size_t)y * fRowBytes), false);
			}
		}
		if (fScan) {
			__asm__ volatile ("dsb sy" ::: "memory");
			if (!hakios_dada_scanout_panel()) {
				IOLockUnlock(fLock);
				return;
			}
			if (fScanLiveSurface != NULL) {
				MiniIOSurfaceSetKernelUse(fScanLiveSurface, -1);
				MiniIOSurfaceDrop(fScanLiveSurface);
				fScanLiveSurface = NULL;
			}
		}
	}
	drawn = mach_absolute_time();
	if (recorded != NULL) {
		record(recorded);
	}
	fSwapsShown++;
	if (gTouchLat) {
		redwood_tl("tl: v %u ready %llu shown %llu done %llu\n", swapWord(swap, SWAP_ID), micros(ready), micros(shown),
		    micros(drawn));
	}
	if (layers != fLayersShown) {
		if (fb_log_layer_change_w29(fLayersShown, layers, gFBTrace)) {
		IOLog("MiniIOMobileFramebuffer: swap #%u: surfaces in layers 0x%x now (0x%x before): %u %u %u %u\n", fSwapsShown, layers,
		    fLayersShown, swapWord(swap, SWAP_SURFACE(0)), swapWord(swap, SWAP_SURFACE(1)), swapWord(swap, SWAP_SURFACE(2)),
		    swapWord(swap, SWAP_SURFACE(3)));
		}
		fLayersShown = layers;
	}

	/* every five seconds in which something was drawn: how many frames, and what each cost here */
	fStatFrames++;
	fStatDrawing += mach_absolute_time() - began;
	if (fStatSince == 0) {
		fStatSince = began;
	}
	absolutetime_to_nanoseconds(mach_absolute_time() - fStatSince, &nanos);
	if (nanos >= 5 * NSEC_PER_SEC) {
		uint64_t drawing, waiting, beat;
		unsigned different;

		absolutetime_to_nanoseconds(fStatDrawing, &drawing);
		absolutetime_to_nanoseconds(fStatWaiting, &waiting);
		absolutetime_to_nanoseconds(fStatBeatWait, &beat);
		IOLog("MiniIOMobileFramebuffer: %u frames in %llu ms (%llu a second), %llu us each in the driver, after %llu us "
		    "waiting for the GPU and, %u of them, %llu us for the next refresh; %u swaps waited for the frame before, "
		    "%u gave up; %u swaps came a refresh late themselves\n", fStatFrames, nanos / NSEC_PER_MSEC,
		    fStatFrames * NSEC_PER_SEC / nanos, drawing / fStatFrames / NSEC_PER_USEC,
		    waiting / fStatFrames / NSEC_PER_USEC, fStatOnBeat, fStatOnBeat ? beat / fStatOnBeat / NSEC_PER_USEC : 0,
		    fStatHeld, fStatLost, fStatSwapsLate);
		IOLog("MiniIOMobileFramebuffer: %u swaps came before the GPU work of their surface, %u of them shown without it\n",
		    fStatStale, fStatStaleShown);
		if (fb_log_verbose_5s_detail_w29(gFBTrace) && surfaces[0] != NULL) {
			IOLog("MiniIOMobileFramebuffer: the last swap's surface %u: its last GPU submission %u (0: none ever named it)\n",
			    surfaces[0]->sid, surfaces[0]->drawn);
		}
		fStatSwapsLate = fStatStale = fStatStaleShown = 0;
		/*
		 * The last swap as it came, every five seconds rather than for the first eight: the
		 * first ones are lost from a long run's log, and with CoreAnimation's GPU renderer the
		 * panel stayed on the loader's picture through hundreds of swaps that each cost 0 us
		 * here -- swaps with no surface in them, or with one not found. The words of the header
		 * that are not zero, offset:value, for what the window server put where.
		 */
		if (fb_log_verbose_5s_detail_w29(gFBTrace)) {
			char words[400];
			unsigned at = 0;

			for (unsigned off = 0; off < 0x110 && at < sizeof(words) - 24; off += 4) {
				uint32_t w = swapWord(swap, off);

				if (w != 0) {
					at += (unsigned) snprintf(words + at, sizeof(words) - at, " %x:%x", off, w);
				}
			}
			words[at] = '\0';
			IOLog("MiniIOMobileFramebuffer: the last swap: surfaces %u %u %u %u (found %d %d %d %d); words%s\n",
			    swapWord(swap, SWAP_SURFACE(0)), swapWord(swap, SWAP_SURFACE(1)), swapWord(swap, SWAP_SURFACE(2)),
			    swapWord(swap, SWAP_SURFACE(3)), surfaces[0] != NULL, surfaces[1] != NULL, surfaces[2] != NULL,
			    surfaces[3] != NULL, words);
		}
		for (different = 0; different < 8 && fStatSurfaces[different] != 0; different++) {
		}
		if (different == 8 && fStatFrames > 8) {
			uint32_t made, freed, again;
			uint64_t making, freeing;

			/* (CoreAnimation has made itself a new surface for every frame: see "the frames' surfaces" above) */
			MiniIOSurfaceCost(&made, &making, &freed, &freeing, &again);
			IOLog("MiniIOMobileFramebuffer: the frames came in surfaces %u, %u, %u, %u, %u and on, none twice; in that time "
			    "%u surfaces of all kinds were made, in %llu us each (%u of them of memory kept from one before), and %u "
			    "freed, in %llu us each\n", fStatSurfaces[0], fStatSurfaces[1], fStatSurfaces[2], fStatSurfaces[3],
			    fStatSurfaces[4], made, making, again, freed, freeing);
		}
		bzero(fStatSurfaces, sizeof(fStatSurfaces));
		fStatHeld = fStatLost = fStatOnBeat = 0;
		fStatWaiting = fStatBeatWait = 0;
		reportFrameTimes();
		if (fDiff) {
			IOLog("MiniIOMobileFramebuffer: %llu pixels of the panel changed a frame, all within %u,%u to %u,%u\n",
			    fDiffPixels / fStatFrames, fDiffLeft, fDiffTop, fDiffRight, fDiffBottom);
			fDiffPixels = 0;
			fDiffLeft = fDiffTop = ~0u;
			fDiffRight = fDiffBottom = 0;
		}
		fStatFrames = 0;
		fStatDrawing = 0;
		fStatSince = 0;
	}
	IOLockUnlock(fLock);
}

/* The run is about to end (redwood_adreno_stop): the frame on screen back in the panel's memory, dada's display on it. */
extern "C" void
MiniIOMobileFramebufferEnd(void)
{
	IOMobileFramebuffer * fb = gFramebuffer;

	if (fb != NULL && fb->fScan) {
		IOLockLock(fb->fLock);
		if (fb->drainScanRetire()) hakios_dada_scanout_end(fb->fBase, fb->fRowBytes);
		fb->fScan = false;
		IOLockUnlock(fb->fLock);
	}
}

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

class IOMobileFramebufferUserClient : public IOUserClient
{
	OSDeclareDefaultStructors(IOMobileFramebufferUserClient);

	task_t                  fTask;
	IOMobileFramebuffer *   fOwner;
	IOLock *                fLock;
	mach_port_t             fPorts[kFBNotifyTypes];
	mach_vm_address_t       fCallbacks[kFBNotifyTypes];
	io_user_reference_t     fRefcons[kFBNotifyTypes];
	thread_call_t           fVSyncCall;
	uint64_t                fVSyncCount;
	uint64_t                fVSyncTime;             /* when the refresh being waited for is due */
	uint32_t fMySwapGen;
	bool fUsedSwapOrVSync;
	void claimSwapClient(void);
	uint64_t                fVSyncLastSent;
	bool                    fVSyncRunning;
	bool                    fClosed;

	static void vsyncFired(thread_call_param_t self, thread_call_param_t unused);
	void vsync(void);
	void armVSync(void);

public:
	IOMobileFramebuffer * owner(void) const { return fOwner; }
	uint32_t swapClientGen(void) const { return __atomic_load_n(&fMySwapGen, __ATOMIC_ACQUIRE); }
	bool usedSwapOrVSync(void) const { return __atomic_load_n(&fUsedSwapOrVSync, __ATOMIC_ACQUIRE); }
	void wakeVSyncOnPanelOn(void);
	virtual bool initWithTask(task_t owningTask, void * securityID, UInt32 type, OSDictionary * properties) APPLE_KEXT_OVERRIDE;
	virtual bool start(IOService * provider) APPLE_KEXT_OVERRIDE;
	virtual IOReturn clientClose(void) APPLE_KEXT_OVERRIDE;
	virtual void free(void) APPLE_KEXT_OVERRIDE;
	virtual IOReturn registerNotificationPort(mach_port_t port, UInt32 type, io_user_reference_t refCon) APPLE_KEXT_OVERRIDE;
	virtual IOReturn externalMethod(uint32_t selector, IOExternalMethodArguments * args,
	    IOExternalMethodDispatch * dispatch, OSObject * target, void * reference) APPLE_KEXT_OVERRIDE;
};

/* ---- Pure VSync period helper (host-testable, FP_ARITH=0) -------------------------------------- */
static inline uint64_t
fb_vsync_period_ns(bool panel_off, uint32_t refresh_hz)
{
	if (panel_off) {
		return 2000000000ULL;   /* v23 P0-B: 0.5 Hz (2000 ms) dark keepalive; instant wake via hakios_fb_panel_wake() */
	}
	uint32_t hz = refresh_hz != 0u ? refresh_hz : 60u;
	return 1000000000ULL / (uint64_t)hz;
}
/* ---- End pure VSync period helper -------------------------------------------------------------- */

/* ---- Pure v54 VSync idle-cadence helper (host-testable, FP_ARITH=0) ---------------------------- */
#define FB_VSYNC_IDLE_GRACE_NS  2000000000ULL           /* full panel rate for 2 s after a swap or touch */
#define FB_VSYNC_IDLE_DEEP_NS   5000000000ULL           /* 60 Hz until 5 s, then fb_vsync_idle_hz */

static inline uint32_t
fb_vsync_idle_hz_clamp(uint32_t hz)
{
	if (hz == 0u) {
		return 0u;              /* off */
	}
	return hz < 20u ? 20u : (hz > 120u ? 120u : hz);
}

/*
 * The VSync period for a lit panel: base_ns (the panel rate) unless nothing was presented and nothing
 * touched for FB_VSYNC_IDLE_GRACE_NS; then never faster than 60 Hz, and after FB_VSYNC_IDLE_DEEP_NS never
 * faster than idle_hz. Never shorter than base_ns; idle_hz == 0 keeps base_ns always.
 */
static inline uint64_t
fb_vsync_idle_period_ns(uint64_t base_ns, uint64_t since_present_ns, uint64_t since_touch_ns, uint32_t idle_hz)
{
	uint64_t want;

	idle_hz = fb_vsync_idle_hz_clamp(idle_hz);
	if (idle_hz == 0u || base_ns == 0u) {
		return base_ns;
	}
	if (since_present_ns < FB_VSYNC_IDLE_GRACE_NS || since_touch_ns < FB_VSYNC_IDLE_GRACE_NS) {
		return base_ns;
	}
	if (since_present_ns < FB_VSYNC_IDLE_DEEP_NS) {
		want = 1000000000ULL / (idle_hz > 60u ? (uint64_t)idle_hz : 60ULL);
	} else {
		want = 1000000000ULL / (uint64_t)idle_hz;
	}
	return want > base_ns ? want : base_ns;
}
/* ---- End pure v54 VSync idle-cadence helper ---------------------------------------------------- */

/* ---- Pure v57 panel-wake VSync first-tick deadline helper (host-testable, FP_ARITH=0) ---------- */
#define FB_VSYNC_WAKE_LEAD_NS   1000000ULL              /* 1 ms fast first tick when >=1 period elapsed */

static inline uint64_t
fb_vsync_wake_deadline_ticks(uint64_t now, uint64_t last_sent, uint64_t period, uint64_t fast_lead)
{
	if (period == 0u) {
		return now;
	}
	if (fast_lead > period / 4u) {
		fast_lead = period / 4u;
	}
	if (last_sent == 0u) {
		return now + period;
	}
	uint64_t earliest = last_sent + period;
	if (now >= last_sent && (now - last_sent) >= period) {
		return now + fast_lead;
	}
	return earliest > now ? earliest : (now + fast_lead);
}
/* ---- End pure v57 panel-wake VSync first-tick deadline helper ---------------------------------- */

/* ---- Pure v58-w6 120Hz VSync critical-leeway selector (host-testable, FP_ARITH=0) -------------- */
/*
 * Eliminate XNU timer-coalescing jitter (1-10 ms slop) on active full-rate 120 Hz VSync ticks
 * while preserving default kernel timer coalescing during dark standby (0.5 Hz) and bright-idle
 * ProMotion step-down (60/30 Hz) so dark and static-screen C4 power savings stay 100% intact.
 */
static inline bool
fb_vsync_use_critical_leeway(bool panel_off, uint64_t period_ns, uint64_t base_ns)
{
	return !panel_off && base_ns > 0ULL && period_ns <= base_ns;
}
/* ---- End pure v58-w6 120Hz VSync critical-leeway selector -------------------------------------- */

/* ---- Pure v58-w14 dark 0.5Hz VSync background coalescing leeway (host-testable, FP_ARITH=0) ---- */
static inline uint64_t __attribute__((unused))
fb_vsync_dark_leeway_ns_w14(bool panel_off, uint64_t period_ns)
{
	/* Only coalesce dark OLED-off 0.5 Hz VSync (2000 ms); bright 120/60/30 Hz stay 100% untouched. */
	if (!panel_off || period_ns < 1000000000ULL) {
		return 0ULL;
	}
	return 250000000ULL;
}
/* ---- End pure v58-w14 dark 0.5Hz VSync background coalescing leeway ---------------------------- */

OSDefineMetaClassAndStructors(IOMobileFramebufferUserClient, IOUserClient);

/* Active VSync client registry (lock order: gFBClientsLock -> client->fLock; never nested in clientClose). */
#define kFBMaxTrackedClients 16u
static IOLock * gFBClientsLock;
static IOMobileFramebufferUserClient * gFBClients[kFBMaxTrackedClients];

static void
fbRegisterClient(IOMobileFramebufferUserClient * client)
{
	if (gFBClientsLock == NULL || client == NULL) {
		return;
	}
	IOLockLock(gFBClientsLock);
	for (unsigned i = 0; i < kFBMaxTrackedClients; i++) {
		if (gFBClients[i] == client) {
			IOLockUnlock(gFBClientsLock);
			return;
		}
	}
	for (unsigned i = 0; i < kFBMaxTrackedClients; i++) {
		if (gFBClients[i] == NULL) {
			gFBClients[i] = client;
			break;
		}
	}
	IOLockUnlock(gFBClientsLock);
}

static void
fbUnregisterClient(IOMobileFramebufferUserClient * client)
{
	if (gFBClientsLock == NULL || client == NULL) {
		return;
	}
	bool removed = false;
	unsigned remaining = 0;

	IOLockLock(gFBClientsLock);
	for (unsigned i = 0; i < kFBMaxTrackedClients; i++) {
		if (gFBClients[i] == client) {
			gFBClients[i] = NULL;
			removed = true;
		} else if (gFBClients[i] != NULL) {
			remaining++;
		}
	}
	IOLockUnlock(gFBClientsLock);
	/* v58-w35: run handoff cleanup strictly AFTER releasing gFBClientsLock (zero lock nesting). */
	if (removed && client->owner() != NULL) {
		IOMobileFramebuffer * owner = client->owner();
		uint32_t ownerGen = __atomic_load_n(&owner->fSwapClientGen, __ATOMIC_ACQUIRE);
		struct fb_client_handoff_plan plan = fb_handoff_on_close_w35(
		    client->usedSwapOrVSync(), client->swapClientGen(), ownerGen, remaining);

		if (plan.clear_committed) {
			owner->clearCommittedLayers();
		}
		if (plan.advance_latched) {
			owner->advanceSwapLatchedToCurrent();
		}
	}
}

void
IOMobileFramebufferUserClient::claimSwapClient(void)
{
	if (__atomic_load_n(&fMySwapGen, __ATOMIC_ACQUIRE) != 0u || fOwner == NULL || fLock == NULL) {
		return;
	}
	uint32_t prevGen = 0u, newGen = 0u;
	bool claimed = false;

	IOLockLock(fLock);
	if (!fClosed && __atomic_load_n(&fMySwapGen, __ATOMIC_RELAXED) == 0u) {
		prevGen = __atomic_fetch_add(&fOwner->fSwapClientGen, 1u, __ATOMIC_ACQ_REL);
		newGen = prevGen + 1u;
		__atomic_store_n(&fUsedSwapOrVSync, true, __ATOMIC_RELEASE);
		__atomic_store_n(&fMySwapGen, newGen, __ATOMIC_RELEASE);
		claimed = true;
	}
	IOLockUnlock(fLock);
	if (!claimed) {
		return;
	}
	struct fb_client_handoff_plan plan = fb_handoff_on_claim_w35(prevGen, hakios_dada_panel_is_off());
	if (plan.clear_committed) {
		fOwner->clearCommittedLayers();
	}
	if (plan.advance_latched) {
		fOwner->advanceSwapLatchedToCurrent();
	}
	if (plan.kick_vsync_full_rate) {
		__atomic_store_n(&gFBLastPresentAbs, mach_absolute_time(), __ATOMIC_RELAXED);
		__atomic_store_n(&gFBVsyncSlowed, 0u, __ATOMIC_RELEASE);
	}
	if (prevGen != 0u) {
		char procname[32] = "?";
		proc_selfname(procname, sizeof(procname));
		IOLog("MiniIOMobileFramebuffer: display handoff gen %u -> %u by %s[%d] (cleared stale layers & latched swaps)\n",
		    prevGen, newGen, procname, proc_selfpid());
	}
}

void
IOMobileFramebufferUserClient::wakeVSyncOnPanelOn(void)
{
	if (fLock == NULL) {
		return;
	}
	IOLockLock(fLock);
	if (fVSyncRunning && !fClosed && fVSyncCall != NULL) {
		if (gFBWakeFastVsync != 0u && !hakios_dada_panel_is_off()) {
			uint64_t now = mach_absolute_time(), period = 0, lead = 0;

			nanoseconds_to_absolutetime(fb_vsync_period_ns(false, refreshHz()), &period);
			nanoseconds_to_absolutetime(FB_VSYNC_WAKE_LEAD_NS, &lead);
			fVSyncTime = fb_vsync_wake_deadline_ticks(now, fVSyncLastSent, period, lead);
			thread_call_enter_delayed_with_leeway(fVSyncCall, NULL, fVSyncTime, 0,
			    THREAD_CALL_DELAY_SYS_CRITICAL);
		} else {
			fVSyncTime = 0;
			armVSync();
		}
	}
	IOLockUnlock(fLock);
}

extern "C" void hakios_fb_panel_wake(void);
extern "C" void
hakios_fb_panel_wake(void)
{
	if (gFBWakeFastVsync != 0u && !hakios_dada_panel_is_off()) {
		/* v57 (Hazard B): refresh idle-VSync grace anchor on panel wake so power-button wake
		 * after >=2-5s dark starts immediately at full panel Hz (120 Hz), never 60/30 Hz. */
		__atomic_store_n(&gFBLastPresentAbs, mach_absolute_time(), __ATOMIC_RELAXED);
		__atomic_store_n(&gFBVsyncSlowed, 0u, __ATOMIC_RELEASE);
	}
	if (gFBClientsLock == NULL) {
		return;
	}
	IOLockLock(gFBClientsLock);
	for (unsigned i = 0; i < kFBMaxTrackedClients; i++) {
		IOMobileFramebufferUserClient * c = gFBClients[i];
		if (c != NULL) {
			c->wakeVSyncOnPanelOn();
		}
	}
	IOLockUnlock(gFBClientsLock);
}

/*
 * v54: the VSync clock back to the panel rate (a swap came, or a touch). From any context: the work is a
 * thread call, which takes the clients' locks (gFBClientsLock -> client->fLock, as hakios_fb_panel_wake()).
 */
static void
fbVsyncKickFired(thread_call_param_t p0 __unused, thread_call_param_t p1 __unused)
{
	__atomic_store_n(&gFBVsyncSlowed, 0u, __ATOMIC_RELEASE);
	(void) __atomic_add_fetch(&gFBVsyncKicks, 1u, __ATOMIC_RELAXED);
	if (!hakios_dada_panel_is_off()) {
		hakios_fb_panel_wake();
	}
}

static void
fbVsyncKickAsync(void)
{
	thread_call_t call = __atomic_load_n(&gFBKickCall, __ATOMIC_ACQUIRE);

	if (call != NULL) {
		(void) thread_call_enter(call);
	}
}

extern "C" void hakios_fb_touch_kick(void);
extern "C" void
hakios_fb_touch_kick(void)
{
	if (__atomic_load_n(&gFBVsyncSlowed, __ATOMIC_ACQUIRE) != 0u) {
		fbVsyncKickAsync();
	}
}

bool
IOMobileFramebufferUserClient::initWithTask(task_t owningTask, void * securityID, UInt32 type, OSDictionary * properties)
{
	if (!IOUserClient::initWithTask(owningTask, securityID, type, properties)) {
		return false;
	}
	fTask = owningTask;
	if (fb_log_client_open_w29(__atomic_fetch_add(&gFBOpenedCount, 1u, __ATOMIC_RELAXED), gFBTrace)) {
		char procname[32] = "?";
		proc_selfname(procname, sizeof(procname));
		IOLog("MiniIOMobileFramebuffer: opened by %s[%d], type %u\n", procname, proc_selfpid(), (unsigned) type);
	}
	return true;
}

bool
IOMobileFramebufferUserClient::start(IOService * provider)
{
	fOwner = OSDynamicCast(IOMobileFramebuffer, provider);
	if (fOwner == NULL || !IOUserClient::start(provider)) {
		return false;
	}
	fLock = IOLockAlloc();
	fVSyncCall = thread_call_allocate(&IOMobileFramebufferUserClient::vsyncFired, this);
	if (fLock == NULL || fVSyncCall == NULL) return false;
	fbRegisterClient(this);
	return true;
}

IOReturn
IOMobileFramebufferUserClient::clientClose(void)
{
	if (fLock != NULL) {
		IOLockLock(fLock);
		fClosed = true;
		IOLockUnlock(fLock);
	}
	fbUnregisterClient(this);
	if (fVSyncCall != NULL) {
		thread_call_cancel_wait(fVSyncCall);
	}
	if (!isInactive()) {
		terminate();
	}
	return kIOReturnSuccess;
}

void
IOMobileFramebufferUserClient::free(void)
{
	fbUnregisterClient(this);
	if (fVSyncCall != NULL) {
		thread_call_cancel_wait(fVSyncCall);
		thread_call_free(fVSyncCall);
		fVSyncCall = NULL;
	}
	for (unsigned i = 0; i < kFBNotifyTypes; i++) {
		if (fPorts[i] != NULL) {
			releaseNotificationPort(fPorts[i]);
			fPorts[i] = NULL;
		}
	}
	if (fLock != NULL) {
		IOLockFree(fLock);
		fLock = NULL;
	}
	IOUserClient::free();
}

IOReturn
IOMobileFramebufferUserClient::registerNotificationPort(mach_port_t port, UInt32 type, io_user_reference_t refCon)
{
	mach_port_t old;

	if (fb_log_notify_port_w29(gFBTrace)) {
		IOLog("MiniIOMobileFramebuffer: notification port for type %u\n", (unsigned) type);
	}
	if (type >= kFBNotifyTypes) {
		return kIOReturnBadArgument;
	}
	IOLockLock(fLock);
	old = fPorts[type];
	fPorts[type] = port;
	IOLockUnlock(fLock);
	if (old != NULL) {
		releaseNotificationPort(old);
	}
	return kIOReturnSuccess;
}

void
IOMobileFramebufferUserClient::vsyncFired(thread_call_param_t self, thread_call_param_t unused)
{
	((IOMobileFramebufferUserClient *) self)->vsync();
}

static bool
traceTouch(uint64_t now)
{
	if (!gVSyncTrace) {
		return false;
	}
	uint64_t touch = __atomic_load_n(&redwood_touch_activity, __ATOMIC_RELAXED);
	return touch != 0 && now >= touch && micros(now - touch) <= 850000;
}

/* With the lock held. */
void
IOMobileFramebufferUserClient::armVSync(void)
{
	uint64_t period, now = mach_absolute_time();

	/* one refresh after the last; pace down to 0.5 Hz (2000 ms) while OLED is off; instant wake via hakios_fb_panel_wake() */
	bool blanked = __atomic_load_n(&dada_blanked, __ATOMIC_ACQUIRE);
	uint64_t period_ns = fb_vsync_period_ns(blanked, refreshHz());
	bool panelOff = (period_ns == 2000000000ULL);
	uint64_t base_ns = period_ns;
	if (!panelOff && gFBClientsLock != NULL && gFBKickCall != NULL && !hakios_dada_panel_is_off()) {
		/* v54: a static lit picture: 60 Hz after 2 s, fb_vsync_idle_hz after 5 s (ProMotion-like idle cadence) */
		uint64_t sinceP = 0, sinceT = 0;
		uint64_t lastP = __atomic_load_n(&gFBLastPresentAbs, __ATOMIC_RELAXED);
		uint64_t lastT = __atomic_load_n(&redwood_touch_last, __ATOMIC_RELAXED);

		absolutetime_to_nanoseconds(lastP != 0 && now > lastP ? now - lastP : 0, &sinceP);
		absolutetime_to_nanoseconds(lastT != 0 && now > lastT ? now - lastT : 0, &sinceT);
		if (lastP == 0) {
			sinceP = 0;     /* nothing presented yet (boot): stay at the panel rate */
		}
		if (lastT == 0) {
			sinceT = ~0ULL; /* never touched: only the swaps count */
		}
		period_ns = fb_vsync_idle_period_ns(base_ns, sinceP, sinceT, gVsyncIdleHz);
		if (period_ns > base_ns) {
			if (__atomic_exchange_n(&gFBVsyncSlowed, 1u, __ATOMIC_ACQ_REL) == 0u) {
				(void) __atomic_add_fetch(&gFBVsyncSlowArms, 1u, __ATOMIC_RELAXED);
			}
		} else if (__atomic_load_n(&gFBVsyncSlowed, __ATOMIC_RELAXED) != 0u) {
			/* Wave-22: clear stale slowed flag once back at full 120 Hz to avoid redundant touch-kick thread_calls. */
			__atomic_store_n(&gFBVsyncSlowed, 0u, __ATOMIC_RELEASE);
		}
	}
	nanoseconds_to_absolutetime(period_ns, &period);
	fVSyncTime += period;
	if (fVSyncTime <= now || fVSyncTime > now + 2 * period) {
		fVSyncTime = now + period;
	}
	if (fb_vsync_use_critical_leeway(panelOff, period_ns, base_ns)) {
		thread_call_enter_delayed_with_leeway(fVSyncCall, NULL, fVSyncTime, 0,
		    THREAD_CALL_DELAY_SYS_CRITICAL);
	} else {
		uint64_t dark_leeway_ns = fb_vsync_dark_leeway_ns_w14(panelOff, period_ns);
		if (dark_leeway_ns != 0ULL) {
			uint64_t dark_leeway_abs = 0;
			nanoseconds_to_absolutetime(dark_leeway_ns, &dark_leeway_abs);
			thread_call_enter_delayed_with_leeway(fVSyncCall, NULL, fVSyncTime, dark_leeway_abs,
			    THREAD_CALL_DELAY_SYS_BACKGROUND | THREAD_CALL_DELAY_LEEWAY);
		} else {
			thread_call_enter_delayed(fVSyncCall, fVSyncTime);
		}
	}
}

/*
 * One refresh: tell the client, which gets three 64-bit numbers as six 32-bit halves --
 * the time of this refresh, the same again (the time it was presented), and a counter.
 */
void
IOMobileFramebufferUserClient::vsync(void)
{
	OSAsyncReference64 ref;
	io_user_reference_t args[6];
	uint64_t now;
	bool send = false;

	IOLockLock(fLock);
	now = fVSyncTime;
	if (fClosed || fCallbacks[kFBNotifyVSync] == 0 || fPorts[kFBNotifyVSync] == NULL) {
		fVSyncRunning = false;
	} else {
		fVSyncCount++;
		fVSyncLastSent = now;
		setAsyncReference64(ref, fPorts[kFBNotifyVSync], fCallbacks[kFBNotifyVSync], fRefcons[kFBNotifyVSync], fTask);
		args[0] = (uint32_t) now;
		args[1] = now >> 32;
		args[2] = (uint32_t) now;
		args[3] = now >> 32;
		args[4] = (uint32_t) fVSyncCount;
		args[5] = fVSyncCount >> 32;
		send = true;
		armVSync();
	}
	IOLockUnlock(fLock);
	if (send) {
		uint64_t fired = gVSyncTrace ? mach_absolute_time() : 0;
		IOReturn result = sendAsyncResult64WithOptions(ref, kIOReturnSuccess, args, 6, kIOUserNotifyOptionCanDrop);
		if (traceTouch(fired)) {
			uint64_t count = args[4] | args[5] << 32;
			redwood_tl("tl: vsync %llu scheduled %llu send %llu result %#x\n", count,
			    micros(now), micros(fired), result);
		}
	}
}

IOReturn
IOMobileFramebufferUserClient::externalMethod(uint32_t selector, IOExternalMethodArguments * args,
    IOExternalMethodDispatch * dispatch, OSObject * target, void * reference)
{
	const uint64_t * in = args->scalarInput;
	uint64_t * out = args->scalarOutput;
	MiniIOSurface * s;

	if (fb_log_selector_call_w29(selector, selector < 128u ? gFBCalls[selector] : 255u, gFBTrace)) {
		char procname[32] = "?";

		gFBCalls[selector]++;
		proc_selfname(procname, sizeof(procname));
		IOLog("MiniIOMobileFramebuffer: %s[%d] selector %u (scalars %u in [0x%llx 0x%llx 0x%llx 0x%llx], %u out; "
		    "structure %u in, %u out)\n", procname, proc_selfpid(), selector, args->scalarInputCount,
		    args->scalarInputCount > 0 ? in[0] : 0, args->scalarInputCount > 1 ? in[1] : 0,
		    args->scalarInputCount > 2 ? in[2] : 0, args->scalarInputCount > 3 ? in[3] : 0, args->scalarOutputCount,
		    args->structureInputSize, args->structureOutputSize);
	}

	switch (selector) {
	case kFBMethodGetDisplaySize:                   /* out: width, height */
		if (args->scalarOutputCount < 2) {
			return kIOReturnBadArgument;
		}
		out[0] = fOwner->fWidth;
		out[1] = fOwner->fHeight;
		args->scalarOutputCount = 2;
		return kIOReturnSuccess;

	case kFBMethodGetID:
		if (args->scalarOutputCount < 1) {
			return kIOReturnBadArgument;
		}
		out[0] = 1;
		args->scalarOutputCount = 1;
		return kIOReturnSuccess;

	case kFBMethodGetDotPitch:                      /* out: pixels per inch */
		if (args->scalarOutputCount < 1) {
			return kIOReturnBadArgument;
		}
		out[0] = fOwner->fDadaStatusBarLayout ? 460 : kFBDotsPerInch * fOwner->fWidth / kFBDefaultWidth;
		args->scalarOutputCount = 1;
		return kIOReturnSuccess;

	case kFBMethodGetLayerDefaultSurface:           /* in: size wanted (or 0, 0); out: a send right for the surface */
		if (args->scalarOutputCount < 1) {
			return kIOReturnBadArgument;
		}
		s = fOwner->defaultSurface();
		if (s == NULL) {
			return kIOReturnNoMemory;
		}
		out[0] = MiniIOSurfaceMakeSendRight(fTask, s);
		args->scalarOutputCount = 1;
		return out[0] != 0 ? kIOReturnSuccess : kIOReturnNoMemory;

	case kFBMethodSwapBegin:                        /* out: the number of the new swap */
		if (args->scalarOutputCount < 1) {
			return kIOReturnBadArgument;
		}
		claimSwapClient();
		out[0] = OSIncrementAtomic(&fOwner->fSwapID) + 1;
		if (gVSyncTrace || gSwapCpuTrace) {
			uint64_t now = mach_absolute_time();
			bool timed = traceSwapCpu("begin", (uint32_t)out[0], now);
			if (traceTouch(now) || timed) {
				redwood_tl("tl: begin %llu at %llu\n", out[0], micros(now));
			}
		}
		args->scalarOutputCount = 1;
		return kIOReturnSuccess;

	case kFBMethodSwapEnd:
		claimSwapClient();
		if (args->structureInput == NULL || args->structureInputSize < SWAP_SIZE) {
			IOLog("MiniIOMobileFramebuffer: swap request of %u bytes, expected %u\n", args->structureInputSize, SWAP_SIZE);
			return kIOReturnBadArgument;
		}
		if (args->structureInputSize >= SWAP26_SIZE) {
			/*
			 * iOS 26's request (0x588 bytes) is iOS 16.5's with 0x48 bytes more ahead of the swap's own
			 * fields: the ID, the layers' surfaces, source rectangles, flags, destination rectangles and the
			 * masks of the layers set and cleared all sit 0x48 further on (kern_SwapBegin/SwapSetLayer in
			 * IOMobileFramebuffer.framework). Seen from there it is the old one.
			 */
			uint8_t old[SWAP_SIZE];

			memcpy(old, (const uint8_t *) args->structureInput + SWAP26_SHIFT, SWAP_SIZE);
			fOwner->present(old);
			return kIOReturnSuccess;
		}
		fOwner->present((const uint8_t *) args->structureInput);
		return kIOReturnSuccess;

	case kFBMethodSwapWait: {                       /* in: swap_id, flags (bit 31 = non-blocking poll), timeout */
		uint32_t swapID = args->scalarInputCount > 0 ? (uint32_t) in[0] : 0u;
		uint32_t flags = args->scalarInputCount > 1 ? (uint32_t) in[1] : 0u;

		if (gTouchLat) {
			redwood_tl("tl: w %llu %#llx %#llx at %llu\n", args->scalarInputCount > 0 ? in[0] : 0,
			    args->scalarInputCount > 1 ? in[1] : 0, args->scalarInputCount > 2 ? in[2] : 0, micros(mach_absolute_time()));
		}
		return fOwner->swapWait(swapID, flags);
	}
	case kFBMethodSwapSignal:
	case kFBMethodSwapCancel:
		return kIOReturnSuccess;
	case kFBMethodSwapCancelAll:
		fOwner->clearCommittedLayers();
		fOwner->advanceSwapLatchedToCurrent();
		return kIOReturnSuccess;
	case kFBMethodRequestPowerChange:
	case kFBMethodChangeFrameInfo:
		return kIOReturnSuccess;

	case kFBMethodNotifications:                    /* in: callback (0 = off), its argument, type, 0 */
		if (args->scalarInputCount < 3 || in[2] >= kFBNotifyTypes) {
			return kIOReturnBadArgument;
		}
		if (in[2] == kFBNotifyVSync && in[0] != 0) claimSwapClient();
		IOLockLock(fLock);
		fCallbacks[in[2]] = in[0];
		fRefcons[in[2]] = in[1];
		if (in[2] == kFBNotifyVSync && in[0] != 0 && !fVSyncRunning && !fClosed) {
			fVSyncRunning = true;
			armVSync();
		}
		IOLockUnlock(fLock);
		return kIOReturnSuccess;

	case kFBMethodSupportedFrameInfo:               /* in: type; out: how many, and their tags: none */
		if (args->scalarOutputCount >= 1) {
			out[0] = 0;
			args->scalarOutputCount = 1;
		}
		if (args->structureOutput != NULL) {
			bzero(args->structureOutput, args->structureOutputSize);
		}
		return kIOReturnSuccess;

	case kFBMethodGetBlock:                         /* in: which block; out: its bytes */
		if (args->structureOutput == NULL) {
			return kIOReturnBadArgument;
		}
		bzero(args->structureOutput, args->structureOutputSize);
		if (args->scalarInputCount >= 1 && in[0] == 0x40 && args->structureOutputSize >= 12) {
			/* the current mode: its colour and timing identifiers */
			uint32_t ids[2] = { kFBColorID, kFBTimingID };

			memcpy((uint8_t *) args->structureOutput + 4, ids, sizeof(ids));
		}
		return kIOReturnSuccess;

	case kFBMethodGetCurrentAbsoluteTime:
		if (args->scalarOutputCount < 1) {
			return kIOReturnBadArgument;
		}
		out[0] = mach_absolute_time();
		args->scalarOutputCount = 1;
		return kIOReturnSuccess;

	default:
		break;
	}

	(void) __atomic_add_fetch(&gFBUnimplCount, 1u, __ATOMIC_RELAXED);
	if (selector < 128) {
		bool already = (gFBLogged[selector / 64] & (1ULL << (selector % 64))) != 0ULL;
		gFBLogged[selector / 64] |= 1ULL << (selector % 64);
		if (fb_log_unimpl_selector_w29(selector, already, gFBTrace)) {
			IOLog("MiniIOMobileFramebuffer: selector %u not implemented (scalars %u in [0x%llx 0x%llx 0x%llx], %u out; "
			    "structure %u in, %u out)\n", selector, args->scalarInputCount, args->scalarInputCount > 0 ? in[0] : 0,
			    args->scalarInputCount > 1 ? in[1] : 0, args->scalarInputCount > 2 ? in[2] : 0, args->scalarOutputCount,
			    args->structureInputSize, args->structureOutputSize);
		}
	}
	/* a request that only sets something is accepted; one that wants an answer gets zeros */
	if (args->scalarOutputCount != 0) {
		bzero(out, args->scalarOutputCount * sizeof(out[0]));
	}
	if (args->structureOutput != NULL && args->structureOutputSize != 0) {
		bzero(args->structureOutput, args->structureOutputSize);
	}
	return kIOReturnSuccess;
}

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

/*
 * IOMobileFramebuffer.framework counts the displays it should wait for by looking for
 * children of /arm-io in the device tree whose device_type is "display-subsystem".
 */
static void
publishDisplayNode(void)
{
	IORegistryEntry * armio = IORegistryEntry::fromPath("/arm-io", gIODTPlane);
	IORegistryEntry * node;
	OSDictionary * props;
	OSData * data;

	if (armio == NULL) {
		IOLog("MiniIOMobileFramebuffer: no /arm-io in the device tree\n");
		return;
	}
	node = OSTypeAlloc(IORegistryEntry);
	props = OSDictionary::withCapacity(4);
	if (node != NULL && props != NULL) {
		data = OSData::withBytes("display-subsystem", sizeof("display-subsystem"));
		props->setObject("device_type", data);
		OSSafeReleaseNULL(data);
		data = OSData::withBytes("redwood,framebuffer", sizeof("redwood,framebuffer"));
		props->setObject("compatible", data);
		OSSafeReleaseNULL(data);
		data = OSData::withBytes("disp0", sizeof("disp0"));
		props->setObject("name", data);
		OSSafeReleaseNULL(data);
		if (node->init(props)) {
			node->setName("disp0");
			node->attachToParent(armio, gIODTPlane);
		}
	}
	OSSafeReleaseNULL(props);
	OSSafeReleaseNULL(node);
	armio->release();
}

/*
 * The graphics accelerator. There is none, but CoreAnimation waits half a minute for a
 * service of this class to appear before it looks for a GPU at all (once per process). An
 * accelerator without the properties that name its Metal and OpenGL ES drivers is passed
 * over by both, which leaves CoreAnimation with its software renderer, as before.
 *
 * With boot-arg metal=1 a user process may put those two properties here, which is the whole
 * of what keeps Metal from finding our driver; see setProperties below, and docs/metal.md 10.31
 * (10.14 for the measurement that made it a boot-arg).
 */

/* Metal's step 2 reads exactly these two, in this order, off this service (docs/metal.md 1). */
#define kAcceleratorPluginNameKey      "MetalPluginName"
#define kAcceleratorPluginClassNameKey "MetalPluginClassName"

static bool gAcceleratorTakesProperties;        /* boot-arg metal=1 */

class IOAcceleratorES : public IOService
{
	OSDeclareDefaultStructors(IOAcceleratorES);

public:
	virtual IOReturn setProperties(OSObject * properties) APPLE_KEXT_OVERRIDE;
};

OSDefineMetaClassAndStructors(IOAcceleratorES, IOService);

/*
 * Switch Metal's own device discovery on, from user space: IORegistryEntrySetCFProperties() with
 * MetalPluginName and MetalPluginClassName. Metal reads the first (getMetalPluginClassForService,
 * 0x181a39ba4), builds "/System/Library/Extensions/" + it + ".bundle", opens that with NSBundle
 * and takes the class the second names; with the first missing it returns nil before it even
 * reads the second, and that single `cbz` is where the chain breaks on this port today.
 *
 * This method is the only thing that was in the way. IORegistryEntry::setProperties is
 * "return kIOReturnUnsupported" (IORegistryEntry.cpp) and IOService does not override it; the
 * MAC check in front of the call has no policy to ask, because this kernel registers no iokit
 * hook (bsd/kern/kern_minimac.c); and this service carries no property whitelist.
 *
 * Why it is gated on a boot-arg, which is a measured risk and not caution in general
 * (docs/metal.md 10.14): the conditions Metal puts on a device object are asserts, not soft
 * refusals (10.2-10.3). A process that asks Metal and is handed a half-made device does not
 * degrade to another renderer -- it aborts ("Assertion failed: ([self
 * conformsToProtocol:@protocol(MTLDeviceSPI)])", "failed assertion _limits.maxColorAttachments
 * > 0"), and an aborting daemon is restarted by launchd, which is a loop. Published instead at
 * registerService() time, the properties would exist before launchd, backboardd and SpringBoard
 * are born, so each of the three would take the Metal road on its first call, with nobody left
 * to read the log. Behind a boot-arg, a machine that has them is a machine booted on purpose to
 * have them, and the first such boot is meant to be RC=rc.ios, where launchd is never born.
 *
 * An empty string removes a property rather than setting it. That is the way out of the loop
 * above without a reboot: the properties live only in the registry, so processes started after
 * they are gone go back to the software road.
 *
 * Everything else is refused, and refused whole, before anything is set: every process on the
 * machine can reach this method and the only thing it exists for is this one switch.
 */
IOReturn
IOAcceleratorES::setProperties(OSObject * properties)
{
	OSDictionary * dict = OSDynamicCast(OSDictionary, properties);
	OSCollectionIterator * keys;
	OSObject * next;
	char who[32] = "?";

	if (!gAcceleratorTakesProperties) {
		static unsigned said;

		if (said++ < 4) {
			proc_selfname(who, sizeof(who));
			IOLog("IOAcceleratorES: %s asks to set properties on it; boot-arg metal=1 was not given\n", who);
		}
		return kIOReturnUnsupported;
	}
	if (dict == NULL || dict->getCount() == 0) {
		return kIOReturnBadArgument;
	}
	keys = OSCollectionIterator::withCollection(dict);
	if (keys == NULL) {
		return kIOReturnNoMemory;
	}
	proc_selfname(who, sizeof(who));
	while ((next = keys->getNextObject()) != NULL) {
		const OSSymbol * key = OSDynamicCast(OSSymbol, next);

		if (key == NULL || (!key->isEqualTo(kAcceleratorPluginNameKey) &&
		    !key->isEqualTo(kAcceleratorPluginClassNameKey))) {
			IOLog("IOAcceleratorES: refusing what %s sent: only " kAcceleratorPluginNameKey " and "
			    kAcceleratorPluginClassNameKey " are taken here\n", who);
			keys->release();
			return kIOReturnUnsupported;
		}
		if (OSDynamicCast(OSString, dict->getObject(key)) == NULL) {
			IOLog("IOAcceleratorES: refusing \"%s\" from %s: Metal reads it as a CFString\n",
			    key->getCStringNoCopy(), who);
			keys->release();
			return kIOReturnBadArgument;
		}
	}
	keys->reset();
	while ((next = keys->getNextObject()) != NULL) {
		const OSSymbol * key = OSDynamicCast(OSSymbol, next);
		OSString * value = OSDynamicCast(OSString, dict->getObject(key));

		if (value->getLength() == 0) {
			removeProperty(key);
			IOLog("IOAcceleratorES: %s removed by %s\n", key->getCStringNoCopy(), who);
		} else if (setProperty(key, value)) {
			IOLog("IOAcceleratorES: %s = %s, set by %s\n", key->getCStringNoCopy(),
			    value->getCStringNoCopy(), who);
		} else {
			IOLog("IOAcceleratorES: %s could not be set\n", key->getCStringNoCopy());
			keys->release();
			return kIOReturnNoMemory;
		}
	}
	keys->release();
	return kIOReturnSuccess;
}

static void
publishAccelerator(IOService * provider)
{
	IOAcceleratorES * accelerator = OSTypeAlloc(IOAcceleratorES);
	uint32_t metal = 0;

	gAcceleratorTakesProperties = PE_parse_boot_argn("metal", &metal, sizeof(metal)) && metal != 0;
	if (accelerator != NULL && accelerator->init() && accelerator->attach(provider)) {
		accelerator->setName("sgx");
		accelerator->registerService();
		/* the first line to look for in the log of such a boot: the gate is open, nothing is set yet */
		if (gAcceleratorTakesProperties) {
			IOLog("IOAcceleratorES: metal=%u: this service takes " kAcceleratorPluginNameKey
			    " and " kAcceleratorPluginClassNameKey " from user space\n", metal);
		}
	}
	OSSafeReleaseNULL(accelerator);
}

/*
 * A picture from inside the kernel (the GPU driver's first ones): rows of 32-bit pixels, put at
 * the top left corner of the panel as they are and cut to its size.
 */
extern "C" void
MiniIOMobileFramebufferShow(const uint8_t * pixels, uint32_t width, uint32_t height, uint32_t rowBytes)
{
	uint32_t columns = width < vinfo.v_width ? width : (uint32_t) vinfo.v_width;
	uint32_t rows = height < vinfo.v_height ? height : (uint32_t) vinfo.v_height;

	if (vinfo.v_baseaddr == 0 || vinfo.v_depth != 32) {
		return;
	}
	for (uint32_t y = 0; y < rows; y++) {
		memcpy((void *) (vinfo.v_baseaddr + (size_t) y * vinfo.v_rowbytes), pixels + (size_t) y * rowBytes,
		    (size_t) columns * 4);
	}
}

void
MiniIOMobileFramebufferStart(IOService * provider)
{
	if (gFBClientsLock == NULL) {
		gFBClientsLock = IOLockAlloc();
	}
	if (__atomic_load_n(&gFBKickCall, __ATOMIC_ACQUIRE) == NULL) {
		thread_call_t call = thread_call_allocate(&fbVsyncKickFired, NULL);

		__atomic_store_n(&gFBKickCall, call, __ATOMIC_RELEASE);
	}
	IOMobileFramebuffer * fb = OSTypeAlloc(IOMobileFramebuffer);

	if (fb == NULL || !fb->init() || !fb->attach(provider)) {
		OSSafeReleaseNULL(fb);
		return;
	}
	if (fb->start(provider)) {
		publishDisplayNode();
		publishAccelerator(provider);
		dcs_start(provider);
	} else {
		fb->detach(provider);
	}
	fb->release();
}
