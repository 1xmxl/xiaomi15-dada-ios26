#pragma once
/* Same ABI as hakios_dada_wlan.c. Unknown/absent station status is never idle. */
struct nw_wifi_status {
    uint32_t state; int32_t result; uint8_t bssid[6],ssid_len,ssid[32];
    uint32_t freq_mhz; int8_t signal_dbm; uint8_t mac[6]; uint32_t channels;
};
_Static_assert(sizeof(struct nw_wifi_status)==64,"nw_wifi_status ABI");
enum { NW_STA_IDLE=1 };
static inline unsigned wifi110_ms(uint64_t *start, uint64_t now, unsigned limit, bool custom,
    bool dark, bool ready, bool busy, const struct nw_wifi_status *sta, bool traffic)
{
    if (custom || !limit || !dark || !ready || busy || traffic || !sta ||
        sta->state!=NW_STA_IDLE || sta->ssid_len || sta->result || sta->channels>256) {
        *start=0;
        return 0;
    }
    if (!*start || now<*start) *start=now;
    if (now-*start<100) return 0;
    return limit>20 ? 20 : limit;
}
