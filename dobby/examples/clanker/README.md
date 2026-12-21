# Clanker

Clanker is an 8x8 int8 systolic-array matrix engine in Verilog, the core of a small
neural-network accelerator. It multiplies an N x K matrix by a K x N one at 64
multiply-accumulates per cycle, then requantizes the int32 results for the next layer: add a
bias, arithmetic shift, optional ReLU, saturate to int8. A CPU drives it through memory-mapped
registers, and in DMA mode Clanker fetches its operands from RAM and writes the results back
itself.

It is the accelerator in [Hedwig](https://github.com/dhrizzy/Hedwig), next to the
[BZBZ](https://github.com/dhrizzy/BZBZ) RISC-V CPU. For an 8x64 by 64x8 multiply there:

| | Cycles |
|---|---:|
| CPU, optimised loop | 31,421 |
| Clanker, CPU copies operands in and results out | 4,179 |
| Clanker, DMA | 437 |

The array itself needs 99 of those cycles. With the CPU doing the copying, nearly all the time
goes on one store per four bytes; DMA moves a word per cycle, which makes the job 71 times faster
than the optimised CPU loop.

## How it works

- **Output-stationary systolic array** (`clanker_array.v`, `clanker_pe.v`): each PE keeps one
  int32 accumulator, and the operands move right and down one PE per cycle.
- **Skew** (`clanker_skew.v`): row i of A and column j of B are delayed by i and j cycles, so
  `A[i][k]` and `B[k][j]` reach PE (i, j) in the same cycle. After K + 2N - 2 cycles every PE
  holds its dot product.
- **Operand banks** (`clanker_bank.v`): one per row of A and one per column of B, four int8
  values per 32-bit write, one element per cycle out to the array.
- **Post-processing** (`clanker.v`): the results drain one row per cycle through
  `(C + bias[j]) >>> shift`, ReLU and saturation, in a 2-stage pipeline. Doing that on the read
  path instead held Fmax at 41 MHz.
- **DMA** (`clanker.v`): start with CTRL bit 2 set and Clanker reads A and B from RAM through its
  master port (one word per cycle, straight into the banks), runs the array, and writes the 64
  int32 results to RAM. While it runs it owns the RAM's data port, so the CPU must only talk to
  Clanker until `done`. Hedwig's simulation flags any CPU access to RAM in that window.

An array run takes K + 3N + 2 cycles. In DMA mode add 2N * ceil(K/4) cycles of reads and
N * N writes, plus a few cycles of hand-off.

## Numbers (ECP5-85F, Yosys + nextpnr)

It uses 13,139 LUTs (15%), 4,914 flip-flops, 64 DSP multipliers (one per PE) and 16 block RAMs
for the operand banks (K up to 256), and closes timing at 50.4 MHz.

Over the testbench's random runs it does 53.45 multiply-accumulates per cycle in host mode
(array time only; the peak is 64) and 11.10 in DMA mode, where the transfers are counted too.

## Register map

Every read returns one cycle after the request, the same bus contract as BZBZ.

| Offset | Name | | |
|---|---|---|---|
| `0x0000` | CTRL | W | bit 0 start, bit 1 ReLU, bit 2 DMA |
| `0x0004` | STATUS | R | bit 0 busy, bit 1 done |
| `0x0008` | K | RW | reduction length, 1 to 256 |
| `0x000C` | SHIFT | RW | requantize shift, 0 to 31 |
| `0x0010` | CYCLES | R | length of the last run, transfers included |
| `0x0014` | INFO | R | `{KMAX, N}` |
| `0x0018` | A_ADDR | RW | DMA: RAM address of A, row-major, ceil(K/4) words per row |
| `0x001C` | B_ADDR | RW | DMA: RAM address of B, column-major, ceil(K/4) words per column |
| `0x0020` | C_ADDR | RW | DMA: RAM address for C, 64 int32, row-major |
| `0x0100` | BIAS[j] | RW | int32 per output column |
| `0x1000` | A | W | row i, elements k to k+3 at word `i*64 + k/4` |
| `0x2000` | B | W | column j, elements k to k+3 at word `j*64 + k/4` |
| `0x3000` | C | R | int32 `C[i][j]` at word `i*8 + j` |
| `0x4000` | Q | R | int8 result, sign-extended, at word `i*8 + j` |

## Testing

`sim/tb_clanker.v` drives Clanker only over its bus, as a CPU would, with a RAM on the DMA port,
and checks every int32 and int8 result against a plain integer model. The corner cases (K = 1,
K = 256, all operands -128 for the largest possible sums, odd K, ReLU, saturation both ways, a
shift of 31) run once in host mode and once in DMA mode, and the random runs alternate.

```bash
python tests/run_tests.py    # 12 directed + 200 random matrix multiplies
```

You need Icarus Verilog on your PATH (the
[OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) has it).

It's also a [Dobby](https://github.com/dhrizzy/Dobby) project: open `clanker.dobby` to simulate,
look at the schematic, or run synthesis and place & route.

```bash
dobby run clanker.dobby sim synth pnr
```

## Files

```
rtl/     clanker.v (registers, sequencer, DMA, post-processing), array, pe, skew, bank
sim/     tb_clanker.v: bus-level testbench, host and DMA modes
tests/   run_tests.py
```

## License

MIT
