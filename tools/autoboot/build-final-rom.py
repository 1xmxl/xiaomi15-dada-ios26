"""Build the final Xiaomi 15 ROM boot payload (DADABOOT) and B-slot XNULoader."""

from hashlib import sha256
from pathlib import Path
from runpy import run_path
from struct import pack, unpack_from
from subprocess import run
from tempfile import TemporaryDirectory
from types import FunctionType
from zlib import crc32


OUTPUT = Path(__file__).resolve().parent
WORK = OUTPUT.parent
PROJECT = Path("G:/15系统/ios26-dada")
FIRMWARE = PROJECT / "firmware/dada-daily-reference/wifi"
KERNEL = WORK / "github-driver-review/dada-merged-github-ports-kernel"
BLOCK = 4096
FIRST_LBA = 5_061_120
LOG_LBA = 5_060_608
READ_LIMIT = 128 * 1024**2

PROD_CMDLINE = " ".join([
    "cpus=8",
    "hv_wdt_pet=1",
    "rd=md0",
    "ufs=2",
    "ufs_native=1",
    "ufs_native_only=1",
    "ufs_write=1",
    "var_store=1",
    "dada_system=darwin",
    "fbwidth=1206",
    "fbheight=0",
    "dadatouch=1",
    "touch_poll_us=2000",
    "touch_spi_hz=12000000",
    "dadabuttons=1",
    "epoch=1796309165",
    "dadagpu=6",
    "dadagpu_keep=1",
    "dadagpu_mhz=0",
    "dadagpu_bin=0xe8",
    "metal=1",
    "caenv=CA_DISABLE_FILTER_MERGING=1",
    "caenv=CA_DISABLE_TILE_SHADERS=1",
    "caenv=CA_DISABLE_INLINE_SDFS=1",
    "fb_hz=120",
    "dadascan=1",
    "dadascan_zc=1",
    "fb_scanout_parallel=1",
    "fb_threads=4",
    "dadagpu_ring_range=1",
    "dadagpu_stamp_range=1",
    "dadagpu_pte_range=1",
    "dadagpu_pte_leaf_cache=1",
    "dada_rpmh=1",
    "dadacpu=3",
    "dadacpu_khz=3072000",
    "dadaddr=4096",
    "dadaddr_idle=1536",
    "psci_idle=1",
    "dadatherm=1",
    "dadahot=900",
    "dadacool=850",
    "dadatoohot=950",
    "dadaboost=2000",
    "adsp=1",
    "dadaadsp=1",
    "dadagauge=1",
    "dadaamp=1",
    "dadaaudio=2",
    "dadamic=3",
    "dadawifi=4",
    "dadawifi_swctrl=1",
    "dadawifi_antshare=1",
    "dadawifi_credits=1",
    "exec_deny=PerfPowerServices,nearbyd,spaceattributiond,gpsd,AssetCacheLocatorService",
])


def build_loader_source(base_builder, wifi_builder, *, autoboot=False):
    usb_cmdline = " ".join(f for f in PROD_CMDLINE.split() if f != "ufs_native_only=1")
    profiles = {
        "prod-timed": PROD_CMDLINE + " loader_return_after=65",
        "prod-usb": usb_cmdline + " bootcpu=2 loader_return_after=65",
    }
    assert all(len(v) + 91 < 1024 for v in profiles.values())
    source = wifi_builder["loader_source"](base_builder, FIRST_LBA, LOG_LBA, READ_LIMIT, profiles)

    # Disable the 90-second test dead-man watchdog so interactive daily iOS runs indefinitely without resetting.
    wdt_old = "static int getenv_wdt_off = 0;"
    wdt_new = "static int getenv_wdt_off = 1;"
    assert source.count(wdt_old) == 1
    source = source.replace(wdt_old, wdt_new, 1)

    # Add safe oem write-rom helper: validates DADABOOT header + CRC-32, writes to darwin LBA 5061120,
    # flushes, and reads back to verify CRC-32.
    write_helper = f'''
static uint64_t last_payload_download;

static int
write_dada_disk_payload(void)
{{
    efi_block_io *bio = partition_named("darwin");
    const uint64_t first = {FIRST_LBA};
    uint8_t *src = (uint8_t *)(uintptr_t)PAYLOAD_BASE;
    if (!bio || bio->media->block_size != 4096 || bio->media->last_block != 5242879 ||
        bio->media->read_only || last_payload_download < 8192 || (last_payload_download & 4095u) != 0) {{
        print("write-rom: invalid darwin media or download size %d\\n", last_payload_download);
        return 0;
    }}
    if (memcmp(src, "DADABOOT", 8) != 0) {{
        print("write-rom: missing DADABOOT magic\\n");
        return 0;
    }}
    uint32_t size = *(uint32_t *)(src + 8);
    uint32_t crc = *(uint32_t *)(src + 12);
    uint64_t aligned = (size + 4095u) & ~4095u;
    if (size < 4096 || size > 0x{READ_LIMIT:08x}u || aligned + 4096u != last_payload_download) {{
        print("write-rom: size mismatch (%d vs %d)\\n", (uint64_t)size, last_payload_download);
        return 0;
    }}
    if (first + (last_payload_download / 4096u) > 5242880ULL) {{
        print("write-rom: exceeds darwin partition bounds\\n");
        return 0;
    }}
    if (ufs_crc32(src + 4096, size) != crc || *(uint32_t *)(src + 4096) != PAYLOAD_MAGIC ||
        *(uint32_t *)(src + 4100) != size - 8) {{
        print("write-rom: staged payload CRC or magic mismatch\\n");
        return 0;
    }}
    for (uint64_t offset = 0; offset < last_payload_download;) {{
        uint64_t count = last_payload_download - offset;
        if (count > BLOCK_BUFFER_SIZE) {{
            count = BLOCK_BUFFER_SIZE;
        }}
        memcpy(block_buffer, src + offset, count);
        if (EFI_ERROR(bio->write_blocks(bio, bio->media->media_id, first + offset / 4096u, count, block_buffer))) {{
            print("write-rom: write_blocks failed at %d\\n", offset);
            return 0;
        }}
        offset += count;
        if (wdt_armed) {{
            wdt_pet();
        }}
    }}
    bio->flush_blocks(bio);
    if (!read_dada_disk_payload()) {{
        print("write-rom: read-back verification failed\\n");
        return 0;
    }}
    print("write-rom: wrote and verified %d bytes at darwin LBA %d\\n", last_payload_download, first);
    return 1;
}}

'''
    anchor = "static int\nparse_payload("
    assert source.count(anchor) == 1
    source = source.replace(anchor, write_helper + anchor, 1)

    dl_anchor = "\t\t\tif (got == total) {\n\t\t\t\tif (to_ramdisk == 1) {"
    dl_replace = "\t\t\tif (got == total) {\n\t\t\t\tif (!to_ramdisk) {\n\t\t\t\t\tlast_payload_download = total;\n\t\t\t\t}\n\t\t\t\tif (to_ramdisk == 1) {"
    assert source.count(dl_anchor) == 1
    source = source.replace(dl_anchor, dl_replace, 1)

    cmd_anchor = '\t\t} else if (str_eq(cmd, "oem run-disk") || starts_with(cmd, "oem run-disk ")) {'
    cmd_add = '''\t\t} else if (str_eq(cmd, "oem bootloader") || str_eq(cmd, "reboot-bootloader")) {
\t\t\tstatic const uint16_t bl[] = u"bootloader";
\t\t\tfb_reply("OKAY", "");
\t\t\tBS->stall(200000);
\t\t\tST->rt->reset_system(3 /* EfiResetPlatformSpecific */, 0, sizeof(bl), (void *)bl);
\t\t} else if (starts_with(cmd, "oem dpuscreen")) {
\t\t\tuint64_t pa = (cmd[13] == ' ' && cmd[14] == '1') ? 0xFE200000ULL : 0xFD500000ULL;
\t\t\tstaged_data = (const char *)(uintptr_t)pa;
\t\t\tstaged_len = 4864ULL * 2670ULL;
\t\t\tfor (uint64_t at = pa; at < pa + staged_len; at += 64) {
\t\t\t\t__asm__ volatile ("dc civac, %0" : : "r" (at) : "memory");
\t\t\t}
\t\t\t__asm__ volatile ("dsb sy" : : : "memory");
\t\t\tfb_reply("OKAY", "");
\t\t} else if (str_eq(cmd, "oem write-rom") && !busy) {
\t\t\tif (write_dada_disk_payload()) {
\t\t\t\tfb_reply("OKAY", "");
\t\t\t} else {
\t\t\t\tfb_reply("FAIL", "write-rom failed (see oem log)");
\t\t\t}
'''
    assert source.count(cmd_anchor) == 1
    source = source.replace(cmd_anchor, cmd_add + cmd_anchor, 1)

    if autoboot:
        ab_helper = '''
static void
autoboot_rom_if_unplugged(void)
{
    uint64_t freq = READ_SYSREG(CNTFRQ_EL0);
    uint64_t deadline = READ_SYSREG(CNTPCT_EL0) + freq * 3ULL;
    print("autoboot: waiting 3 s for USB host (plug PC to stay in fastboot)...\\n");
    while (READ_SYSREG(CNTPCT_EL0) < deadline) {
        uint32_t msg = UsbDeviceEventNoEvent;
        uint64_t sz = 0;
        usb_device_event_data ev;
        if (USB != NULL) {
            USB->handle_event(&msg, &sz, &ev);
            if (msg == UsbDeviceEventDeviceStateChange) {
                usb_connected = (ev.device_state == UsbDeviceStateConnected);
                usb_rx_queued = 0;
            }
        }
        if (usb_connected) {
            print("autoboot: USB host attached, staying in fastboot rescue loop\\n");
            return;
        }
        if (wdt_armed) {
            wdt_pet();
        }
        BS->stall(5000);
    }
    print("autoboot: no USB host after 3 s; loading darwin ROM payload\\n");
    log_len = 0;
    if (!read_dada_disk_payload()) {
        disk_boot_note("Autoboot payload rejected");
        return;
    }
    disk_boot_note("Autoboot payload verified");
    set_result("running", 0, 0);
    report_disk_boot = 1;
    int started = run_kernel(0, 0);
    report_disk_boot = 0;
    disk_profile_override = NULL;
    if (!started) {
        disk_boot_note("Autoboot XNU not started");
        set_result("not-started", 0, 0);
        compose_logs(NULL, 0);
    } else {
        save_wifi_test_log();
        disk_boot_note("Autoboot XNU returned to loader");
    }
}

'''
        loop_anchor = "static void\nusb_command_loop(void)"
        assert source.count(loop_anchor) == 1
        source = source.replace(loop_anchor, ab_helper + loop_anchor, 1)

        call_anchor = "\tif (have_payload && pi.usb_mode && usb_start()) {\n\t\tflush_log();\n\t\tusb_command_loop();\n\t}"
        call_new = "\tif (have_payload && pi.usb_mode && usb_start()) {\n\t\tflush_log();\n\t\tautoboot_rom_if_unplugged();\n\t\tusb_command_loop();\n\t}"
        assert source.count(call_anchor) == 1
        source = source.replace(call_anchor, call_new, 1)

    return source


def main():
    assert KERNEL.is_file(), f"Missing {KERNEL}"
    assert len(PROD_CMDLINE) + 91 < 1024, f"PROD_CMDLINE too long: {len(PROD_CMDLINE)}"
    base_builder = run_path(str(OUTPUT / "build-manual-disk-candidate.py"))
    wifi_builder = run_path(str(OUTPUT / "build-ios26-wifi.py"))

    # Use the clean daily-use ramdisk with ad-hoc signed var_store v4 targeting /dev/rufs_var.
    ramdisk_src = WORK / "dada-gpt-daily-varstore-ramdisk.apfs"
    assert ramdisk_src.is_file(), f"Missing {ramdisk_src}"
    ramdisk_bytes = ramdisk_src.read_bytes()

    usb_live_cmdline = " ".join(
        [f for f in PROD_CMDLINE.split() if f != "ufs_native_only=1"] + ["bootcpu=2"]
    )
    assert len(usb_live_cmdline) + 91 < 1024, f"usb_live_cmdline too long: {len(usb_live_cmdline)}"

    with TemporaryDirectory(dir=OUTPUT, prefix="final-rom-") as tmp:
        stage = Path(tmp)
        ramdisk_path = stage / "ramdisk.apfs"
        ramdisk_path.write_bytes(ramdisk_bytes)
        payload_path = stage / "final-rom-payload.bin"
        run([
            "python", str(base_builder["SOURCE"] / "mkpayload.py"),
            "-o", str(payload_path),
            f"kernel={KERNEL}",
            f"ramdisk={ramdisk_path}",
            "--cmdline", PROD_CMDLINE,
        ], check=True)
        data = payload_path.read_bytes()
        (OUTPUT / "ios26-dada-final-daily-live.bin").write_bytes(data)
        assert 4096 <= len(data) <= READ_LIMIT
        envelope = pack("<8sII", b"DADABOOT", len(data), crc32(data)).ljust(BLOCK, b"\0")
        envelope += data + bytes(-len(data) % BLOCK)
        assert FIRST_LBA * BLOCK + len(envelope) <= 20 * 1024**3

        # Build 7-core USB live debug payload (no ufs_native_only=1, with bootcpu=2).
        usb_live_path = OUTPUT / "dec07-v8-offline-live.bin"
        run([
            "python", str(base_builder["SOURCE"] / "mkpayload.py"),
            "-o", str(usb_live_path),
            f"kernel={KERNEL}",
            f"ramdisk={ramdisk_path}",
            "--cmdline", usb_live_cmdline,
        ], check=True)

        # Clean-/var variant (var_store=0) for fresh LaunchServices/Home Screen app registration verification.
        cleanvar_cmdline = usb_live_cmdline.replace("var_store=1", "var_store=0")
        cleanvar_path = OUTPUT / "dec07-v8-cleanvar-live.bin"
        run([
            "python", str(base_builder["SOURCE"] / "mkpayload.py"),
            "-o", str(cleanvar_path),
            f"kernel={KERNEL}",
            f"ramdisk={ramdisk_path}",
            "--cmdline", cleanvar_cmdline,
        ], check=True)

        # Build upgraded boot_b loaders: manual USB fastboot and standalone 3s no-USB autoboot.
        build_fn = base_builder["build_loader"]
        scope_manual = build_fn.__globals__ | {
            "OUTPUT": stage / "manual",
            "loader_source": lambda: build_loader_source(base_builder, wifi_builder, autoboot=False),
        }
        (stage / "manual").mkdir()
        boot_manual = FunctionType(build_fn.__code__, scope_manual)()
        assert boot_manual[:8] == b"ANDROID!" and unpack_from("<I", boot_manual, 40)[0] == 4

        scope_auto = build_fn.__globals__ | {
            "OUTPUT": stage / "autoboot",
            "loader_source": lambda: build_loader_source(base_builder, wifi_builder, autoboot=True),
        }
        (stage / "autoboot").mkdir()
        boot_auto = FunctionType(build_fn.__code__, scope_auto)()
        assert boot_auto[:8] == b"ANDROID!" and unpack_from("<I", boot_auto, 40)[0] == 4

    rom_out = OUTPUT / "ios26-dada-final-darwin-rom.img"
    boot_out = OUTPUT / "ios26-dada-final-boot-b.img"
    boot_auto_out = OUTPUT / "ios26-dada-final-boot-b-autoboot.img"
    rom_out.write_bytes(envelope)
    boot_out.write_bytes(boot_manual)
    boot_auto_out.write_bytes(boot_auto)
    live_bytes = (OUTPUT / "dec07-v8-offline-live.bin").read_bytes()
    clean_bytes = (OUTPUT / "dec07-v8-cleanvar-live.bin").read_bytes()
    print(f"{rom_out.name}: {len(envelope)} bytes SHA-256 {sha256(envelope).hexdigest()}")
    print(f"{boot_out.name}: {len(boot_manual)} bytes SHA-256 {sha256(boot_manual).hexdigest()}")
    print(f"{boot_auto_out.name}: {len(boot_auto)} bytes SHA-256 {sha256(boot_auto).hexdigest()}")
    print(f"dec07-v8-offline-live.bin: {len(live_bytes)} bytes SHA-256 {sha256(live_bytes).hexdigest()}")
    print(f"dec07-v8-cleanvar-live.bin: {len(clean_bytes)} bytes SHA-256 {sha256(clean_bytes).hexdigest()}")
    print(f"PROD_CMDLINE ({len(PROD_CMDLINE)} B): {PROD_CMDLINE}")


if __name__ == "__main__":
    main()
