`timescale 1ns / 1ps
`default_nettype none

// Drives Clanker only through its bus, the way a CPU would, and checks every result
// against a plain integer model of the same maths.
//
//   +runs=<n>   random matrix multiplies after the directed corner cases (default 60)
//   +seed=<n>   random seed (default 1)
module tb;
    localparam N = 8, KMAX = 256;

    reg clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;

    reg         sel = 1'b0;
    reg  [15:0] addr = 16'd0;
    reg  [31:0] wdata = 32'd0;
    reg  [3:0]  wstrb = 4'd0;
    wire [31:0] rdata;
    wire        done;

    clanker #(.N(N), .KMAX(KMAX)) dut (
        .clk(clk), .rst(rst), .sel(sel), .addr(addr), .wdata(wdata), .wstrb(wstrb),
        .rdata(rdata), .done(done)
    );

    // ---------------------------------------------------------------- bus helpers
    task write32(input [15:0] a, input [31:0] d);
        begin
            @(negedge clk);
            sel = 1'b1; addr = a; wdata = d; wstrb = 4'hf;
            @(negedge clk);
            sel = 1'b0; wstrb = 4'h0;
        end
    endtask

    task read32(input [15:0] a, output [31:0] d);
        begin
            @(negedge clk);
            sel = 1'b1; addr = a; wstrb = 4'h0;
            @(negedge clk);
            sel = 1'b0;
            d = rdata;
        end
    endtask

    // ---------------------------------------------------------------- test data + reference
    integer A [0:N-1][0:KMAX-1];
    integer B [0:KMAX-1][0:N-1];
    integer bias [0:N-1];
    integer seed, runs, errors, total_cycles, total_macs, run_no;

    function integer rand8(input integer mode);
        begin
            case (mode)
                1:       rand8 = -128;                                   // worst-case magnitude
                2:       rand8 = 127;
                default: rand8 = ($random(seed) % 256 + 256) % 256 - 128;
            endcase
        end
    endfunction

    function integer sat8(input integer v);
        sat8 = (v > 127) ? 127 : (v < -128) ? -128 : v;
    endfunction

    task run_case(input integer K, input integer shift, input integer relu, input integer mode);
        integer i, j, k, w, ref_c, ref_q, got_q, cyc;
        reg [31:0] word, got;
        begin
            for (i = 0; i < N; i = i + 1) for (k = 0; k < K; k = k + 1) A[i][k] = rand8(mode);
            for (k = 0; k < K; k = k + 1) for (j = 0; j < N; j = j + 1) B[k][j] = rand8(mode == 1 ? 1 : mode);
            for (j = 0; j < N; j = j + 1) bias[j] = $random(seed) % 100000;

            // operands: four int8 per word, A by row, B by column
            for (i = 0; i < N; i = i + 1)
                for (w = 0; w < (K + 3) / 4; w = w + 1) begin
                    for (k = 0; k < 4; k = k + 1)
                        word[8*k +: 8] = (4*w + k < K) ? A[i][4*w + k] : 0;
                    write32(16'h1000 + 4 * (i * KMAX / 4 + w), word);
                end
            for (j = 0; j < N; j = j + 1)
                for (w = 0; w < (K + 3) / 4; w = w + 1) begin
                    for (k = 0; k < 4; k = k + 1)
                        word[8*k +: 8] = (4*w + k < K) ? B[4*w + k][j] : 0;
                    write32(16'h2000 + 4 * (j * KMAX / 4 + w), word);
                end
            for (j = 0; j < N; j = j + 1) write32(16'h0100 + 4 * j, bias[j]);
            write32(16'h0008, K);
            write32(16'h000C, shift);
            write32(16'h0000, {30'd0, relu[0], 1'b1});

            got = 32'd0;
            while (!got[1]) read32(16'h0004, got);
            read32(16'h0010, got);
            cyc = got;
            total_cycles = total_cycles + cyc;
            total_macs   = total_macs + N * N * K;

            for (i = 0; i < N; i = i + 1)
                for (j = 0; j < N; j = j + 1) begin
                    ref_c = 0;
                    for (k = 0; k < K; k = k + 1) ref_c = ref_c + A[i][k] * B[k][j];
                    read32(16'h3000 + 4 * (i * N + j), got);
                    if ($signed(got) !== ref_c) begin
                        errors = errors + 1;
                        if (errors < 10) $display("  C[%0d][%0d] = %0d, expected %0d (K=%0d)", i, j, $signed(got), ref_c, K);
                    end
                    ref_q = (ref_c + bias[j]) >>> shift;
                    if (relu && ref_q < 0) ref_q = 0;
                    ref_q = sat8(ref_q);
                    read32(16'h4000 + 4 * (i * N + j), got);
                    got_q = $signed(got);
                    if (got_q !== ref_q) begin
                        errors = errors + 1;
                        if (errors < 10) $display("  Q[%0d][%0d] = %0d, expected %0d", i, j, got_q, ref_q);
                    end
                end
            run_no = run_no + 1;
        end
    endtask

    integer r, info;
    reg [31:0] tmp;
    initial begin
        if (!$test$plusargs("novcd")) begin
            $dumpfile("build/sim.vcd");
            $dumpvars(1, tb);
            $dumpvars(1, dut);
        end
        if (!$value$plusargs("runs=%d", runs)) runs = 60;
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        errors = 0; total_cycles = 0; total_macs = 0; run_no = 0;
        repeat (3) @(posedge clk);
        rst = 1'b0;

        read32(16'h0014, tmp);
        $display("Clanker %0dx%0d, KMAX %0d", tmp[15:0], tmp[15:0], tmp[31:16]);

        // directed corner cases
        run_case(1,    0, 0, 0);       // shortest reduction
        run_case(KMAX, 0, 0, 1);       // longest reduction, every product +16384: largest sum
        run_case(KMAX, 0, 0, 0);
        run_case(37,   4, 1, 0);       // odd K, ReLU, shift
        run_case(64,  10, 0, 2);       // saturates high after shift
        run_case(16,  31, 1, 0);       // huge shift
        // random
        for (r = 0; r < runs; r = r + 1)
            run_case(1 + ($random(seed) % KMAX + KMAX) % KMAX, ($random(seed) % 16 + 16) % 16, $random(seed) & 1, 0);

        $display("%0d runs, %0d MACs in %0d cycles = %0d.%02d MAC/cycle (peak %0d)",
                 run_no, total_macs, total_cycles, total_macs / total_cycles,
                 (total_macs * 100 / total_cycles) % 100, N * N);
        if (errors == 0) $display("PASS");
        else             $display("FAIL: %0d mismatches", errors);
        $finish;
    end
endmodule

`default_nettype wire
