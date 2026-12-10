# Sieve of Eratosthenes over a byte array. a0 = number of primes below 1000 (168).
        .equ SIEVE, 0x6000
        .equ LIMIT, 1000

start:  li    s0, SIEVE
        li    s1, LIMIT
        li    t0, 0
clear:  add   t1, s0, t0
        sb    zero, 0(t1)
        addi  t0, t0, 1
        blt   t0, s1, clear

        li    t0, 2              # p
sieve:  mul   t1, t0, t0
        bge   t1, s1, count
        add   t2, s0, t0
        lbu   t3, 0(t2)
        bnez  t3, next_p         # already crossed out
mark:   add   t2, s0, t1
        li    t3, 1
        sb    t3, 0(t2)
        add   t1, t1, t0
        blt   t1, s1, mark
next_p: addi  t0, t0, 1
        j     sieve

count:  li    a0, 0
        li    t0, 2
cnt:    add   t1, s0, t0
        lbu   t2, 0(t1)
        seqz  t2, t2
        add   a0, a0, t2
        addi  t0, t0, 1
        blt   t0, s1, cnt
        ecall
