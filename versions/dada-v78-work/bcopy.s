/*
 * Copyright (c) 2012 Apple Computer, Inc. All rights reserved.
 *
 * @APPLE_OSREFERENCE_LICENSE_HEADER_START@
 * 
 * This file contains Original Code and/or Modifications of Original Code
 * as defined in and that are subject to the Apple Public Source License
 * Version 2.0 (the 'License'). You may not use this file except in
 * compliance with the License. The rights granted to you under the License
 * may not be used to create, or enable the creation or redistribution of,
 * unlawful or unlicensed copies of an Apple operating system, or to
 * circumvent, violate, or enable the circumvention or violation of, any
 * terms of an Apple operating system software license agreement.
 * 
 * Please obtain a copy of the License at
 * http://www.opensource.apple.com/apsl/ and read it before using this file.
 * 
 * The Original Code and all software distributed under the License are
 * distributed on an 'AS IS' basis, WITHOUT WARRANTY OF ANY KIND, EITHER
 * EXPRESS OR IMPLIED, AND APPLE HEREBY DISCLAIMS ALL SUCH WARRANTIES,
 * INCLUDING WITHOUT LIMITATION, ANY WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE, QUIET ENJOYMENT OR NON-INFRINGEMENT.
 * Please see the License for the specific language governing rights and
 * limitations under the License.
 * 
 * @APPLE_OSREFERENCE_LICENSE_HEADER_END@
 *
 *  This file implements the following functions for the arm64 architecture.
 *
 *  void bcopy(const void * source,
 *             void * destination,
 *             size_t length);
 *
 *  void *memmove(void * destination,
 *                const void * source,
 *                size_t n);
 *
 *  void *memcpy(void * restrict destination,
 *               const void * restrict source,
 *               size_t n);
 *
 * All copy n successive bytes from source to destination.  Memmove and memcpy
 * return destination, whereas bcopy has no return value.  Copying takes place
 * as if it were through a temporary buffer -- after return destination
 * contains exactly the bytes from source, even if the buffers overlap (this is
 * not required of memcpy by the C standard; its behavior is undefined if the
 * buffers overlap, but we are holding ourselves to the historical behavior of
 * this function on MacOS).
 */

#include "asm.h"

.globl _bcopy
.globl _ovbcopy
.globl _memcpy
.globl _memmove

/*****************************************************************************
 *  Macros                                                                   *
 *****************************************************************************/

#define kSmallCopy 64

/*****************************************************************************
 *  Entrypoints                                                              *
 *****************************************************************************/

.text
.align 5
_bcopy:
_ovbcopy:
//  Translate bcopy into memcpy by swapping the first and second arguments.
	ARM64_PROLOG
	mov     x3,      x0
	mov     x0,      x1
	mov     x1,      x3

.align 4
_memcpy:
_memmove:
//	Our preference is to copy the data in ascending address order, but if the
//	buffers overlap such that the beginning of the destination buffer aliases
//	the end of the source buffer, we need to copy in descending address order
//	instead to preserve the memmove semantics.  We detect this case with the
//	test:
//
//	    destination - source < length    (unsigned compare)
//
//	If the address of the source buffer is higher than the address of the
//	destination buffer, this arithmetic can overflow, but the overflowed value
//	can only be smaller than length if the buffers do not overlap, so we don't
//	need to worry about false positives due to the overflow (they happen, but
//	only in cases where copying in either order is correct).
	ARM64_STACK_PROLOG
	PUSH_FRAME
	sub     x3,      x0, x1
	cmp     x3,      x2
	b.cc    L_reverse
	mov     x3,      x0      // copy destination pointer
	cmp     x2,      #(kSmallCopy)
	b.cc    L_forwardSmallCopy

/*****************************************************************************
 *  Forward large copy                                                       *
 *****************************************************************************/

//	Load the first 32 bytes from src, and compute the number of bytes to the
//	first 32-byte aligned location in dst.  Even though we are going to copy
//	32 bytes, only those preceeding that 32-byte location "count" towards
//	reducing the length of the buffer or advancing the pointers.  We will need
//	to issue the first load from the advanced src pointer BEFORE the store to
//	the unmodified dst pointer.
	add     x3,      x3, #32
	and     x3,      x3, #-32 // aligned dst
	ldp     x12,x13,[x1]
	ldp     x14,x15,[x1, #16]
	sub     x5,      x3, x0   // bytes between original dst and aligned dst
	add     x1,      x1, x5   // update src pointer

//	At this point, data in the following registers is in flight:
//
//		x0    original dst pointer
//		x1    corresponding location in src buffer.
//		x2    length from aligned location in dst to end of buffer.  This is
//		      guaranteed to be >= (64 - 32).
//		x3    aligned location in dst buffer.
//		x12:x15 first 32 bytes of src buffer.
//
//	We now load 32 bytes from x1, and store 32 bytes from x12:x15 to x3.  The
//	store *may* overlap the first 32 bytes of the load, so in order to get
//	correct memmove semantics, the first 32 byte load must occur before the
//	store.
//
//	After loading these 32 bytes, we advance x1, and decrement the length by
//	64.  If the remaining length of the buffer was less than 64, then we jump
//	directly to the cleanup path.
	ldp     x8, x9, [x1]
	ldp     x10,x11,[x1, #16]
	add     x1,      x1, #32
	sub     x2,      x2, x5   // update length
	stp     x12,x13,[x0]      // initial unaligned store
	stp     x14,x15,[x0, #16] // initial unaligned store
	subs    x2,      x2, #64
	b.ls    L_forwardCleanup

// Bias the residual by 32. Two 32-byte steps per branch. Keep the same non-temporal access widths.
	subs x2, x2, #32
	b.ls L_forwardCopyLoopTail
L_forwardCopyLoop:
	stnp x8, x9, [x3, #0]
	stnp x10, x11, [x3, #16]
	ldnp x12, x13, [x1, #0]
	ldnp x14, x15, [x1, #16]
	ldnp x8, x9, [x1, #32]
	ldnp x10, x11, [x1, #48]
	stnp x12, x13, [x3, #32]
	stnp x14, x15, [x3, #48]
	add x1, x1, #64
	add x3, x3, #64
	subs x2, x2, #64
	b.hi L_forwardCopyLoop
	adds x2, x2, #32
	b.le L_forwardCleanup
	sub x2, x2, #32
L_forwardCopyLoopTail:
	stnp    x8, x9, [x3]
	stnp    x10,x11,[x3, #16]
	add     x3,      x3, #32
	ldnp    x8, x9, [x1]
	ldnp    x10,x11,[x1, #16]
	add     x1,      x1, #32

L_forwardCleanup:
//	There are 32 bytes in x8-x11 that were loaded in the previous loop
//	iteration, which need to be stored to [x3,x3+32).  In addition, between
//  0 and 32 more bytes need to be copied from x1 to x3 + 32.  The exact
//	number of bytes to copy is x2 + 32.  Instead of using smaller conditional
//	copies, we simply copy 32 unaligned bytes from x1+x2 to 64+x3+x2.
//	This copy may overlap with the first store, so the loads must come before
//	the store of the data from the previous loop iteration.
	add     x1,      x1, x2
	ldp     x12,x13,[x1]
	ldp     x14,x15,[x1, #16]
	stp     x8, x9, [x3]
	stp     x10,x11,[x3, #16]
	add     x3,      x3, x2
	stp     x12,x13,[x3, #32]
	stp     x14,x15,[x3, #48]
	POP_FRAME
	ARM64_STACK_EPILOG _memcpy

/*****************************************************************************
 *  forward small copy                                                       *
 *****************************************************************************/

L_forwardSmallCopy:
	cmp x2, #8
	b.lo L_forwardSmallCopyBytes
	tbz x2, #5, L_forwardSmallCopy5
	ldp x10, x11, [x1, #16]
	ldp x8, x9, [x1], #32
	stp x10, x11, [x3, #16]
	stp x8, x9, [x3], #32
L_forwardSmallCopy5:
	tbz x2, #4, L_forwardSmallCopy4
	ldp x8, x9, [x1], #16
	stp x8, x9, [x3], #16
L_forwardSmallCopy4:
	tbz x2, #3, L_forwardSmallCopy3
	ldr x8, [x1], #8
	str x8, [x3], #8
L_forwardSmallCopy3:
	tst x2, #7
	b.eq 2f
L_forwardSmallCopyBytes:
	tbz x2, #2, L_forwardSmallCopy2
	ldrb w11, [x1, #3]
	ldrb w10, [x1, #2]
	ldrb w9, [x1, #1]
	ldrb w8, [x1], #4
	strb w11, [x3, #3]
	strb w10, [x3, #2]
	strb w9, [x3, #1]
	strb w8, [x3], #4
L_forwardSmallCopy2:
	tbz x2, #1, L_forwardSmallCopy1
	ldrb w9, [x1, #1]
	ldrb w8, [x1], #2
	strb w9, [x3, #1]
	strb w8, [x3], #2
L_forwardSmallCopy1:
	tbz x2, #0, L_forwardSmallCopy0
	ldrb w8, [x1], #1
	strb w8, [x3], #1
L_forwardSmallCopy0:
2:	POP_FRAME
	ARM64_STACK_EPILOG _memcpy

/*****************************************************************************
 *  Reverse copy engines                                                     *
 *****************************************************************************/

//	The reverse copy engines are identical in every way to the forward copy
//	engines, except in that they do everything backwards.  For this reason, they
//	are somewhat more sparsely commented than the forward copy loops.  I have
//	tried to only comment things that might be somewhat surprising in how they
//	differ from the forward implementation.
//
//	The one important thing to note is that (almost without fail), x1 and x3
//	will point to ONE BYTE BEYOND the "right-hand edge" of the active buffer
//	throughout these copy loops.  They are initially advanced to that position
//	in the L_reverse jump island.  Because of this, whereas the forward copy
//	loops generally follow a "copy data, then advance pointers" scheme, in the
//	reverse copy loops, we advance the pointers, then copy the data.

L_reverse:
//	As a minor optimization, we early out if dst == src.
	cbz     x3,      L_return
//	advance both pointers to the ends of their respective buffers before
//	jumping into the appropriate reverse copy loop.
	add     x4,      x0, x2
	add     x1,      x1, x2
	cmp     x2,      #(kSmallCopy)
	b.cc    L_reverseSmallCopy

/*****************************************************************************
 *  Reverse large copy                                                       *
 *****************************************************************************/

	ldp     x12,x13,[x1, #-16]
	ldp     x14,x15,[x1, #-32]
	sub     x3,      x4, #1   // In the forward copy, we used dst+32 & -32
	and     x3,      x3, #-32 // to find an aligned location in the dest
	sub     x5,      x4, x3   // buffer.  Here we use dst-1 & -32 instead,
	sub     x1,      x1, x5   // because we are going backwards.
	sub     x2,      x2, x5
	ldp     x8, x9, [x1, #-16]
	ldp     x10,x11,[x1, #-32]
	stp     x12,x13,[x4, #-16]
	stp     x14,x15,[x4, #-32]
	sub     x1,      x1, #32
	subs    x2,      x2, #64
	b.ls    L_reverseCleanup

// Bias the residual by 32. Two 32-byte steps per branch. Keep the same non-temporal access widths.
	subs x2, x2, #32
	b.ls L_reverseCopyLoopTail
L_reverseCopyLoop:
	stnp x8, x9, [x3, #-16]
	stnp x10, x11, [x3, #-32]
	ldnp x12, x13, [x1, #-16]
	ldnp x14, x15, [x1, #-32]
	ldnp x8, x9, [x1, #-48]
	ldnp x10, x11, [x1, #-64]
	stnp x12, x13, [x3, #-48]
	stnp x14, x15, [x3, #-64]
	sub x1, x1, #64
	sub x3, x3, #64
	subs x2, x2, #64
	b.hi L_reverseCopyLoop
	adds x2, x2, #32
	b.le L_reverseCleanup
	sub x2, x2, #32
L_reverseCopyLoopTail:
	stnp    x8, x9, [x3, #-16]
	stnp    x10,x11,[x3, #-32]
	sub     x3,      x3, #32
	ldnp    x8, x9, [x1, #-16]
	ldnp    x10,x11,[x1, #-32]
	sub     x1,      x1, #32

L_reverseCleanup:
	sub     x1,      x1, x2
	ldp     x12,x13,[x1, #-16]
	ldp     x14,x15,[x1, #-32]
	stp     x8, x9, [x3, #-16]
	stp     x10,x11,[x3, #-32]
	stp     x12,x13,[x0, #16] // In the forward copy, we need to compute the
	stp     x14,x15,[x0]      // address of these stores, but here we already
	POP_FRAME       // have a pointer to the start of the buffer.
	ARM64_STACK_EPILOG _memcpy

/*****************************************************************************
 *  reverse small copy                                                       *
 *****************************************************************************/

L_reverseSmallCopy:
	cmp x2, #8
	b.lo L_reverseSmallCopyBytes
	tbz x2, #5, L_reverseSmallCopy5
	ldp x10, x11, [x1, #-16]
	ldp x8, x9, [x1, #-32]!
	stp x10, x11, [x4, #-16]
	stp x8, x9, [x4, #-32]!
L_reverseSmallCopy5:
	tbz x2, #4, L_reverseSmallCopy4
	ldp x8, x9, [x1, #-16]!
	stp x8, x9, [x4, #-16]!
L_reverseSmallCopy4:
	tbz x2, #3, L_reverseSmallCopy3
	ldr x8, [x1, #-8]!
	str x8, [x4, #-8]!
L_reverseSmallCopy3:
	tst x2, #7
	b.eq 2f
L_reverseSmallCopyBytes:
	tbz x2, #2, L_reverseSmallCopy2
	ldrb w11, [x1, #-3]
	ldrb w10, [x1, #-2]
	ldrb w9, [x1, #-1]
	ldrb w8, [x1, #-4]!
	strb w11, [x4, #-3]
	strb w10, [x4, #-2]
	strb w9, [x4, #-1]
	strb w8, [x4, #-4]!
L_reverseSmallCopy2:
	tbz x2, #1, L_reverseSmallCopy1
	ldrb w9, [x1, #-1]
	ldrb w8, [x1, #-2]!
	strb w9, [x4, #-1]
	strb w8, [x4, #-2]!
L_reverseSmallCopy1:
	tbz x2, #0, L_reverseSmallCopy0
	ldrb w8, [x1, #-1]!
	strb w8, [x4, #-1]!
L_reverseSmallCopy0:
2:	POP_FRAME
	ARM64_STACK_EPILOG _memcpy


L_return:
	POP_FRAME
	ARM64_STACK_EPILOG _memcpy
