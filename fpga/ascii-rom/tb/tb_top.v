`timescale 1ns/1ps
// top 的功能仿真：clk 为 50 MHz；clk_in 周期与请求个数由参数给定。
// 前置占位每个 step=1 的 clk_in 上升沿发出一次请求，依次是入口 Q1、Q2、…（ASCII 码 0、1、…，满 128 后回到 0）。
// 按 clk_out 上升沿采样 sdo，clk_out 停 4 个 clk 周期以上算一帧结束，每帧打印一行：FRAME 位数 位串。
module tb_top;
    parameter CLKIN_HALF = 50;      // clk_in 半周期（ns）：50 → 10 MHz
    parameter NREQ = 128;           // 请求个数
    parameter TAIL_US = 80;         // 请求结束后再跑多久（微秒），让缓冲发完

    reg clk = 0, clk_in = 0, step = 0;
    wire clk_out, sdo;
    top dut (.clk(clk), .clk_in(clk_in), .step(step), .clk_out(clk_out), .sdo(sdo));

    always #10 clk = ~clk;
    always #(CLKIN_HALF) clk_in = ~clk_in;

    // 请求：等两个时钟域都出复位后，在 clk_in 下降沿拉高 step，保持 NREQ 个上升沿
    integer n = 0;
    initial begin
        #400;
        @(negedge clk_in) step = 1;
        while (n < NREQ) begin @(posedge clk_in); n = n + 1; end
        @(negedge clk_in) step = 0;
        #(TAIL_US * 1000);
        $display("END requests=%0d", NREQ);
        $finish;
    end

    // 收帧
    reg [15:0] bits = 0;
    integer nb = 0, idle = 0;
    reg co_d = 0;
    always @(posedge clk) begin
        co_d <= clk_out;
        if (clk_out && !co_d) begin bits <= {bits[14:0], sdo}; nb <= nb + 1; idle <= 0; end
        else begin
            idle <= idle + 1;
            if (idle == 4 && nb > 0) begin
                $display("FRAME %0d %b", nb, bits & ((16'd1 << nb) - 1));
                nb <= 0; bits <= 0;
            end
        end
    end
endmodule
