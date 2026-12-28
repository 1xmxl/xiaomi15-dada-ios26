#!/usr/bin/env python3
"""Wave B GPS patcher (dry-run by default): add QMI_LOC REG_EVENTS MHAL fallback TLVs.

Context:
  In pandora-ios/drivers/board/mpss.c (HyperOS GNSS capture gnsscap1), QMI_LOC
  0x0021 REG_EVENTS rejected a mask-only request with QMI error 48 (INVALID_ARG),
  succeeding when three optional client-registration TLVs were included:
    - TLV 0x10: 4 bytes ASCII "MHAL"
    - TLV 0x11: u32 LE 1
    - TLV 0x12: u8 0

Safety for SM8750 (dada):
  - Does NOT blindly assume SM8850 == SM8750.
  - First REG_EVENTS attempt remains standard QMI_LOC v02 (TLV 0x01 only).
  - ONLY if SM8750 MPSS returns a non-zero REG_EVENTS_RESP (setting
    st->reg_events_fallback = true) does the retry include the MHAL TLVs
    alongside the core 5-event mask.
  - Zero changes to bsd/dev/redwood_gps.h ABI (SHA-256 preserved).
  - Zero heap allocations, zero FP/NEON instructions.
  - Default target is patches-overnight/07-gps/out/redwood_gps.c (NOT active
    fix7/fix8 or xnu-dada-v97i directly). Dry-run by default.
"""

from __future__ import annotations

import argparse
import difflib
import pathlib
import sys

DEFAULT_SRC = pathlib.Path(
    "${DADA_WORKSPACE}/patches-overnight/07-gps/out/redwood_gps.c"
)

OLD_ENCODER_BLOCK = """\
uint32_t
rw_gps_encode_reg_events_req(uint8_t *out, uint32_t cap, uint16_t txn, uint64_t event_mask)
{
\tuint32_t pos = RW_GPS_QMI_HDR_LEN;
\tuint8_t mask_le[8];

\tif (out == NULL || cap < RW_GPS_QMI_HDR_LEN + 11u) {
\t\treturn 0u;
\t}
\tgps_wr64(mask_le, event_mask);
\tif (!gps_qmi_tlv_put(out, cap, &pos, 0x01u, mask_le, sizeof(mask_le))) {
\t\treturn 0u;
\t}
\treturn gps_qmi_finish_req(out, pos, txn, RW_GPS_LOC_REG_EVENTS);
}"""

NEW_ENCODER_BLOCK = """\
uint32_t
rw_gps_encode_reg_events_req(uint8_t *out, uint32_t cap, uint16_t txn, uint64_t event_mask)
{
\tuint32_t pos = RW_GPS_QMI_HDR_LEN;
\tuint8_t mask_le[8];

\tif (out == NULL || cap < RW_GPS_QMI_HDR_LEN + 11u) {
\t\treturn 0u;
\t}
\tgps_wr64(mask_le, event_mask);
\tif (!gps_qmi_tlv_put(out, cap, &pos, 0x01u, mask_le, sizeof(mask_le))) {
\t\treturn 0u;
\t}
\treturn gps_qmi_finish_req(out, pos, txn, RW_GPS_LOC_REG_EVENTS);
}

/*
 * Wave B fallback encoder for QMI_LOC 0x0021 REG_EVENTS.
 * HyperOS GNSS service (pandora-ios mpss.c / gnsscap1) rejects mask-only
 * REG_EVENTS with QMI error 48 (INVALID_ARG) unless these three optional
 * client-registration TLVs are present:
 *   TLV 0x10: "MHAL" (4 bytes)
 *   TLV 0x11: u32 LE 1
 *   TLV 0x12: u8 0
 * Total encoded size: 7 + 11 + 7 + 7 + 4 = 36 bytes (fits RW_GPS_MAX_QMI_REQ).
 */
static uint32_t
gps_encode_reg_events_mhal_req(uint8_t *out, uint32_t cap, uint16_t txn, uint64_t event_mask)
{
\tstatic const uint8_t client_name[4] = { 'M', 'H', 'A', 'L' };
\tstatic const uint8_t client_id_le[4] = { 1u, 0u, 0u, 0u };
\tstatic const uint8_t client_flag = 0u;
\tuint32_t pos = RW_GPS_QMI_HDR_LEN;
\tuint8_t mask_le[8];

\tif (out == NULL || cap < RW_GPS_QMI_HDR_LEN + 29u) {
\t\treturn 0u;
\t}
\tgps_wr64(mask_le, event_mask);
\tif (!gps_qmi_tlv_put(out, cap, &pos, 0x01u, mask_le, sizeof(mask_le)) ||
\t    !gps_qmi_tlv_put(out, cap, &pos, 0x10u, client_name, sizeof(client_name)) ||
\t    !gps_qmi_tlv_put(out, cap, &pos, 0x11u, client_id_le, sizeof(client_id_le)) ||
\t    !gps_qmi_tlv_put(out, cap, &pos, 0x12u, &client_flag, 1u)) {
\t\treturn 0u;
\t}
\treturn gps_qmi_finish_req(out, pos, txn, RW_GPS_LOC_REG_EVENTS);
}"""

OLD_CALL_BLOCK = """\
\tuint64_t evt_mask = st->reg_events_fallback ?
\t    RW_GPS_LOC_EVT_STAGE2_CORE : RW_GPS_LOC_EVT_STAGE2_DEFAULT;
\tlen = rw_gps_encode_reg_events_req(pkt, sizeof(pkt), gps_alloc_txn(st), evt_mask);"""

NEW_CALL_BLOCK = """\
\tif (st->reg_events_fallback) {
\t\tlen = gps_encode_reg_events_mhal_req(pkt, sizeof(pkt), gps_alloc_txn(st),
\t\t    RW_GPS_LOC_EVT_STAGE2_CORE);
\t} else {
\t\tlen = rw_gps_encode_reg_events_req(pkt, sizeof(pkt), gps_alloc_txn(st),
\t\t    RW_GPS_LOC_EVT_STAGE2_DEFAULT);
\t}"""


def replace_unique(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"Anchor {label!r} matched {count} times (expected 1)")
    return text.replace(old, new, 1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", type=pathlib.Path, default=DEFAULT_SRC)
    ap.add_argument("--out", type=pathlib.Path, default=None,
                    help="Write patched redwood_gps.c to this path (optional)")
    ap.add_argument("--patch-out", type=pathlib.Path, default=None,
                    help="Write unified diff to this path (optional)")
    args = ap.parse_args()

    original = args.src.read_text(encoding="utf-8")
    patched = replace_unique(original, OLD_ENCODER_BLOCK, NEW_ENCODER_BLOCK, "encoder")
    patched = replace_unique(patched, OLD_CALL_BLOCK, NEW_CALL_BLOCK, "start_stage2_call")

    diff = "".join(difflib.unified_diff(
        original.splitlines(keepends=True),
        patched.splitlines(keepends=True),
        fromfile=f"a/{args.src.name}",
        tofile=f"b/{args.src.name}",
    ))

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(patched, encoding="utf-8")
        print(f"Wrote patched source: {args.out}")
    if args.patch_out is not None:
        args.patch_out.parent.mkdir(parents=True, exist_ok=True)
        args.patch_out.write_text(diff, encoding="utf-8")
        print(f"Wrote unified diff: {args.patch_out}")
    if args.out is None and args.patch_out is None:
        sys.stdout.write(diff)
    print(f"OK: matched all 2 anchors uniquely ({len(diff.splitlines())} diff lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
