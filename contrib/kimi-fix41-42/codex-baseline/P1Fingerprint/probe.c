#include "probe.h"
#include "hakios_dada_fp_hw.h"

static enum dada_probe_status
exchange(dada_sensor_exchange send, void *context, struct dada_gf_cmd_header *h,
         uint32_t command, uint32_t length)
{
    h->target_id = DADA_GF_TARGET_SENSOR;
    h->cmd_id = command;
    if (send(context, h, length) != 0)
        return DADA_PROBE_TRANSPORT;
    if (h->target_id != DADA_GF_TARGET_SENSOR || h->cmd_id != command || h->result)
        return DADA_PROBE_RESPONSE;
    return DADA_PROBE_INFO_RECEIVED;
}

enum dada_probe_status
dada_sensor_probe(dada_sensor_exchange send, void *context, uint64_t seconds,
                  uint8_t info[16])
{
    if (!info) return DADA_PROBE_UNAVAILABLE;
    for (unsigned i=0; i<16; ++i) info[i]=0;
    if (!send || !seconds) return DADA_PROBE_UNAVAILABLE;
    struct dada_gf_cmd_pre_detect pre = {.localtime_sec=seconds};
    enum dada_probe_status status = exchange(send, context, &pre.hdr,
        DADA_GF_CMD_SENSOR_PRE_DETECT, sizeof(pre));
    if (status != DADA_PROBE_INFO_RECEIVED) return status;
    struct dada_gf_cmd_detect_sensor detect = {0};
    status = exchange(send, context, &detect.hdr,
        DADA_GF_CMD_SENSOR_DETECT_SENSOR, sizeof(detect));
    if (status != DADA_PROBE_INFO_RECEIVED) return status;
    unsigned any=0, all=255;
    for (unsigned i=0; i<16; ++i) {
        any |= detect.sensor_info[i];
        all &= detect.sensor_info[i];
    }
    if (!any || all==255) return DADA_PROBE_EMPTY;
    for (unsigned i=0; i<16; ++i) info[i]=detect.sensor_info[i];
    return DADA_PROBE_INFO_RECEIVED;
}
