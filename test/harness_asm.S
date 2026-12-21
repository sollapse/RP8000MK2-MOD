        .syntax unified
        .cpu    cortex-m3
        .thumb

@ The test image's vector table: run_tests.py copies these 16 words over the
@ firmware's. Reset starts the harness; every exception reports a fault.
        .section .vectors, "a", %progbits
        .p2align 2
        .word   __stack_top
        .word   harness_reset
        .rept   14
        .word   harness_fault
        .endr

        .section .text.harness_reset, "ax", %progbits
        .global harness_reset
        .thumb_func
harness_reset:
        ldr     r0, =__stack_top
        mov     sp, r0
        ldr     r0, =__bss_start
        ldr     r1, =__bss_end
        movs    r2, #0
1:      cmp     r0, r1
        bhs     2f
        str     r2, [r0], #4
        b       1b
2:      bl      harness_main
        b       .

        .section .text.harness_fault, "ax", %progbits
        .global harness_fault
        .thumb_func
harness_fault:
        tst     lr, #4
        ite     eq
        mrseq   r0, msp
        mrsne   r0, psp
        b       fault_report

@ uint32_t call_firmware(uint32_t a0, uint32_t a1, uint32_t fn): calls the
@ firmware's function at fn (a Thumb address) with r0 = a0, r1 = a1, r2 and r3
@ from fw_args, and r4-r11 holding marks; stores the r0-r3 it returns in fw_out
@ (fw_result is its r0), and returns a bit for each of r4-r11 that came back
@ changed, and 0x100 if sp did. It saves r3 as well, so that the firmware runs
@ with sp 8-byte aligned, as AAPCS calls it.
        .section .text.call_firmware, "ax", %progbits
        .global call_firmware
        .thumb_func
call_firmware:
        push    {r3-r11, lr}
        mov     r12, r2
        ldr     r4, =0x44444444
        ldr     r5, =0x55555555
        ldr     r6, =0x66666666
        ldr     r7, =0x77777777
        ldr     r8, =0x88888888
        ldr     r9, =0x99999999
        ldr     r10, =0xAAAAAAAA
        ldr     r11, =0xBBBBBBBB
        ldr     r2, =saved_sp
        mov     r3, sp
        str     r3, [r2]
        ldr     r3, =fw_args
        ldr     r2, [r3]
        ldr     r3, [r3, #4]
        blx     r12
        ldr     r12, =fw_out
        stm     r12, {r0-r3}
        movs    r0, #0
        ldr     r1, =0x44444444
        cmp     r4, r1
        it      ne
        orrne   r0, r0, #0x01
        ldr     r1, =0x55555555
        cmp     r5, r1
        it      ne
        orrne   r0, r0, #0x02
        ldr     r1, =0x66666666
        cmp     r6, r1
        it      ne
        orrne   r0, r0, #0x04
        ldr     r1, =0x77777777
        cmp     r7, r1
        it      ne
        orrne   r0, r0, #0x08
        ldr     r1, =0x88888888
        cmp     r8, r1
        it      ne
        orrne   r0, r0, #0x10
        ldr     r1, =0x99999999
        cmp     r9, r1
        it      ne
        orrne   r0, r0, #0x20
        ldr     r1, =0xAAAAAAAA
        cmp     r10, r1
        it      ne
        orrne   r0, r0, #0x40
        ldr     r1, =0xBBBBBBBB
        cmp     r11, r1
        it      ne
        orrne   r0, r0, #0x80
        ldr     r1, =saved_sp
        ldr     r1, [r1]
        mov     r2, sp
        cmp     r2, r1
        it      ne
        orrne   r0, r0, #0x100
        pop     {r3-r11, pc}
        .ltorg

        .section .bss.call_firmware, "aw", %nobits
        .p2align 2
saved_sp:
        .space  4
        .global fw_out
        .global fw_result
fw_out:
fw_result:
        .space  16
        .global fw_args
fw_args:
        .space  8
