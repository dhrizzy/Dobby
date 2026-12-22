# BZBZ

BZBZ is a 6-stage pipelined RISC-V CPU (RV32IM with Zicsr and machine-mode traps) written in
Verilog. It comes with its own assembler, a small instruction-set simulator to check it against,
a test script that throws random programs at both and compares the results, and a GCC flow that
runs CoreMark at 2.42 CoreMark/MHz. It passes riscv-arch-test (47/47) and riscv-formal (52/52). It runs on a ULX3S board (Lattice ECP5) at 40 MHz and prints
a greeting over the serial port.

## The core

It's an in-order IF / ID / EX / MEM1 / MEM2 / WB pipeline: the classic five stages plus MEM2,
which does nothing but register the word coming out of the data RAM.

- Results are forwarded from MEM1, MEM2 and WB, so back-to-back dependent instructions don't stall.
  A load followed straight away by an instruction that uses it costs two bubbles.
- Branches and jumps resolve in EX. It always predicts not-taken, so a taken branch costs 2 cycles.
- Multiply takes one cycle on the ECP5's DSP blocks. Divide is a 32-cycle restoring divider that
  holds EX until it's done. The awkward cases follow the spec: divide by zero, `INT_MIN / -1`, and
  every signed/unsigned `MULH` variant.
- Machine-mode traps, taken precisely in EX: illegal instruction, `ecall`, `ebreak`, misaligned
  loads, stores and jump targets, a timer interrupt and one external interrupt input. The CSRs are
  `mstatus`, `mie`, `mip`, `mtvec`, `mepc`, `mcause`, `mtval`, `mscratch`, `misa`, `mhartid` and
  the counters, with the full Zicsr instruction set and `mret`. Nothing behind a trapping
  instruction gets to write back.
- With `mtvec` left at 0 (no handler installed) a trap stops the core instead: `ecall` and
  `ebreak` halt it, anything else halts it and raises `trap`. The test programs end that way.
- Instruction memory has a one-cycle read latency, so it maps straight onto block RAM. The data
  port is a pipelined Wishbone-style bus with one request outstanding: a request is taken when
  `stb && !stall`, and `ack` brings the answer any number of cycles later. While it waits the
  whole pipeline holds still. A slave that never stalls and answers in the next cycle, like block
  RAM, costs nothing extra, and a slow one (Hedwig's SDRAM) just takes longer.

## Numbers

On the ECP5-25F with Yosys and nextpnr the board build (core, RAM, UART, timer) uses 4,721 LUTs
(19%), 1,236 flip-flops, 32 block RAMs (32 KiB) and 4 DSP multipliers, and closes timing at
43.4 MHz. The board runs it at 40 MHz from the ECP5 PLL.

MEM2 is a trade. Without it, the longest path ran from the block RAM's output (5.8 ns
clock-to-out, since the RAM's own output register isn't used) through the load alignment and
sign extension into the register file, and Fmax was 34.7 MHz. Registering the RAM word first moved
Fmax to 43.9 MHz (+26%; both figures are from before traps were added). The price is a second bubble after a load, so load-heavy code got a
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
and stores at every alignment, the M extension on awkward operands, and `irq.S`, which takes a
timer and an external interrupt). There's also a random program generator that leans on the
things pipelines usually get wrong: chains of dependent instructions, loads followed by uses,
multiplies and divides mixed in, and branches and jumps. Half the random programs also install a
trap handler and sprinkle in misaligned accesses, illegal instructions, `ebreak`, jumps to
misaligned targets and CSR reads and writes; the handler folds `mcause`, `mtval` and `mepc` into
registers, so the comparison checks every trap too. A quarter of the runs also put random wait
states on the data bus (requests stalled, answers held back), and every directed program runs
once with them as well: the results must not change. 2,000 random programs pass over two seeds.

`irq.S` is compared on registers and memory but not on instruction count: the RTL's timer
counts cycles and the reference model's counts instructions, so the interrupt lands at a
different point in the wait loop.

```bash
python tests/run_tests.py                       # directed programs + 200 random ones
python tests/run_tests.py --random 1000 --seed 7
```

You need [Icarus Verilog](https://steveicarus.github.io/iverilog/) on your PATH. The
[OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) has it.

## Formal verification

[`formal/`](formal) connects BZBZ to [riscv-formal](https://github.com/YosysHQ/riscv-formal)
through an RVFI port (compiled in only under `RISCV_FORMAL`). The wrapper leaves every input to
the solver, including random bus stalls and late answers. `formal/run.sh` fetches riscv-formal
at a pinned commit and runs the RV32IM instruction checks plus the register, PC, causality,
uniqueness and illegal-instruction checks with SymbiYosys (all in OSS CAD Suite). Multiply and
divide are checked with riscv-formal's ALTOPS stand-ins, which leaves the arithmetic to the
simulation tests and proves the pipeline around it.

```bash
bash formal/run.sh 8          # Linux or WSL; prints one line per failing check and a total
bash formal/run.sh 8 bus      # the same with random bus stalls and late answers (much slower)
```

All 52 checks pass (`riscv-formal: 52 passed, 0 failed`, about 30 seconds on 12 cores): every
RV32IM instruction to depth 24, register-file consistency to depth 16, PC forward and backward,
causality, uniqueness, illegal instructions, and a cover check that confirms instructions really
retire. This run uses a data bus that answers in one cycle, like block RAM.

`formal/run.sh 8 bus` repeats the instruction, register and causality checks with the solver
free to stall any request and hold back any answer, to depth 16: all 47 pass
(`riscv-formal: 47 passed, 0 failed`, about 5 minutes on 12 cores).

## Compliance tests

[`archtest/`](archtest) runs the official [riscv-arch-test](https://github.com/riscv-non-isa/riscv-arch-test)
suite (3.9.1) through RISCOF, with the [Sail](https://github.com/riscv/sail-riscv) model as the
reference: each test is compiled with GCC, run on the RTL, and its signature compared with Sail's.
All 47 RV32I and M tests pass.

```bash
bash archtest/run.sh          # needs riscof, sail_riscv_sim, a RISC-V GCC, Icarus Verilog
```

The suite's `LA()` macro pads with compressed `c.nop`s, which a core without the C extension
can't execute, so `run.sh` patches that one macro to pad with ordinary nops before running.
Sail runs the same patched source.

## Writing programs

You don't need a GCC toolchain. [`sw/bzbz_asm.py`](sw/bzbz_asm.py) is a two-pass assembler for
RV32IM with labels, `.equ`, `.word`, `.byte`, `.string`, `.space`, `.align` and the common
pseudo-instructions (`li`, `la`, `call`, `ret`, `beqz`, `bgt`, `csrr` and so on).

```bash
python sw/bzbz_asm.py sw/programs/hello.S -o sw/images/hello.hex
python sw/bzbz_iss.py sw/images/hello.hex       # run it on the reference model
```

## C and CoreMark

[`sw/c`](sw/c) has a startup file, a linker script and `build.py`, which compiles C with a RISC-V
GCC (`riscv-none-elf-gcc` from xPack, or `riscv64-unknown-elf-gcc`) for `-march=rv32im_zicsr`.

[`sw/c/coremark`](sw/c/coremark) is a port of EEMBC CoreMark. `run.py` fetches CoreMark 1.01,
builds it with GCC 15.2 at `-O2`, runs it on the RTL in simulation and checks its four CRCs
against the published values for the 2K performance run:

```bash
python sw/c/coremark/run.py --iterations 20
# 12456 bytes, 20 iterations in 8255699 cycles: 2.423 CoreMark/MHz (CRCs validated)
```

That is 2.42 CoreMark/MHz. It is not an official CoreMark score: those need a run of at least
10 seconds, which a simulation can't do in reasonable time, so CoreMark itself prints "Errors
detected" for that reason alone.

## On the board

`rtl/bzbz_top.v` puts the core on the ULX3S with 32 KiB of RAM, the LEDs, a UART transmitter, a
cycle counter and the machine timer, clocked at 40 MHz by the ECP5 PLL in `ip/pll.v` (made with
Dobby's Clocking Wizard, which runs `ecppll`). It boots `sw/images/demo.hex`, says hello at 115200 baud and runs a light chaser
on the LEDs. If the core ever hits an illegal instruction, all the LEDs come on.

| Address | |
|---|---|
| `0x0000_0000` to `0x0000_7FFF` | RAM |
| `0x8000_0000` | LEDs |
| `0x8000_0004` | UART: write sends a byte, bit 0 of a read means busy |
| `0x8000_0008` | cycle counter |
| `0x8000_0010` to `0x8000_001C` | machine timer: `mtime`, `mtimecmp` |

This is also a [Dobby](https://github.com/dhrizzy/Dobby) project. Open `bzbz.dobby` and hit
Simulate, or build and flash it from the command line:

```bash
dobby run bzbz.dobby sim synth pnr bitstream program
```

## Files

```
rtl/     bzbz_core.v is the pipeline; decode, alu, regfile, muldiv, ram, uart_tx, timer, top
sim/     tb_bzbz.v loads a program, runs until ecall and dumps the state for the tests
sw/      assembler, reference simulator, programs/*.S, images/*.hex, c/ (GCC flow, CoreMark)
tests/   run_tests.py
```

## What's missing

No user mode or privilege levels beyond machine mode, no vectored `mtvec`, and no branch
predictor. Writes to `mcycle` and `minstret` are ignored.

It's also the CPU in [Hedwig](https://github.com/dhrizzy/Hedwig), where it drives the
[Clanker](https://github.com/dhrizzy/Clanker) matrix accelerator.

## License

MIT
