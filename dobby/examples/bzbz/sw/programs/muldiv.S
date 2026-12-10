# Every M-extension instruction over a set of awkward operands (zero, one, minus one,
# INT_MIN, INT_MAX, ...). Results go to memory and are compared against the reference model.
        .equ OUT, 0x6000

start:  li    s0, OUT
        la    s1, operands
        li    s2, 7              # number of operands
        li    t0, 0              # i
loop_i: li    t1, 0              # j
loop_j: slli  t2, t0, 2
        add   t2, s1, t2
        lw    a0, 0(t2)
        slli  t2, t1, 2
        add   t2, s1, t2
        lw    a1, 0(t2)
        mul    t3, a0, a1
        sw     t3, 0(s0)
        mulh   t3, a0, a1
        sw     t3, 4(s0)
        mulhsu t3, a0, a1
        sw     t3, 8(s0)
        mulhu  t3, a0, a1
        sw     t3, 12(s0)
        div    t3, a0, a1
        sw     t3, 16(s0)
        divu   t3, a0, a1
        sw     t3, 20(s0)
        rem    t3, a0, a1
        sw     t3, 24(s0)
        remu   t3, a0, a1
        sw     t3, 28(s0)
        div    t4, a0, a1        # back-to-back divides with a dependent use
        add    t4, t4, t3
        sw     t4, 32(s0)
        addi   s0, s0, 36
        addi   t1, t1, 1
        blt    t1, s2, loop_j
        addi   t0, t0, 1
        blt    t0, s2, loop_i
        ecall

operands:
        .word 0, 1, -1, 0x80000000, 0x7fffffff, 7, -13
