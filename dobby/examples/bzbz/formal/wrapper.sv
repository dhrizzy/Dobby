// riscv-formal wrapper: BZBZ with every input left to the solver.
module rvfi_wrapper (
    input clock,
    input reset,
    `RVFI_OUTPUTS
);
    (* keep *) `rvformal_rand_reg [31:0] imem_rdata;
    (* keep *) `rvformal_rand_reg [31:0] dmem_rdata;
    (* keep *) `rvformal_rand_reg        irq_timer;
    (* keep *) `rvformal_rand_reg        irq_external;
`ifdef BZBZ_BUS_WAITS
    // random request stalls and late answers (formal/checks_bus.cfg)
    (* keep *) `rvformal_rand_reg        dmem_stall;
    (* keep *) `rvformal_rand_reg        dmem_late;
`else
    // a block-RAM-like slave: never stalls, answers in the next cycle
    wire dmem_stall = 1'b0;
    wire dmem_late  = 1'b0;
`endif

    // the slave: one request outstanding, answered any number of cycles later
    reg pending = 1'b0;
    wire dmem_ack = pending && !dmem_late;
    always @(posedge clock)
        if (reset) pending <= 1'b0;
        else if (dmem_stb && !dmem_stall) pending <= 1'b1;
        else if (dmem_ack) pending <= 1'b0;

    (* keep *) wire [31:0] imem_addr, dmem_addr, dmem_wdata;
    (* keep *) wire [3:0]  dmem_wstrb;
    (* keep *) wire        dmem_re, dmem_stb, halted, trap;
    (* keep *) wire [63:0] cycles, instret;

    bzbz_core uut (
        .clk(clock), .rst(reset),
        .imem_addr(imem_addr), .imem_rdata(imem_rdata),
        .dmem_addr(dmem_addr), .dmem_wdata(dmem_wdata), .dmem_wstrb(dmem_wstrb),
        .dmem_re(dmem_re), .dmem_stb(dmem_stb), .dmem_stall(dmem_stall), .dmem_ack(dmem_ack),
        .dmem_rdata(dmem_rdata),
        .irq_timer(irq_timer), .irq_external(irq_external),
        .halted(halted), .trap(trap), .cycles(cycles), .instret(instret),
        `RVFI_CONN32
    );
endmodule
