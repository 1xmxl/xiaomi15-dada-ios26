"""Standalone reboot-to-bootloader / reboot-to-HyperOS patcher for dada (SM8750) XNU.

Adds a root-only sysctl `kern.redwood_reboot` (CTLTYPE_INT | CTLFLAG_RW | CTLFLAG_LOCKED)
inside `bsd/kern/kern_shutdown.c` (composes cleanly after `build_fix6_kernel.patch_kern_shutdown_fix6`):

  0 = no-op (reads return last recorded mode/status code)
  1 = cold reboot to HyperOS via PSCI_SYSTEM_RESET (0x84000009, SMC, zero SPMI writes)
  2 = reboot to Android bootloader (fastboot) via guarded PMK8550 SDAM 0x71:0x48
      (bits <1:7> = 0x02, raw byte (orig & 0x01) | 0x04) + readback check + PSCI_SYSTEM_RESET
  3 = read-only SPMI probe of PMK8550 SDAM 0x71:0x48 (zero writes, never resets)
  4 = reboot to Recovery via guarded PMK8550 SDAM 0x71:0x48
      (bits <1:7> = 0x01, raw byte (orig & 0x01) | 0x02) + readback check + PSCI_SYSTEM_RESET

All hardware addresses are verified directly from dada.dtb and dada's working SPMI v7
drivers (`bsd/dev/redwood_buttons.c`, `v97i-dsu-fixed/dada_torch.c`):
  - /soc/qcom,spmi@c42d000:
      cnfg   = 0x0c42d000 (0x4000)  qcom,ee = 0
      core   = 0x0c400000 (0x3000)  version >= 0x70000000, ppid map at +0x2000 + 4*ch
      chnls  = 0x0c500000 (0x400000) write channel stride 0x1000
      obsrvr = 0x0c440000 (0x80000)  EE0 stride 0x8000, channel stride 0x20
  - /soc/qcom,spmi@c42d000/qcom,pmk8550@0/sdam@7100/restart@48:
      PPID = 0x0071, reg = 0x48, len = 1, bits = <1 7>
  - /soc/reboot_reason: compatible = "qcom,reboot-reason", nvmem-cells = <&restart@48>
  - /soc/psci: compatible = "arm,psci-1.0", method = "smc"
  - Live boot logs confirm: SYSTEM_OFF feat=0 (ok), SYSTEM_RESET feat=0 (ok)

IMPORTANT SAFETY NOTE:
  `restart_reason` enum value `0x02` (Fastboot) / `0x01` (Recovery) matches sibling SM8750
  ports (`nx789j` `qcom-reboot-reason.ko` disassembly and `k90` `loader_spmi_reboot_private.h`),
  but has NOT yet been live-tested on Xiaomi 15 (`dada`) ABL. Always run mode=3 (read-only
  probe) first to verify APID/owner==0/current value before trying mode=2.
  Does NOT modify slide-to-power-off (`RB_HALT`) or any existing `.apfs`/`.xnup`/`.img` file.

Usage:
  python3 patch_reboot_fastboot.py --check
  python3 patch_reboot_fastboot.py --compile-check
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
CACHE = WORKSPACE / "cache/dada-v97i-1ec670d8.PYZjtkI1"
XNU = CACHE / "xnu-dada-v97i"
KERN_SHUTDOWN = XNU / "bsd/kern/kern_shutdown.c"
KERN_SHUTDOWN_JSON = (
    XNU
    / "BUILD/obj/DEVELOPMENT_ARM64_BCM2837/bsd/DEVELOPMENT/kern_shutdown.o.json"
)

REBOOT_SYSCTL_INCLUDE = "#include <sys/kauth.h>\n#include <sys/sysctl.h>\n"

REBOOT_SYSCTL_CODE = r"""
/*
 * hakios (dada SM8750): root-only software reboot control (`sysctl kern.redwood_reboot=<mode>`).
 *   0 = no-op (reads return last status/mode)
 *   1 = cold reboot to HyperOS (PSCI_SYSTEM_RESET 0x84000009, zero SPMI writes)
 *   2 = reboot to Android bootloader (SDAM 0x71:0x48 bits<1:7>=0x02 + readback + PSCI_SYSTEM_RESET)
 *   3 = read-only probe of SDAM 0x71:0x48 (zero writes, never resets)
 *   4 = reboot to Recovery (SDAM 0x71:0x48 bits<1:7>=0x01 + readback + PSCI_SYSTEM_RESET)
 *
 * Verified against dada.dtb + redwood_buttons.c:
 *   SPMI v7: core=0x0c400000, cnfg=0x0c42d000, obsrvr=0x0c440000, chnls=0x0c500000, EE=0
 *   PMK8550 sdam@7100/restart@48: PPID=0x0071, reg=0x48, bits=<1 7>
 */
#define HK_SPMI_CORE_PHYS      0x0c400000UL
#define HK_SPMI_CORE_SIZE      0x3000UL
#define HK_SPMI_CNFG_PHYS      0x0c42d000UL
#define HK_SPMI_CNFG_SIZE      0x4000UL
#define HK_SPMI_OBS_PHYS       0x0c440000UL
#define HK_SPMI_OBS_SIZE       0x8000UL
#define HK_SPMI_CHNLS_PHYS     0x0c500000UL
#define HK_SPMI_ARB_V7         0x70000000u
#define HK_SPMI_ARB_V8         0x80000000u
#define HK_SPMI_MAX_CH         1024u
#define HK_SPMI_CMD_READ       (1u << 27)
#define HK_SPMI_STATUS_DONE    0x01u
#define HK_SPMI_STATUS_ERR     0x0eu
#define HK_SDAM71_PPID         0x0071u
#define HK_SDAM71_RESTART_REG  0x48u
#define HK_REBOOT_REASON_REC   0x01u   /* bits<1:7> = 1 -> raw | 0x02 */
#define HK_REBOOT_REASON_FB    0x02u   /* bits<1:7> = 2 -> raw | 0x04 */
#define HK_SPMI_TIMEOUT_US     2000u

extern vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern void redwood_spmi_lock(void);
extern void redwood_spmi_unlock(void);
extern int64_t psci_smp_system_reset(void);
extern void psci_smp_power_off_or_reset(boolean_t reboot);
extern void redwood_adreno_stop(void);
extern void loader_log_line(const char *line);

static int hakios_reboot_last_status;

static inline uint32_t
hk_r32(vm_offset_t a)
{
	return *(volatile uint32_t *)a;
}

static inline void
hk_w32(vm_offset_t a, uint32_t v)
{
	*(volatile uint32_t *)a = v;
	__builtin_arm_dsb(0xf);
}

static int
hk_spmi_sdam_find(vm_offset_t core, vm_offset_t cnfg, uint32_t *ver_out, uint32_t *ch_out, uint32_t *owner_out)
{
	uint32_t ver = hk_r32(core + 0x000u);
	uint32_t nch = hk_r32(core + 0x004u) & 0x7ffu;
	uint32_t best_ch = 0, best_owner = 0xffu;
	bool found = false;

	if (ver_out != NULL) {
		*ver_out = ver;
	}
	if (ver < HK_SPMI_ARB_V7 || ver >= HK_SPMI_ARB_V8) {
		return ENXIO;
	}
	if (nch == 0u || nch > HK_SPMI_MAX_CH) {
		nch = HK_SPMI_MAX_CH;
	}
	for (uint32_t ch = 0; ch < nch; ch++) {
		uint32_t map = hk_r32(core + 0x2000UL + 4UL * ch);
		if (map != 0u && ((map >> 8) & 0xfffu) == HK_SDAM71_PPID) {
			uint32_t owner = hk_r32(cnfg + 4UL * ch) & 7u;
			if (!found || (owner == 0u && best_owner != 0u)) {
				best_ch = ch;
				best_owner = owner;
				found = true;
			}
			if (owner == 0u) {
				break;
			}
		}
	}
	if (!found) {
		return ENOENT;
	}
	if (ch_out != NULL) {
		*ch_out = best_ch;
	}
	if (owner_out != NULL) {
		*owner_out = best_owner;
	}
	return 0;
}

static int
hk_spmi_obs_read1(vm_offset_t obs, uint32_t ch, uint8_t reg, uint8_t *val_out)
{
	vm_offset_t base = obs + 0x20UL * ch;
	uint64_t start, timeout, now;
	uint32_t st = 0, data = 0;

	nanoseconds_to_absolutetime((uint64_t)HK_SPMI_TIMEOUT_US * NSEC_PER_USEC, &timeout);
	redwood_spmi_lock();
	start = mach_absolute_time();
	hk_w32(base + 0x00UL, HK_SPMI_CMD_READ | ((uint32_t)reg << 4));
	do {
		st = hk_r32(base + 0x08UL);
		now = mach_absolute_time();
	} while (!(st & HK_SPMI_STATUS_DONE) && (now - start) < timeout);
	data = hk_r32(base + 0x18UL);
	redwood_spmi_unlock();

	if (!(st & HK_SPMI_STATUS_DONE) || (st & HK_SPMI_STATUS_ERR)) {
		return EIO;
	}
	*val_out = (uint8_t)(data & 0xffu);
	return 0;
}

static int
hk_spmi_ch_write1(vm_offset_t ch_base, uint8_t reg, uint8_t val)
{
	uint64_t start, timeout, now;
	uint32_t st = 0;

	nanoseconds_to_absolutetime((uint64_t)HK_SPMI_TIMEOUT_US * NSEC_PER_USEC, &timeout);
	redwood_spmi_lock();
	start = mach_absolute_time();
	hk_w32(ch_base + 0x10UL, (uint32_t)val);
	hk_w32(ch_base + 0x00UL, ((uint32_t)reg << 4));
	do {
		st = hk_r32(ch_base + 0x08UL);
		now = mach_absolute_time();
	} while (!(st & HK_SPMI_STATUS_DONE) && (now - start) < timeout);
	redwood_spmi_unlock();

	if (!(st & HK_SPMI_STATUS_DONE) || (st & HK_SPMI_STATUS_ERR)) {
		return EIO;
	}
	return 0;
}

static int
hk_sdam71_access(uint8_t reason, bool do_write)
{
	static vm_offset_t s_core, s_cnfg, s_obs;
	uint32_t ver = 0, ch = 0, owner = 0xffu;
	uint8_t orig = 0, target = 0, readback = 0;
	char line[160];
	int err;

	if (s_core == 0) {
		s_core = ml_io_map(HK_SPMI_CORE_PHYS, HK_SPMI_CORE_SIZE);
		s_cnfg = ml_io_map(HK_SPMI_CNFG_PHYS, HK_SPMI_CNFG_SIZE);
		s_obs = ml_io_map(HK_SPMI_OBS_PHYS, HK_SPMI_OBS_SIZE);
	}
	if (s_core == 0 || s_cnfg == 0 || s_obs == 0) {
		loader_log_line("hakios: reboot-sdam: ml_io_map failed\n");
		return ENOMEM;
	}
	err = hk_spmi_sdam_find(s_core, s_cnfg, &ver, &ch, &owner);
	if (err != 0) {
		snprintf(line, sizeof(line), "hakios: reboot-sdam: find err=%d ver=%#x\n", err, ver);
		loader_log_line(line);
		return err;
	}
	err = hk_spmi_obs_read1(s_obs, ch, HK_SDAM71_RESTART_REG, &orig);
	if (err != 0) {
		snprintf(line, sizeof(line), "hakios: reboot-sdam: read err=%d ver=%#x ch=%u owner=%u\n", err, ver, ch, owner);
		loader_log_line(line);
		return err;
	}
	if (!do_write) {
		snprintf(line, sizeof(line), "hakios: reboot-probe: ver=%#x ch=%u owner=%u sdam71[0x48]=%#04x (RO)\n",
		    ver, ch, owner, orig);
		loader_log_line(line);
		return 0;
	}
	if (owner != 0u) {
		snprintf(line, sizeof(line), "hakios: reboot-sdam: abort write, owner=%u (need EE 0) ch=%u val=%#04x\n",
		    owner, ch, orig);
		loader_log_line(line);
		return EACCES;
	}
	vm_offset_t ch_base = ml_io_map(HK_SPMI_CHNLS_PHYS + 0x1000UL * ch, 0x1000UL);
	if (ch_base == 0) {
		loader_log_line("hakios: reboot-sdam: write channel map failed\n");
		return ENOMEM;
	}
	target = (uint8_t)((orig & 0x01u) | ((reason & 0x7fu) << 1));
	err = hk_spmi_ch_write1(ch_base, HK_SDAM71_RESTART_REG, target);
	if (err != 0) {
		snprintf(line, sizeof(line), "hakios: reboot-sdam: write err=%d ch=%u target=%#04x\n", err, ch, target);
		loader_log_line(line);
		return err;
	}
	err = hk_spmi_obs_read1(s_obs, ch, HK_SDAM71_RESTART_REG, &readback);
	snprintf(line, sizeof(line), "hakios: reboot-sdam: ch=%u reason=%#04x %#04x->%#04x rb=%#04x err=%d\n",
	    ch, reason, orig, target, readback, err);
	loader_log_line(line);
	if (err != 0 || readback != target) {
		return EIO;
	}
	return 0;
}

int hakios_redwood_reboot_exec(int val);
int
hakios_redwood_reboot_exec(int val)
{
	int err;

	if (val == 0) {
		hakios_reboot_last_status = 0;
		return 0;
	}
	if (val == 3) {
		/* Read-only probe: zero PMIC writes, never resets. */
		err = hk_sdam71_access(0u, false);
		hakios_reboot_last_status = err == 0 ? 3 : -err;
		return err;
	}
	if (val == 2 || val == 4) {
		uint8_t reason = (val == 2) ? HK_REBOOT_REASON_FB : HK_REBOOT_REASON_REC;
		err = hk_sdam71_access(reason, true);
		if (err != 0) {
			hakios_reboot_last_status = -err;
			return err;
		}
	} else if (val != 1) {
		return EINVAL;
	}

	{
		char msg[96];
		snprintf(msg, sizeof(msg), "hakios: kern.redwood_reboot=%d -> PSCI_SYSTEM_RESET\n", val);
		loader_log_line(msg);
	}
	hakios_reboot_last_status = val;
	redwood_adreno_stop();
	psci_smp_power_off_or_reset(TRUE);
	/* Only reached if PSCI_SYSTEM_RESET returned; do not hang silently. */
	hakios_reboot_last_status = -EIO;
	return EIO;
}

static int
sysctl_kern_redwood_reboot(__unused struct sysctl_oid *oidp, __unused void *arg1, __unused int arg2,
    struct sysctl_req *req)
{
	int val = hakios_reboot_last_status;
	int err;

	err = sysctl_io_number(req, val, sizeof(val), &val, NULL);
	if (err != 0 || req->newptr == USER_ADDR_NULL) {
		return err;
	}
	if ((err = suser(kauth_cred_get(), NULL)) != 0) {
		return err;
	}
	return hakios_redwood_reboot_exec(val);
}

SYSCTL_PROC(_kern, OID_AUTO, redwood_reboot, CTLTYPE_INT | CTLFLAG_RW | CTLFLAG_LOCKED, NULL, 0,
    sysctl_kern_redwood_reboot, "I",
    "dada reboot: 1=HyperOS, 2=fastboot(SDAM71:48), 3=RO probe, 4=recovery");
"""


def _replace_once(src: str, old: str, new: str) -> str:
    cnt = src.count(old)
    if cnt != 1:
        raise ValueError(f"Expected 1 occurrence of {old!r}, found {cnt}")
    return src.replace(old, new, 1)


def patch_kern_shutdown_reboot(src: str) -> str:
    """Apply kern.redwood_reboot sysctl onto kern_shutdown.c (post-fix6)."""
    if "sysctl_kern_redwood_reboot" in src:
        raise ValueError("patch_kern_shutdown_reboot already applied")
    if "#include <sys/sysctl.h>" not in src:
        src = _replace_once(
            src,
            "#include <sys/sysproto.h>",
            "#include <sys/sysproto.h>\n" + REBOOT_SYSCTL_INCLUDE.rstrip("\n"),
        )
    return src + REBOOT_SYSCTL_CODE


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Verify anchors on fix6-patched kern_shutdown.c")
    ap.add_argument("--compile-check", action="store_true", help="Also compile-check via XNU arm64e clang flags")
    args = ap.parse_args()

    if not args.check and not args.compile_check:
        ap.print_help()
        return 0

    sys.path.insert(0, str(HERE))
    import build_fix6_kernel as f6  # noqa: E402

    raw = KERN_SHUTDOWN.read_text(encoding="utf-8")
    fix6_src = f6.patch_kern_shutdown_fix6(raw)
    patched = patch_kern_shutdown_reboot(fix6_src)

    required_markers = (
        "HK_SPMI_CORE_PHYS      0x0c400000UL",
        "HK_SPMI_CNFG_PHYS      0x0c42d000UL",
        "HK_SPMI_OBS_PHYS       0x0c440000UL",
        "HK_SPMI_CHNLS_PHYS     0x0c500000UL",
        "HK_SDAM71_PPID         0x0071u",
        "HK_SDAM71_RESTART_REG  0x48u",
        "sysctl_kern_redwood_reboot",
        "SYSCTL_PROC(_kern, OID_AUTO, redwood_reboot",
        "readonly-ramdisk fast path -> force_reboot",
    )
    for m in required_markers:
        if m not in patched:
            raise ValueError(f"Missing required marker: {m!r}")

    print(f"ANCHOR CHECK OK: {len(raw)} -> {len(patched)} bytes (all {len(required_markers)} markers present)")

    if args.compile_check:
        rec = json.loads(KERN_SHUTDOWN_JSON.read_text().strip().removesuffix(","))
        with TemporaryDirectory(prefix="dada-reboot-cc-") as td:
            src_tmp = Path(td) / "kern_shutdown.c"
            obj_tmp = Path(td) / "kern_shutdown.o"
            src_tmp.write_text(patched, encoding="utf-8")
            cmd = list(rec["arguments"])
            cmd[cmd.index(rec["file"])] = str(src_tmp)
            cmd[cmd.index("-o") + 1] = str(obj_tmp)
            if "-fno-ptrauth-function-pointer-type-discrimination" not in cmd:
                cmd.append("-fno-ptrauth-function-pointer-type-discrimination")
            res = subprocess.run(cmd, cwd=rec["directory"], capture_output=True, text=True)
            if res.returncode != 0:
                print(res.stdout)
                print(res.stderr, file=sys.stderr)
                return res.returncode
            print(f"COMPILE CHECK OK: {obj_tmp.stat().st_size} bytes (0 errors)")
            if res.stderr.strip():
                print("Warnings:\n" + res.stderr.strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
