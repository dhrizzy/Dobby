# Board demo for the ULX3S: greet over the UART, then run a light chaser on the LEDs forever.
# (Never halts, so the test runner skips it - see tests/run_tests.py.)
        .equ LED,    0x80000000
        .equ UART,   0x80000004
        .equ CYCLES, 0x80000008
        .equ STEP,   2500000          # 100 ms at 25 MHz

start:  li    sp, 0x5ff0
        la    s0, greeting
greet:  lbu   a0, 0(s0)
        beqz  a0, chase
        li    t0, UART
wait:   lw    t1, 0(t0)
        bnez  t1, wait
        sw    a0, 0(t0)
        addi  s0, s0, 1
        j     greet

chase:  li    s1, 1               # lit LED
        li    s2, 1               # direction: 1 = left
        li    s3, LED
        li    s4, CYCLES
        li    s5, STEP
next:   sw    s1, 0(s3)
        lw    t0, 0(s4)
delay:  lw    t1, 0(s4)
        sub   t1, t1, t0
        bltu  t1, s5, delay
        beqz  s2, go_right
        slli  s1, s1, 1
        li    t2, 0x80
        bne   s1, t2, next
        li    s2, 0
        j     next
go_right:
        srli  s1, s1, 1
        li    t2, 1
        bne   s1, t2, next
        li    s2, 1
        j     next

greeting:
        .string "BZBZ says hi! RV32IM, 5 stages, running on your ULX3S.\r\n"
