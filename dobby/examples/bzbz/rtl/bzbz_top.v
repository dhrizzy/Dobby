`timescale 1ns / 1ps
`default_nettype none

// BZBZ on the ULX3S: core + 32 KiB RAM + LEDs + UART, clocked at 40 MHz from the ECP5 PLL
// (ip/pll.v, made by Dobby's Clocking Wizard: 25 MHz in, 40 MHz out; the core closes at 43.9 MHz).
//
// Memory map
//   0x0000_0000 - 0x0000_7FFF   RAM (program and data)
//   0x8000_0000                 LEDs        (write: led[7:0], read back)
//   0x8000_0004                 UART        (write: send byte, read: bit 0 = busy)
//   0x8000_0008                 cycle count (read, low 32 bits)
//   0x8000_0010 - 0x8000_001C   machine timer: mtime, mtimecmp (timer interrupt)
module bzbz_top #(
    parameter CLK_HZ   = 40_000_000,
    parameter PROGRAM  = "sw/images/demo.hex"
) (
    input  wire       clk_25mhz,
    output wire [7:0] led,
    output wire       ftdi_rxd          // FPGA -> PC serial
);
    wire clk, locked;
    pll pll (.clkin(clk_25mhz), .clkout0(clk), .locked(locked));

    // power-on reset: hold for 16 cycles after the PLL locks
    reg [4:0] por = 5'd0;
    wire rst = !por[4];
    always @(posedge clk) if (!locked) por <= 5'd0; else if (!por[4]) por <= por + 5'd1;

    wire [31:0] imem_addr, imem_rdata, dmem_addr, dmem_wdata, dmem_rdata;
    wire [3:0]  dmem_wstrb;
    wire        dmem_re, dmem_stb, halted, trap, irq_timer;
    reg         dmem_ack = 1'b0;            // every slave here answers in the next cycle
    always @(posedge clk) dmem_ack <= dmem_stb;
    wire [63:0] cycles, instret;

    bzbz_core core (
        .clk(clk), .rst(rst),
        .imem_addr(imem_addr), .imem_rdata(imem_rdata),
        .dmem_addr(dmem_addr), .dmem_wdata(dmem_wdata), .dmem_wstrb(dmem_wstrb),
        .dmem_re(dmem_re), .dmem_stb(dmem_stb), .dmem_stall(1'b0), .dmem_ack(dmem_ack),
        .dmem_rdata(dmem_rdata),
        .irq_timer(irq_timer), .irq_external(1'b0),     // nothing on the board drives an external IRQ
        .halted(halted), .trap(trap), .cycles(cycles), .instret(instret)
    );

    wire is_io = dmem_addr[31];
    wire [31:0] ram_rdata;

    bzbz_ram #(.WORDS(8192), .INIT(PROGRAM)) ram (
        .clk(clk),
        .i_addr(imem_addr), .i_rdata(imem_rdata),
        .d_addr(dmem_addr), .d_wdata(dmem_wdata), .d_wstrb(is_io ? 4'b0000 : dmem_wstrb),
        .d_rdata(ram_rdata)
    );

    // ---------------------------------------------------------------- peripherals
    reg  [7:0] led_q;
    wire       uart_busy;
    wire       io_low    = is_io && !dmem_addr[4];
    wire       tmr_sel   = is_io && dmem_addr[4];
    wire       uart_send = io_low && dmem_addr[3:2] == 2'd1 && dmem_wstrb[0];
    wire [31:0] tmr_rdata;

    always @(posedge clk)
        if (rst) led_q <= 8'd0;
        else if (io_low && dmem_addr[3:2] == 2'd0 && dmem_wstrb[0]) led_q <= dmem_wdata[7:0];

    bzbz_timer timer (
        .clk(clk), .rst(rst), .sel(tmr_sel), .addr(dmem_addr[3:2]), .wdata(dmem_wdata),
        .we(dmem_wstrb != 4'd0), .rdata(tmr_rdata), .irq(irq_timer)
    );

    bzbz_uart_tx #(.CLK_HZ(CLK_HZ)) uart (
        .clk(clk), .rst(rst), .send(uart_send), .data(dmem_wdata[7:0]),
        .busy(uart_busy), .tx(ftdi_rxd)
    );

    // reads return one cycle later, like the RAM
    reg        io_sel, tmr_rd;
    reg [31:0] io_rdata;
    always @(posedge clk) begin
        io_sel <= is_io;
        tmr_rd <= tmr_sel;
        case (dmem_addr[3:2])
            2'd0:    io_rdata <= {24'd0, led_q};
            2'd1:    io_rdata <= {31'd0, uart_busy};
            default: io_rdata <= cycles[31:0];
        endcase
    end

    assign dmem_rdata = !io_sel ? ram_rdata : tmr_rd ? tmr_rdata : io_rdata;
    // every LED lights up on a trap, so a crashed program is obvious on the board
    assign led = trap ? 8'hff : led_q;
endmodule

`default_nettype wire
