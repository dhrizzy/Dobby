# BZBZ

BZBZ is a 6-stage pipelined RISC-V CPU (RV32IM) written in Verilog. It comes with its own
assembler, a small instruction-set simulator to check it against, and a test script that throws
random programs at both and compares the results. It runs on a ULX3S board (Lattice ECP5) at
25 MHz and prints a greeting over the serial port.

## The core

It's an in-order IF / ID / EX / MEM1 / MEM2 / WB pipeline: the classic five stages plus MEM2,
which does nothing but register the word coming out of the data RAM.

- Results are forwarded from MEM1, MEM2 and WB, so back-to-back dependent instructions don't stall.
  A load followed straight away by an instruction that uses it costs two bubbles.
- Branches and jumps resolve in EX. It always predicts not-taken, so a taken branch costs 2 cycles.
- Multiply takes one cycle on the ECP5's DSP blocks. Divide is a 32-cycle restoring divider that
  holds EX until it's done. The awkward cases follow the spec: divide by zero, `INT_MIN / -1`, and
  every signed/unsigned `MULH` variant.
- `ecall`, `ebreak` and illegal instructions stop the core cleanly. Nothing behind them gets to
  write back.
- `cycle` and `instret` can be read with `csrr`.
- Instruction and data memory both have a one-cycle read latency, so they map straight onto block RAM.

## Numbers

On the ECP5-25F with Yosys and nextpnr it uses 4,322 LUTs (17%), 867 flip-flops, 32 block RAMs
(32 KiB) and 4 DSP multipliers, and closes timing at 43.9 MHz.

MEM2 is a trade. Without it, the longest path ran from the block RAM's output (5.8 ns
clock-to-out, since the RAM's own output register isn't used) through the load alignment and
sign extension into the register file, and Fmax was 34.7 MHz. Registering the RAM word first moved
Fmax to 43.9 MHz (+26%). The price is a second bubble after a load, so load-heavy code got a
little slower per clock: `sort` went from CPI 1.38 to 1.50, `primes` from 1.46 to 1.52. At the
higher clock that is still a net win.

| Program | Instructions | Cycles | CPI |
|---|---:|---:|---:|
| `sort`: insertion sort, 128 words | 36,532 | 54,727 | 1.50 |
| `primes`: sieve up to 1000 | 17,254 | 26,203 | 1.52 |
| `fib`: table + recursive fib(15) | 19,910 | 32,787 | 1.65 |
| `muldiv`: M extension edge cases | 1,400 | 9,684 | 6.92 |

`muldiv` is slow because it's mostly divides.

## Testing

Each test runs the same program on the RTL and on [`sw/bzbz_iss.py`](sw/bzbz_iss.py), a simple
reference simulator written from the ISA spec. Then it compares all 31 registers, a 1 KiB window
of memory, everything printed to the UART, and the number of instructions retired.

There are directed programs in [`sw/programs`](sw/programs) (recursion, sorting, a sieve, loads
and stores at every alignment, the M extension on awkward operands). There's also a random
program generator that leans on the things pipelines usually get wrong: chains of dependent
instructions, loads followed by uses, multiplies and divides mixed in, and branches and jumps.
1,000 random programs pass.

```bash
python tests/run_tests.py                       # directed programs + 200 random ones
python tests/run_tests.py --random 1000 --seed 7
```

You need [Icarus Verilog](https://steveicarus.github.io/iverilog/) on your PATH. The
[OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) has it.

## Writing programs

You don't need a GCC toolchain. [`sw/bzbz_asm.py`](sw/bzbz_asm.py) is a two-pass assembler for
RV32IM with labels, `.equ`, `.word`, `.byte`, `.string`, `.space`, `.align` and the common
pseudo-instructions (`li`, `la`, `call`, `ret`, `beqz`, `bgt`, `csrr` and so on).

```bash
python sw/bzbz_asm.py sw/programs/hello.S -o sw/images/hello.hex
python sw/bzbz_iss.py sw/images/hello.hex       # run it on the reference model
```

## On the board

`rtl/bzbz_top.v` puts the core on the ULX3S with 32 KiB of RAM, the LEDs, a UART transmitter and
a cycle counter. It boots `sw/images/demo.hex`, says hello at 115200 baud and runs a light chaser
on the LEDs. If the core ever hits an illegal instruction, all the LEDs come on.

| Address | |
|---|---|
| `0x0000_0000` to `0x0000_7FFF` | RAM |
| `0x8000_0000` | LEDs |
| `0x8000_0004` | UART: write sends a byte, bit 0 of a read means busy |
| `0x8000_0008` | cycle counter |

This is also a [Dobby](https://github.com/dhrizzy/Dobby) project. Open `bzbz.dobby` and hit
Simulate, or build and flash it from the command line:

```bash
dobby run bzbz.dobby sim synth pnr bitstream program
```

## Files

```
rtl/     bzbz_core.v is the pipeline; decode, alu, regfile, muldiv, ram, uart_tx, top
sim/     tb_bzbz.v loads a program, runs until ecall and dumps the state for the tests
sw/      assembler, reference simulator, programs/*.S and images/*.hex
tests/   run_tests.py
```

## What's missing

There are no interrupts, and exceptions just stop the core. Misaligned loads and stores don't trap
(the low address bits are ignored). There's no branch predictor either. The board still runs at the 25 MHz board clock;
a PLL would let it use the new 43.9 MHz.

It's also the CPU in [Hedwig](https://github.com/dhrizzy/Hedwig), where it drives the
[Clanker](https://github.com/dhrizzy/Clanker) matrix accelerator.

## License

MIT
