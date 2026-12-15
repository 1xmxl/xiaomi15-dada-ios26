"""Keep bulk IOSurface clearing off the display presenter in a pinned trial kernel."""
from hashlib import sha256
import struct


KERNEL_SHA256 = '58654ceda35d6a9a28c2a3ea35c543f5b3aeab0218f8834d0c08e1598382518e'
CALL_OFFSET = 0xBC2BC0
CALL = 0x97FFCACC
NOP = 0xD503201F
SIGNATURE_OFFSET = 0x1410FB0
CODE_DIRECTORY = SIGNATURE_OFFSET + 0x24
HASH_OFFSET = 161
PAGES = 5137
PAGE_BYTES = 4096


def move_clear_off_presenter(kernel):
    if sha256(kernel).hexdigest() != KERNEL_SHA256:
        raise ValueError('The display-clear candidate requires the exact offscreen-thermal kernel')
    if struct.unpack_from('<I', kernel, CALL_OFFSET) != (CALL,):
        raise ValueError('The presenter call to MiniIOSurfaceClearKept does not match')
    if struct.unpack_from('>9I', kernel, CODE_DIRECTORY) != (
            0xFADE0C02, 0x282C1, 0x20400, 2, HASH_OFFSET, 88, 2, PAGES, SIGNATURE_OFFSET):
        raise ValueError('Unexpected kernel CodeDirectory')

    updated = bytearray(kernel)
    struct.pack_into('<I', updated, CALL_OFFSET, NOP)
    for page in range(PAGES):
        start = page * PAGE_BYTES
        end = min(start + PAGE_BYTES, SIGNATURE_OFFSET)
        slot = CODE_DIRECTORY + HASH_OFFSET + page * 32
        if sha256(kernel[start:end]).digest() != kernel[slot:slot + 32]:
            raise ValueError(f'Invalid original kernel code hash at page {page}')
        if start <= CALL_OFFSET < end:
            updated[slot:slot + 32] = sha256(updated[start:end]).digest()
    return bytes(updated)
