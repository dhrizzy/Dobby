"""Target database.

Families with `pnr` build end-to-end on the bundled open-source toolchain
(Yosys -> nextpnr -> packer). Families with `vendor` hand the design to the
vendor's own tool in batch mode. Any part string can be typed in for a family,
the lists below are just the common ones offered in the UI.
"""

FAMILIES = {
    # ---- open-source flow, end to end ----
    "iCE40": dict(vendor="Lattice", synth="synth_ice40", pnr="ice40", cons=".pcf",
                  parts={"up5k": ["sg48", "uwg30"], "up3k": ["sg48"], "u4k": ["sg48"],
                         "hx8k": ["ct256", "cb132", "bg121", "tq144:4k"], "hx4k": ["tq144", "cb132", "bg121"],
                         "hx1k": ["tq144", "vq100", "cb132"], "lp8k": ["cm81", "cm121", "cm225"],
                         "lp1k": ["cm36", "cm49", "qn84", "cm81", "cm121"], "lp384": ["qn32", "cm36", "cm49"]},
                  static_mw=0.1, uw_per_mhz=dict(lut=0.12, ff=0.05, ram=4.0, dsp=6.0, io=2.0, carry=0.03)),
    "ECP5": dict(vendor="Lattice", synth="synth_ecp5", pnr="ecp5", cons=".lpf",
                 parts={p: ["CABGA381", "CABGA256", "CABGA554", "CABGA756", "CSFBGA285"]
                        for p in ["25k", "12k", "45k", "85k", "um-25k", "um-45k", "um-85k",
                                  "um5g-25k", "um5g-45k", "um5g-85k"]},
                 static_mw=25.0, uw_per_mhz=dict(lut=0.45, ff=0.12, ram=12.0, dsp=20.0, io=8.0, carry=0.1)),
    "Nexus": dict(vendor="Lattice", synth="synth_nexus", pnr="nexus", cons=".pdc",
                  parts={"LIFCL-40-9BG400C": [""], "LIFCL-40-8SG72C": [""], "LIFCL-17-8UWG72C": [""],
                         "LIFCL-17-7SG72C": [""], "LFD2NX-40-9BG256C": [""]},
                  static_mw=8.0, uw_per_mhz=dict(lut=0.25, ff=0.07, ram=8.0, dsp=12.0, io=5.0, carry=0.06)),
    "Gowin": dict(vendor="Gowin", synth="synth_gowin", pnr="gowin", cons=".cst", vendor_tool="gowin",
                  parts={"GW1NR-LV9QN88PC6/I5": [""], "GW1N-LV1QN48C6/I5": [""], "GW1NZ-LV1QN48C6/I5": [""],
                         "GW1NSR-LV4CQN48PC7/I6": [""], "GW2A-LV18PG256C8/I7": [""], "GW2AR-LV18QN88C8/I7": [""],
                         "GW5A-LV25MG121NC1/I0": [""]},
                  static_mw=5.0, uw_per_mhz=dict(lut=0.3, ff=0.08, ram=9.0, dsp=14.0, io=5.0, carry=0.07)),
    # ---- vendor tool backends (open synthesis used for quick estimates) ----
    "Artix-7": dict(vendor="AMD Xilinx", synth="synth_xilinx -family xc7", pnr="xilinx", vendor_tool="vivado", cons=".xdc",
                    parts={p: [""] for p in ["xc7a35ticsg324-1L", "xc7a35tcpg236-1", "xc7a100tcsg324-1",
                                             "xc7a200tsbg484-1", "xc7a12tcpg238-1"]},
                    static_mw=70.0, uw_per_mhz=dict(lut=0.6, ff=0.15, ram=25.0, dsp=30.0, io=15.0, carry=0.1)),
    "Spartan-7": dict(vendor="AMD Xilinx", synth="synth_xilinx -family xc7", pnr="xilinx", vendor_tool="vivado", cons=".xdc",
                      parts={p: [""] for p in ["xc7s50csga324-1", "xc7s25csga324-1", "xc7s15ftgb196-1"]},
                      static_mw=40.0, uw_per_mhz=dict(lut=0.6, ff=0.15, ram=25.0, dsp=30.0, io=15.0, carry=0.1)),
    "Kintex-7": dict(vendor="AMD Xilinx", synth="synth_xilinx -family xc7", pnr="xilinx", vendor_tool="vivado", cons=".xdc",
                     parts={p: [""] for p in ["xc7k325tffg900-2", "xc7k160tffg676-2", "xc7k70tfbg484-1"]},
                     static_mw=180.0, uw_per_mhz=dict(lut=0.55, ff=0.14, ram=24.0, dsp=28.0, io=15.0, carry=0.1)),
    "Virtex-7": dict(vendor="AMD Xilinx", synth="synth_xilinx -family xc7", pnr="xilinx", vendor_tool="vivado", cons=".xdc",
                     parts={p: [""] for p in ["xc7vx485tffg1761-2", "xc7vx690tffg1761-2"]},
                     static_mw=600.0, uw_per_mhz=dict(lut=0.55, ff=0.14, ram=24.0, dsp=28.0, io=15.0, carry=0.1)),
    "Zynq-7000": dict(vendor="AMD Xilinx", synth="synth_xilinx -family xc7", pnr="xilinx", vendor_tool="vivado", cons=".xdc",
                      parts={p: [""] for p in ["xc7z020clg400-1", "xc7z010clg400-1", "xc7z020clg484-1",
                                               "xc7z045ffg900-2"]},
                      static_mw=150.0, uw_per_mhz=dict(lut=0.6, ff=0.15, ram=25.0, dsp=30.0, io=15.0, carry=0.1)),
    "Kintex UltraScale": dict(vendor="AMD Xilinx", synth="synth_xilinx -family xcu", vendor_tool="vivado",
                              cons=".xdc", parts={p: [""] for p in ["xcku040-ffva1156-2-e", "xcku060-ffva1156-2-e"]},
                              static_mw=400.0, uw_per_mhz=dict(lut=0.4, ff=0.1, ram=18.0, dsp=20.0, io=12.0, carry=0.08)),
    "UltraScale+": dict(vendor="AMD Xilinx", synth="synth_xilinx -family xcup", vendor_tool="vivado", cons=".xdc",
                        parts={p: [""] for p in ["xcku5p-ffvb676-2-e", "xcvu9p-flga2104-2L-e", "xcau15p-ffvb676-2-e"]},
                        static_mw=500.0, uw_per_mhz=dict(lut=0.3, ff=0.08, ram=14.0, dsp=16.0, io=10.0, carry=0.06)),
    "Zynq UltraScale+": dict(vendor="AMD Xilinx", synth="synth_xilinx -family xcup", vendor_tool="vivado",
                             cons=".xdc", parts={p: [""] for p in ["xczu3eg-sbva484-1-e", "xczu7ev-ffvc1156-2-e",
                                                                   "xczu9eg-ffvb1156-2-e"]},
                             static_mw=700.0, uw_per_mhz=dict(lut=0.3, ff=0.08, ram=14.0, dsp=16.0, io=10.0, carry=0.06)),
    "Versal": dict(vendor="AMD Xilinx", synth="synth -lut 6", vendor_tool="vivado", cons=".xdc",
                   parts={p: [""] for p in ["xcvc1902-vsva2197-2MP-e-S", "xcvm1802-vsva2197-2MP-e-S"]},
                   static_mw=2500.0, uw_per_mhz=dict(lut=0.25, ff=0.06, ram=12.0, dsp=14.0, io=10.0, carry=0.05)),
    "Cyclone IV E": dict(vendor="Intel Altera", synth="synth -lut 4", vendor_tool="quartus", cons=".sdc",
                         parts={p: [""] for p in ["EP4CE22F17C6", "EP4CE10E22C8", "EP4CE115F29C7"]},
                         static_mw=90.0, uw_per_mhz=dict(lut=0.7, ff=0.2, ram=20.0, dsp=25.0, io=15.0, carry=0.1)),
    "Cyclone V": dict(vendor="Intel Altera", synth="synth -lut 6", vendor_tool="quartus", cons=".sdc",
                      parts={p: [""] for p in ["5CSEMA5F31C6", "5CEBA4F23C7", "5CSXFC6D6F31C6"]},
                      static_mw=300.0, uw_per_mhz=dict(lut=0.5, ff=0.14, ram=20.0, dsp=25.0, io=15.0, carry=0.1)),
    "Cyclone 10 LP": dict(vendor="Intel Altera", synth="synth -lut 4", vendor_tool="quartus", cons=".sdc",
                          parts={p: [""] for p in ["10CL025YU256C8G", "10CL016YU256C8G"]},
                          static_mw=80.0, uw_per_mhz=dict(lut=0.6, ff=0.18, ram=18.0, dsp=22.0, io=14.0, carry=0.1)),
    "MAX 10": dict(vendor="Intel Altera", synth="synth -lut 4", vendor_tool="quartus", cons=".sdc",
                   parts={p: [""] for p in ["10M50DAF484C7G", "10M08SAE144C8G", "10M16SAU169C8G"]},
                   static_mw=60.0, uw_per_mhz=dict(lut=0.7, ff=0.2, ram=20.0, dsp=25.0, io=15.0, carry=0.1)),
    "Arria 10": dict(vendor="Intel Altera", synth="synth -lut 6", vendor_tool="quartus", cons=".sdc",
                     parts={p: [""] for p in ["10AX115S2F45I1SG", "10AS066N3F40E2SG"]},
                     static_mw=1500.0, uw_per_mhz=dict(lut=0.35, ff=0.1, ram=15.0, dsp=18.0, io=12.0, carry=0.07)),
    "Stratix 10": dict(vendor="Intel Altera", synth="synth -lut 6", vendor_tool="quartus", cons=".sdc",
                       parts={p: [""] for p in ["1SG280LU2F50E2VG", "1SX280HU2F50E1VG"]},
                       static_mw=3000.0, uw_per_mhz=dict(lut=0.3, ff=0.08, ram=13.0, dsp=16.0, io=10.0, carry=0.06)),
    "Agilex 7": dict(vendor="Intel Altera", synth="synth -lut 6", vendor_tool="quartus", cons=".sdc",
                     parts={p: [""] for p in ["AGFB014R24B2E2V", "AGIB027R29A1E2VR0"]},
                     static_mw=3000.0, uw_per_mhz=dict(lut=0.22, ff=0.06, ram=10.0, dsp=12.0, io=8.0, carry=0.05)),
    "Certus/CertusPro-NX": dict(vendor="Lattice", synth="synth_nexus", vendor_tool="radiant", cons=".pdc",
                                parts={p: [""] for p in ["LFCPNX-100-9LFG672C", "LFD2NX-40-9BG256C",
                                                         "LAV-AT-E70-1LFG676C"]},
                                static_mw=15.0, uw_per_mhz=dict(lut=0.25, ff=0.07, ram=8.0, dsp=12.0, io=5.0, carry=0.06)),
    "PolarFire": dict(vendor="Microchip", synth="synth -lut 4", vendor_tool="libero", cons=".pdc",
                      parts={p: [""] for p in ["MPF300T:FCG1152:-1", "MPF100T:FCG484:STD", "MPFS250T:FCVG484:STD"]},
                      static_mw=50.0, uw_per_mhz=dict(lut=0.3, ff=0.08, ram=10.0, dsp=12.0, io=8.0, carry=0.06)),
    "IGLOO2/SmartFusion2": dict(vendor="Microchip", synth="synth -lut 4", vendor_tool="libero", cons=".pdc",
                                parts={p: [""] for p in ["M2GL025:VF256:STD", "M2S025:VF256:STD", "M2S010:TQ144:STD"]},
                                static_mw=10.0, uw_per_mhz=dict(lut=0.4, ff=0.1, ram=12.0, dsp=15.0, io=8.0, carry=0.08)),
    # ---- synthesis + estimates only (no open P&R, no vendor bridge yet) ----
    "Efinix Trion/Titanium": dict(vendor="Efinix", synth="synth_efinix", cons=".sdc",
                                  parts={p: [""] for p in ["T20F256", "T120F324", "Ti60F225"]},
                                  static_mw=20.0, uw_per_mhz=dict(lut=0.3, ff=0.08, ram=10.0, dsp=12.0, io=6.0, carry=0.06)),
    "QuickLogic EOS S3": dict(vendor="QuickLogic", synth="synth_quicklogic -family pp3", cons=".pcf",
                              parts={"EOS-S3": [""]},
                              static_mw=1.0, uw_per_mhz=dict(lut=0.2, ff=0.06, ram=6.0, dsp=8.0, io=4.0, carry=0.05)),
    # ---- ASIC ----
    "ASIC": dict(vendor="Generic / PDK", synth="asic", cons=".sdc",
                 parts={"generic-cmos": [""], "sky130_fd_sc_hd": [""], "gf180mcu_fd_sc_mcu7t5v0": [""],
                        "ihp-sg13g2": [""]},
                 static_mw=0.01, uw_per_mhz=dict(lut=0.0, ff=0.02, ram=2.0, dsp=3.0, io=1.0, carry=0.0, gate=0.005)),
}

GOWIN_FAMILY = {  # device -> family name used by nextpnr/gowin_pack
    "GW1NR-LV9QN88PC6/I5": "GW1N-9C", "GW1N-LV1QN48C6/I5": "GW1N-1", "GW1NZ-LV1QN48C6/I5": "GW1NZ-1",
    "GW1NSR-LV4CQN48PC7/I6": "GW1NS-4", "GW2A-LV18PG256C8/I7": "GW2A-18", "GW2AR-LV18QN88C8/I7": "GW2A-18C",
    "GW5A-LV25MG121NC1/I0": "GW5A-25A",
}


def family(name):
    if name not in FAMILIES:
        raise KeyError(f"unknown family {name!r}; known: {', '.join(FAMILIES)}")
    return FAMILIES[name]


def gowin_family(part):
    if part in GOWIN_FAMILY:
        return GOWIN_FAMILY[part]
    # Best effort for typed-in parts: GW1NR-LV9... -> GW1N-9
    import re
    m = re.match(r"(GW\d[A-Z]*?)R?-[A-Z]*(\d+)", part)
    return f"{m.group(1)}-{m.group(2)}" if m else part


def flow_kind(name):
    """'open' (full open flow), 'vendor' (vendor bridge), 'synth-only' or 'asic'."""
    f = family(name)
    if f["synth"] == "asic":
        return "asic"
    if f.get("pnr"):
        return "open"
    return "vendor" if f.get("vendor_tool") else "synth-only"
