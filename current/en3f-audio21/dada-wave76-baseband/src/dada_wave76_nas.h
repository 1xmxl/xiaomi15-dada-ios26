#ifndef DADA_WAVE76_NAS_H
#define DADA_WAVE76_NAS_H

#define DADA_W76_QMI_SDU_HEADER 7U
#define DADA_W76_NAS_SET_SYS_SEL_PREF 0x0033U
#define DADA_W76_NAS_TLV_MODE_PREF 0x11U
#define DADA_W76_NAS_TLV_CHANGE_DURATION 0x17U
#define DADA_W76_NAS_TLV_NR_DISABLE_MODE 0x2EU
#define DADA_W76_NAS_TLV_APPLE_ENABLE_NR 0xA5U
#define DADA_W76_NAS_MODE_LTE 0x0010U
#define DADA_W76_NAS_MODE_NR5G 0x0040U
#define DADA_W76_NAS_DEFAULT_MODE_PREF 0x005CU

static inline uint16_t
dada_w76_rd16(const uint8_t *p)
{
	return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

static inline uint32_t
dada_w76_rd32(const uint8_t *p)
{
	return (uint32_t)p[0] |
	    ((uint32_t)p[1] << 8) |
	    ((uint32_t)p[2] << 16) |
	    ((uint32_t)p[3] << 24);
}

static inline void
dada_w76_wr16(uint8_t *p, uint16_t value)
{
	p[0] = (uint8_t)(value & 0xFFU);
	p[1] = (uint8_t)((value >> 8) & 0xFFU);
}

static inline void
dada_w76_wr32(uint8_t *p, uint32_t value)
{
	p[0] = (uint8_t)(value & 0xFFU);
	p[1] = (uint8_t)((value >> 8) & 0xFFU);
	p[2] = (uint8_t)((value >> 16) & 0xFFU);
	p[3] = (uint8_t)((value >> 24) & 0xFFU);
}

static inline int
dada_w76_sdu_ok(const uint8_t *sdu, uint32_t size)
{
	if (sdu == NULL || size < DADA_W76_QMI_SDU_HEADER ||
	    (uint32_t)dada_w76_rd16(sdu + 5U) != size - DADA_W76_QMI_SDU_HEADER) {
		return 0;
	}
	for (uint32_t at = DADA_W76_QMI_SDU_HEADER; at < size;) {
		if (size - at < 3U) {
			return 0;
		}
		uint32_t length = (uint32_t)dada_w76_rd16(sdu + at + 1U);
		if (length > size - at - 3U) {
			return 0;
		}
		at += 3U + length;
	}
	return 1;
}

static inline const uint8_t *
dada_w76_find(const uint8_t *sdu, uint32_t size, uint8_t type, uint32_t *length_out)
{
	if (!dada_w76_sdu_ok(sdu, size)) {
		return NULL;
	}
	for (uint32_t at = DADA_W76_QMI_SDU_HEADER; at < size;) {
		uint32_t length = (uint32_t)dada_w76_rd16(sdu + at + 1U);
		if (sdu[at] == type) {
			if (length_out != NULL) {
				*length_out = length;
			}
			return sdu + at + 3U;
		}
		at += 3U + length;
	}
	return NULL;
}

static inline uint32_t
dada_w76_put_tlv(uint8_t *out, uint32_t room, uint8_t type,
    const uint8_t *value, uint32_t length)
{
	if (out == NULL || length > 0xFFFFU || room < 3U + length ||
	    (length != 0U && value == NULL)) {
		return 0U;
	}
	out[0] = type;
	dada_w76_wr16(out + 1U, (uint16_t)length);
	if (length != 0U) {
		__builtin_memcpy(out + 3U, value, length);
	}
	return 3U + length;
}

static inline uint32_t
dada_w76_put_u32(uint8_t *out, uint32_t room, uint8_t type, uint32_t value)
{
	uint8_t encoded[4];
	dada_w76_wr32(encoded, value);
	return dada_w76_put_tlv(out, room, type, encoded, sizeof(encoded));
}

static inline int
dada_w76_nas_apple_enable_nr(const uint8_t *sdu, uint32_t size)
{
	if (!dada_w76_sdu_ok(sdu, size) || sdu[0] != 0x00U ||
	    dada_w76_rd16(sdu + 3U) != DADA_W76_NAS_SET_SYS_SEL_PREF) {
		return -1;
	}
	uint32_t length = 0U;
	const uint8_t *enable = dada_w76_find(sdu, size,
	    DADA_W76_NAS_TLV_APPLE_ENABLE_NR, &length);
	return enable != NULL && length == 1U ? enable[0] != 0U : -1;
}

static inline uint32_t
dada_w76_nas_select_5g_sa_ex(uint8_t *sdu, uint32_t size, uint32_t room,
    int32_t last_mode_pref, int32_t last_nr_sent, int apple_enable_nr,
    int32_t *mode_out, int32_t *original_nr_out, int32_t *sent_nr_out)
{
	if (!dada_w76_sdu_ok(sdu, size) || sdu[0] != 0x00U ||
	    dada_w76_rd16(sdu + 3U) != DADA_W76_NAS_SET_SYS_SEL_PREF) {
		return size;
	}

	if (apple_enable_nr >= 0) {
		uint8_t *preference = NULL;
		uint8_t *duration = NULL;
		uint8_t *nr_mode = NULL;
		for (uint32_t at = DADA_W76_QMI_SDU_HEADER; at < size;) {
			uint32_t length = (uint32_t)dada_w76_rd16(sdu + at + 1U);
			uint8_t **value = NULL;
			uint32_t expected = 0U;
			switch (sdu[at]) {
			case DADA_W76_NAS_TLV_MODE_PREF:
				value = &preference;
				expected = 2U;
				break;
			case DADA_W76_NAS_TLV_CHANGE_DURATION:
				value = &duration;
				expected = 1U;
				break;
			case DADA_W76_NAS_TLV_NR_DISABLE_MODE:
				value = &nr_mode;
				expected = 4U;
				break;
			default:
				break;
			}
			if (value != NULL) {
				if (*value != NULL || length != expected) {
					return 0U;
				}
				*value = sdu + at + 3U;
			}
			at += 3U + length;
		}

		uint32_t extra = (preference != NULL ? 0U : 5U) +
		    (duration != NULL ? 0U : 4U) +
		    (apple_enable_nr != 0 && nr_mode == NULL ? 7U : 0U);
		if (room < size || room - size < extra ||
		    (uint32_t)dada_w76_rd16(sdu + 5U) > 0xFFFFU - extra) {
			return 0U;
		}

		uint16_t base_mode = preference != NULL ? dada_w76_rd16(preference) :
		    (last_mode_pref >= 0 ? (uint16_t)last_mode_pref :
		    (uint16_t)DADA_W76_NAS_DEFAULT_MODE_PREF);
		uint16_t wanted_mode = apple_enable_nr != 0 ?
		    (uint16_t)(base_mode | DADA_W76_NAS_MODE_NR5G | DADA_W76_NAS_MODE_LTE) :
		    (uint16_t)((base_mode & ~DADA_W76_NAS_MODE_NR5G) | DADA_W76_NAS_MODE_LTE);
		if (preference != NULL) {
			dada_w76_wr16(preference, wanted_mode);
		} else {
			uint8_t encoded[2];
			dada_w76_wr16(encoded, wanted_mode);
			size += dada_w76_put_tlv(sdu + size, room - size,
			    DADA_W76_NAS_TLV_MODE_PREF, encoded, sizeof(encoded));
		}

		if (duration != NULL) {
			*duration = 0U;
		} else {
			const uint8_t power_cycle = 0U;
			size += dada_w76_put_tlv(sdu + size, room - size,
			    DADA_W76_NAS_TLV_CHANGE_DURATION, &power_cycle, 1U);
		}

		int32_t original = nr_mode != NULL ? (int32_t)dada_w76_rd32(nr_mode) :
		    (apple_enable_nr != 0 ? -2 : -3);
		int32_t sent = apple_enable_nr != 0 ? 0 : (nr_mode != NULL ? 1 : -1);
		if (nr_mode != NULL) {
			dada_w76_wr32(nr_mode, (uint32_t)sent);
		} else if (apple_enable_nr != 0) {
			size += dada_w76_put_u32(sdu + size, room - size,
			    DADA_W76_NAS_TLV_NR_DISABLE_MODE, 0U);
		}

		dada_w76_wr16(sdu + 5U, (uint16_t)(size - DADA_W76_QMI_SDU_HEADER));
		if (mode_out != NULL) {
			*mode_out = wanted_mode;
		}
		if (original_nr_out != NULL) {
			*original_nr_out = original;
		}
		if (sent_nr_out != NULL) {
			*sent_nr_out = sent;
		}
		return size;
	}

	uint32_t length = 0U;
	const uint8_t *preference = dada_w76_find(sdu, size,
	    DADA_W76_NAS_TLV_MODE_PREF, &length);
	if (preference != NULL && length != 2U) {
		return size;
	}
	int32_t mode_pref = preference != NULL ?
	    (int32_t)dada_w76_rd16(preference) : last_mode_pref;
	if (preference != NULL && mode_out != NULL) {
		*mode_out = mode_pref;
	}
	int nr_allowed = mode_pref < 0 ||
	    (mode_pref & (int32_t)DADA_W76_NAS_MODE_NR5G) != 0;

	const uint8_t *nr_mode_const = dada_w76_find(sdu, size,
	    DADA_W76_NAS_TLV_NR_DISABLE_MODE, &length);
	if (nr_mode_const != NULL) {
		if (length != 4U) {
			return size;
		}
		uint32_t requested = dada_w76_rd32(nr_mode_const);
		int enable_sa = nr_allowed && requested == 1U;
		if (original_nr_out != NULL) {
			*original_nr_out = (int32_t)requested;
		}
		if (enable_sa) {
			dada_w76_wr32(sdu + (uint32_t)(nr_mode_const - sdu), 0U);
		}
		if (sent_nr_out != NULL) {
			*sent_nr_out = enable_sa ? 0 : (int32_t)requested;
		}
		return size;
	}

	if (preference == NULL || !nr_allowed || last_nr_sent == 0 ||
	    room < size + 7U ||
	    (uint32_t)dada_w76_rd16(sdu + 5U) > 0xFFFFU - 7U) {
		return size;
	}
	dada_w76_put_u32(sdu + size, room - size,
	    DADA_W76_NAS_TLV_NR_DISABLE_MODE, 0U);
	dada_w76_wr16(sdu + 5U,
	    (uint16_t)(size + 7U - DADA_W76_QMI_SDU_HEADER));
	if (original_nr_out != NULL) {
		*original_nr_out = -2;
	}
	if (sent_nr_out != NULL) {
		*sent_nr_out = 0;
	}
	return size + 7U;
}

#endif
