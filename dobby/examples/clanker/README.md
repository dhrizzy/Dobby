# Clanker

An **8×8 int8 systolic-array matrix engine** in Verilog: the core of a small neural-network
accelerator. It multiplies an *N×K* matrix by a *K×N* one at **64 multiply-accumulates per cycle**,
then requantizes the int32 results for the next layer (bias, arithmetic shift, ReLU, saturate to
int8). A CPU drives it through a handful of memory-mapped registers.

It is the accelerator half of [Hedwig](https://github.com/dhrizzy/Hedwig), where the
[BZBZ](https://github.com/dhrizzy/BZBZ) RISC-V core uses it to run a matrix multiply **451× faster**
than doing the same work in software.

```
             B[k][0]  B[k][1]  ...  B[k][7]        (each column delayed by its index)
                 |        |             |
   A[0][k] --> [PE] --> [PE] --> ... --> [PE]       every PE:  acc += a * b
   A[1][k] --> [PE] --> [PE] --> ... --> [PE]                  pass a right, b down
     ...         |        |             |
   A[7][k] --> [PE] --> [PE] --> ... --> [PE]
   (each row delayed by its index)               PE[i][j] ends up holding C[i][j]
```

## How it works

- **Output-stationary systolic array** (`clanker_array.v`, `clanker_pe.v`): each PE keeps one
  int32 accumulator. Operands march right and down one PE per cycle.
- **Skew** (`clanker_skew.v`): row *i* of A and column *j* of B are delayed by *i* and *j* cycles,
  so `A[i][k]` and `B[k][j]` arrive at PE *(i, j)* in the same cycle. After `K + 2N − 2` cycles
  every PE holds its dot product.
- **Operand banks** (`clanker_bank.v`): one per row of A and one per column of B. The host writes
  four int8 values per 32-bit store; the array side reads one element per cycle.
- **Post-processing pipeline** (`clanker.v`): after the array finishes, results are drained one
  row per cycle through `(C + bias[j]) >>> shift → ReLU → saturate`. Doing this in a 2-stage
  pipeline instead of on the read path took Fmax from 41 to 52 MHz.

A full run takes `K + 3N + 2` cycles, so long reductions approach the 64 MAC/cycle peak.

## Results (ECP5-85F, Yosys + nextpnr)

| | |
|---|---|
| Logic | 10,916 LUT4 (13 %), 4,713 FF |
| DSP | 64 MULT18X18D (one per PE) |
| Memory | 16 DP16KD (operand banks, K up to 256) |
| Fmax | 52 MHz |
| Throughput | 64 MAC/cycle peak, 52–56 MAC/cycle measured over random K |

## Register map

Every read returns one cycle after the request (the same bus contract as BZBZ).

| Offset | Name | | |
|---|---|---|---|
| `0x0000` | CTRL | W | bit 0 start, bit 1 ReLU |
| `0x0004` | STATUS | R | bit 0 busy, bit 1 done |
| `0x0008` | K | RW | reduction length, 1–256 |
| `0x000C` | SHIFT | RW | requantize shift, 0–31 |
| `0x0010` | CYCLES | R | length of the last run |
| `0x0014` | INFO | R | `{KMAX, N}` |
| `0x0100` | BIAS[j] | RW | int32 per output column |
| `0x1000` | A | W | row *i*, elements *k…k+3* at word `i·64 + k/4` |
| `0x2000` | B | W | column *j*, elements *k…k+3* at word `j·64 + k/4` |
| `0x3000` | C | R | int32 `C[i][j]` at word `i·8 + j` |
| `0x4000` | Q | R | int8 result (sign-extended) at word `i·8 + j` |

## Verification

`sim/tb_clanker.v` talks to Clanker only over the bus, like a CPU would, and checks every int32
and int8 result against a plain integer model. Besides random runs it covers the corners:
`K = 1`, `K = 256`, all-`-128` operands (the largest possible sums), odd `K`, ReLU, saturation in
both directions and a shift of 31.

```bash
python tests/run_tests.py            # 200 random matrix multiplies + the directed cases
```

## Using it

It is a [Dobby](https://github.com/dhrizzy/Dobby) project: open `clanker.dobby` to simulate,
look at the schematic or run synthesis and place & route.

```bash
dobby run clanker.dobby sim synth pnr
```

## Layout

```
rtl/     clanker.v (registers, sequencer, post-processing), array, pe, skew, bank
sim/     tb_clanker.v - bus-level random + corner-case testbench
tests/   run_tests.py
```

## License

MIT
