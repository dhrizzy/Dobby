# BZBZ

A 5-stage pipelined **RISC-V RV32IM** CPU in Verilog, with its own assembler, a reference
instruction-set simulator, and a random-program test bench that checks the RTL against it.
It runs on a ULX3S (Lattice ECP5) at 25 MHz and says hi over the serial port.



## Features

- **RV32I + M** (multiply/divide), plus the read-only `cycle`/`instret` counters
- Classic 5-stage in-order pipeline: **IF → ID → EX → MEM → WB**
- **Full forwarding** from MEM and WB; a load followed by a dependent instruction costs one bubble
- Branches resolve in EX, predict-not-taken, **2-cycle penalty** when taken
- **Single-cycle multiplier** on the FPGA DSP blocks, **32-cycle restoring divider** that stalls EX
- Correct RISC-V corner cases: division by zero, `INT_MIN / -1`, all `MULH*` signedness variants
- **Precise stop** on `ecall` / `ebreak` / illegal instructions: nothing younger ever commits
- Synchronous instruction and data ports, so the memory maps straight onto block RAM

## Results (ULX3S, ECP5-25F, Yosys + nextpnr)

| | |
|---|---|
| Logic | 4,456 LUT4 (18 %), 790 FF (3 %) |
| Memory | 32 KiB in 32 DP16KD block RAMs |
| DSP | 4 MULT18X18D (the 32×32 multiplier) |
| Fmax | ~31 MHz (board clock 25 MHz) |

| Program | Instructions | Cycles | CPI |
|---|---:|---:|---:|
| `sort` – insertion sort of 128 words | 36,532 | 50,371 | 1.38 |
| `primes` – sieve below 1000 | 17,254 | 25,174 | 1.46 |
| `fib` – table + recursive fib(15) | 19,910 | 30,814 | 1.55 |
| `muldiv` – every M instruction on edge cases | 1,400 | 9,634 | 6.88 (divider-bound) |

## Verification

The RTL is never trusted on its own: every test runs the same program on the core and on
[`sw/bzbz_iss.py`](sw/bzbz_iss.py), a small instruction-set simulator written straight from the ISA
manual, and compares **all 31 registers, a 1 KiB data window, the UART output and the retired
instruction count**.

- **Directed programs** in [`sw/programs`](sw/programs): recursion, sorting, a byte-array sieve,
  sign-extending loads at every alignment, and the M extension over awkward operands.
- **Random programs**: [`tests/run_tests.py`](tests/run_tests.py) generates programs full of
  back-to-back dependent ALU ops, multiplies and divides, loads and stores of every width, and
  forward branches and jumps, then diffs RTL against the model. 600 random programs pass with seed 42.

```bash
python tests/run_tests.py                 # directed + 200 random programs
python tests/run_tests.py --random 1000 --seed 7
```

Needs [Icarus Verilog](https://steveicarus.github.io/iverilog/) (e.g. from OSS CAD Suite).

## Writing programs

There is no GCC dependency: [`sw/bzbz_asm.py`](sw/bzbz_asm.py) is a two-pass assembler for the whole
RV32IM set with labels, `.equ`, `.word/.byte/.string/.space/.align` and the usual pseudo-instructions
(`li`, `la`, `call`, `ret`, `beqz`, `bgt`, `csrr`, …).

```bash
python sw/bzbz_asm.py sw/programs/hello.S -o sw/images/hello.hex
python sw/bzbz_iss.py sw/images/hello.hex        # run it on the reference model
```

## On the board

`rtl/bzbz_top.v` wraps the core for the ULX3S: 32 KiB RAM, LEDs, a UART transmitter and a
cycle counter. It boots `sw/images/demo.hex`, prints a greeting at 115200 baud and runs a light
chaser on the LEDs. All LEDs light up if the core ever hits an illegal instruction.

| Address | |
|---|---|
| `0x0000_0000 – 0x0000_7FFF` | RAM (program + data) |
| `0x8000_0000` | LEDs (write) |
| `0x8000_0004` | UART: write a byte / read bit 0 = busy |
| `0x8000_0008` | cycle counter (read) |

The repository is a [Dobby](https://github.com/dhrizzy/Dobby) project: open `bzbz.dobby` and
press *Simulate*, or build and flash from the command line:

```bash
dobby run bzbz.dobby sim synth pnr bitstream program
```

## Layout

```
rtl/      bzbz_core.v (pipeline), decode, alu, regfile, muldiv, ram, uart_tx, top
sim/      tb_bzbz.v - loads a program, runs to ecall, dumps state for the tests
sw/       assembler, reference ISS, programs/*.S, images/*.hex
tests/    run_tests.py - directed + random differential testing
```

## Not (yet) in here

Interrupts and exceptions beyond stopping the core, misaligned-access traps (low address bits
are ignored for words/halves), and a branch predictor. The next step would be a small BTB and
splitting the multiplier over two stages to push Fmax up.

## License

MIT
