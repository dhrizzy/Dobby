# Says hello over the UART and prints the first Fibonacci numbers in decimal.
        .equ LED,  0x80000000
        .equ UART, 0x80000004

start:  li    sp, 0x5ff0
        la    a0, greeting
        call  puts
        li    s0, 0
        li    s1, 1
        li    s2, 20
fibs:   mv    a0, s0
        call  print_uint
        li    a0, 32
        call  putc
        add   t0, s0, s1
        mv    s0, s1
        mv    s1, t0
        addi  s2, s2, -1
        bnez  s2, fibs
        li    a0, 10
        call  putc
        li    t0, LED
        li    t1, 0xa5
        sw    t1, 0(t0)
        ecall

# void putc(char c): wait until the transmitter is free, then send
putc:   li    t0, UART
putc_w: lw    t1, 0(t0)
        bnez  t1, putc_w
        sw    a0, 0(t0)
        ret

# void puts(const char *s)
puts:   addi  sp, sp, -8
        sw    ra, 4(sp)
        sw    s0, 0(sp)
        mv    s0, a0
puts_l: lbu   a0, 0(s0)
        beqz  a0, puts_d
        call  putc
        addi  s0, s0, 1
        j     puts_l
puts_d: lw    s0, 0(sp)
        lw    ra, 4(sp)
        addi  sp, sp, 8
        ret

# void print_uint(unsigned n): digits come out of remu/divu by 10 in reverse, so buffer them
print_uint:
        addi  sp, sp, -24
        sw    ra, 20(sp)
        mv    t2, sp             # digit buffer (12 bytes)
        li    t3, 10
pu_div: remu  t4, a0, t3
        addi  t4, t4, 48
        sb    t4, 0(t2)
        addi  t2, t2, 1
        divu  a0, a0, t3
        bnez  a0, pu_div
pu_out: addi  t2, t2, -1
        lbu   a0, 0(t2)
        sw    t2, 16(sp)
        call  putc
        lw    t2, 16(sp)
        bne   t2, sp, pu_out
        lw    ra, 20(sp)
        addi  sp, sp, 24
        ret

greeting:
        .string "Hello from BZBZ, a 5-stage RV32IM core!\n"
