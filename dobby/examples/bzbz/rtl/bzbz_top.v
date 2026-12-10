`timescale 1ns / 1ps
`default_nettype none

// BZBZ on the ULX3S: core + 32 KiB RAM + LEDs + UART.
//
// Memory map
//   0x0000_0000 - 0x0000_7FFF   RAM (program and data)
//   0x8000_0000                 LEDs        (write: led[7:0], read back)
//   0x8000_0004                 UART        (write: send byte, read: bit 0 = busy)
//   0x8000_0008                 cycle count (read, low 32 bits)
module bzbz_top #(
    parameter CLK_HZ   = 25_000_000,
    parameter PROGRAM  = "sw/images/demo.hex"
) (
    input  wire       clk_25mhz,
    output wire [7:0] led,
    output wire       ftdi_rxd          // FPGA -> PC serial
);
    // power-on reset: hold for 16 cycles after configuration
    reg [4:0] por = 5'd0;
    wire rst = !por[4];
    always @(posedge clk_25mhz) if (!por[4]) por <= por + 5'd1;

    wire [31:0] imem_addr, imem_rdata, dmem_addr, dmem_wdata, dmem_rdata;
    wire [3:0]  dmem_wstrb;
    wire        dmem_re, halted, trap;
    wire [63:0] cycles, instret;

    bzbz_core core (
        .clk(clk_25mhz), .rst(rst),
        .imem_addr(imem_addr), .imem_rdata(imem_rdata),
        .dmem_addr(dmem_addr), .dmem_wdata(dmem_wdata), .dmem_wstrb(dmem_wstrb),
        .dmem_re(dmem_re), .dmem_rdata(dmem_rdata),
        .halted(halted), .trap(trap), .cycles(cycles), .instret(instret)
    );

    wire is_io = dmem_addr[31];
    wire [31:0] ram_rdata;

    bzbz_ram #(.WORDS(8192), .INIT(PROGRAM)) ram (
        .clk(clk_25mhz),
        .i_addr(imem_addr), .i_rdata(imem_rdata),
        .d_addr(dmem_addr), .d_wdata(dmem_wdata), .d_wstrb(is_io ? 4'b0000 : dmem_wstrb),
        .d_rdata(ram_rdata)
    );

    // ---------------------------------------------------------------- peripherals
    reg  [7:0] led_q;
    wire       uart_busy;
    wire       uart_send = is_io && dmem_addr[3:2] == 2'd1 && dmem_wstrb[0];

    always @(posedge clk_25mhz)
        if (rst) led_q <= 8'd0;
        else if (is_io && dmem_addr[3:2] == 2'd0 && dmem_wstrb[0]) led_q <= dmem_wdata[7:0];

    bzbz_uart_tx #(.CLK_HZ(CLK_HZ)) uart (
        .clk(clk_25mhz), .rst(rst), .send(uart_send), .data(dmem_wdata[7:0]),
        .busy(uart_busy), .tx(ftdi_rxd)
    );

    // reads return one cycle later, like the RAM
    reg        io_sel;
    reg [31:0] io_rdata;
    always @(posedge clk_25mhz) begin
        io_sel <= is_io;
        case (dmem_addr[3:2])
            2'd0:    io_rdata <= {24'd0, led_q};
            2'd1:    io_rdata <= {31'd0, uart_busy};
            default: io_rdata <= cycles[31:0];
        endcase
    end

    assign dmem_rdata = io_sel ? io_rdata : ram_rdata;
    // every LED lights up on a trap, so a crashed program is obvious on the board
    assign led = trap ? 8'hff : led_q;
endmodule

`default_nettype wire
