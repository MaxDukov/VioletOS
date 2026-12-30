/* albus probe v2 — AArch64 entry stub for Moto Z2 Play (MSM8953).
 * Entered from aboot with MMU/D-cache off, x0 = physical address of DTB.
 * Writes a diagnostic log into ramoops (0xef000000) and paints the
 * bootloader framebuffer (0x90001000), then resets via PSCI.
 */
    .section .text.head, "ax"
    .globl _start
_start:
    b       entry
    .long   0
    .quad   0                       // text_offset
    .quad   _image_end - _start     // image_size
    .quad   0xa                     // LE, 4K pages, place anywhere
    .quad   0, 0, 0
    .ascii  "ARM\x64"
    .long   0

entry:
    msr     daifset, #0xf
    mov     x19, x0                 // DTB
    mrs     x20, CurrentEL
    mrs     x21, MIDR_EL1
    mrs     x22, MPIDR_EL1
    mrs     x23, ID_AA64MMFR0_EL1
    mrs     x24, CNTFRQ_EL0

    /* Install vectors so a fault logs instead of hanging silently. */
    adr     x0, vectors
    mrs     x1, CurrentEL
    cmp     x1, #(2 << 2)
    b.ne    1f
    msr     vbar_el2, x0
    b       2f
1:  msr     vbar_el1, x0
2:  isb

    /* Stack */
    adrp    x0, _stack_top
    add     x0, x0, :lo12:_stack_top
    mov     sp, x0

    /* Zero .bss */
    adrp    x0, _bss_start
    add     x0, x0, :lo12:_bss_start
    adrp    x1, _bss_end
    add     x1, x1, :lo12:_bss_end
3:  cmp     x0, x1
    b.hs    4f
    str     xzr, [x0], #8
    b       3b
4:
    mov     x0, x19
    mov     x1, x20
    mov     x2, x21
    mov     x3, x22
    mov     x4, x23
    mov     x5, x24
    bl      probe_main

    bl      psci_reset
5:  wfe
    b       5b

    .balign 2048
vectors:
    .rept   16
    b       fault
    .balign 128
    .endr

fault:
    mrs     x0, CurrentEL
    lsr     x0, x0, #2
    cmp     x0, #2
    b.ne    1f
    mrs     x1, esr_el2
    mrs     x2, elr_el2
    mrs     x3, far_el2
    b       2f
1:  mrs     x1, esr_el1
    mrs     x2, elr_el1
    mrs     x3, far_el1
2:  bl      probe_fault
3:  wfe
    b       3b

    .globl psci_reset
psci_reset:
    ldr     x0, =0x84000009         // PSCI_0_2_FN_SYSTEM_RESET
    smc     #0
    ret

    .globl read_cntvct
read_cntvct:
    mrs     x0, CNTVCT_EL0
    ret

    .globl read_gicd_typer
read_gicd_typer:
    ldr     x0, =0x0b000000         // GICD base
    ldr     w0, [x0]
    ret
