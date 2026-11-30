// ASCII 全表 rom（方案 A）在 Icepi Zero（ECP5 25F，CABGA256）上的实现，按 FPGA.md 第 2.4、3 节。
// 对应的模型是 assets/ascii-bit-design/ASCII.jkm.json（gen_jkm.py 生成，check_jkm.py 按 JKRD8 第 9 节核对）：
// 根 JKS G1 写 "type": "rom"，第 k 根通知线对应输入入口 Q(k+1)，表中这一行就是 ASCII 码 k，所以下面 rom_src 的或门就是这张表。
// 五个部分各是一个 keep_hierarchy 模块，布局布线后可按实例名分组统计与定位：
//   u_input 输入触发、u_sched 流程调度、u_src 源数据存储、u_fifo FIFO 队列、u_out 输出。
// u_front 是前置调用（../front_call.v）：JKRD8 尚未定义 JKM 调用，由两个按钮选择调用模式与速度、驱动 128 根通知线，
// 5 个 LED 按模式闪烁；它的资源单独统计，不算进 rom 设计。

module top #(
    parameter DEB = 19, parameter LEDW = 23,                                   // 前置调用的消抖与 LED 步长（仿真时改小）
    parameter [29:0] P1 = 30'd50000000, parameter [29:0] P10 = 30'd500000000,  // 暂停 1 秒、10 秒
    parameter BP = 1                                                           // 0 只用于仿真测试缓冲满报错
) (
    input  wire       clk,      // 板载 50 MHz（M1）
    input  wire [1:0] button,   // button[0]（C4）切换调用模式，button[1]（C5）切换速度；按下为 0
    output wire [4:0] led,      // 5 个 LED，按调用模式闪烁
    output wire       clk_out,  // 串行输出时钟，25 MHz，只在发送时翻转
    output wire       sdo       // 串行数据
);
    wire clk_in = clk;          // 没有外部引脚输入：前置调用与模型都在板载 50 MHz 下运行（FPGA.md 本文 3.7）
    wire         rst_in, rst_out;
    wire [127:0] lines;
    wire         v, multi, ok, full_w, afull_w, empty_r, pop, err_r, cause_r;
    wire [6:0]   qn, rdata;

    front_call #(.N(128), .W(7), .DEB(DEB), .LEDW(LEDW), .P1(P1), .P10(P10), .BP(BP)) u_front (.clk(clk_in), .rst(rst_in),
                           .btn_mode_n(button[0]), .btn_speed_n(button[1]), .afull(afull_w), .fdone(pop), .lines(lines), .led(led), .mode(), .speed());
    input_trigger u_input (.lines(lines), .v(v), .multi(multi));
    sched         u_sched (.clk_in(clk_in), .clk(clk), .v(v), .multi(multi), .full_w(full_w),
                           .rst_in(rst_in), .rst_out(rst_out), .ok(ok), .err_r(err_r), .cause_r(cause_r));
    rom_src       u_src   (.clk(clk_in), .rst(rst_in), .lines(lines), .ok(ok), .qn(qn));
    afifo         u_fifo  (.wclk(clk_in), .wrst(rst_in), .we(ok), .wdata(qn), .full(full_w), .afull(afull_w),
                           .rclk(clk), .rrst(rst_out), .re(pop), .rdata(rdata), .empty(empty_r));
    out_tx        u_out   (.clk(clk), .rst(rst_out), .empty(empty_r), .rdata(rdata), .pop(pop),
                           .err(err_r), .cause(cause_r), .clk_out(clk_out), .sdo(sdo));
endmodule


// 输入触发：v = 有请求；multi = 两根以上为 1（§11.3）。按二叉堆下标建树，A 为“有 1”，M 为“两个以上”
(* keep_hierarchy *)
module input_trigger (input wire [127:0] lines, output wire v, output wire multi);
    wire [255:0] A, M;
    genvar i;
    generate
        for (i = 0; i < 128; i = i + 1) begin : leaf
            assign A[128 + i] = lines[i];
            assign M[128 + i] = 1'b0;
        end
        for (i = 1; i < 128; i = i + 1) begin : node
            assign A[i] = A[2*i] | A[2*i+1];
            assign M[i] = M[2*i] | M[2*i+1] | (A[2*i] & A[2*i+1]);
        end
    endgenerate
    assign A[0] = 1'b0;
    assign M[0] = 1'b0;
    assign v     = A[1];
    assign multi = M[1];
endmodule

// 流程调度：执行条件、报错标志与原因、报错跨域同步、两个时钟域的上电复位同步
(* keep_hierarchy *)
module sched (
    input  wire clk_in, input wire clk,
    input  wire v, input wire multi, input wire full_w,
    output wire rst_in, output wire rst_out,
    output wire ok, output wire err_r, output wire cause_r
);
    reg [1:0] por_in = 2'b00, por_out = 2'b00;
    always @(posedge clk_in) por_in  <= {por_in[0], 1'b1};
    always @(posedge clk)    por_out <= {por_out[0], 1'b1};
    assign rst_in  = ~por_in[1];
    assign rst_out = ~por_out[1];

    reg err_w = 1'b0, cause_w = 1'b0;
    assign ok = v & ~multi & ~full_w & ~err_w;
    always @(posedge clk_in)
        if (rst_in) begin err_w <= 1'b0; cause_w <= 1'b0; end
        // cause_w 写 multi & v 而不是 multi：在 v=1 的条件下两者相同，但这样 D 端由本模块的 LUT 产生，
        // nextpnr 不会把输入触发里的 LUT 与这个触发器打包进同一个切片（每个 PFU 只放一个部分）
        else if (v & ~err_w & (multi | full_w)) begin err_w <= 1'b1; cause_w <= multi & v; end

    reg [1:0] es = 2'b00;
    always @(posedge clk)
        if (rst_out) es <= 2'b00; else es <= {es[0], err_w};
    assign err_r   = es[1];
    assign cause_r = cause_w;   // err_w 置 1 之后 cause_w 不再变化，err_r 为 1 时读它是稳定的
endmodule

// 源数据存储：查表。表从 ASCII.jkm.json 推出（gen_rom_v.py 按 JKRD8 §3.3 生成 build/rom_table.vh）：
// ROM_MASKS 的第 j 段（128 位）是“表中这一行第 j 位为 1”的输入入口，B_j 就是这些线取或；
// q 是 rom 输出成员中非常量位的寄存器（§10.1），B7 与 done 在表中各行相同且等于初值，是常量，不生成
(* keep_hierarchy *)
module rom_src (input wire clk, input wire rst, input wire [127:0] lines, input wire ok, output wire [6:0] qn);
    `include "rom_table.vh"
    genvar j;
    generate
        for (j = 0; j < 7; j = j + 1) begin : bit_
            assign qn[j] = |(lines & ROM_MASKS[j*128 +: 128]);
        end
    endgenerate
    (* keep *) reg [6:0] q = 7'd0;
    always @(posedge clk)
        if (rst) q <= 7'd0; else if (ok) q <= qn;
endmodule

// FIFO 队列：深 1024、宽 7 的异步 FIFO，存储推断为 EBR；两侧 11 位二进制与格雷码指针，两级同步
(* keep_hierarchy *)
module afifo #(parameter AW = 10, parameter DW = 7) (
    input  wire wclk, input wire wrst, input wire we, input wire [DW-1:0] wdata, output wire full, output reg afull = 1'b0,
    input  wire rclk, input wire rrst, input wire re, output wire [DW-1:0] rdata, output wire empty
);
    reg [DW-1:0] mem [0:(1<<AW)-1];
    reg [AW:0] wbin = 0, wgray = 0, rbin = 0, rgray = 0;
    reg [AW:0] rg1 = 0, rg2 = 0, wg1 = 0, wg2 = 0;

    wire [AW:0] wbin_n  = wbin + {{AW{1'b0}}, (we & ~full)};
    wire [AW:0] wgray_n = (wbin_n >> 1) ^ wbin_n;
    always @(posedge wclk)
        if (wrst) begin wbin <= 0; wgray <= 0; end else begin wbin <= wbin_n; wgray <= wgray_n; end
    always @(posedge wclk)
        if (we & ~full) mem[wbin[AW-1:0]] <= wdata;
    always @(posedge wclk)
        if (wrst) begin rg1 <= 0; rg2 <= 0; end else begin rg1 <= rgray; rg2 <= rg1; end
    assign full = (wgray == {~rg2[AW:AW-1], rg2[AW-2:0]});
    // 将满：写侧已用项数 ≥ 深度 − 16，打一拍给前置调用作背压（读指针晚到几个周期，只会更保守）
    wire [AW:0] rb2;                                   // rg2 由格雷码还原成二进制
    assign rb2[AW] = rg2[AW];
    genvar b;
    generate for (b = AW - 1; b >= 0; b = b - 1) begin : g2b assign rb2[b] = rb2[b+1] ^ rg2[b]; end endgenerate
    wire [AW:0] used = wbin - rb2;
    always @(posedge wclk) afull <= (used >= (1 << AW) - 16);

    wire [AW:0] rbin_n  = rbin + {{AW{1'b0}}, (re & ~empty)};
    wire [AW:0] rgray_n = (rbin_n >> 1) ^ rbin_n;
    always @(posedge rclk)
        if (rrst) begin rbin <= 0; rgray <= 0; end else begin rbin <= rbin_n; rgray <= rgray_n; end
    always @(posedge rclk)
        if (rrst) begin wg1 <= 0; wg2 <= 0; end else begin wg1 <= wgray; wg2 <= wg1; end
    assign empty = (rgray == wg2);

    reg [DW-1:0] rd = 0;
    always @(posedge rclk) rd <= mem[rbin_n[AW-1:0]];
    assign rdata = rd;
endmodule

// 输出：9 位帧（B7=0、B6…B0、done=1）逐位送出；每位 2 个 50 MHz 周期，clk_out 低时换 sdo；
// 帧间空 4 个周期；报错时等 FIFO 空后发 10 位报错帧（9 个 1 加原因位），之后停止
(* keep_hierarchy *)
module out_tx (
    input wire clk, input wire rst, input wire empty, input wire [6:0] rdata, output reg pop,
    input wire err, input wire cause, output reg clk_out, output reg sdo
);
    reg       busy = 0, ph = 0, efr = 0, halt = 0;
    reg [3:0] bitc = 0;
    reg [2:0] gap = 0;
    wire [8:0] nb = {1'b0, rdata, 1'b1};
    wire [9:0] eb = {9'h1FF, cause};
    always @(posedge clk) begin
        if (rst) begin
            busy <= 0; ph <= 0; efr <= 0; halt <= 0; bitc <= 0; gap <= 0; pop <= 0; clk_out <= 0; sdo <= 0;
        end else begin
            pop <= 0;
            if (!busy) begin
                clk_out <= 0; sdo <= 0;
                if (gap != 0) gap <= gap - 3'd1;
                else if (!halt && !empty) begin busy <= 1; efr <= 0; bitc <= 0; ph <= 0; end
                else if (!halt && err)    begin busy <= 1; efr <= 1; bitc <= 0; ph <= 0; end
            end else if (!ph) begin
                sdo <= efr ? eb[4'd9 - bitc] : nb[4'd8 - bitc];
                clk_out <= 0; ph <= 1;
            end else begin
                clk_out <= 1; ph <= 0;
                if (bitc == (efr ? 4'd9 : 4'd8)) begin
                    busy <= 0; gap <= 3'd4;
                    if (efr) halt <= 1; else pop <= 1;
                end else bitc <= bitc + 4'd1;
            end
        end
    end
endmodule
