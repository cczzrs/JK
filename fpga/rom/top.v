// rom.jkm.json（ASCII 与拼音的并行级联）在 Icepi Zero（ECP5 25F，CABGA256）上的实现，按 FPGA.md 第 2.4、3 节与 3.8 节。
// 模型 assets/rom/rom.jkm.json：根 G1 的 595 个输入入口（128 个单字符＋467 个拼音多字母），第 k 根通知线对应入口 G1.Q(k+1)。
// 五个部分各是一个 keep_hierarchy 模块：u_input 输入触发、u_sched 流程调度、u_src 源数据存储、u_fifo FIFO 队列（jiang.pinyin.FIFO）、u_out 输出。
// u_src 按模型层级生成（build/rom_src.v，gen_rom_v.py）：u_pinyin（G2）→ u_call（159 个级联点）→ u_ascii1—6（G3—G8 六份 ASCII rom）。
// u_front 是前置调用（../front_call.v）：按钮 A 切换 正序／倒序／随机／固定，按钮 B 切换每帧 done 之后暂停 0／1／5／10 秒；
// LED 按调用方式闪，步长随暂停档位变（用户 2026-11-30）。资源单独统计，不算进 rom 设计。
// 读写两侧都用板载 50 MHz 晶振（用户 2026-11-30：“外部时钟”指板上的时钟）；读侧以最高速度每个周期发一位，
// clk_out 把 50 MHz 原样送出（ODDRX1F，与数据边沿对齐），sdo 为数据、frame 为帧有效，接收方在 clk_out 下降沿采样。

module top #(
    parameter DEB = 19, parameter LEDW = 23,                                   // 前置调用的消抖与 LED 步长（仿真时改小）
    parameter [29:0] P1 = 30'd50000000, parameter [29:0] P5 = 30'd250000000, parameter [29:0] P10 = 30'd500000000,
    parameter BP = 1                                                           // 0 只用于仿真测试缓冲满报错
) (
    input  wire       clk,      // 板载 50 MHz（M1）
    input  wire [1:0] button,   // button[0]（C4）切换调用方式，button[1]（C5）切换暂停档位；按下为 0
    output wire [4:0] led,      // 5 个 LED：闪法对应调用方式，步长对应暂停档位
    output wire       clk_out,  // 送出的 50 MHz 时钟（读侧每个周期一位）
    output wire       sdo,      // 串行数据，时钟上升沿后更新，接收方在 clk_out 下降沿采样
    output wire       frame     // 帧有效：为 1 的位属于一帧，帧间至少一个周期为 0
);
    wire clk_in = clk;
    wire clk_rd = clk;         // 读侧时钟：板载 50 MHz（FIFO 仍按两个时钟域的写法，结构不变）
    // 三个输出都在引脚单元里用 ODDRX1F 输出，同一时刻出引脚（数据不经内部走线到引脚，与 clk_out 没有偏差）：
    // clk_out 上升沿后为 1、下降沿后为 0；sdo、frame 两个输入接同一个值，等于引脚上的输出寄存器（比 u_out 晚一个周期，帧内容不变）
    wire sdo_r, frame_r;
    ODDRX1F u_ck (.D0(1'b1),    .D1(1'b0),    .SCLK(clk), .RST(1'b0), .Q(clk_out));
    ODDRX1F u_sd (.D0(sdo_r),   .D1(sdo_r),   .SCLK(clk), .RST(1'b0), .Q(sdo));
    ODDRX1F u_fr (.D0(frame_r), .D1(frame_r), .SCLK(clk), .RST(1'b0), .Q(frame));
    `include "rom_params.vh"
    wire          rst_in, rst_out;
    wire [N-1:0]  lines;
    wire          v, multi, ok, full_w, afull_w, empty_r, pop, err_r, cause_r, fdone;
    wire [NV-1:0] q, rdata;

    front_call #(.N(N), .W(10), .DEB(DEB), .LEDW(LEDW), .P1(P1), .P5(P5), .P10(P10), .NSPD(4), .LEDSPD(1), .BP(BP)) u_front (
                           .clk(clk_in), .rst(rst_in), .btn_mode_n(button[0]), .btn_speed_n(button[1]), .afull(afull_w), .fdone(fdone),
                           .lines(lines), .led(led), .mode(), .speed());
    input_trigger #(.N(N)) u_input (.clk(clk_in), .lines(lines), .v(v), .multi(multi));
    sched         u_sched (.clk_in(clk_in), .clk(clk_rd), .v(v), .multi(multi), .full_w(full_w), .pop(pop),
                           .rst_in(rst_in), .rst_out(rst_out), .ok(ok), .err_r(err_r), .cause_r(cause_r), .fdone(fdone));
    rom_src       u_src   (.clk(clk_in), .lines(lines), .q(q));
    jiang_pinyin_fifo #(.AW(10), .DW(NV)) u_fifo (.wclk(clk_in), .wrst(rst_in), .we(ok), .wdata(q), .full(full_w), .afull(afull_w),
                           .rclk(clk_rd), .rrst(rst_out), .re(pop), .rdata(rdata), .empty(empty_r));
    out_ext       u_out   (.clk(clk_rd), .rst(rst_out), .empty(empty_r), .rdata(rdata), .pop(pop),
                           .err(err_r), .cause(cause_r), .sdo(sdo_r), .frame(frame_r));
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

// 流程调度：写侧（clk_in）求 ok、记报错；读侧（clk_rd，现在也是板载 50 MHz）的上电复位、报错同步；
// 读侧每发完一帧的 done 位（pop）翻转一次，同步到写侧变成 fdone 脉冲，给前置调用计在途请求与暂停
(* keep_hierarchy *)
module sched (
    input  wire clk_in, input wire clk,
    input  wire v, input wire multi, input wire full_w, input wire pop,
    output wire rst_in, output wire rst_out,
    output wire ok, output wire err_r, output wire cause_r, output wire fdone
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
        else if (v & ~err_w & (multi | full_w)) begin err_w <= 1'b1; cause_w <= multi & v; end

    reg [1:0] es = 2'b00;
    always @(posedge clk)
        if (rst_out) es <= 2'b00; else es <= {es[0], err_w};
    assign err_r   = es[1];
    assign cause_r = cause_w;

    reg tg = 1'b0;
    always @(posedge clk) if (rst_out) tg <= 1'b0; else if (pop) tg <= ~tg;
    reg [2:0] ts = 3'b000;
    always @(posedge clk_in) ts <= {ts[1:0], tg};
    assign fdone = ts[2] ^ ts[1];
endmodule

// FIFO 队列 jiang.pinyin.FIFO（Verilog 标识符不能含点，模块名写作 jiang_pinyin_fifo）：与 pinyin 的 afifo 相同，
// 深 1024、EBR，写侧 clk_in、读侧 clk_rd（都是板载 50 MHz，仍按两个时钟域的写法），格雷码指针两级同步；将满 afull 打一拍给前置调用作背压
(* keep_hierarchy *)
module jiang_pinyin_fifo #(parameter AW = 10, parameter DW = 30) (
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

    reg [DW-1:0] rd = 0;
    always @(posedge rclk) rd <= mem[rbin_n[AW-1:0]];
    assign rdata = rd;
endmodule

// 输出（clk_rd，板载 50 MHz）：以最高速度每个周期发一位。帧 = 前 nbytes 个非 0x00 字节（高位在前）＋ done=1，共 8·nbytes+1 位（9—49 位），
// 帧内 frame=1；一帧发完后 frame=0 两个周期再发下一帧。报错时等 FIFO 空后发 50 位报错帧（49 个 1 加原因位），之后停止
(* keep_hierarchy *)
module out_ext (
    input wire clk, input wire rst, input wire empty, input wire [29:0] rdata, output reg pop,
    input wire err, input wire cause, output reg sdo, output reg frame
);
    wire [47:0] d;
    `include "rom_expand.vh"
    wire [5:0] nz;
    genvar k;
    generate for (k = 0; k < 6; k = k + 1) begin : byte_
        assign nz[k] = |d[47 - 8*k -: 8];
    end endgenerate
    wire [2:0] nbytes = nz[0] + nz[1] + nz[2] + nz[3] + nz[4] + nz[5];

    reg        busy = 0, halt = 0, efr = 0, gap = 0;
    reg [5:0]  last = 0, bitc = 0;
    reg [49:0] sr = 0;
    always @(posedge clk) begin
        if (rst) begin
            busy <= 0; halt <= 0; efr <= 0; gap <= 0; last <= 0; bitc <= 0; sr <= 0; pop <= 0; sdo <= 0; frame <= 0;
        end else begin
            pop <= 0;
            if (!busy) begin
                sdo <= 0; frame <= 0;
                if (gap) gap <= 0;
                else if (!halt && !empty) begin
                    busy <= 1; efr <= 0; bitc <= 0; sr <= {d, 2'b00}; last <= {nbytes, 3'b000};
                end else if (!halt && err) begin
                    busy <= 1; efr <= 1; bitc <= 0; sr <= {49'h1FFFFFFFFFFFF, cause}; last <= 6'd49;
                end
            end else begin
                frame <= 1;
                sdo <= (!efr && bitc == last) ? 1'b1 : sr[49];
                sr <= {sr[48:0], 1'b0};
                if (bitc == last) begin
                    busy <= 0; gap <= 1;
                    if (efr) halt <= 1; else pop <= 1;
                end else bitc <= bitc + 6'd1;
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
