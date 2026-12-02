`timescale 1ns/1ps
// 两个实例共用的 top 功能仿真（sim_call.py 调用）：clk 50 MHz；消抖、LED 步长与两种暂停按参数缩短。
// 上电后先按 MP 次模式键，再按 SP 次速度键；之后再跑 RUN 个周期。打印（第一列是 clk 周期数）：
//   REQ  周期 入口编号        lines 中为 1 的线（每个周期至多一根；多根时打印 MULTI）
//   PRESS 周期 m|s           按键松开
//   MODE、SPEED 周期 值       前置调用的模式、速度改变（u_front.mode、speed）
//   LED  周期 五位            LED 变化
//   FRAME 周期 位数 位串      clk_out 停 4 个周期以上算一帧结束；定义 EXT 时见下
// 定义 EXT 时（fpga/rom）：top 的端口为 clk_out、sdo、frame，多一个暂停参数 P5；在 clk_out 下降沿采样，frame 为 1 的位是一帧
module tb_call;
    parameter N = 128;
    parameter MP = 0, SP = 0, BP = 1;
    parameter RUN = 100000;
    parameter P1 = 5000, P10 = 50000, P5 = 25000;

    reg clk = 0;
    reg [1:0] button = 2'b11;
    wire [4:0] led;
    wire clk_out, sdo, frame;
`ifdef GATED
    // fpga/rom-2wire：门控 clk_out＋sdo，连续文本
    top #(.DEB(4), .LEDW(10), .P1(P1), .P5(P5), .P10(P10), .BP(BP)) dut (.clk(clk), .button(button), .led(led), .clk_out(clk_out), .sdo(sdo));
    assign frame = 1'b0;
`elsif ONEWIRE
    // fpga/rom-1wire：只有 txd 一根线（4B5B＋NRZI，100 MBd）
    wire txd;
    top #(.DEB(4), .LEDW(10), .P1(P1), .P5(P5), .P10(P10), .BP(BP)) dut (.clk(clk), .button(button), .led(led), .txd(txd));
    assign clk_out = 1'b0, sdo = 1'b0, frame = 1'b0;
`elsif EXT
    top #(.DEB(4), .LEDW(10), .P1(P1), .P5(P5), .P10(P10), .BP(BP)) dut (.clk(clk), .button(button), .led(led), .clk_out(clk_out), .sdo(sdo), .frame(frame));
`else
    top #(.DEB(4), .LEDW(10), .P1(P1), .P10(P10), .BP(BP)) dut (.clk(clk), .button(button), .led(led), .clk_out(clk_out), .sdo(sdo));
`endif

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
`ifdef GATED
    // 接收方：在 clk_out 下降沿采样 sdo，每 8 位一个字节（高位在前），打印 BYTE 周期 八位
    reg [7:0] by = 0;
    integer nbit = 0;
    reg hi = 0;                                   // 只计真正的 1→0：上电时 x→0 也会触发 negedge
    always @(posedge clk_out) if (clk_out === 1'b1) hi = 1;
    always @(negedge clk_out) if (hi) begin
        hi = 0;
        by = {by[6:0], sdo}; nbit = nbit + 1;
        if (nbit == 8) begin $display("BYTE %0d %b", cyc, by); nbit = 0; end
    end
`elsif ONEWIRE
    // 接收方：不用 FPGA 的时钟，用自己的过采样时钟（约 400 MHz，比 4 倍偏快 0.12%）从 txd 上恢复时钟（见 fpga/rom-1wire/README.md）。
    // 每看到一次跳变就把相位计数清零；两次跳变之间每 4 个采样是一个符号，计数为 2、6、10……时在符号中间附近取样。
    // NRZI：本次取样与上次取样不同为 1，相同为 0。找到 J K（1100010001）后按 5 位一组解码，直到 T R。
    reg osclk = 0;
    always #(1.2485) osclk = ~osclk;
    reg prev = 0, lastlvl = 0;
    integer ph = 0, st = 0, gc = 0, cause = 0, herr = 0;
    reg [9:0] win = 0;
    reg [4:0] grp = 0;
    reg [3:0] nib;
    reg isdata;
    task rxbit(input b);
        begin
            win = {win[8:0], b};
            if (st == 0) begin
                if (win == 10'b1100010001) begin st = 1; gc = 0; bits = 0; nb = 0; herr = 0; end
            end else begin
                grp = {grp[3:0], b}; gc = gc + 1;
                if (gc == 5) begin
                    gc = 0; isdata = 1;
                    case (grp)
                        5'b11110: nib = 4'h0; 5'b01001: nib = 4'h1; 5'b10100: nib = 4'h2; 5'b10101: nib = 4'h3;
                        5'b01010: nib = 4'h4; 5'b01011: nib = 4'h5; 5'b01110: nib = 4'h6; 5'b01111: nib = 4'h7;
                        5'b10010: nib = 4'h8; 5'b10011: nib = 4'h9; 5'b10110: nib = 4'hA; 5'b10111: nib = 4'hB;
                        5'b11010: nib = 4'hC; 5'b11011: nib = 4'hD; 5'b11100: nib = 4'hE; 5'b11101: nib = 4'hF;
                        default: isdata = 0;
                    endcase
                    if (st == 2) begin
                        if (grp == 5'b00111) begin
                            if (herr) $display("FRAME %0d 0 ERR%0d", cyc, cause);
                            else if (nb == 0) $display("FRAME %0d 0 -", cyc);
                            else $display("FRAME %0d %0d %b", cyc, nb, bits);
                        end else $display("FRAME %0d 0 BAD", cyc);
                        st = 0;
                    end else if (grp == 5'b01101) st = 2;
                    else if (grp == 5'b00100) herr = 1;
                    else if (isdata) begin
                        if (herr) cause = nib; else begin bits = {bits[59:0], nib}; nb = nb + 4; end
                    end else begin $display("FRAME %0d 0 BAD", cyc); st = 0; end
                end
            end
        end
    endtask
    always @(posedge osclk) begin
        if (txd !== prev) begin prev = txd; ph = 0; end else ph = ph + 1;
        if (ph % 4 == 2) begin rxbit(txd != lastlvl); lastlvl = txd; end
    end
`elsif FAST
    // fpga/rom-fast：clk_out 上升沿采 frame 与第一位，下降沿采第二位；上升沿时 frame 为 0 且已收到位，一帧结束
    reg fr_s = 0;
    always @(posedge clk_out) begin
        fr_s = frame;
        if (frame) begin bits = {bits[62:0], sdo}; nb = nb + 1; end
        else if (nb > 0) begin $display("FRAME %0d %0d %b", cyc, nb, bits); nb = 0; bits = 0; end
    end
    always @(negedge clk_out) if (fr_s) begin bits = {bits[62:0], sdo}; nb = nb + 1; end
`elsif EXT
    always @(negedge clk_out) begin
        if (frame) begin bits = {bits[62:0], sdo}; nb = nb + 1; end
        else if (nb > 0) begin $display("FRAME %0d %0d %b", cyc, nb, bits); nb = 0; bits = 0; end
    end
`else
    always @(posedge clk) begin
        co_d <= clk_out;
        if (clk_out && !co_d) begin bits <= {bits[62:0], sdo}; nb <= nb + 1; idle <= 0; end
        else begin
            idle <= idle + 1;
            if (idle == 4 && nb > 0) begin $display("FRAME %0d %0d %b", cyc, nb, bits); nb <= 0; bits <= 0; end
        end
    end
`endif
endmodule
