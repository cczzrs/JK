// rom.jkm.json（ASCII 与拼音的并行级联）的两线版（fpga/rom-2wire/，用户 2026-12-01：门控 clk_out＋sdo，只要连续文本，不标边界，50 MHz 单沿）。
// 写侧（前置调用、模型、FIFO 写口）与 fpga/rom 相同；读侧（FIFO 读口、输出）也在板载 50 MHz，没有 PLL。
// 五个部分各是一个 keep_hierarchy 模块：u_input 输入触发、u_sched 流程调度、u_src 源数据存储、u_fifo FIFO 队列（jiang.pinyin.FIFO）、u_out 输出。
// u_src 按模型层级生成（build/rom_src.v，gen_rom_v.py）：u_pinyin（G2）→ u_call（159 个级联点）→ u_ascii1—6（G3—G8 六份 ASCII rom）。
// u_front 是前置调用（../front_call.v）：按钮 A 切换 正序／倒序／随机／固定，按钮 B 切换每次请求发完后暂停 0／1／5／10 秒，LED 对应。
// 输出两根线，都由引脚单元的 ODDRX1F 驱动：sdo 每个周期一位（上升沿后更新）；clk_out 只在发数据位的周期出一个脉冲（上升沿后为 1、
// 下降沿后为 0），所以它的下降沿落在每一位正中，接收方在 clk_out 下降沿采样 sdo，每 8 个脉冲一个字节。
// 内容是各次请求的字符串的非 0x00 字节，高位在前，首尾相接成连续文本，不标边界；单字符 0x00 不发任何位；done 不发（JKRD8 §11.3）。
// 报错时发 0xFF 与原因字节（0x80 溢出、0x81 多根线），之后 clk_out 不再有脉冲；ASCII 字节最高位都是 0，所以这两个字节不会与文本混淆。

module top #(
    parameter DEB = 19, parameter LEDW = 23,                                   // 前置调用的消抖与 LED 步长（仿真时改小）
    parameter [29:0] P1 = 30'd50000000, parameter [29:0] P5 = 30'd250000000, parameter [29:0] P10 = 30'd500000000,
    parameter BP = 1                                                           // 0 只用于仿真测试缓冲满报错
) (
    input  wire       clk,      // 板载 50 MHz（M1）
    input  wire [1:0] button,   // button[0]（C4）切换调用方式，button[1]（C5）切换暂停档位；按下为 0
    output wire [4:0] led,      // 5 个 LED：闪法对应调用方式，步长对应暂停档位
    output wire       clk_out,  // 门控时钟：只在发数据位的周期有一个脉冲，接收方在下降沿采样 sdo
    output wire       sdo       // 串行数据，每个周期一位，高位在前
);
    wire clk_in = clk;
    wire clk_rd = clk, locked = 1'b1;         // 读侧也在板载 50 MHz
    wire en_r, bit_r;
    ODDRX1F u_ck (.D0(en_r),  .D1(1'b0),  .SCLK(clk_rd), .RST(1'b0), .Q(clk_out));
    ODDRX1F u_sd (.D0(bit_r), .D1(bit_r), .SCLK(clk_rd), .RST(1'b0), .Q(sdo));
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
    out_text      u_out   (.clk(clk_rd), .rst(rst_out), .ready(ready_r), .rdata_in(rdata), .pop(pop), .fend(fend),
                           .err(err_r), .cause(cause_r), .en(en_r), .bit_(bit_r));
endmodule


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

// 流程调度：写侧（clk_in）求 ok、记报错；读侧（clk_rd，就是板载 50 MHz）的上电复位、报错同步；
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
// 深 1024、EBR，写侧 clk_in、读侧 clk_rd（都是板载 50 MHz，仍按两个时钟域的写法），格雷码指针两级同步；将满 afull 打一拍给前置调用作背压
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
    // ready 用触发器输出（查找表输出时会和输出模块的触发器打包进同一切片）；取走一项的那个周期就清零，输出模块另有 3 个周期的间隔保证打拍后的数据已更新
    reg [1:0] ed = 2'b11;
    reg       rdy = 1'b0;
    always @(posedge rclk) begin ed <= {ed[0], empty}; rdy <= ~empty & ~ed[0] & ~ed[1] & ~re; end
    assign ready = rdy;

    reg [DW-1:0] rd = 0;
    always @(posedge rclk) rd <= mem[rbin_n[AW-1:0]];
    assign rdata = rd;
endmodule

// 输出（板载 50 MHz）：连续文本。每次从 FIFO 取一项，把它的非 0x00 字节一位一位发出（en=1、bit_ 为这一位）；
// 这一项的最后一位发出的同一个周期，如果下一项已就绪就接着装入，所以字节首尾相接、clk_out 连续有脉冲；没有数据时 en=0，clk_out 停住。
// FIFO 读出先打一拍再用；取走一项后至少隔 3 个周期才看下一项（cool），保证打拍后的数据已是新的一项（单字符 0x00 没有位要发，只占这 3 个周期）。
// 一项的最后一位发出时（或空项被取走时）fend 为 1 一个周期，给前置调用计在途与暂停。报错：发 0xFF 与 0x80|原因，之后停止
(* keep_hierarchy *)
module out_text (
    input wire clk, input wire rst, input wire ready, input wire [29:0] rdata_in, output reg pop, output reg fend,
    input wire err, input wire cause, output reg en, output reg bit_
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
    wire [2:0] nbytes = nz[0] + nz[1] + nz[2] + nz[3] + nz[4] + nz[5];   // 字符串不含 0x00，非零字节都在前面

    reg [47:0] sr = 0;         // 待发的位，每周期移出最高位
    reg [5:0]  left = 0;       // 这一项还剩几位
    reg [1:0]  cool = 0;       // 取走一项后的间隔
    reg        halt = 0, efr = 0, nf = 0;   // nf：空项的 fend 延后一个周期，免得和上一项的 fend 并成一个
    wire last = (left == 6'd1);
    wire can  = !halt && cool == 0 && (left == 0 || last);
    always @(posedge clk) begin
        if (rst) begin
            sr <= 0; left <= 0; cool <= 0; halt <= 0; efr <= 0; nf <= 0; pop <= 0; fend <= 0; en <= 0; bit_ <= 0;
        end else begin
            pop <= 0; fend <= nf; nf <= 0;
            if (cool != 0) cool <= cool - 2'd1;
            // 发这个周期的一位
            if (left != 0) begin en <= 1; bit_ <= sr[47]; sr <= {sr[46:0], 1'b0}; left <= left - 6'd1; end
            else begin en <= 0; bit_ <= 0; end
            if (last && !efr) fend <= 1;
            if (last && efr) halt <= 1;
            // 装入下一项（与上一项的最后一位同一个周期，首尾相接）
            if (can && ready) begin
                sr <= d; left <= {nbytes, 3'b000}; pop <= 1; cool <= 2'd3;
                if (nbytes == 3'd0) nf <= 1;                         // 单字符 0x00：没有位要发，下一个周期给 fend
            end else if (can && err && !ready && left == 0) begin
                sr <= {8'hFF, 7'b1000000, cause, 32'd0}; left <= 6'd16; efr <= 1; cool <= 2'd3;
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
