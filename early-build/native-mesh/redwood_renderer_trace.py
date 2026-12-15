"""Enable the renderer's built-in trace in an isolated RAM-only diagnostic."""

from hashlib import sha256
import struct

from turnip_wait_once import verify_and_rehash_code_pages


TRIAL121_METAL_SHA256 = 'b61f27d7ac952910de5db15458a3139cded4cc73944e77644ec619fb950fbd50'
DIAG_VARIABLE_OFFSET = 0xC373B8
JOURNAL_FORMAT_OFFSET = 0xC38509


def branch(source, target):
    return 0x14000000 | ((target - source) // 4 & 0x03FFFFFF)


def branch_on(source, target, original):
    return (original & ~0x00FFFFE0) | (((target - source) // 4 & 0x7FFFF) << 5)


def enable_renderer_trace(original, *, journal=False, runtime_metrics=False):
    if runtime_metrics and not journal:
        raise ValueError('Runtime metrics require the diagnostic journal')
    if sha256(original).hexdigest() != TRIAL121_METAL_SHA256:
        raise ValueError('Expected the exact trial-121 RedwoodMetal bundle executable')
    # Launchd gives the renderer PATH at startup. The trace writer checks the process.
    settings = [(DIAG_VARIABLE_OFFSET, b'SHENG_DIAG\0', b'PATH'.ljust(11, b'\0'))]
    if journal:
        # Initialize the temporary libc++ string, then go through the existing
        # renderer, mkdir and access checks independently of the cache directory.
        # Other processes and failed directory checks go to the string destructor.
        code = (
            (0x57EC4, 0xB4001774, 0xA90C7FFF),  # stp xzr, xzr, [sp,#0xc0]
            (0x57EC8, 0xF0007A68, 0xF9006BFF),  # str xzr, [sp,#0xd0]
            (0x57ECC, 0x913C4108, 0x910303FB),  # add x27, sp, #0xc0
            (0x57ED0, 0x38BFC108, branch(0x57ED0, 0x57EE4)),
            (0x57EEC, 0xAA1403E0, branch(0x57EEC, 0x57F4C)),
            (0x57F68, 0x34000268, branch_on(0x57F68, 0x58198, 0x34000268)),
            (0x57F8C, 0x54000141, branch_on(0x57F8C, 0x58198, 0x54000141)),
            (0x57FA0, 0x350000A0, branch_on(0x57FA0, 0x58198, 0x350000A0)),
            (0x58134, 0xAA1403E0, branch(0x58134, 0x58184)),  # Reset this boot's journal.
            (0x527DC, 0xCB1A0389, 0xAA1C03E9),  # Use uptime before division to ms.
        )
        if runtime_metrics:
            # The Rust metrics getter checks SHENG_DIAG separately. Enter the
            # existing readout path after retaining the original null checks.
            code += ((0x9775C, 0xF0005DA0, branch(0x9775C, 0x977A0)),)
        settings.extend((offset, struct.pack('<I', before), struct.pack('<I', after))
                        for offset, before, after in code)
        settings.append((JOURNAL_FORMAT_OFFSET, b'R t=%llu', b'R u=%llu'))
    updated = bytearray(original)
    for start, before, after in settings:
        end = start + len(before)
        if len(before) != len(after) or original[start:end] != before:
            raise ValueError(f'Unexpected renderer bytes at 0x{start:x}')
        updated[start:end] = after
    verify_and_rehash_code_pages(original, updated, (offset for offset, _, _ in settings), macho_type=8)
    return bytes(updated)
