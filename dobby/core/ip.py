"""IP catalog (parameterised, vendor-neutral Verilog) and the clocking wizard (PLL generators)."""
import re
import subprocess
from pathlib import Path

from . import devices, tools

# name -> (description, {param: default}, verilog template using {mod} and the params)
CATALOG = {
    "sync_fifo": ("Synchronous FIFO with full/empty flags and fill count", {"WIDTH": 8, "DEPTH_LOG2": 4}, """
// {mod}: synchronous FIFO, {WIDTH} bits x {depth} entries
module {mod} #(parameter WIDTH = {WIDTH}, parameter AW = {DEPTH_LOG2}) (
    input  wire             clk, rst,
    input  wire             wr_en, rd_en,
    input  wire [WIDTH-1:0] din,
    output reg  [WIDTH-1:0] dout,
    output wire             full, empty,
    output reg  [AW:0]      count
);
    reg [WIDTH-1:0] mem [0:(1<<AW)-1];
    reg [AW-1:0] wp = 0, rp = 0;
    wire do_wr = wr_en && !full, do_rd = rd_en && !empty;
    assign full = count == (1 << AW);
    assign empty = count == 0;
    always @(posedge clk) begin
        if (rst) begin
            wp <= 0; rp <= 0; count <= 0;
        end else begin
            if (do_wr) begin mem[wp] <= din; wp <= wp + 1'b1; end
            if (do_rd) begin dout <= mem[rp]; rp <= rp + 1'b1; end
            count <= count + do_wr - do_rd;
        end
    end
endmodule
"""),
    "uart": ("UART transmitter + receiver (8N1)", {"CLK_HZ": 12000000, "BAUD": 115200}, """
// {mod}_tx / {mod}_rx: 8N1 UART, {CLK_HZ} Hz clock, {BAUD} baud
module {mod}_tx #(parameter DIV = {div}) (
    input  wire       clk, rst,
    input  wire       start,
    input  wire [7:0] data,
    output reg        tx = 1'b1,
    output wire       busy
);
    reg [9:0] sh = 10'h3ff;
    reg [3:0] n = 0;
    reg [$clog2(DIV)-1:0] cnt = 0;
    assign busy = n != 0;
    always @(posedge clk) begin
        if (rst) begin n <= 0; tx <= 1'b1; end
        else if (!busy && start) begin sh <= {{1'b1, data, 1'b0}}; n <= 11; cnt <= 0; end  // 11: full stop bit
        else if (busy) begin
            if (cnt == 0) begin tx <= sh[0]; sh <= {{1'b1, sh[9:1]}}; n <= n - 1'b1; cnt <= DIV - 1; end
            else cnt <= cnt - 1'b1;
        end
    end
endmodule

module {mod}_rx #(parameter DIV = {div}) (
    input  wire       clk, rst,
    input  wire       rx,
    output reg  [7:0] data,
    output reg        valid
);
    reg [1:0] sync = 2'b11;
    reg [3:0] n = 0;
    reg [7:0] sh = 0;
    reg [$clog2(DIV)-1:0] cnt = 0;
    always @(posedge clk) begin
        sync <= {{sync[0], rx}};
        valid <= 1'b0;
        if (rst) n <= 0;
        else if (n == 0) begin
            if (!sync[1]) begin n <= 10; cnt <= DIV / 2; end          // start bit edge
        end else if (cnt == 0) begin
            cnt <= DIV - 1;
            n <= n - 1'b1;
            if (n == 10 && sync[1]) n <= 0;                            // false start
            else if (n >= 2) sh <= {{sync[1], sh[7:1]}};
            else if (n == 1) begin data <= sh; valid <= sync[1]; end  // stop bit must be 1
        end else cnt <= cnt - 1'b1;
    end
endmodule
"""),
    "spi_master": ("SPI master, mode 0, MSB first", {"WIDTH": 8, "CLK_DIV": 4}, """
// {mod}: SPI master (mode 0), {WIDTH}-bit transfers, SCLK = clk / (2*{CLK_DIV})
module {mod} #(parameter WIDTH = {WIDTH}, parameter DIV = {CLK_DIV}) (
    input  wire             clk, rst,
    input  wire             start,
    input  wire [WIDTH-1:0] tx_data,
    output reg  [WIDTH-1:0] rx_data,
    output reg              done,
    output reg              sclk = 1'b0,
    output reg              cs_n = 1'b1,
    output wire             mosi,
    input  wire             miso
);
    reg [WIDTH-1:0] sh;
    reg [$clog2(WIDTH+1)-1:0] bits = 0;
    reg [$clog2(DIV+1)-1:0] cnt = 0;
    assign mosi = sh[WIDTH-1];
    always @(posedge clk) begin
        done <= 1'b0;
        if (rst) begin cs_n <= 1'b1; sclk <= 1'b0; bits <= 0; end
        else if (cs_n) begin
            if (start) begin sh <= tx_data; bits <= WIDTH; cs_n <= 1'b0; cnt <= DIV - 1; end
        end else if (cnt != 0) cnt <= cnt - 1'b1;
        else begin
            cnt <= DIV - 1;
            sclk <= ~sclk;
            if (!sclk) rx_data <= {{rx_data[WIDTH-2:0], miso}};            // sample on rising edge
            else begin
                sh <= sh << 1;                                         // shift on falling edge
                bits <= bits - 1'b1;
                if (bits == 1) begin cs_n <= 1'b1; done <= 1'b1; end
            end
        end
    end
endmodule
"""),
    "pwm": ("PWM generator", {"WIDTH": 8}, """
// {mod}: {WIDTH}-bit PWM, duty = duty / 2^{WIDTH}
module {mod} #(parameter WIDTH = {WIDTH}) (
    input  wire             clk,
    input  wire [WIDTH-1:0] duty,
    output reg              out
);
    reg [WIDTH-1:0] cnt = 0;
    always @(posedge clk) begin
        cnt <= cnt + 1'b1;
        out <= cnt < duty;
    end
endmodule
"""),
    "debounce": ("Button debouncer with synchroniser", {"CYCLES": 120000}, """
// {mod}: input must be stable for {CYCLES} clocks
module {mod} #(parameter CYCLES = {CYCLES}) (
    input  wire clk,
    input  wire in,
    output reg  out = 1'b0
);
    reg [1:0] sync = 0;
    reg [$clog2(CYCLES+1)-1:0] cnt = 0;
    always @(posedge clk) begin
        sync <= {{sync[0], in}};
        if (sync[1] == out) cnt <= 0;
        else if (cnt == CYCLES - 1) begin out <= sync[1]; cnt <= 0; end
        else cnt <= cnt + 1'b1;
    end
endmodule
"""),
    "bram": ("Simple dual-port block RAM (inferred), optional init file", {"WIDTH": 16, "DEPTH_LOG2": 9,
                                                                          "INIT_FILE": ""}, """
// {mod}: {WIDTH} x {depth} simple dual-port RAM, maps to block RAM on every family
module {mod} #(parameter WIDTH = {WIDTH}, parameter AW = {DEPTH_LOG2}, parameter INIT_FILE = "{INIT_FILE}") (
    input  wire             clk,
    input  wire             we,
    input  wire [AW-1:0]    waddr, raddr,
    input  wire [WIDTH-1:0] din,
    output reg  [WIDTH-1:0] dout
);
    reg [WIDTH-1:0] mem [0:(1<<AW)-1];
    initial if (INIT_FILE != "") $readmemh(INIT_FILE, mem);
    always @(posedge clk) begin
        if (we) mem[waddr] <= din;
        dout <= mem[raddr];
    end
endmodule
"""),
    "clk_div": ("Clock-enable divider (strobe every N cycles)", {"N": 1000}, """
// {mod}: one-cycle strobe every {N} clocks (use as clock enable, not as a clock)
module {mod} #(parameter N = {N}) (
    input  wire clk,
    output reg  tick = 1'b0
);
    reg [$clog2(N)-1:0] cnt = 0;
    always @(posedge clk) begin
        tick <= cnt == N - 1;
        cnt <= (cnt == N - 1) ? 0 : cnt + 1'b1;
    end
endmodule
"""),
}


def generate(name, mod, params):
    """Return Verilog for catalog IP `name` instantiated as module `mod`."""
    if not re.fullmatch(r"[A-Za-z_]\w*", mod):
        raise ValueError(f"invalid module name {mod!r}")
    _, defaults, tmpl = CATALOG[name]
    p = {**defaults, **params}
    for k, v in p.items():
        if k != "INIT_FILE" and (not str(v).lstrip("-").isdigit() or int(v) <= 0):
            raise ValueError(f"{k} must be a positive integer")
        if k == "INIT_FILE" and '"' in str(v):
            raise ValueError("INIT_FILE must not contain quotes")
    p = {k: (v if k == "INIT_FILE" else int(v)) for k, v in p.items()}
    extra = {"depth": 1 << p.get("DEPTH_LOG2", 0)}
    if name == "uart":
        extra["div"] = max(2, round(p["CLK_HZ"] / p["BAUD"]))
    return tmpl.format(mod=mod, **p, **extra).lstrip()


def add_to_project(proj, name, mod, params):
    path = proj.dir / "ip" / f"{mod}.v"
    path.parent.mkdir(exist_ok=True)
    path.write_text(generate(name, mod, params))
    proj.add_file(path)
    proj.save()
    return path


# ---------------------------------------------------------------- clocking wizard

def gowin_pll_device(part):
    m = re.match(r"(GW\d\w*?)-(?:LV|UV|UX|LX|ES)?(\d+)\w*?(C\d+/I\d+)$", part)
    return f"{m.group(1)}-{m.group(2)} {m.group(3)}" if m else part


def pll(proj, fin, fout, mod="pll"):
    """Generate a PLL module with the family's PLL calculator; returns (path, tool output)."""
    if not re.fullmatch(r"[A-Za-z_]\w*", mod):
        raise ValueError(f"invalid module name {mod!r}")
    pnr = devices.family(proj.family).get("pnr")
    out = proj.dir / "ip" / f"{mod}.v"
    out.parent.mkdir(exist_ok=True)
    fi, fo = f"{float(fin):g}", f"{float(fout):g}"
    if pnr == "ice40":
        argv = ["icepll", "-i", fi, "-o", fo, "-m", "-n", mod, "-f", str(out)]
    elif pnr == "ecp5":
        argv = ["ecppll", "-i", fi, "-o", fo, "-n", mod, "-f", str(out)]
    elif pnr == "gowin":
        argv = ["gowin_pll", "-d", gowin_pll_device(proj.part), "-i", fi, "-o", fo, "-m", mod, "-f", str(out)]
    else:
        raise ValueError(f"no open PLL generator for {proj.family}; use the vendor's clocking IP")
    exe = tools.find(argv[0])
    if not exe:
        raise RuntimeError(f"{argv[0]} not found — install the toolchain (Tools → Toolchain Settings)")
    r = subprocess.run([exe, *argv[1:]], capture_output=True, text=True, env=tools.env(), cwd=proj.dir,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    text = (r.stdout + r.stderr).strip()
    if r.returncode or not out.exists():
        raise RuntimeError(text or f"{argv[0]} failed")
    proj.add_file(out)
    proj.save()
    return out, text
