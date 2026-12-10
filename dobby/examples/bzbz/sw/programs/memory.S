# Byte and halfword accesses: every alignment, signed and unsigned loads.
        .equ OUT, 0x6000

start:  li    s0, OUT
        li    t0, 0x8081f2e3
        sw    t0, 0(s0)
        lb    a0, 0(s0)
        lb    a1, 1(s0)
        lb    a2, 2(s0)
        lb    a3, 3(s0)
        lbu   a4, 0(s0)
        lbu   a5, 3(s0)
        lh    a6, 0(s0)
        lh    a7, 2(s0)
        lhu   s2, 0(s0)
        lhu   s3, 2(s0)
        li    t1, 0x5a
        sb    t1, 5(s0)
        li    t1, 0xbeef
        sh    t1, 10(s0)
        sb    t1, 15(s0)
        lw    s4, 4(s0)
        lw    s5, 8(s0)
        lw    s6, 12(s0)
        add   s7, a0, a1         # load-use right after a load
        ecall
