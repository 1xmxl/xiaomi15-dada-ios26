/*
 * File-scoped performance variant for IOMobileFramebuffer::drawRows.
 * On entry x1=start, x8=end (end > start). x9-x17 are scratch here.
 * The packer retargets the final branch to the original DSB and copy.
 */
.text
.p2align 2
.globl _dada_scanout_batch
_dada_scanout_batch:
    mov x9, x1
    sub x17, x8, x1
    lsr x17, x17, #9
    cbz x17, 2f
1:
    add x10, x9, #64
    add x11, x9, #128
    add x12, x9, #192
    add x13, x9, #256
    add x14, x9, #320
    add x15, x9, #384
    add x16, x9, #448
    dc civac, x9
    dc civac, x10
    dc civac, x11
    dc civac, x12
    dc civac, x13
    dc civac, x14
    dc civac, x15
    dc civac, x16
    add x9, x9, #512
    subs x17, x17, #1
    b.ne 1b
2:
    cmp x9, x8
    b.hs 4f
3:
    dc civac, x9
    add x9, x9, #64
    cmp x9, x8
    b.lo 3b
4:
    b .

