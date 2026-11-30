`timescale 1ns/1ps
// 两个实例共用的 top 功能仿真（sim_call.py 调用）：clk 50 MHz；消抖、LED 步长与两种暂停按参数缩短。
// 上电后先按 MP 次模式键，再按 SP 次速度键；之后再跑 RUN 个周期。打印（第一列是 clk 周期数）：
//   REQ  周期 入口编号        lines 中为 1 的线（每个周期至多一根；多根时打印 MULTI）
//   PRESS 周期 m|s           按键松开
//   MODE、SPEED 周期 值       前置调用的模式、速度改变（u_front.mode、speed）
//   LED  周期 五位            LED 变化
//   FRAME 周期 位数 位串      clk_out 停 4 个周期以上算一帧结束
module tb_call;
    parameter N = 128;
    parameter MP = 0, SP = 0, BP = 1;
    parameter RUN = 100000;
    parameter P1 = 5000, P10 = 50000;

    reg clk = 0;
    reg [1:0] button = 2'b11;
    wire [4:0] led;
    wire clk_out, sdo;
    top #(.DEB(4), .LEDW(10), .P1(P1), .P10(P10), .BP(BP)) dut (.clk(clk), .button(button), .led(led), .clk_out(clk_out), .sdo(sdo));

    always #10 clk = ~clk;
    integer cyc = 0;
    always @(posedge clk) cyc <= cyc + 1;

    task press(input integer b);
        begin
            button[b] = 1'b0; repeat (60) @(posedge clk);
            button[b] = 1'b1; repeat (60) @(posedge clk);
            $display("PRESS %0d %s", cyc, b == 0 ? "m" : "s");
        end
    endtask

    integer k;
    initial begin
        repeat (20) @(posedge clk);
        for (k = 0; k < MP; k = k + 1) press(0);
        for (k = 0; k < SP; k = k + 1) press(1);
        repeat (RUN) @(posedge clk);
        $display("END %0d", cyc);
        $finish;
    end

    integer i, cnt, at;
    always @(posedge clk) begin
        cnt = 0; at = 0;
        for (i = 0; i < N; i = i + 1) if (dut.lines[i]) begin cnt = cnt + 1; at = i; end
        if (cnt == 1) $display("REQ %0d %0d", cyc, at);
        else if (cnt > 1) $display("MULTI %0d", cyc);
    end

    reg [1:0] md = 0, sd = 0;
    always @(posedge clk) begin
        md <= dut.u_front.mode; sd <= dut.u_front.speed;
        if (dut.u_front.mode != md) $display("MODE %0d %0d", cyc, dut.u_front.mode);
        if (dut.u_front.speed != sd) $display("SPEED %0d %0d", cyc, dut.u_front.speed);
    end

    reg [4:0] led_d = 0;
    always @(posedge clk) begin led_d <= led; if (led != led_d) $display("LED %0d %b", cyc, led); end

    reg [63:0] bits = 0;
    integer nb = 0, idle = 0;
    reg co_d = 0;
    always @(posedge clk) begin
        co_d <= clk_out;
        if (clk_out && !co_d) begin bits <= {bits[62:0], sdo}; nb <= nb + 1; idle <= 0; end
        else begin
            idle <= idle + 1;
            if (idle == 4 && nb > 0) begin $display("FRAME %0d %0d %b", cyc, nb, bits); nb <= 0; bits <= 0; end
        end
    end
endmodule
