<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo_light.png">
    <img src="docs/logo_dark.png" alt="Dobby" width="140">
  </picture>
</p>
<h1 align="center">Dobby</h1>
<p align="center"><b>Design, simulate and program FPGAs — free and open source.</b><br>
Windows · Linux · macOS &nbsp;|&nbsp; <a href="../../releases/latest">Download</a></p>

Dobby is a cross-platform desktop IDE for digital hardware design.
It takes a design from RTL through simulation, synthesis, place & route and bitstream to
a programmed board, with waveform, schematic, utilization, timing and power views along
the way — in the spirit of Vivado/Quartus, but vendor-neutral and built on the open-source
EDA ecosystem.

![Start page](docs/start.png)

New to FPGAs? The Start page and the numbered *Design flow* panel walk you from your first
line of Verilog to a programmed board, with every step explained in plain words and a glossary.

![Project summary](docs/summary.png)

## Example projects

Dobby ships with three real designs, one click away on the Start page:

| | |
|---|---|
| **[Goblin](https://github.com/dhrizzy/Goblin)** | RISC-V system-on-chip: CPU + NPU on one bus, runs a matrix multiply 451× faster on the NPU |
| **[BZBZ](https://github.com/dhrizzy/BZBZ)** | 5-stage pipelined RV32IM CPU with its own assembler and reference simulator |
| **[Clanker](https://github.com/dhrizzy/Clanker)** | 8×8 int8 systolic-array matrix engine, 64 MAC/cycle |

## Features

| Area | What Dobby does |
|---|---|
| **Projects** | `.dobby` JSON projects, design / simulation / constraint sources, templates with real board pin-outs, recent projects |
| **Editor** | Verilog / SystemVerilog / VHDL / constraint highlighting, line numbers, auto-indent, find & replace, jump-to-error |
| **IP Catalog** | FIFO, UART, SPI master, PWM, debouncer, block RAM, clock divider — parameterised and tested |
| **Clocking Wizard** | PLL generation for iCE40, ECP5 and Gowin from input/output frequency |
| **I/O Planner** | Pin and I/O-standard table per port bit, written in each family's own constraint format |
| **Simulation** | Icarus Verilog (default), Verilator, GHDL; VCD is captured automatically even if the testbench never calls `$dumpfile` |
| **Waveform viewer** | Built-in, fast on large VCDs (pixel-bounded rendering), buses with hex/dec/signed/bin radix, cursor values, edge-to-edge navigation |
| **Verification** | Gate-level simulation of the synthesized netlist; formal proofs (SymbiYosys) with counterexample waveforms |
| **RTL analysis** | Linting (Verilator, Yosys fallback), elaborated schematic, synthesized schematic |
| **Synthesis** | Yosys with the right `synth_*` script per family; utilization by cell type and resource class |
| **Implementation** | nextpnr (iCE40, ECP5, Nexus, Gowin) with timing-driven placement, Fmax per clock, critical paths, post-route utilization |
| **Bitstream & programming** | icepack / ecppack / prjoxide / gowin_pack, then openFPGALoader (100+ boards and cables) |
| **Power** | Activity-based estimate: per-resource dynamic + static power, toggle rate taken from your simulation |
| **Vendor tools** | One-click batch runs in Vivado, Quartus, Radiant, Gowin EDA and Libero for parts without an open flow |
| **ASIC** | Yosys synthesis to a liberty standard-cell library (sky130, gf180, IHP, …) or generic CMOS, with area / transistor count / power |
| **Console** | Run any flow step or raw tool command inside the configured toolchain environment |
| **Headless CLI** | `dobby run project.dobby build` — same engine as the GUI, CI-friendly |

### Waveforms and schematics

![Waveform viewer](docs/waveform.png)
![Schematic viewer](docs/schematic.png)

## Supported devices

| Flow | Families |
|---|---|
| **Full open flow** (synth → P&R → bitstream → program) | Lattice **iCE40** (LP/HX/UltraPlus), Lattice **ECP5** / ECP5-5G, Lattice **Nexus** (CrossLink-NX, Certus-NX), **Gowin** GW1N/GW1NR/GW1NS/GW1NZ/GW2A/GW5A |
| **Vendor-tool bridge** (needs the vendor tool installed) | AMD/Xilinx 7-series, UltraScale, UltraScale+, Zynq, Zynq UltraScale+, Versal (**Vivado**) · Intel/Altera Cyclone IV/V/10, MAX 10, Arria 10, Stratix 10, Agilex (**Quartus**) · Lattice Certus/CertusPro-NX, Avant (**Radiant**) · Microchip PolarFire, PolarFire SoC, IGLOO2, SmartFusion2 (**Libero**) · Gowin (**Gowin EDA**) |
| **Synthesis + estimates** | Efinix Trion/Titanium, QuickLogic EOS S3 |
| **ASIC** | Any liberty library; presets for sky130, gf180mcu, IHP SG13G2 |

Any part number can be typed into *Project Settings*; the lists are presets. `dobby devices` prints the catalogue.

> **Honest limits.** Bitstream formats for most AMD, Intel and Microchip devices are proprietary,
> so those parts are built by driving the vendor's own tool, which must be installed and licensed.
> The power numbers are early-design estimates (±50 %), not signoff. ASIC place & route
> (OpenROAD) is not yet integrated.

## Install

| OS | Download from [Releases](../../releases/latest) | |
|---|---|---|
| **Windows** | `Dobby-<version>-Setup.exe` | Run it, click *Next* a few times. On the last page keep *download the FPGA toolchain* ticked — Dobby fetches everything it needs from GitHub with a progress bar. |
| **Linux** | `Dobby-<version>-x86_64.AppImage` | Make it executable (`chmod +x`, or *Properties → Allow executing*) and double-click. On first start Dobby offers to download the toolchain. |
| **macOS** | `Dobby-<version>-macos-arm64.zip` | Unzip, right-click `Dobby.app` → *Open* (the app is not signed). |

Portable archives (`windows-x64.zip`, `linux-x64.tar.gz`) are attached too.

**From source** (Python ≥ 3.10):

```bash
pip install .
dobby            # GUI
```

**Toolchain:** Dobby needs the open-source EDA tools. Either click
*Tools → Toolchain Settings → Download open-source toolchain*, or run `dobby install-tools`.
Both fetch the latest [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) into
`~/.dobby/oss-cad-suite`, which is auto-detected. Vendor tools are found in their default
install locations (`C:/Xilinx`, `/tools/Xilinx`, `C:/intelFPGA`, `C:/lscc`, `C:/Gowin`, …) or any
directory you add in the same dialog.

## Quick start

1. **File → New Project**, pick e.g. *ECP5 → 25k → CABGA381* and keep the blinky template.
2. **F5** simulates and opens the waveform. **F7** synthesizes. **F8** places & routes. **F9** writes the bitstream.
3. **F10** programs the board (set the board name, e.g. `ulx3s`, in *Project Settings*).
4. **Power** in the toolbar writes `build/power.rpt` and adds it to the summary.

Headless:

```bash
dobby new blinky --family iCE40           # iCEBreaker pin-out
dobby run blinky/blinky.dobby sim build power
dobby tools                               # what was found where
```

## Keyboard shortcuts

| Key | Action | Key | Action |
|---|---|---|---|
| F5 | Simulate | F9 | Bitstream |
| F6 | Lint | F10 | Program |
| F7 | Synthesize | Ctrl+B | Build all |
| F8 | Implement | Ctrl+. | Cancel |
| Shift+F5 | Post-synthesis sim | F11 | Formal verification |
| Ctrl+I | IP Catalog | Ctrl+Shift+I | I/O Planner |

Waveform: Ctrl+wheel zoom, Shift+wheel pan, click for cursor, ←/→ jump between edges, F fit, Del remove.

## Architecture

```
dobby/
  core/            # no Qt dependency; used by the GUI, the CLI and the tests
    project.py     # .dobby model + templates
    devices.py     # family / part database, power coefficients
    flow.py        # step -> tool invocations, Runner (streamed, cancellable)
    tools.py       # tool discovery + OSS CAD Suite installer
    vcd.py         # streaming VCD parser
    reports.py     # Yosys stat / nextpnr report parsing
    power.py       # activity-based power model
    vendor.py      # Vivado / Quartus / Radiant / Gowin / Libero batch scripts
    ip.py          # IP catalog + clocking wizard
    io_plan.py     # I/O planner constraint writers/readers
  gui/             # PySide6 (Qt 6) front end
tests/             # unit + end-to-end tests with the real toolchain
```

## Development

```bash
pip install -e .[dev]
python -m pytest -q          # tool-dependent tests skip when a tool is missing
python tools/screenshots.py docs
```

## Author

Made by **Dhruv Rohilla**.

## License

MIT. Dobby calls the external tools as separate programs; each keeps its own license.
