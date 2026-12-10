`timescale 1ns/1ps
`default_nettype none

// Runs a program on the core until ecall/ebreak, then prints everything the test scripts compare:
//   UART output, registers, a window of data memory and the performance counters.
//
//   +prog=<file.hex>    program image            (default sw/images/hello.hex)
//   +max=<cycles>       give up after this many  (default 2000000)
module tb;
    reg clk = 1'b0;
    reg rst = 1'b1;
    always #5 clk = ~clk;

    wire [31:0] imem_addr, imem_rdata, dmem_addr, dmem_wdata, dmem_rdata, ram_rdata;
    wire [3:0]  dmem_wstrb;
    wire        dmem_re, halted, trap;
    wire [63:0] cycles, instret;

    bzbz_core dut (
        .clk(clk), .rst(rst),
        .imem_addr(imem_addr), .imem_rdata(imem_rdata),
        .dmem_addr(dmem_addr), .dmem_wdata(dmem_wdata), .dmem_wstrb(dmem_wstrb),
        .dmem_re(dmem_re), .dmem_rdata(dmem_rdata),
        .halted(halted), .trap(trap), .cycles(cycles), .instret(instret)
    );

    wire is_io = dmem_addr[31];

    bzbz_ram #(.WORDS(8192)) ram (
        .clk(clk), .i_addr(imem_addr), .i_rdata(imem_rdata),
        .d_addr(dmem_addr), .d_wdata(dmem_wdata), .d_wstrb(is_io ? 4'b0000 : dmem_wstrb),
        .d_rdata(ram_rdata)
    );

    // I/O as seen by software: LED register, UART (never busy here), cycle counter
    reg        io_sel;
    reg [31:0] io_rdata;
    reg [7:0]  leds;
    always @(posedge clk) begin
        io_sel   <= is_io;
        io_rdata <= (dmem_addr[3:2] == 2'd0) ? {24'd0, leds} :
                    (dmem_addr[3:2] == 2'd1) ? 32'd0 : cycles[31:0];
        if (is_io && dmem_wstrb[0]) begin
            if (dmem_addr[3:2] == 2'd0) leds <= dmem_wdata[7:0];
            if (dmem_addr[3:2] == 2'd1) $write("%c", dmem_wdata[7:0]);
        end
    end
    assign dmem_rdata = io_sel ? io_rdata : ram_rdata;

    reg [8*256-1:0] prog;
    integer max_cycles, i;

    initial begin
        if (!$value$plusargs("prog=%s", prog)) prog = "sw/images/hello.hex";
        if (!$value$plusargs("max=%d", max_cycles)) max_cycles = 2000000;
        for (i = 0; i < 8192; i = i + 1) ram.mem[i] = 32'd0;
        $readmemh(prog, ram.mem);
        leds = 8'd0;
        repeat (4) @(posedge clk);
        rst <= 1'b0;

        while (!halted && cycles < max_cycles) @(posedge clk);
        repeat (2) @(posedge clk);

        $display("");
        $display("STATUS %s", trap ? "trap" : halted ? "halt" : "timeout");
        $display("CYCLES %0d", cycles);
        $display("INSTRET %0d", instret);
        $display("LEDS %02x", leds);
        for (i = 1; i < 32; i = i + 1)
            $display("REG %0d %08x", i, dut.regfile.regs[i]);
        // data window used by the self-checking and random tests: 0x6000 - 0x63FF
        for (i = 0; i < 256; i = i + 1)
            $display("MEM %04x %08x", 32'h6000 + 4 * i, ram.mem[(32'h6000 >> 2) + i]);
        $finish;
    end
endmodule

`default_nettype wire
