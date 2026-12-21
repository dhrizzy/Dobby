# Interrupts: a timer interrupt, then the external line, each handled once.
# The handler records mcause in the data window; the final registers do not depend on when
# the interrupts land, so the RTL and the reference model can be compared exactly.

        .equ MTIME,    0x80000010
        .equ MTIMECMP, 0x80000018
        .equ IRQ,      0x80000020     # testbench external interrupt line

        li    s0, 0x6000
        la    t0, handler
        csrw  mtvec, t0

        li    t1, MTIME               # timer: fire 200 ticks from now
        lw    t2, 0(t1)
        addi  t2, t2, 200
        li    t1, MTIMECMP
        sw    zero, 4(t1)             # high word first: {0, 0xffffffff} is still out of reach
        sw    t2, 0(t1)
        li    t0, 0x80
        csrw  mie, t0                 # MTIE
        csrrsi x0, mstatus, 8         # MIE
wait_t: lw    t0, 0(s0)
        beqz  t0, wait_t

        li    t0, 0x800
        csrw  mie, t0                 # MEIE
        li    t1, IRQ
        li    t0, 1
        sw    t0, 0(t1)               # raise the external line
wait_e: lw    t0, 4(s0)
        beqz  t0, wait_e

        csrrci x0, mstatus, 8
        csrw  mtvec, zero
        lw    a0, 0(s0)               # 0x80000007
        lw    a1, 4(s0)               # 0x8000000b
        ecall

handler:
        csrr  t3, mcause
        li    t4, 0x80000007
        bne   t3, t4, h_ext
        li    t1, MTIMECMP
        li    t2, -1
        sw    t2, 4(t1)               # push the compare value out of reach
        sw    t3, 0(s0)
        mret
h_ext:  li    t1, IRQ
        sw    zero, 0(t1)             # acknowledge: drop the line
        sw    t3, 4(s0)
        mret
