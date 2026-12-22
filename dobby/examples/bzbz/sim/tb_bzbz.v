`timescale 1ns/1ps
`default_nettype none

// Runs a program on the core until ecall/ebreak, then prints everything the test scripts compare:
//   UART output, registers, a window of data memory and the performance counters.
//
//   +prog=<file.hex>    program image            (default sw/images/hello.hex)
//   +max=<cycles>       give up after this many  (default 2000000)
//   +trace              print each instruction leaving EX (pc, instruction word)
//   +waits              the data bus stalls requests and delays answers at random
//   +sig_begin=<hex> +sig_end=<hex> +sig_file=<path>
//                       also write memory [begin, end) to a file, one word per line
//                       (riscv-arch-test signatures); build with -DTB_RAM_WORDS=n for big tests
`ifndef TB_RAM_WORDS
`define TB_RAM_WORDS 8192
`endif
// TB_ARCHTEST: riscv-arch-test layout, code and data at 0x8000_0000 (the RAM ignores the high
// address bits), no I/O region
`ifdef TB_ARCHTEST
`define TB_RESET_PC 32'h8000_0000
`else
`define TB_RESET_PC 32'h0000_0000
`endif
module tb;
    reg clk = 1'b0;
    reg rst = 1'b1;
    always #5 clk = ~clk;

    wire [31:0] imem_addr, imem_rdata, dmem_addr, dmem_wdata, dmem_rdata, ram_rdata;
    wire [3:0]  dmem_wstrb;
    wire        dmem_re, dmem_stb, dmem_stall, dmem_ack, halted, trap, irq_timer;
    reg         irq_ext = 1'b0;
    wire [63:0] cycles, instret;

    bzbz_core #(.RESET_PC(`TB_RESET_PC)) dut (
        .clk(clk), .rst(rst),
        .imem_addr(imem_addr), .imem_rdata(imem_rdata),
        .dmem_addr(dmem_addr), .dmem_wdata(dmem_wdata), .dmem_wstrb(dmem_wstrb),
        .dmem_re(dmem_re), .dmem_stb(dmem_stb), .dmem_stall(dmem_stall), .dmem_ack(dmem_ack),
        .dmem_rdata(dmem_rdata),
        .irq_timer(irq_timer), .irq_external(irq_ext),
        .halted(halted), .trap(trap), .cycles(cycles), .instret(instret)
    );

`ifdef TB_ARCHTEST
    wire is_io = 1'b0;
`else
    wire is_io = dmem_addr[31];
`endif

    // ---------------------------------------------------------------- data bus slave
    // A request is taken when stb && !stall; the slave's word is ready the cycle after. Normally it
    // acks right then; with +waits it stalls requests and holds the answer back at random.
    reg  waits = 1'b0, stall_r = 1'b0;
    initial waits = $test$plusargs("waits");
    always @(posedge clk) stall_r <= waits && ($random & 3) == 0;
    assign dmem_stall = stall_r;
    wire take = dmem_stb && !dmem_stall;

    reg        busy = 1'b0, held_v = 1'b0;
    reg [1:0]  delay = 2'd0;
    reg [31:0] held;
    wire [31:0] slave_rdata;
    assign dmem_ack   = busy && delay == 2'd0;
    assign dmem_rdata = held_v ? held : slave_rdata;
    always @(posedge clk) begin
        if (rst) busy <= 1'b0;
        else if (take) begin
            busy <= 1'b1; held_v <= 1'b0; delay <= waits ? $random : 2'd0;
        end else if (busy) begin
            if (dmem_ack) busy <= 1'b0;
            if (!held_v) begin held <= slave_rdata; held_v <= 1'b1; end
            if (delay != 2'd0) delay <= delay - 2'd1;
        end
    end

    bzbz_ram #(.WORDS(`TB_RAM_WORDS)) ram (
        .clk(clk), .i_addr(imem_addr), .i_rdata(imem_rdata),
        .d_addr(dmem_addr), .d_wdata(dmem_wdata), .d_wstrb((is_io || !take) ? 4'b0000 : dmem_wstrb),
        .d_rdata(ram_rdata)
    );

    // I/O as seen by software: 0x00 LEDs, 0x04 UART (never busy here), 0x08 cycle counter,
    // 0x10-0x1C machine timer, 0x20 external interrupt line (testbench only: write bit 0)
    wire       tmr_sel = is_io && dmem_addr[5:4] == 2'b01;
    wire       io_low  = is_io && dmem_addr[5:4] == 2'b00;
    wire [31:0] tmr_rdata;
    reg        io_sel, tmr_rd;
    reg [31:0] io_rdata;
    reg [7:0]  leds;

    bzbz_timer timer (
        .clk(clk), .rst(rst), .sel(tmr_sel), .addr(dmem_addr[3:2]), .wdata(dmem_wdata),
        .we(take && dmem_wstrb != 4'd0), .rdata(tmr_rdata), .irq(irq_timer)
    );

    always @(posedge clk) begin
        io_sel   <= is_io;
        tmr_rd   <= tmr_sel;
        io_rdata <= !io_low                    ? {31'd0, irq_ext} :
                    (dmem_addr[3:2] == 2'd0)   ? {24'd0, leds} :
                    (dmem_addr[3:2] == 2'd1)   ? 32'd0 : cycles[31:0];
        if (take && dmem_wstrb[0]) begin
            if (io_low && dmem_addr[3:2] == 2'd0) leds <= dmem_wdata[7:0];
            if (io_low && dmem_addr[3:2] == 2'd1) $write("%c", dmem_wdata[7:0]);
            if (is_io && dmem_addr[5:4] == 2'b10) irq_ext <= dmem_wdata[0];
        end
    end
    assign slave_rdata = !io_sel ? ram_rdata : tmr_rd ? tmr_rdata : io_rdata;

    // +trace: print every instruction as it passes through EX
    reg trace = 1'b0;
    initial trace = $test$plusargs("trace");
    always @(posedge clk)
        if (trace && dut.valid_e && !dut.stall_ex)
            $display("EX %08x %08x", dut.pc_e, dut.instr_e);

    reg [8*256-1:0] prog, sig_path;
    integer max_cycles, i, sig_fd;
    reg [31:0] sig_begin, sig_end;

    initial begin
        if (!$value$plusargs("prog=%s", prog)) prog = "sw/images/hello.hex";
        if (!$value$plusargs("max=%d", max_cycles)) max_cycles = 2000000;
        for (i = 0; i < `TB_RAM_WORDS; i = i + 1) ram.mem[i] = 32'd0;
        $readmemh(prog, ram.mem);
        leds = 8'd0;
        repeat (4) @(posedge clk);
        rst <= 1'b0;

        while (!halted && cycles < max_cycles) @(posedge clk);
        repeat (2) @(posedge clk);

        if ($value$plusargs("sig_begin=%h", sig_begin) && $value$plusargs("sig_end=%h", sig_end) &&
            $value$plusargs("sig_file=%s", sig_path)) begin
            sig_fd = $fopen(sig_path, "w");
            for (i = sig_begin >> 2; i < sig_end >> 2; i = i + 1)
                $fdisplay(sig_fd, "%08x", ram.mem[i % `TB_RAM_WORDS]);
            $fclose(sig_fd);
        end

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
