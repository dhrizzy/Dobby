# Fibonacci two ways: an iterative table and a naive recursive call tree.
# The recursion hammers jal/jalr, the stack and load-use hazards.
        .equ TABLE, 0x6000

start:  li    sp, 0x5ff0
        li    s0, TABLE
        li    t0, 0              # fib(n-2)
        li    t1, 1              # fib(n-1)
        li    t2, 25             # entries
        mv    t3, s0
table:  sw    t0, 0(t3)
        add   t4, t0, t1
        mv    t0, t1
        mv    t1, t4
        addi  t3, t3, 4
        addi  t2, t2, -1
        bnez  t2, table

        li    a0, 15
        call  fib                # a0 = fib(15) = 610
        sw    a0, 100(s0)
        ecall

# int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }
fib:    li    t0, 2
        blt   a0, t0, fib_done
        addi  sp, sp, -12
        sw    ra, 8(sp)
        sw    s1, 4(sp)
        sw    a0, 0(sp)
        addi  a0, a0, -1
        call  fib
        mv    s1, a0
        lw    a0, 0(sp)
        addi  a0, a0, -2
        call  fib
        add   a0, a0, s1
        lw    s1, 4(sp)
        lw    ra, 8(sp)
        addi  sp, sp, 12
fib_done:
        ret
