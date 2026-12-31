// GPU42 v78 only. Enter from vk_pipeline_cache_load after the reader's
// overrun check, with x5 = NULL (Mesa's normal deferred import path).
// x3 = data, w23 = key length, w24 = object type, x26 = data length.
// No stack, calls, relocations or new object lifetime rules.
.text
    cbnz w24, deferred
    cmp w23, #33
    b.ne deferred
    // Only small caches. The blob_reader at sp+8 holds data and end.
    ldp x8, x9, [sp, #8]
    sub x9, x9, x8
    cmp x9, #0x400, lsl #12
    b.hi deferred
    cmp x26, #3361
    b.lo deferred
    cmp x26, #3, lsl #12
    b.hi deferred
    // ir3 main variant: stage, ISA byte count, private bytes.
    ldr w8, [x3, #260]
    ldr w9, [x3, #268]
    ldr w10, [x3, #424]
    cbnz w10, deferred
    cbz w9, deferred
    tst w9, #127
    b.ne deferred
    // 268-byte prefix + 0x674 variant + 0x5a0 constant state.
    add x9, x9, #3360
    cmp w8, #4
    b.eq fragment
    cbnz w8, deferred
    // Vertex shaders have a second variant unless key bits 3..5 are set.
    // Leave all unusual layouts to the ordinary lookup path.
    ldrb w10, [x3, #180]
    tst w10, #0x38
    b.ne deferred
    add x10, x9, #0x674
    cmp x10, x26
    b.hs deferred
    add x11, x3, x9
    ldr w12, [x11, #156]
    cbnz w12, deferred
    ldr w11, [x11]
    cbz w11, deferred
    tst w11, #127
    b.ne deferred
    add x9, x10, x11
    add x10, x9, #1
    b check_tail
fragment:
    // Fragment state takes 16 more bytes after has_safe_const.
    add x10, x9, #17
check_tail:
    cmp x10, x26
    b.ne deferred
    ldrb w10, [x3, x9]
    cbnz w10, deferred
    // Reuse the device's own import ops, matching the v78 dispatch for
    // type zero. Never treat raw data (-1) as a typed shader.
    ldr x8, [x19, #0x10]
    ldr x8, [x8, #0x70]
    ldr x8, [x8, #0x1618]
    cbz x8, deferred
    ldr x5, [x8]
deferred:
    // The packer replaces this final instruction with b 0x1e1e14.
    nop
