#pragma once
struct dada_sample {
    uint64_t stamp;
    int32_t mca, bq;
    bool mca_ok, bq_ok, usb;
};
extern void dada_perf_snapshot(struct dada_sample *);
enum { SRC_MCA, SRC_NO_PAIR, SRC_STALE, SRC_BATTERY, SRC_DELTA, SRC_HOT, SRC_MAX, SRC_USB, SRC_AB };
static inline int32_t dada_cpu_temp(struct dada_sample s, uint64_t age_ms, int32_t raw,
                                    unsigned mode, unsigned *why)
{
    *why = SRC_MCA;
    if (!mode || mode > 2) return raw;
    int32_t safe = raw;
    if (s.mca_ok && s.mca > safe) safe = s.mca;
    if (s.bq_ok && s.bq > safe) safe = s.bq;
    if (!s.mca_ok || !s.bq_ok || raw != s.mca) { *why = SRC_NO_PAIR; return safe; }
    /* Two 5 s idle polls plus 2 s for bus and scheduling delays. */
    if (!s.stamp || age_ms > 12000) { *why = SRC_STALE; return safe; }
    if (!s.usb) { *why = SRC_BATTERY; return safe; }
    int diff = s.mca - s.bq;
    if (diff > 50 || diff < -50) { *why = SRC_DELTA; return safe; }
    if (s.mca >= (mode == 2 ? 440 : 430)) { *why = SRC_HOT; return safe; }
    if (diff <= 0) { *why = SRC_MAX; return safe; }
    if (mode == 2) { *why = SRC_AB; return s.bq; }
    *why = SRC_USB;
    return s.mca - (diff > 20 ? 20 : diff);
}
static inline bool dada_wifi_budget(uint64_t elapsed, unsigned turns, uint64_t limit)
{
    return turns >= 32 || elapsed >= limit;
}
