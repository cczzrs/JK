// rom.jkm.json（ASCII 与拼音的并行级联）的单线版（fpga/rom-1wire/，用户 2026-12-01：100 MHz 单沿、单线，时钟编进数据）。
// 写侧（前置调用、模型、FIFO 写口）与 fpga/rom、fpga/rom-fast 相同，在板载 50 MHz；读侧（FIFO 读口、输出）在 PLL 产生的 clk_rd（100 MHz）。
// 五个部分各是一个 keep_hierarchy 模块：u_input 输入触发、u_sched 流程调度、u_src 源数据存储、u_fifo FIFO 队列（jiang.pinyin.FIFO）、u_out 输出。
// u_src 按模型层级生成（build/rom_src.v，gen_rom_v.py）：u_pinyin（G2）→ u_call（159 个级联点）→ u_ascii1—6（G3—G8 六份 ASCII rom）。
// u_front 是前置调用（../front_call.v）：按钮 A 切换 正序／倒序／随机／固定，按钮 B 切换每帧发完后暂停 0／1／5／10 秒，LED 对应。
// 输出只有一根线 txd（引脚单元 ODDRX1F 输出）：每个 clk_rd 周期一个线路符号，4B5B 编码后用 NRZI 发出（符号 1 翻转、0 保持）。
// 帧 = J K（起始）＋ 每个数据字节两个半字节（高半字节在前，各 5 个符号）＋ T R（结束）；帧间发 IDLE（11111，线上是 50 MHz 方波）。
// 数据是字符串的非 0x00 字节，单字符 0x00 发空帧（J K T R）；done 恒为 1，按 JKRD8 §11.3 省略。协议与接收方做法见 README.md。

module top #(
    parameter DEB = 19, parameter LEDW = 23,                                   // 前置调用的消抖与 LED 步长（仿真时改小）
    parameter [29:0] P1 = 30'd50000000, parameter [29:0] P5 = 30'd250000000, parameter [29:0] P10 = 30'd500000000,
    parameter BP = 1                                                           // 0 只用于仿真测试缓冲满报错
) (
    input  wire       clk,      // 板载 50 MHz（M1）
    input  wire [1:0] button,   // button[0]（C4）切换调用方式，button[1]（C5）切换暂停档位；按下为 0
    output wire [4:0] led,      // 5 个 LED：闪法对应调用方式，步长对应暂停档位
    output wire       txd       // 单线输出：4B5B＋NRZI，100 MBd
);
    wire clk_in = clk;
    // 读侧时钟：PLL（pll.v，ecppll 生成）由 50 MHz 产生 clk_rd 100 MHz；仿真时用行为模型，半周期 RDH 纳秒
    wire clk_rd, locked;
`ifdef SYNTHESIS
    pll_rd u_pll (.clkin(clk), .clk_rd(clk_rd), .locked(locked));
`else
`ifndef RDH
`define RDH 5
`endif
    reg sclk = 1'b0;
    always #(`RDH) sclk = ~sclk;
    assign clk_rd = sclk, locked = 1'b1;
`endif
    wire line_r;
    ODDRX1F u_tx (.D0(line_r), .D1(line_r), .SCLK(clk_rd), .RST(1'b0), .Q(txd));   // 引脚上的输出寄存器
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
    out_4b5b      u_out   (.clk(clk_rd), .rst(rst_out), .ready(ready_r), .rdata_in(rdata), .pop(pop), .fend(fend),
                           .err(err_r), .cause(cause_r), .line(line_r));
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
    // rom-1wire：ready 再打一拍，用触发器输出（查找表输出时会和输出模块的触发器打包进同一切片）；取走一项后，下一次取用至少隔 20 个周期，晚一拍无妨
    reg [1:0] ed = 2'b11;
    reg       rdy = 1'b0;
    always @(posedge rclk) begin ed <= {ed[0], empty}; rdy <= ~empty & ~ed[0] & ~ed[1] & ~re; end
    assign ready = rdy;

    reg [DW-1:0] rd = 0;
    always @(posedge rclk) rd <= mem[rbin_n[AW-1:0]];
    assign rdata = rd;
endmodule

// 输出（clk_rd，PLL 100 MHz）：每个周期一个线路符号。符号流按 5 个符号一组（一个 4B5B 码组），码组内左边的位先发；
// 线电平 line 按 NRZI：这个符号为 1 就翻转，为 0 就保持。码组的来源：
//   空闲      I = 11111（帧间与报错之后）
//   一帧      J = 11000、K = 10001，然后每个数据字节的高半字节、低半字节各一个数据码，最后 T = 01101、R = 00111
//   报错      J、K、H = 00100、原因（数据码 0 = 溢出，1 = 多根线）、T、R，之后只发 I
// 数据码（4B5B）：0 11110，1 01001，2 10100，3 10101，4 01010，5 01011，6 01110，7 01111，
//                8 10010，9 10011，A 10110，B 10111，C 11010，D 11011，E 11100，F 11101。
// 这些码组连在一起时，连续的 0 不超过 3 个，所以线上至少每 4 个符号跳变一次，接收方据此恢复时钟。
// FIFO 读出先打一拍再用（同 fpga/rom-fast），由 FIFO 的 ready 判定；开始发 J 时取走这一项（pop），一帧的 R 发完时 fend 为 1 一个周期
(* keep_hierarchy *)
module out_4b5b (
    input wire clk, input wire rst, input wire ready, input wire [29:0] rdata_in, output reg pop, output reg fend,
    input wire err, input wire cause, output reg line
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

    function [4:0] enc(input [3:0] n);
        case (n)
            4'h0: enc = 5'b11110; 4'h1: enc = 5'b01001; 4'h2: enc = 5'b10100; 4'h3: enc = 5'b10101;
            4'h4: enc = 5'b01010; 4'h5: enc = 5'b01011; 4'h6: enc = 5'b01110; 4'h7: enc = 5'b01111;
            4'h8: enc = 5'b10010; 4'h9: enc = 5'b10011; 4'hA: enc = 5'b10110; 4'hB: enc = 5'b10111;
            4'hC: enc = 5'b11010; 4'hD: enc = 5'b11011; 4'hE: enc = 5'b11100; default: enc = 5'b11101;
        endcase
    endfunction
    localparam [4:0] SI = 5'b11111, SJ = 5'b11000, SK = 5'b10001, ST = 5'b01101, SR = 5'b00111, SH = 5'b00100;
    localparam [2:0] P_IDLE = 0, P_K = 1, P_DATA = 2, P_T = 3, P_R = 4, P_H = 5, P_C = 6, P_HALT = 7;

    reg [2:0]  ph = P_IDLE;            // 下一个码组是什么
    reg [4:0]  sym = SI;               // 正在发的码组
    reg [2:0]  bc = 0;                 // 码组内第几位（0—4）
    reg [47:0] dsr = 0;                // 待发的数据，每个数据码移出最高 4 位
    reg [3:0]  nleft = 0;              // 还要发的半字节数
    reg        efr = 0;                // 这一帧是报错帧
    reg        rend = 0;               // 正在发的码组是一帧正常帧的 R
    always @(posedge clk) begin
        if (rst) begin
            ph <= P_IDLE; sym <= SI; bc <= 0; dsr <= 0; nleft <= 0; efr <= 0; rend <= 0; pop <= 0; fend <= 0; line <= 0;
        end else begin
            pop <= 0; fend <= 0;
            line <= line ^ sym[4 - bc];
            if (bc != 3'd4) bc <= bc + 3'd1;
            else begin                                  // 这个码组发完，选下一个
                bc <= 0;
                fend <= rend; rend <= 0;                // 一帧的 R 刚发完
                case (ph)
                    P_IDLE: if (ready) begin
                                sym <= SJ; ph <= P_K; dsr <= d; nleft <= {nbytes, 1'b0}; efr <= 0; pop <= 1;
                            end else if (err) begin
                                sym <= SJ; ph <= P_K; efr <= 1;
                            end else sym <= SI;
                    P_K:    begin sym <= SK; ph <= efr ? P_H : (nleft != 0 ? P_DATA : P_T); end
                    P_DATA: begin
                                sym <= enc(dsr[47:44]); dsr <= {dsr[43:0], 4'h0}; nleft <= nleft - 4'd1;
                                if (nleft == 4'd1) ph <= P_T;
                            end
                    P_H:    begin sym <= SH; ph <= P_C; end
                    P_C:    begin sym <= enc({3'b000, cause}); ph <= P_T; end
                    P_T:    begin sym <= ST; ph <= P_R; end
                    P_R:    begin sym <= SR; ph <= efr ? P_HALT : P_IDLE; rend <= ~efr; end
                    default: sym <= SI;                 // P_HALT：报错之后只发空闲
                endcase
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
