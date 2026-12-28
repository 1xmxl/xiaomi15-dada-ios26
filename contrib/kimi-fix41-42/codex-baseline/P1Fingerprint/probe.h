#ifndef DADA_P1_PROBE_H
#define DADA_P1_PROBE_H
#include <stdint.h>
/* A synchronous backend owns an exclusive, powered, reset gfdada session.
 * It must reject missing replies and validate transport status, length and
 * request sequence before returning zero. No DMA or physical pointers here. */
typedef int (*dada_sensor_exchange)(void *context, void *payload, uint32_t bytes);
enum dada_probe_status {
    DADA_PROBE_UNAVAILABLE, DADA_PROBE_TRANSPORT, DADA_PROBE_RESPONSE,
    DADA_PROBE_EMPTY, DADA_PROBE_INFO_RECEIVED
};
/* INFO_RECEIVED means only nonempty sensor metadata. Never an auth result. */
enum dada_probe_status dada_sensor_probe(dada_sensor_exchange send, void *context,
                                        uint64_t localtime_sec, uint8_t info[16]);
#endif
