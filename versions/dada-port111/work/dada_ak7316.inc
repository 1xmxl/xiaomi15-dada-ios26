/* Xiaomi 15 Sunny/Ofilm OVX9100 mode 24. AK7316: 0x18 >> 1,
 * register 0x00 is a big-endian 12-bit command left-aligned in a word.
 * The normalized focus search is retained. The scale around the stock
 * preset is provisional pending optical calibration on this module. */
#define DADA_AK_ADDR 0x0cu
static bool cam_native_lens_ready;

static void
cam_native_lens_down(void)
{
	if (wide_bus_mode == 1u && cam_vaf_powered) {
		if (!cci_ready) (void)cci0_m1_init();
		if (cam_native_lens_ready && cci_ready) {
			if (wide_bus_write(DADA_AK_ADDR, 2u, 0x40u, 0, 2u))
				delay_for_interval(200u, NSEC_PER_USEC);
			if (!cci_ready) (void)cci0_m1_init();
		}
	}
	cam_native_lens_ready = false;
	cam_native_applied_focus = ANNIBALE_CAMERA_NO_FOCUS;
}

static bool
dada_ak_position(uint32_t pos)
{
	uint8_t data[2];
	if (pos < 16u || pos > 700u) return false;
	uint32_t raw = (916u + 4u * pos) << 4;
	if (!wide_bus_write(DADA_AK_ADDR, 0, (uint8_t)(raw >> 8), (uint8_t)raw, 3u))
		return false;
	if (!cci0_m1_read_bytes(DADA_AK_ADDR, 0, 1u, data, 2u) ||
	    (((uint32_t)data[0] << 8) | data[1]) != raw)
		return false;
	cam_native_applied_focus = pos;
	cam_native_focus_steps++;
	return true;
}

static void
cam_native_apply_focus(bool force)
{
	if (!cam_native_lens_ready) return;
	uint32_t to = cam_native_focus < 16u ? 16u : cam_native_focus > 700u ? 700u : cam_native_focus;
	uint32_t from = cam_native_applied_focus;
	if (!force && from == to) return;
	/* One bounded command per sensor frame, no sleeps in the frame path. */
	if (to > from + 64u) to = from + 64u;
	if (from > to + 64u) to = from - 64u;
	if (!dada_ak_position(to)) {
		say("lens: AK7316 move failed, stopping focus for this stream\n");
		cam_native_lens_down();
	}
}

static void
cam_native_lens_up(void)
{
	uint8_t ctl = 0xffu;
	cam_native_lens_ready = false;
	cam_native_applied_focus = ANNIBALE_CAMERA_NO_FOCUS;
	if (!cam_native_is_ovx8000_m24(cam_profile) || wide_bus_mode != 1u || !cam_vaf_powered)
		return;
	if (!cci0_m1_read_bytes(DADA_AK_ADDR, 2u, 1u, &ctl, 1u) || (ctl & ~0x60u) ||
	    !wide_bus_write(DADA_AK_ADDR, 2u, 0, 0, 2u)) {
		say("lens: AK7316 probe or wake failed, control=%#x\n", (unsigned)ctl);
		cam_native_lens_down();
		return;
	}
	cam_native_lens_ready = true;
	delay_for_interval(1900u, NSEC_PER_USEC);
	for (unsigned i = 0; i <= 10u; ++i) {
		if (!cci0_m1_read_bytes(DADA_AK_ADDR, 2u, 1u, &ctl, 1u)) break;
		if (ctl == 0) {
			if (!dada_ak_position(275u)) break;
			delay_for_interval(7000u, NSEC_PER_USEC);
			say("lens: AK7316 preset 0x7e00 verified\n");
			return;
		}
		if (i < 10u) delay_for_interval(500u, NSEC_PER_USEC);
	}
	say("lens: AK7316 startup readback failed\n");
	cam_native_lens_down();
}
