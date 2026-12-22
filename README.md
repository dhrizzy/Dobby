<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo_light.png">
    <img src="docs/logo_dark.png" alt="Dobby" width="140">
  </picture>
</p>
<h1 align="center">Dobby</h1>
<p align="center">A free FPGA design tool for Windows, Linux and macOS.<br>
<a href="../../releases/latest">Download</a></p>

Dobby is a desktop app for FPGA work: write Verilog or VHDL, simulate it, look at the
waveforms, synthesize, place and route, generate the bitstream and program the board, all
from one window. Think Vivado or Quartus, but it isn't tied to one vendor and it runs on the
open-source tools (Yosys, nextpnr, Icarus Verilog, openFPGALoader) instead of a licensed
toolchain.

![Start page](docs/start.png)

If you've never touched an FPGA before, the start page and the numbered design flow on the
left walk you through it one step at a time, and there's a glossary for the jargon.

## Example projects

Three real designs come with the app and open with one click from the start page:

- [BZBZ](https://github.com/dhrizzy/BZBZ), a 6-stage pipelined RISC-V CPU (RV32IM, Zicsr,
  machine-mode traps and interrupts) with its own assembler, an instruction-set simulator and a
  CoreMark port: 2.42 CoreMark/MHz, 43.5 MHz on an ECP5-25F
- [Clanker](https://github.com/dhrizzy/Clanker), an 8x8 int8 systolic-array matrix engine
  (64 multiply-accumulates per cycle) with DMA
- [Hedwig](https://github.com/dhrizzy/Hedwig), the two of them on one bus. The demo firmware
  does the same matrix multiply four ways; Clanker with DMA takes 437 cycles, 71x faster than an
  optimised CPU loop.

## What it does

![Project summary](docs/summary.png)

- **Editor** with highlighting for Verilog, SystemVerilog, VHDL and constraint files, find and
  replace, and click-to-jump on tool errors.
- **Simulation** with Icarus Verilog, Verilator or GHDL. You get a VCD even if your testbench
  never calls `$dumpfile`. Post-synthesis simulation and formal proofs (SymbiYosys) are there too.
- **cocotb**: point Project Settings at a Python test file and Simulate runs it through cocotb's
  runner instead of the HDL testbench; the waveform opens in the viewer as usual.
- **SystemVerilog** through the slang frontend when the Yosys slang plugin is installed (it ships
  in OSS CAD Suite), so packages, structs and typed parameters synthesise.
- **Waveform viewer** that stays fast on big dumps, with bus radix, cursors and edge jumping.
- **Schematic viewer** for the elaborated and the synthesized design.
- **Synthesis and place & route** with Yosys and nextpnr: utilization, Fmax per clock and the
  critical path.
- **Bitstream and programming** through icepack / ecppack / prjoxide / gowin_pack and openFPGALoader.
- **IP catalog** (FIFO, UART, SPI, PWM, block RAM...), a PLL wizard and an I/O planner that
  writes the right constraint format for each family.
- **Logic analyser** (Tools > Logic Analyser, or `dobby la-core` / `dobby la-read`): Dobby adds a
  small capture core to your design (trigger, pre-trigger samples, block RAM, its own UART), reads
  a capture from the board's serial port and opens it in the waveform viewer. The same idea as
  [Manta](https://github.com/fischermoseley/manta) and
  [LiteScope](https://github.com/enjoy-digital/litescope), which do a lot more; this one is about
  having it one click away.
- **Power estimate** based on toggle rates from your own simulation.
- **ASIC** synthesis to a standard-cell library (sky130, gf180, IHP), and place & route to GDS
  with [LibreLane](https://github.com/librelane/librelane) (OpenROAD, Magic, KLayout, Netgen). It
  runs in LibreLane's Docker image unless OpenROAD is installed, and reports cell count, slack and
  the DRC and LVS results. The blinky template on sky130 goes from RTL to a DRC- and LVS-clean GDS
  in about 45 seconds. Linux or WSL.
- **CLI**: `dobby run project.dobby build` uses the same engine as the GUI, so it works in CI.

![Waveform viewer](docs/waveform.png)
![Schematic viewer](docs/schematic.png)

## Devices

The full open flow (synthesis through programming) works for Lattice iCE40, ECP5 and Nexus,
and for Gowin.

Xilinx 7-series also has an open flow: Dobby writes the bitstream itself from the Project X-Ray
database. `dobby install-tools --xilinx` downloads the xc7a35t chip database and the Artix-7
part of the X-Ray database (checksummed, from this repository's
[xc7-data release](../../releases/tag/xc7-data-1)). Place & route also needs
[nextpnr-xilinx](https://github.com/openXC7) itself, which builds on Linux or WSL; the installer
does not provide it. For other 7-series parts the chip database has to be generated once with
nextpnr-xilinx's `bbaexport.py` and `bbasm` and put in `~/.dobby/chipdb/<device>.bin`.

If one is missing, place & route stops and says which.

For Zynq UltraScale+ (tested on a ZCU102), Dobby has its own bitstream reader/writer, frame map
and CLB database, all worked out by fuzzing. Routing isn't mapped yet, so you can't build a full
design for it without Vivado.

Every other device (most AMD, Intel, Microchip and the newer Lattice parts) is built by calling
the vendor's tool in batch mode. That tool has to be installed. `dobby devices` lists everything.

One honest caveat: the power numbers are early estimates (expect ±50%).

## Install

Grab the latest from [Releases](../../releases/latest):

- **Windows:** `Dobby-<version>-Setup.exe`. Leave "download the FPGA toolchain" ticked on the
  last page and Dobby fetches what it needs (about 600 MB, once).
- **Linux:** `Dobby-<version>-x86_64.AppImage`. `chmod +x` it and run it. It offers to download
  the toolchain on first start.
- **macOS:** `Dobby-<version>-macos-arm64.zip`. It isn't signed, so right-click the app and
  choose Open the first time.

Or from source, with Python 3.10+:

```bash
pip install .
dobby                 # opens the GUI
dobby install-tools   # downloads OSS CAD Suite into ~/.dobby
```

Vendor tools are picked up from their usual install folders. You can add other folders in
Tools > Toolchain Settings.

## Quick start

1. File > New Project, pick a board (iCEBreaker, ULX3S, Tang Nano 9K...) and keep the blinky template.
2. F5 simulates and opens the waveform, F7 synthesizes, F8 places and routes, F9 writes the bitstream.
3. F10 programs the board.

Or without the GUI:

```bash
dobby new blinky --board icebreaker
dobby run blinky/blinky.dobby sim build program
```

| Key | | Key | |
|---|---|---|---|
| F5 | Simulate | F9 | Bitstream |
| F6 | Lint | F10 | Program |
| F7 | Synthesize | Ctrl+B | Build everything |
| F8 | Place & route | Ctrl+. | Cancel |
| Shift+F5 | Post-synthesis sim | F11 | Formal |

In the waveform and schematic views, Ctrl+wheel (or Ctrl + / Ctrl -) zooms.

## Code layout

`dobby/core` has no Qt in it. It's the project model, the device list, the flow runner, the
report parsers and the power model, and both the GUI and the CLI sit on top of it.
`dobby/gui` is the PySide6 front end. `dobby/bitstream` is the Xilinx bitstream code, and
`fuzzers/` has the scripts that built its databases.

```bash
pip install -e .[dev]
python -m pytest -q   # tests that need a missing tool are skipped
```

## License

MIT. The external tools Dobby runs keep their own licenses.

Made by Dhruv Rohilla.
