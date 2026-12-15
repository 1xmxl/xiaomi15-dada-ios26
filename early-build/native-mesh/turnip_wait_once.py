"""Build isolated driver trials from the exact archived Turnip arm64e dylib."""

from hashlib import sha256
import struct


TURNIP_SHA256 = '994efa53f7a80e6b85e298c2496111b39ec3e4696b8834352c98e100ff155b89'

# The source change is in mesa-dada-turnip-wait-once.patch. This backport keeps
# the original ABI, load commands, symbols and fixups for the comparison.
# Offsets are file offsets in the pinned binary's __TEXT segment.
INSTRUCTIONS = (
    (0x11932C, 0x35000180, 0x350001E0),  # cbnz w0, raw_result
    (0x11935C, 0xB9401348, 0x2A1703E0),  # mov w0, w23 (retirement result)
    (0x119360, 0x7100091F, 0x17FFFFDA),  # b return_result
    (0x119368, 0xB9401741, 0x7100081F),  # raw_result: cmp w0, #VK_TIMEOUT
    (0x11936C, 0xAA1503E0, 0x540001E0),  # b.eq next_sync
    (0x119370, 0xD2800002, 0x17FFFFD6),  # b return_result
)

BACKOFF_INSTRUCTIONS = (
    # The wait-once rewrite made this duplicate path unreachable. Use its
    # instruction space for the common wait-any fallback's short delay.
    (0x119378, 0x35000180, 0xB100067F),  # cmn x19, #1 (deadline == UINT64_MAX)
    (0x11937C, 0xF94D82B6, 0x5432BE41),  # b.ne to next fallback polling pass
    (0x119380, 0xAA1603E0, 0x52800C80),  # mov w0, #100
    (0x119384, 0x940DC5D1, 0x940DC6DD),  # bl existing usleep stub
    (0x119388, 0x35FFF9E0, 0x140195EF),  # b to next fallback polling pass
    (0x17EBC4, 0x54FFFC03, 0x54CD3DA3),  # b.lo to the delay cave
)

# The transport's timing report takes a process-wide mutex on each call and
# can write to the console while holding it. Keep the real transport, census,
# error reporting and the separate clock read that computes fence deadlines.
NO_RW_TIMING_INSTRUCTIONS = (
    (0x1178E0, 0x52800100, 0xD503201F),  # remove clock argument
    (0x1178E4, 0x940DCAB5, 0xD503201F),  # remove entry clock read
    (0x1178EC, 0xAA0003F5, 0xD503201F),  # remove saved entry time
    (0x1183A8, 0x52800100, 0x14000091),  # skip timing report to census/error dispatch
)


def verify_and_rehash_code_pages(original, updated, offsets, *, macho_type=6):
    # Pinned thin Mach-O with a single ad-hoc SHA-256 CodeDirectory.
    magic, cpu, _, kind, count, commands_size = struct.unpack_from('<6I', original)
    if (magic, cpu, kind) != (0xFEEDFACF, 0x100000C, macho_type):
        raise ValueError('Expected a thin arm64 Mach-O of the selected type')
    signature = None
    cursor = 32
    for _ in range(count):
        command, size = struct.unpack_from('<II', original, cursor)
        if size < 8 or cursor + size > 32 + commands_size:
            raise ValueError('Invalid load commands')
        if command == 0x1D:
            signature = struct.unpack_from('<II', original, cursor + 8)
        cursor += size
    if signature is None or cursor != 32 + commands_size:
        raise ValueError('No expected signature command')
    sig, sig_size = signature
    magic, length, count, slot, offset = struct.unpack_from('>5I', original, sig)
    if (magic, count, slot, offset) != (0xFADE0CC0, 1, 0, 20) or length > sig_size:
        raise ValueError('Unexpected signature layout')
    cd = sig + offset
    magic, length, version, flags, hashes, _, special, pages, limit = struct.unpack_from('>9I', original, cd)
    size, algorithm, _, exponent = struct.unpack_from('>4B', original, cd + 36)
    if ((magic, version, flags, special, limit, size, algorithm, exponent)
            != (0xFADE0C02, 0x20400, 2, 0, sig, 32, 2, 12)):
        raise ValueError('Unsupported CodeDirectory')
    page_size = 1 << exponent
    if pages != (limit + page_size - 1) // page_size or hashes + pages * size != length:
        raise ValueError('Invalid CodeDirectory hashes')
    changed = {offset // page_size for offset in offsets}
    for index in range(pages):
        start = index * page_size
        stop = min(start + page_size, limit)
        digest = cd + hashes + index * size
        if sha256(original[start:stop]).digest() != original[digest:digest + size]:
            raise ValueError(f'Original code hash mismatch at page {index}')
        if index in changed:
            updated[digest:digest + size] = sha256(updated[start:stop]).digest()


def patch_wait_any(original, *, backoff=False):
    return patch_driver(original, wait_once=True, backoff=backoff)


def patch_driver(original, *, wait_once=False, backoff=False, no_rw_timing=False):
    if backoff and not wait_once:
        raise ValueError('The wait-any backoff needs the single-query path')
    if sha256(original).hexdigest() != TURNIP_SHA256:
        raise ValueError('The driver changes need the exact trial-121 Turnip binary')
    instructions = INSTRUCTIONS if wait_once else ()
    if backoff:
        instructions += BACKOFF_INSTRUCTIONS
    if no_rw_timing:
        instructions += NO_RW_TIMING_INSTRUCTIONS
    updated = bytearray(original)
    for offset, old, new in instructions:
        if struct.unpack_from('<I', original, offset)[0] != old:
            raise ValueError(f'Unexpected ARM instruction at {offset:#x}')
        struct.pack_into('<I', updated, offset, new)
    verify_and_rehash_code_pages(original, updated, (offset for offset, _, _ in instructions))
    return bytes(updated)
