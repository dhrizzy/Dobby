# Changelog

## 1.5.0 - 2026-12-22

- **cocotb:** a project can name a Python cocotb test; Simulate runs it through cocotb's runner and
  shows the waveform. Dobby uses the first Python that has cocotb, OSS CAD Suite's own first.
- **Logic analyser:** Tools > Logic Analyser (and `dobby la-core`, `dobby la-read`) adds a capture
  core to the design, reads a capture over the serial port and opens it as a waveform.
- **ASIC place & route to GDS** with LibreLane, natively or in its Docker image, with the cell
  count, slack, DRC and LVS results in the log.
- **Xilinx 7-series data:** `dobby install-tools --xilinx` fetches the xc7a35t chip database and the
  Artix-7 Project X-Ray database.
- Examples: BZBZ passes riscv-arch-test (47/47), has riscv-formal set up and a stall/ack data bus; Hedwig runs
  MNIST on CPU and Clanker and has a 32 MiB SDRAM controller.

## 1.4.0 - 2026-12-22

- SystemVerilog: when a project has `.sv` files and the Yosys slang plugin is installed (it ships in
  OSS CAD Suite), synthesis, schematics and the Yosys lint fallback read them with `read_slang`.
  Yosys's own parser rejects packages, typed localparams and struct ports. The log says which
  frontend was used.
- README: the Xilinx 7-series flow needs nextpnr-xilinx, the X-Ray database and a chip database,
  none of which the installer provides. The "no manual setup" in 1.1.0 was about the open-source
  toolchain download only.
- Examples:
  - Hedwig times every run end to end. The 451x in 1.2.0 counted only Clanker's START to DONE;
    end to end with the CPU copying data it was 12x. Clanker now has a DMA mode, and the firmware
    also has an optimised CPU loop: Clanker with DMA is 71x faster than that loop (437 against
    31,421 cycles).
  - BZBZ registers load data before writeback (a new MEM2 stage; Fmax 34.7 to 43.9 MHz, a load-use
    now costs two bubbles), has machine-mode traps, Zicsr, timer and external interrupts, runs at
    40 MHz from the ECP5 PLL on the board, and has a GCC flow with a CoreMark port
    (2.42 CoreMark/MHz in simulation).

## 1.3.0 - 2026-12-22

- The SoC example is now called Hedwig.
- macOS builds are back in CI and in the release.
- Toolchain download is safe to interrupt: it unpacks next to the old copy and swaps at the end.
- Panels you closed stay closed instead of popping back after every build step.
- Double-clicking a recent project opens it once.
- The Windows installer has a single "start Dobby and download the toolchain" option.
- README rewritten.

## 1.2.0 — 2026-12-11

- **Example projects**, one click from the Start page or *File → Open Example*, copied into
  `~/DobbyProjects` and opened with their README:
  - **Hedwig** – RISC-V system-on-chip: the BZBZ CPU and the Clanker NPU on one bus. The firmware
    multiplies matrices on the NPU and on the CPU and prints the speed-up (451×) over the UART.
  - **BZBZ** – 5-stage pipelined RV32IM CPU with its own assembler and reference simulator.
  - **Clanker** – 8×8 int8 systolic-array matrix engine, 64 multiply-accumulates per cycle.
- Include paths: every folder that holds a source is searched for `` `include `` files.
- Simulation always creates `build/` first, so testbenches can write their own waveform files there.
- Help → About credits the author.

## 1.1.1 — 2026-12-11

- **Readable schematics.** Orthogonal wire routing: each net has its own track, wires that skip columns or
  loop back (counters, feedback) run in their own lanes around the diagram, so no wire crosses a cell.
  Fanout is drawn as a tree with junction dots; hovering a wire or clicking a cell highlights its nets.
- **Schematic zoom:** Ctrl + mouse wheel, Ctrl + "+", Ctrl + "-", Ctrl + 0 (fit), plus −/+/Fit buttons.
  Plain wheel scrolls. Large synthesized netlists open at a readable zoom at the inputs.

## 1.1.0 — 2026-12-11

- **New look and a beginner-friendly start.** Dobby opens on a Start page (new project, open, recent
  projects, toolchain status) instead of silently reopening the last project. The *Design flow* panel is
  a numbered 1–5 journey (write → simulate → synthesize → place & route → program) with plain-English
  tooltips and a ✔ on each finished step; power, IP, verification and vendor tools sit under *Advanced*.
  Help → *Glossary for beginners*. New logo and app icon.
- **One-click installers.** Windows: `Dobby-<version>-Setup.exe` (shortcuts, `.dobby` file association,
  uninstaller, per-user install). Linux: a single `AppImage`. Both download the open-source toolchain from
  GitHub on first start with a progress bar — no manual setup.
- **Open 7-series flow.** Artix-7, Spartan-7, Kintex-7, Virtex-7 and Zynq-7000 build without a vendor tool:
  Yosys → nextpnr-xilinx → Dobby's own bitstream writer on the Project X-Ray database.
- **Dobby's own Xilinx bitstream engine** (`dobby.bitstream`): packet/CRC/ECC handling, learned frame maps,
  and a fuzzed ZU9EG logic-slice database (LUT contents and flip-flop init for every slice).
- Fix: tests no longer write into the user's recent-projects list.

## 1.0.0 — 2026-12-10

- **I/O Planner** (Ctrl+Shift+I): one row per top-level port bit with pin and I/O standard, pre-filled from
  existing constraints; writes PCF / LPF / CST / PDC / XDC (with `create_clock`) / Quartus Tcl. Inputs are
  validated so a pin field cannot inject extra constraint commands.
- Editors reload files changed on disk; unsaved edits are never discarded.
- VCD parser tolerates truncated or corrupt files (e.g. from a crashed simulation).
- Performance test: a 100k-timestep VCD parses and renders within budget.

## 0.3.0 — 2026-12-10

- **Post-synthesis (gate-level) simulation** (Shift+F5): simulates the synthesized netlist against Yosys's
  primitive models for iCE40, ECP5, Nexus, Gowin, Xilinx and generic targets. Testbenches that override
  parameters of the top module are rejected up front with an explanation, since a netlist has no parameters.
- **Formal verification** (F11) with SymbiYosys: prove / bmc / cover modes and configurable depth in
  Project Settings. When a property fails, the counterexample trace opens in the waveform viewer.

## 0.2.0 — 2026-12-10

- **IP Catalog** (Ctrl+I): parameterised, vendor-neutral IP generated into `ip/` and added to the project:
  synchronous FIFO, UART TX/RX, SPI master, PWM, debouncer, dual-port block RAM, clock-enable divider.
  Every IP is synthesized in the test suite, and UART/FIFO/SPI are verified with self-checking testbenches.
- **Clocking Wizard**: PLL modules for iCE40 (icepll), ECP5 (ecppll) and Gowin (gowin_pll).
- Fix: designs instantiating vendor primitives (PLLs, IO buffers) no longer fail the pre-synthesis
  hierarchy check; the RTL schematic shows primitives as black boxes.

## 0.1.0 — 2026-12-10

First release.

- Project model (`.dobby`), templates with board pin-outs (iCEBreaker, ULX3S, CrossLink-NX EVN, Tang Nano 9K, Arty A7).
- Flow engine shared by GUI and CLI: lint, simulation, elaboration, synthesis, place & route, bitstream, programming, power, vendor tools.
- Full open flow for iCE40, ECP5, Nexus and Gowin; vendor bridges for Vivado, Quartus, Radiant, Gowin EDA and Libero.
- ASIC synthesis to liberty or generic CMOS.
- GUI: flow navigator, sources tree, HDL editor, waveform viewer, schematic viewer, project summary dashboard, log and messages with jump-to-source, console.
- Activity-based power estimation.
- One-click OSS CAD Suite download (`dobby install-tools`).
