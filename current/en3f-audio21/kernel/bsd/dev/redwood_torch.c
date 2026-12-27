#define DADA_TORCH_DEFAULT_MODE 3u
#include <kern/clock.h>
#include <kern/locks.h>
#include <kern/sched_prim.h>
#include <kern/thread.h>
#include <libkern/libkern.h>
#include <mach/mach_time.h>
#include <machine/machine_routines.h>
#include <miscfs/devfs/devfs.h>
#include <pexpert/pexpert.h>
#include <sys/conf.h>
#include <sys/errno.h>
#include <sys/fcntl.h>
#include <sys/hakios_rpmh.h>
#include <sys/param.h>
#include <sys/redwood_audio.h>
#include <sys/uio.h>

#include "hakios_soc.h"

#define ARB_CORE_PHYS           0x0c400000UL
#define ARB_OWNER_PHYS          0x0c42d000UL
#define ARB_OBSERVER_PHYS       0x0c440000UL
#define ARB_WRITE_PHYS          0x0c500000UL
#define ARB_PPID(channel)       (0x2000UL + 4UL * (channel))
#define ARB_OWNER(channel)      (4UL * (channel))
#define ARB_MAX_CHANNELS        1024u
#define FLASH_PPID              0x1eeu
#define ALARM_PPID              0x10au
#define SPMI_STATUS             0x08u
#define SPMI_WRITE_DATA         0x10u
#define SPMI_READ_DATA          0x18u
#define SPMI_DONE               0x01u
#define SPMI_ERROR              0x0eu
#define SPMI_DROPPED            0x08u

#define FLASH_STATUS1           0x06u
#define FLASH_STATUS2           0x07u
#define FLASH_IRQ_STATUS        0x10u
#define FLASH_TIMER(channel)    (0x3eu + (channel))
#define FLASH_CURRENT(channel)  (0x42u + (channel))
#define FLASH_ENABLE            0x46u
#define FLASH_RESOLUTION        0x49u
#define FLASH_STROBE(channel)   (0x4au + (channel))
#define FLASH_ENABLE_CHANNELS   0x4eu
#define DADA_LED_COUNT          2u
#define DADA_LED_MASK           0x03u
#define DADA_CURRENT_UA         100000u
#define DADA_STEP_UA            12500u
#define DADA_TORCH_SECONDS      30u
#define DADA_HOT_DECI_C         450
#define MOBILE_UID             501

#ifndef DADA_TORCH_DEFAULT_MODE
#define DADA_TORCH_DEFAULT_MODE 0u
#endif

extern vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern kern_return_t thread_terminate(thread_t thread);
extern void redwood_spmi_lock(void);
extern void redwood_spmi_unlock(void);
extern void redwood_tl(const char *format, ...) __printflike(1, 2);
extern bool hakios_dada_gauge_temperature(int32_t *deci_c);

struct torch_peripheral {
	uint32_t ppid;
	uint32_t channel;
	bool found;
};

static struct torch_peripheral flash = { .ppid = FLASH_PPID };
static struct torch_peripheral alarm = { .ppid = ALARM_PPID };
static vm_offset_t arb_core, arb_owner, arb_observer, flash_write;
static uint8_t alarm_subtype;
static uint32_t shown;
static uint64_t light_deadline;
static bool owned, timed_out, faulted, leaving;
static LCK_GRP_DECLARE(torch_group, "dada torch");
static LCK_MTX_DECLARE(torch_lock, &torch_group);

static uint32_t
mmio_read(vm_offset_t address)
{
	return *(volatile uint32_t *)address;
}

static void
mmio_write(vm_offset_t address, uint32_t value)
{
	*(volatile uint32_t *)address = value;
	__builtin_arm_dsb(0xf);
}

static uint32_t
channel_ppid(uint32_t channel)
{
	return (mmio_read(arb_core + ARB_PPID(channel)) >> 8) & 0xfffu;
}

static bool
channel_owned(uint32_t channel)
{
	return (mmio_read(arb_owner + ARB_OWNER(channel)) & 7u) == 0;
}

static void
find_channel(struct torch_peripheral *part, uint32_t channels)
{
	for (uint32_t channel = 0; channel < channels; channel++) {
		if (channel_ppid(channel) == part->ppid) {
			part->found = true;
			part->channel = channel;
			if (channel_owned(channel)) {
				return;
			}
		}
	}
}

static bool
spmi_byte(vm_offset_t page, const struct torch_peripheral *part, uint8_t reg,
    uint8_t *value, bool write)
{
	for (unsigned attempt = 0; attempt < 3; attempt++) {
		uint32_t status;
		uint64_t deadline;
		if (!leaving) {
			redwood_spmi_lock();
		}
		if (channel_ppid(part->channel) != part->ppid || (write && !channel_owned(part->channel))) {
			if (!leaving) {
				redwood_spmi_unlock();
			}
			return false;
		}
		if (write) {
			mmio_write(page + SPMI_WRITE_DATA, *value);
		}
		clock_interval_to_deadline(2000u, NSEC_PER_USEC, &deadline);
		mmio_write(page, (write ? 0u : (1u << 27)) | ((uint32_t)reg << 4));
		do {
			status = mmio_read(page + SPMI_STATUS);
		} while (!(status & SPMI_DONE) && mach_absolute_time() < deadline);
		bool ok = (status & (SPMI_DONE | SPMI_ERROR)) == SPMI_DONE;
		if (ok && !write) {
			*value = (uint8_t)mmio_read(page + SPMI_READ_DATA);
		}
		if (!leaving) {
			redwood_spmi_unlock();
		}
		if ((status & SPMI_ERROR) != SPMI_DROPPED) {
			return ok;
		}
	}
	return false;
}

static bool
pmic_read(const struct torch_peripheral *part, uint8_t reg, uint8_t *value)
{
	return part->found && spmi_byte(arb_observer + 0x20UL * part->channel, part, reg, value, false);
}

static bool
flash_field_allowed(uint8_t reg, uint8_t mask, uint8_t value)
{
	if (reg == FLASH_ENABLE) {
		return mask == 0x80u && (value == 0 || value == 0x80u);
	}
	if (reg == FLASH_ENABLE_CHANNELS) {
		return mask == DADA_LED_MASK && (value == 0 || value == DADA_LED_MASK);
	}
	if (reg == FLASH_RESOLUTION) {
		return mask == DADA_LED_MASK && value == 0;
	}
	for (unsigned led = 0; led < DADA_LED_COUNT; led++) {
		if (reg == FLASH_TIMER(led)) {
			return mask == 0x80u && value == 0;
		}
		if (reg == FLASH_CURRENT(led)) {
			return mask == 0x7fu && value < DADA_CURRENT_UA / DADA_STEP_UA;
		}
		if (reg == FLASH_STROBE(led)) {
			return mask == 0x74u && value == 0;
		}
	}
	return false;
}

static bool
update_flash(uint8_t reg, uint8_t mask, uint8_t value)
{
	uint8_t prior, check;
	if (!flash_field_allowed(reg, mask, value) || flash_write == 0 || !pmic_read(&flash, reg, &prior)) {
		return false;
	}
	uint8_t next = (prior & ~mask) | (value & mask);
	return prior == next || (spmi_byte(flash_write, &flash, reg, &next, true) &&
	    pmic_read(&flash, reg, &check) && check == next);
}

static bool
turn_off(void)
{
	if (!owned) {
		return true;
	}
	bool disabled = update_flash(FLASH_ENABLE_CHANNELS, DADA_LED_MASK, 0);
	bool module_off = update_flash(FLASH_ENABLE, 0x80u, 0);
	if (disabled && module_off) {
		owned = false;
		shown = 0;
	}
	return !owned;
}

static bool
power_ok(void)
{
	uint8_t status1, status2, irq, temp;
	return pmic_read(&flash, FLASH_STATUS1, &status1) && status1 == 0 &&
	       pmic_read(&flash, FLASH_STATUS2, &status2) && (status2 & 0x31u) == 0 &&
	       pmic_read(&flash, FLASH_IRQ_STATUS, &irq) && (irq & 1u) == 0 &&
	       pmic_read(&alarm, 0x08u, &temp) &&
	       (alarm_subtype == 0x08u ? temp & 3u : (temp >> 4) & 7u) == 0;
}

static bool
battery_cool(void)
{
	int32_t deci_c;
	struct hakios_battmgr_telem reading;
	hakios_battmgr_telemetry(&reading);
	return reading.raw_batt_deci_c < DADA_HOT_DECI_C &&
	       hakios_dada_gauge_temperature(&deci_c) && deci_c < DADA_HOT_DECI_C;
}

static uint8_t
current_code(uint32_t level)
{
	uint32_t steps = ((DADA_CURRENT_UA / 1000u) * MIN(level, 1000u) + DADA_STEP_UA / 2u) / DADA_STEP_UA;
	return (uint8_t)(MAX(1u, steps) - 1u);
}

static int
set_level(uint32_t level)
{
	if (level == 0) {
		timed_out = false;
		return turn_off() ? 0 : EIO;
	}
	if (level > 1000u) {
		return EINVAL;
	}
	if (timed_out || faulted) {
		return EBUSY;
	}
	if (level == shown) {
		return 0;
	}
	bool starting = !owned;
	if (starting) {
		uint8_t enabled, channels;
		if (!power_ok() || !battery_cool() || !pmic_read(&flash, FLASH_ENABLE, &enabled) ||
		    !pmic_read(&flash, FLASH_ENABLE_CHANNELS, &channels) || (enabled & 0x80u) || (channels & 0x0fu)) {
			return EBUSY;
		}
		for (unsigned led = 0; led < DADA_LED_COUNT; led++) {
			if (!update_flash(FLASH_STROBE(led), 0x74u, 0) || !update_flash(FLASH_TIMER(led), 0x80u, 0)) {
				goto fault;
			}
		}
		if (!update_flash(FLASH_RESOLUTION, DADA_LED_MASK, 0)) {
			goto fault;
		}
	}
	uint8_t code = current_code(level);
	for (unsigned led = 0; led < DADA_LED_COUNT; led++) {
		if (!update_flash(FLASH_CURRENT(led), 0x7fu, code)) {
			goto fault;
		}
	}
	if (starting) {
		owned = true;
		if (!update_flash(FLASH_ENABLE, 0x80u, 0x80u) ||
		    !update_flash(FLASH_ENABLE_CHANNELS, DADA_LED_MASK, DADA_LED_MASK)) {
			goto fault;
		}
		clock_interval_to_deadline(DADA_TORCH_SECONDS, NSEC_PER_SEC, &light_deadline);
	}
	shown = level;
	redwood_tl("torch: dada level=%u current_ua=%u per LED\n", level, (code + 1u) * DADA_STEP_UA);
	return 0;

fault:
	faulted = true;
	(void)turn_off();
	redwood_tl("torch: dada stopped after an SPMI error\n");
	return EIO;
}

static int
torch_open(__unused dev_t dev, __unused int flags, __unused int type, __unused struct proc *proc)
{
	return 0;
}

static int
torch_close(__unused dev_t dev, int flags, __unused int type, __unused struct proc *proc)
{
	int error = 0;
	if (flags & FWRITE) {
		lck_mtx_lock(&torch_lock);
		error = set_level(0);
		lck_mtx_unlock(&torch_lock);
	}
	return error;
}

static int
torch_read(__unused dev_t dev, struct uio *uio, __unused int flags)
{
	lck_mtx_lock(&torch_lock);
	uint32_t level = shown;
	lck_mtx_unlock(&torch_lock);
	return uiomove((caddr_t)&level, (int)MIN(sizeof(level), (size_t)uio_resid(uio)), uio);
}

static int
torch_write(__unused dev_t dev, struct uio *uio, __unused int flags)
{
	if (uio_resid(uio) % sizeof(uint32_t) != 0) {
		return EINVAL;
	}
	while (uio_resid(uio) != 0) {
		uint32_t level = 0;
		int error = uiomove((caddr_t)&level, sizeof(level), uio);
		if (error != 0) {
			return error;
		}
		lck_mtx_lock(&torch_lock);
		error = set_level(level);
		thread_wakeup((event_t)&shown);
		lck_mtx_unlock(&torch_lock);
		if (error != 0) {
			return error;
		}
	}
	return 0;
}

static const struct cdevsw torch_cdevsw = {
	.d_open = torch_open,
	.d_close = torch_close,
	.d_read = torch_read,
	.d_write = torch_write,
	.d_ioctl = eno_ioctl,
	.d_stop = eno_stop,
	.d_reset = eno_reset,
	.d_select = eno_select,
	.d_mmap = eno_mmap,
	.d_strategy = eno_strat,
};

static void
guard_light(void)
{
	uint64_t battery_deadline = 0;
	lck_mtx_lock(&torch_lock);
	for (;;) {
		if (!owned) {
			(void)lck_mtx_sleep(&torch_lock, LCK_SLEEP_DEFAULT, (event_t)&shown, THREAD_UNINT);
			continue;
		}
		uint64_t now = mach_absolute_time();
		bool expired = now >= light_deadline;
		bool battery_ok = now < battery_deadline || battery_cool();
		if (now >= battery_deadline) {
			clock_interval_to_deadline(1u, NSEC_PER_SEC, &battery_deadline);
		}
		if (expired || faulted || !battery_ok || !power_ok()) {
			if (!timed_out) {
				redwood_tl("torch: dada auto off (%s)\n", expired ? "timer" : "power/thermal guard");
			}
			timed_out = true;
			if (turn_off()) {
				continue;
			}
			faulted = true;
		}
		uint64_t next;
		clock_interval_to_deadline(100u, NSEC_PER_MSEC, &next);
		(void)lck_mtx_sleep_deadline(&torch_lock, LCK_SLEEP_DEFAULT, (event_t)&shown, THREAD_UNINT, next);
	}
}

static bool
torch_setup(bool service)
{
	arb_core = ml_io_map(ARB_CORE_PHYS, 0x3000UL);
	arb_owner = ml_io_map(ARB_OWNER_PHYS, 0x4000UL);
	arb_observer = ml_io_map(ARB_OBSERVER_PHYS, 0x8000UL);
	if (arb_core == 0 || arb_owner == 0 || arb_observer == 0 ||
	    (mmio_read(arb_core) & 0xf0000000u) != 0x70000000u) {
		redwood_tl("torch: dada SPMI v7 unavailable\n");
		return false;
	}
	uint32_t channels = mmio_read(arb_core + 4) & 0x7ffu;
	if (channels == 0 || channels > ARB_MAX_CHANNELS) {
		redwood_tl("torch: dada invalid SPMI channel count %u\n", channels);
		return false;
	}
	find_channel(&flash, channels);
	find_channel(&alarm, channels);
	uint8_t type, subtype;
	if (!pmic_read(&flash, 0x04u, &type) || type != 0x18u ||
	    !pmic_read(&flash, 0x05u, &subtype) || subtype != 0x07u ||
	    !pmic_read(&alarm, 0x05u, &alarm_subtype) ||
	    (alarm_subtype != 0x08u && alarm_subtype != 0x09u && alarm_subtype != 0x0au)) {
		redwood_tl("torch: dada could not confirm flash and thermal peripherals\n");
		return false;
	}
	bool can_write = channel_owned(flash.channel);
	redwood_tl("torch: dada probe flash=%u alarm=%u writable=%u mode=%u\n",
	    flash.channel, alarm.channel, (unsigned)can_write, service ? 3u : 1u);
	if (!service || !can_write) {
		return false;
	}
	flash_write = ml_io_map(ARB_WRITE_PHYS + 0x1000UL * flash.channel, 0x1000UL);
	if (flash_write == 0) {
		return false;
	}
	int major = cdevsw_add(-1, &torch_cdevsw);
	if (major < 0 || devfs_make_node(makedev(major, 0), DEVFS_CHAR, MOBILE_UID, GID_WHEEL, 0660, "redwood-torch") == NULL) {
		redwood_tl("torch: dada devfs registration failed\n");
		return false;
	}
	redwood_tl("torch: dada ready mask=%#x limit_ua=%u timeout=%u\n", DADA_LED_MASK, DADA_CURRENT_UA, DADA_TORCH_SECONDS);
	return true;
}

static void
torch_thread(void *parameter, __unused wait_result_t result)
{
	if (torch_setup((uintptr_t)parameter == 3u)) {
		guard_light();
	}
	thread_terminate(current_thread());
}

void
redwood_torch_init(void)
{
	const char *device = hakios_soc_device();
	uint32_t mode;
	thread_t thread;
	if (device == NULL || strcmp(device, "dada") != 0) {
		return;
	}
	if (!PE_parse_boot_argn("torch", &mode, sizeof(mode))) {
		mode = DADA_TORCH_DEFAULT_MODE;
		if (mode != 0u) {
			redwood_tl("torch: dada default mode=%u\n", mode);
		}
	}
	if (mode != 1u && mode != 3u) {
		return;
	}
	if (kernel_thread_start(torch_thread, (void *)(uintptr_t)mode, &thread) == KERN_SUCCESS) {
		thread_deallocate(thread);
	}
}

void
redwood_torch_quiesce(void)
{
	leaving = true;
	if (owned && !turn_off()) {
		redwood_tl("torch: dada failed to confirm LEDs off at shutdown\n");
	}
}
