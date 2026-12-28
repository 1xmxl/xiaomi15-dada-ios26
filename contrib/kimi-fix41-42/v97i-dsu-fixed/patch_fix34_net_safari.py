"""Safe, minimal fix34 patch helper for bsd/dev/hakios_ipa_v55.c (pdp_ip0 UL tail flush + IFF_NOARP).

Strictly standalone: does NOT modify any existing build_fix*.py, *.xnup, *.apfs, or cache files.
Intended to be chained AFTER dada_ap_ims.apply_ipa_ifnet() (and dada_cell_en1.apply_ipa()) inside
a future build_fix34_kernel.py.

Changes:
1. Unconditional UL doorbell flush at end of batch lock window in ipa_pdp_output() (line 4211)
   and ipa_data_send_batch_host() (line 5798):
   Previously `if (batch_err && g_ipa.tx_ul_pending_tres > 0u)` could leave `pdp_ip0` (mux=1)
   tail TREs (>=128 B, in_flight_hw>=2) un-rung if an earlier IEOB IRQ drained before tx_lock.
   `pdp_ip1` (mux=2, VoLTE) was immune because ipa_tx_should_defer_db_locked() returns false for it.
   Flushing unconditionally at batch exit keeps multi-TRE coalescing within each batch[0..nbatch-1]
   while eliminating stranded tail packets on `pdp_ip0`.
2. Restores `IFF_NOARP` alongside `IFF_POINTOPOINT | IFF_MULTICAST | IFF_SIMPLEX` on raw-IP
   cellular ifnets (`pdp_ip0..3`, addrlen=0, hdrlen=0) so XNU's dlil_send_arp_internal() /
   arp_ifinit() never attempt ARP on cellular interfaces.
   (Handles both pre- and post-dada_ap_ims flag expressions.)
"""
from __future__ import annotations

from pathlib import Path

IPA_V55_REL = Path('bsd/dev/hakios_ipa_v55.c')


def _r1(src: str, old: str, new: str) -> str:
    n = src.count(old)
    if n != 1:
        raise ValueError(f'expected exactly 1 occurrence of anchor (got {n}): {old[:80]!r}')
    return src.replace(old, new, 1)


def patch_ipa_v55_fix34(source: str) -> str:
    """Apply minimal pdp_ip0 UL tail flush and IFF_NOARP restoration to hakios_ipa_v55.c."""
    # 1. Flush any deferred pdp_ip0 (mux=1) UL TREs unconditionally at end of ipa_pdp_output() batch.
    source = _r1(
        source,
        '\t\tif (batch_err && g_ipa.tx_ul_pending_tres > 0u) {\n'
        '\t\t\t(void)ipa_tx_flush_ul_batch_locked();\n'
        '\t\t}',
        '\t\t(void)batch_err;\n'
        '\t\tif (g_ipa.tx_ul_pending_tres > 0u) {\n'
        '\t\t\t(void)ipa_tx_flush_ul_batch_locked();\n'
        '\t\t}',
    )
    # 2. Mirror same fix in host-test batch sender so unit tests match kernel behavior.
    source = _r1(
        source,
        '\tif (last_rc != 0 && g_ipa.tx_ul_pending_tres > 0u) {\n'
        '\t\t(void)ipa_tx_flush_ul_batch_locked();\n'
        '\t}',
        '\tif (g_ipa.tx_ul_pending_tres > 0u) {\n'
        '\t\t(void)ipa_tx_flush_ul_batch_locked();\n'
        '\t}',
    )
    # 3. Restore IFF_NOARP on raw-IP pdp_ip0..3 (dada_ap_ims.py replaced IFF_NOARP with IFF_SIMPLEX).
    post_ap_ims = 'IFF_POINTOPOINT | IFF_MULTICAST | IFF_SIMPLEX'
    pre_ap_ims = 'IFF_POINTOPOINT | IFF_MULTICAST | IFF_NOARP'
    target = 'IFF_POINTOPOINT | IFF_MULTICAST | IFF_SIMPLEX | IFF_NOARP'
    if post_ap_ims in source:
        source = _r1(source, post_ap_ims, target)
    elif pre_ap_ims in source:
        source = _r1(source, pre_ap_ims, target)
    else:
        raise ValueError('could not find pdp_ip0..3 ifnet_set_flags() anchor')
    return source


def self_check() -> None:
    repo = Path(__file__).resolve().parent.parent
    ipa_path = repo / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i' / IPA_V55_REL
    raw = ipa_path.read_text(encoding='utf-8')
    # Verify on raw base source
    out_raw = patch_ipa_v55_fix34(raw)
    assert out_raw != raw
    assert 'IFF_POINTOPOINT | IFF_MULTICAST | IFF_SIMPLEX | IFF_NOARP' in out_raw
    assert 'if (batch_err && g_ipa.tx_ul_pending_tres > 0u)' not in out_raw
    assert 'if (last_rc != 0 && g_ipa.tx_ul_pending_tres > 0u)' not in out_raw

    # Verify on simulated post-dada_ap_ims source
    sim = raw.replace(
        'IFF_POINTOPOINT | IFF_MULTICAST | IFF_NOARP',
        'IFF_POINTOPOINT | IFF_MULTICAST | IFF_SIMPLEX',
        1,
    )
    out_sim = patch_ipa_v55_fix34(sim)
    assert out_sim == out_raw
    print(f'OK: patch_fix34_net_safari verified against both base and post-dada_ap_ims {IPA_V55_REL}')


if __name__ == '__main__':
    self_check()
