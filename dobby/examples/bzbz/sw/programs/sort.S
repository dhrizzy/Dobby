# Insertion sort of 128 pseudo-random words, then a pass that checks the order.
# a0 = 1 when the array came out sorted.
        .equ ARRAY, 0x6000
        .equ N, 128

start:  li    s0, ARRAY
        li    s1, N
        li    t0, 12345          # LCG seed
        li    t5, 1103515245
        li    t6, 12345
        mv    t1, s0
        mv    t2, s1
fill:   mul   t0, t0, t5
        add   t0, t0, t6
        srai  t3, t0, 3          # keep some negative values
        sw    t3, 0(t1)
        addi  t1, t1, 4
        addi  t2, t2, -1
        bnez  t2, fill

        li    t1, 1              # i
outer:  bge   t1, s1, check
        slli  t2, t1, 2
        add   t2, s0, t2
        lw    t3, 0(t2)          # key
        addi  t4, t1, -1         # j
inner:  bltz  t4, place
        slli  t5, t4, 2
        add   t5, s0, t5
        lw    t6, 0(t5)
        ble   t6, t3, place
        sw    t6, 4(t5)
        addi  t4, t4, -1
        j     inner
place:  addi  t5, t4, 1
        slli  t5, t5, 2
        add   t5, s0, t5
        sw    t3, 0(t5)
        addi  t1, t1, 1
        j     outer

check:  li    a0, 1
        mv    t1, s0
        addi  t2, s1, -1
chk:    lw    t3, 0(t1)
        lw    t4, 4(t1)
        ble   t3, t4, ok
        li    a0, 0
ok:     addi  t1, t1, 4
        addi  t2, t2, -1
        bnez  t2, chk
        ecall
