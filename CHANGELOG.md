# Changelog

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
