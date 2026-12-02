// rom.jkm.json（ASCII 与拼音的并行级联）的提速版（fpga/rom-fast/，用户 2026-12-01：去掉 done、帧间 1 周期、双沿发送、PLL 提高读侧时钟，保留 frame）。
// 写侧（前置调用、模型、FIFO 写口）与 fpga/rom 相同，在板载 50 MHz；读侧（FIFO 读口、输出）在 PLL 产生的 clk_rd（100 MHz）。
// 五个部分各是一个 keep_hierarchy 模块：u_input 输入触发、u_sched 流程调度、u_src 源数据存储、u_fifo FIFO 队列（jiang.pinyin.FIFO）、u_out 输出。
// u_src 按模型层级生成（build/rom_src.v，gen_rom_v.py）：u_pinyin（G2）→ u_call（159 个级联点）→ u_ascii1—6（G3—G8 六份 ASCII rom）。
// u_front 是前置调用（../front_call.v）：按钮 A 切换 正序／倒序／随机／固定，按钮 B 切换每帧发完后暂停 0／1／5／10 秒，LED 对应。
// 输出（都由引脚单元的 ODDRX1F 驱动）：sdo 双沿，每个 clk_rd 周期两位（上升沿后第一位、下降沿后第二位）；frame 单沿，帧内为 1；
// clk_out 由相移 90° 的 clk_rd90 送出，上升沿落在第一位正中、下降沿落在第二位正中，接收方在 clk_out 两个沿都采样 sdo、上升沿采样 frame。
// 帧 = 非 0x00 字节（第 1 字节在前，高位在前），8n 位、4n 个周期；单字符 0x00 发一个 0x00 字节；done 恒为 1，按 JKRD8 §11.3 省略。

module top #(
    parameter DEB = 19, parameter LEDW = 23,                                   // 前置调用的消抖与 LED 步长（仿真时改小）
    parameter [29:0] P1 = 30'd50000000, parameter [29:0] P5 = 30'd250000000, parameter [29:0] P10 = 30'd500000000,
    parameter BP = 1                                                           // 0 只用于仿真测试缓冲满报错
) (
    input  wire       clk,      // 板载 50 MHz（M1）
    input  wire [1:0] button,   // button[0]（C4）切换调用方式，button[1]（C5）切换暂停档位；按下为 0
    output wire [4:0] led,      // 5 个 LED：闪法对应调用方式，步长对应暂停档位
    output wire       clk_out,  // 送出的读侧时钟（clk_rd 相移 90°），接收方在它的两个沿采样 sdo
    output wire       sdo,      // 串行数据，双沿：每个周期两位
    output wire       frame     // 帧有效：为 1 的位属于一帧，帧间至少一个周期为 0
);
    wire clk_in = clk;
    // 读侧时钟：PLL（pll.v，ecppll 生成）由 50 MHz 产生 clk_rd 与相移 90° 的 clk_rd90；仿真时用行为模型，半周期 RDH 纳秒
    wire clk_rd, clk_rd90, locked;
`ifdef SYNTHESIS
    pll_rd u_pll (.clkin(clk), .clk_rd(clk_rd), .clk_rd90(clk_rd90), .locked(locked));
`else
`ifndef RDH
`define RDH 5
`endif
    reg sclk = 1'b0, sclk90 = 1'b0;
    always #(`RDH) sclk = ~sclk;
    always @(sclk) sclk90 <= #(`RDH / 2.0) sclk;
    assign clk_rd = sclk, clk_rd90 = sclk90, locked = 1'b1;
`endif
    // 三个输出都在引脚单元里用 ODDRX1F 输出：clk_out 是 clk_rd90 的 D0=1、D1=0；sdo 的 D0、D1 是这个周期的两位；frame 两个输入接同一个值
    wire sd_a, sd_b, frame_r;
    ODDRX1F u_ck (.D0(1'b1),    .D1(1'b0),    .SCLK(clk_rd90), .RST(1'b0), .Q(clk_out));
    ODDRX1F u_sd (.D0(sd_a),    .D1(sd_b),    .SCLK(clk_rd),   .RST(1'b0), .Q(sdo));
    ODDRX1F u_fr (.D0(frame_r), .D1(frame_r), .SCLK(clk_rd),   .RST(1'b0), .Q(frame));
    `include "rom_params.vh"
    wire          rst_in, rst_out;
    wire [N-1:0]  lines;
    wire          v, multi, ok, full_w, afull_w, empty_r, ready_r, pop, fend, err_r, cause_r, fdone;
    wire [NV-1:0] q, rdata;

    front_call #(.N(N), .W(10), .DEB(DEB), .LEDW(LEDW), .P1(P1), .P5(P5), .P10(P10), .NSPD(4), .LEDSPD(1), .BP(BP)) u_front (
                           .clk(clk_in), .rst(rst_in), .btn_mode_n(button[0]), .btn_speed_n(button[1]), .afull(afull_w), .fdone(fdone),
                           .lines(lines), .led(led), .mode(), .speed());
    input_trigger #(.N(N)) u_input (.clk(clk_in), .lines(lines), .v(v), .multi(multi));
    sched         u_sched (.clk_in(clk_in), .clk(clk_rd), .locked(locked), .v(v), .multi(multi), .full_w(full_w), .fend(fend),
                           .rst_in(rst_in), .rst_out(rst_out), .ok(ok), .err_r(err_r), .cause_r(cause_r), .fdone(fdone));
    rom_src       u_src   (.clk(clk_in), .lines(lines), .q(q));
    jiang_pinyin_fifo #(.AW(10), .DW(NV)) u_fifo (.wclk(clk_in), .wrst(rst_in), .we(ok), .wdata(q), .full(full_w), .afull(afull_w),
                           .rclk(clk_rd), .rrst(rst_out), .re(pop), .rdata(rdata), .empty(empty_r), .ready(ready_r));
    out_ext       u_out   (.clk(clk_rd), .rst(rst_out), .empty(empty_r), .ready(ready_r), .rdata_in(rdata), .pop(pop), .fend(fend),
                           .err(err_r), .cause(cause_r), .sd_a(sd_a), .sd_b(sd_b), .frame(frame_r));
endmodule


// 输入触发：v = 有请求；multi = 两根以上为 1（§11.3）。二叉堆下标建树，叶子补到 1024 个，A 为“有 1”，M 为“两个以上”。
// 源数据存储分两拍（级联点、查表），所以判定也分两拍，与查表结果对齐：第一拍把 595 根线分成 64 组、每组 16 根，
// 各算“有 1”与“两个以上”并打一拍；第二拍从这 64 组算到根（一拍算完整棵树时，50 MHz 域只有约 33 MHz，绕线是主要延迟）。
// 每组与第二拍都是成对合并的二叉树（am 函数逐层两两合并）；写成函数是为了仿真快（一个大向量上的上千个 assign 互相触发）
(* keep_hierarchy *)
module input_trigger #(parameter N = 595) (input wire clk, input wire [N-1:0] lines, output reg v = 1'b0, output reg multi = 1'b0);
    localparam G = 64, K = 16;
    function [1:0] am(input [63:0] x, input integer n);      // n 个输入（2 的幂）的 {有 1, 两个以上}
        integer l, i;
        reg [63:0] a, m;
        begin
            a = x; m = 0;
            for (l = n / 2; l >= 1; l = l / 2)
                for (i = 0; i < l; i = i + 1) begin
                    m[i] = m[2*i] | m[2*i+1] | (a[2*i] & a[2*i+1]);
                    a[i] = a[2*i] | a[2*i+1];
                end
            am = {a[0], m[0]};
        end
    endfunction
    wire [G*K-1:0] pad = {{(G*K-N){1'b0}}, lines};
    reg  [G-1:0]   ra = 0, rm = 0;
    integer g;
    always @(posedge clk) begin
        for (g = 0; g < G; g = g + 1) {ra[g], rm[g]} <= am({48'd0, pad[g*K +: K]}, K);
        {v, multi} <= am_top(ra, rm);
    end
    function [1:0] am_top(input [G-1:0] a0, input [G-1:0] m0);   // 第二拍：64 组的结果两两合并到根
        integer l, i;
        reg [G-1:0] a, m;
        begin
            a = a0; m = m0;
            for (l = G / 2; l >= 1; l = l / 2)
                for (i = 0; i < l; i = i + 1) begin
                    m[i] = m[2*i] | m[2*i+1] | (a[2*i] & a[2*i+1]);
                    a[i] = a[2*i] | a[2*i+1];
                end
            am_top = {a[0], m[0]};
        end
    endfunction
endmodule

// 流程调度：写侧（clk_in）求 ok、记报错；读侧（clk_rd，PLL 100 MHz）的上电复位（PLL 锁定前保持复位）、报错同步；
// 读侧每发完一帧（fend）翻转一次，同步到写侧变成 fdone 脉冲，给前置调用计在途请求与暂停
(* keep_hierarchy *)
module sched (
    input  wire clk_in, input wire clk, input wire locked,
    input  wire v, input wire multi, input wire full_w, input wire fend,
    output wire rst_in, output wire rst_out,
    output wire ok, output wire err_r, output wire cause_r, output wire fdone
);
    reg [1:0] por_in = 2'b00, por_out = 2'b00;
    always @(posedge clk_in) por_in  <= {por_in[0], 1'b1};
    always @(posedge clk)    por_out <= locked ? {por_out[0], 1'b1} : 2'b00;
    assign rst_in  = ~por_in[1];
    assign rst_out = ~por_out[1];

    reg err_w = 1'b0, cause_w = 1'b0;
    assign ok = v & ~multi & ~full_w & ~err_w;
    always @(posedge clk_in)
        if (rst_in) begin err_w <= 1'b0; cause_w <= 1'b0; end
        else if (v & ~err_w & (multi | full_w)) begin err_w <= 1'b1; cause_w <= multi & v; end

    reg [1:0] es = 2'b00;
    always @(posedge clk)
        if (rst_out) es <= 2'b00; else es <= {es[0], err_w};
    assign err_r   = es[1];
    assign cause_r = cause_w;

    reg tg = 1'b0;
    always @(posedge clk) if (rst_out) tg <= 1'b0; else if (fend) tg <= ~tg;
    reg [2:0] ts = 3'b000;
    always @(posedge clk_in) ts <= {ts[1:0], tg};
    assign fdone = ts[2] ^ ts[1];
endmodule

// FIFO 队列 jiang.pinyin.FIFO（Verilog 标识符不能含点，模块名写作 jiang_pinyin_fifo）：与 pinyin 的 afifo 相同，
// 深 1024、EBR，写侧 clk_in（50 MHz）、读侧 clk_rd（PLL 100 MHz），格雷码指针两级同步；将满 afull 打一拍给前置调用作背压
(* keep_hierarchy *)
module jiang_pinyin_fifo #(parameter AW = 10, parameter DW = 30) (
    input  wire wclk, input wire wrst, input wire we, input wire [DW-1:0] wdata, output wire full, output reg afull = 1'b0,
    input  wire rclk, input wire rrst, input wire re, output wire [DW-1:0] rdata, output wire empty, output wire ready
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
    wire [AW:0] rb2;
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
    // ready：非空已持续三个周期（输出模块把读出数据打一拍再用，由空变非空时要等打拍后的数据就位）。
    // 放在 FIFO 里而不是输出模块里：否则 empty 的查找表会和输出模块的触发器打包进同一切片，两个分区都放不下
    reg [1:0] ed = 2'b11;
    always @(posedge rclk) ed <= {ed[0], empty};
    assign ready = ~empty & ~ed[0] & ~ed[1];

    reg [DW-1:0] rd = 0;
    always @(posedge rclk) rd <= mem[rbin_n[AW-1:0]];
    assign rdata = rd;
endmodule

// 输出（clk_rd，PLL 100 MHz）：双沿，每个周期两位 sd_a、sd_b（由 ODDR 在上升沿后、下降沿后送出）。
// 帧 = 前 nbytes 个非 0x00 字节（高位在前），8·nbytes 位、4·nbytes 个周期；nbytes 为 0（单字符 0x00）时发一个 0x00 字节；done 恒为 1，不发。
// 开始发一帧时从 FIFO 取走这一项（pop），所以帧间 frame=0 只要 1 个周期；发完最后两位时 fend 为 1 一个周期（给前置调用计在途与暂停）。
// 报错时等 FIFO 空后发 56 位报错帧（55 个 1 加原因位，比最长的正常帧 48 位长），之后停止。
// FIFO 读出（EBR，时钟到输出约 5.8 ns）先打一拍再算帧长，否则 100 MHz 放不下；最短的帧 4 个周期，打拍的数据在下一次取用前早已就位。
// 由空变非空时，用 FIFO 给出的 ready（非空已持续三个周期），保证打拍后的数据已是新的一项
(* keep_hierarchy *)
module out_ext (
    input wire clk, input wire rst, input wire empty, input wire ready, input wire [29:0] rdata_in, output reg pop, output reg fend,
    input wire err, input wire cause, output reg sd_a, output reg sd_b, output reg frame
);
    reg  [29:0] rdata = 0;
    always @(posedge clk) rdata <= rdata_in;
    wire [47:0] d;
    `include "rom_expand.vh"
    wire [5:0] nz;
    genvar k;
    generate for (k = 0; k < 6; k = k + 1) begin : byte_
        assign nz[k] = |d[47 - 8*k -: 8];
    end endgenerate
    wire [2:0] nbytes = nz[0] + nz[1] + nz[2] + nz[3] + nz[4] + nz[5];
    wire [2:0] nb = (nbytes == 3'd0) ? 3'd1 : nbytes;

    reg        busy = 0, halt = 0;
    reg [4:0]  last = 0, cc = 0;       // last = 帧的周期数 − 1
    reg [55:0] sr = 0;                 // 移位寄存器，每周期移出最高两位
    always @(posedge clk) begin
        if (rst) begin
            busy <= 0; halt <= 0; last <= 0; cc <= 0; sr <= 0; pop <= 0; fend <= 0; sd_a <= 0; sd_b <= 0; frame <= 0;
        end else begin
            pop <= 0; fend <= 0;
            if (!busy) begin
                sd_a <= 0; sd_b <= 0; frame <= 0;
                if (!halt && ready) begin
                    busy <= 1; cc <= 0; sr <= {d, 8'h00}; last <= {nb, 2'b00} - 5'd1; pop <= 1;
                end else if (!halt && err) begin
                    busy <= 1; cc <= 0; sr <= {55'h7FFFFFFFFFFFFF, cause}; last <= 5'd27; halt <= 1;
                end
            end else begin
                frame <= 1; sd_a <= sr[55]; sd_b <= sr[54]; sr <= {sr[53:0], 2'b00};
                if (cc == last) begin busy <= 0; fend <= 1; end
                else cc <= cc + 5'd1;
            end
        end
    end
endmodule

`ifndef SYNTHESIS
// ODDRX1F 的仿真模型（综合时用 ECP5 的引脚单元原语）：上升沿后输出 D0，下降沿后输出 D1
module ODDRX1F (input wire D0, input wire D1, input wire SCLK, input wire RST, output reg Q = 1'b0);
    reg d1 = 1'b0;
    always @(posedge SCLK) begin Q <= D0; d1 <= D1; end
    always @(negedge SCLK) Q <= d1;
endmodule
`endif
