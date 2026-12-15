#if defined(ARM64_BOARD_CONFIG_BCM2837) && !__ARM_KERNEL_PROTECT__ && !CONFIG_SPTM && !HAS_CONTINUOUS_HWCLOCK && !HAS_APPLE_GENERIC_TIMER
	// Adapted from iola1999's K90 clock trap. Dada keeps its native timebase.
	stp		x1, x2, [sp, #-16]!
	mrs		x1, ESR_EL1
	mov		w2, #0x56000000
	add		w2, w2, #0x80
	cmp		x1, x2
	b.ne		Ldada_time_slow
	cmn		w16, #-MACH_ARM_TRAP_ABSTIME
	b.eq		Ldada_time_candidate
	cmn		w16, #-MACH_ARM_TRAP_CONTTIME
	b.ne		Ldada_time_slow
Ldada_time_candidate:
	adrp		x1, EXT(dada_fast_user_time)@page
	ldr		w1, [x1, EXT(dada_fast_user_time)@pageoff]
	cbz		w1, Ldada_time_slow
	mrs		x1, SPSR_EL1
	tbnz		x1, #PSR64_SS_SHIFT, Ldada_time_slow
	mrs		x1, TPIDR_EL1
	ldr		x1, [x1, ACT_CPUDATAP]
	ldr		w2, [x1, CPU_PENDING_AST]
	cbnz		w2, Ldada_time_slow
	stp		x3, x4, [sp, #-32]!
	str		x5, [sp, #16]
	adrp		x3, EXT(mach_absolutetime_asleep)@page
	add		x3, x3, EXT(mach_absolutetime_asleep)@pageoff
Ldada_time_retry:
	ldr		x4, [x3]
	ldr		x2, [x1, DADA_CPU_BASE_TIMEBASE]
	isb
	mrs		x5, CNTVCT_EL0
	ldr		x3, [x1, DADA_CPU_BASE_TIMEBASE]
	cmp		x2, x3
	b.ne		Ldada_time_new_base
	add		x5, x5, x2
	cmn		w16, #-MACH_ARM_TRAP_CONTTIME
	b.ne		Ldada_time_result
	dmb		sy
	adrp		x3, EXT(mach_absolutetime_asleep)@page
	add		x3, x3, EXT(mach_absolutetime_asleep)@pageoff
	ldr		x2, [x3]
	cmp		x4, x2
	b.ne		Ldada_time_retry
	add		x5, x5, x4
Ldada_time_result:
	ldr		w2, [x1, CPU_PENDING_AST]
	cbnz		w2, Ldada_time_restore_slow
	mov		x0, x5
	ldr		x5, [sp, #16]
	ldp		x3, x4, [sp], #32
	ldp		x1, x2, [sp], #16
	ERET_NO_STRAIGHT_LINE_SPECULATION
Ldada_time_new_base:
	adrp		x3, EXT(mach_absolutetime_asleep)@page
	add		x3, x3, EXT(mach_absolutetime_asleep)@pageoff
	b		Ldada_time_retry
Ldada_time_restore_slow:
	ldr		x5, [sp, #16]
	ldp		x3, x4, [sp], #32
Ldada_time_slow:
	ldp		x1, x2, [sp], #16
#endif
