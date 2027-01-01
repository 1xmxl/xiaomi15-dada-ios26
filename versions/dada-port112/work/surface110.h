#pragma once
/* 23G90 uses a three-word header. Never infer a short request from
 * uninitialised bytes 8..11 alone. An ambiguous removal must fail closed. */
static inline unsigned surf110_key(const uint8_t *p, size_t n, bool legacy_hit, bool modern_hit)
{
    if (!p || n < 9 || p[n-1]) return 0;
    size_t z = 8;
    while (z < n && p[z]) ++z;
    if (n <= 12) return z == n-1 ? 8 : 0;
    /* Missing legacy keys cannot veto a modern CopyAllValues request.
     * RemoveValue separately rejects an ambiguous flush. */
    if (z == n-1 && legacy_hit) {
        if (modern_hit) return 0;
        return 8;
    }
    for (size_t i=12; i<n-1; ++i) if (!p[i]) return 0;
    return 12;
}
static inline bool surf110_binary(const uint8_t *p, size_t n)
{
    return n>=4 && (p[0]==0xd3 || p[0]==0xd4) && !p[1] && !p[2] && !p[3];
}
static inline uint32_t surf110_size(uint32_t serialized, const uint8_t *bulk, size_t n)
{
    if (serialized) return serialized;
    for (size_t i=0; i<n; ++i) if (bulk[i]) return 64;
    return 0;
}
static inline uint32_t surf110_total(uint32_t len, unsigned head)
{
    return len && len <= 0xffffffffu-head ? head+len : 0;
}
