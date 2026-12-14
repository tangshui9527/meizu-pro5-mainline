/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Minimal arm64 Linux reboot(2) wrapper. BusyBox 1.37's reboot applet does
 * not pass its trailing target to LINUX_REBOOT_CMD_RESTART2, so this helper
 * sends the supplied target string directly to the kernel.
 */
	.section .text
	.global _start
	.type _start, %function
_start:
	ldr	x4, [sp]
	cmp	x4, #2
	b.ne	.Lusage

	/* Flush all mounted filesystems before requesting a direct reboot. */
	mov	x8, #81		/* __NR_sync on arm64 */
	svc	#0

	ldr	x3, [sp, #16]

	/* LINUX_REBOOT_MAGIC1, MAGIC2, CMD_RESTART2, __NR_reboot (arm64). */
	movz	x0, #0xdead
	movk	x0, #0xfee1, lsl #16
	movz	x1, #0x1969
	movk	x1, #0x2812, lsl #16
	movz	x2, #0xc3d4
	movk	x2, #0xa1b2, lsl #16
	mov	x8, #142
	svc	#0

	adr	x1, .Lfailed_msg
	mov	x2, #(.Lfailed_msg_end - .Lfailed_msg)
	b	.Lwrite_error

.Lusage:
	adr	x1, .Lusage_msg
	mov	x2, #(.Lusage_msg_end - .Lusage_msg)
.Lwrite_error:
	mov	x0, #2
	mov	x8, #64
	svc	#0
	mov	x0, #1
	mov	x8, #93
	svc	#0
.Lstop:
	wfe
	b	.Lstop

.Lusage_msg:
	.ascii	"usage: pro5-reboot TARGET (for Fastboot: fastboot)\n"
.Lusage_msg_end:
.Lfailed_msg:
	.ascii	"pro5-reboot: reboot syscall returned\n"
.Lfailed_msg_end:
	.size _start, . - _start
