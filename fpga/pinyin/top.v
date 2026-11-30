// 拼音 rom（方案 A）在 Icepi Zero（ECP5 25F，CABGA256）上的实现，结构与 fpga/ascii-rom/top.v 相同，按 FPGA.md 第 2.4、3 节。
// 对应的模型是 assets/pinyin/pinyin.jkm.json（gen_jkm.py 生成，check_jkm.py 按 JKRD8 第 9 节核对）：
// 根 JKS G1 写 "type": "rom"，497 个同级独热入口，第 k 根通知线对应入口 Q(k+1)，代表 assets/pinyin/entries.json 的第 k 个字符串。
// 五个部分各是一个 keep_hierarchy 模块：u_input 输入触发、u_sched 流程调度、u_src 源数据存储、u_fifo FIFO 队列、u_out 输出。
// u_front 是前置调用（../front_call.v，JKRD8 尚未定义 JKM 调用）：两个按钮选择调用模式与速度，驱动 497 根通知线，5 个 LED 按模式闪烁；
// 资源单独统计，不算进 rom 设计。
// 与 ascii-rom 的不同只有三处：线数 497；表宽 29 位（data 48 位中 10 位是常量、9 位与别的位相同，都不存）；输出帧变长（只发有效字节）。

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
    `include "rom_table.vh"
    wire          rst_in, rst_out;
    wire [N-1:0]  lines;
    wire          v, multi, ok, full_w, afull_w, empty_r, pop, err_r, cause_r;
    wire [NV-1:0] q, rdata;

    front_call #(.N(N), .W(9), .DEB(DEB), .LEDW(LEDW), .P1(P1), .P10(P10), .BP(BP)) u_front (.clk(clk_in), .rst(rst_in),
                           .btn_mode_n(button[0]), .btn_speed_n(button[1]), .afull(afull_w), .fdone(pop), .lines(lines), .led(led), .mode(), .speed());
    input_trigger #(.N(N)) u_input (.clk(clk_in), .lines(lines), .v(v), .multi(multi));
    sched         u_sched (.clk_in(clk_in), .clk(clk), .v(v), .multi(multi), .full_w(full_w),
                           .rst_in(rst_in), .rst_out(rst_out), .ok(ok), .err_r(err_r), .cause_r(cause_r));
    rom_src       u_src   (.clk(clk_in), .lines(lines), .q(q));
    afifo #(.AW(10), .DW(NV)) u_fifo (.wclk(clk_in), .wrst(rst_in), .we(ok), .wdata(q), .full(full_w), .afull(afull_w),
                           .rclk(clk), .rrst(rst_out), .re(pop), .rdata(rdata), .empty(empty_r));
    out_tx        u_out   (.clk(clk), .rst(rst_out), .empty(empty_r), .rdata(rdata), .pop(pop),
                           .err(err_r), .cause(cause_r), .clk_out(clk_out), .sdo(sdo));
endmodule


// 输入触发：v = 有请求；multi = 两根以上为 1（§11.3）。二叉堆下标建树，叶子补到 512 个，A 为“有 1”，M 为“两个以上”。
// 树的结果在本模块打一拍再交给流程调度（两拍流水的第一拍，见 sched）
(* keep_hierarchy *)
module input_trigger #(parameter N = 497) (input wire clk, input wire [N-1:0] lines, output reg v = 1'b0, output reg multi = 1'b0);
    localparam L = 512;
    wire [2*L-1:0] A, M;
    genvar i;
    generate
        for (i = 0; i < L; i = i + 1) begin : leaf
            assign A[L + i] = (i < N) ? lines[i] : 1'b0;
            assign M[L + i] = 1'b0;
        end
        for (i = 1; i < L; i = i + 1) begin : node
            assign A[i] = A[2*i] | A[2*i+1];
            assign M[i] = M[2*i] | M[2*i+1] | (A[2*i] & A[2*i+1]);
        end
    endgenerate
    assign A[0] = 1'b0;
    assign M[0] = 1'b0;
    always @(posedge clk) begin v <= A[1]; multi <= M[1]; end
endmodule

// 流程调度：与 ascii-rom 相同。不同在于一次请求分两拍：第一拍 u_input 记下 v、multi，u_src 记下查表结果 q；
// 第二拍这里用记下的 v、multi 与当时的 full 求 ok，写 FIFO（写入的是 q）或报错。帧内容不变，只是写入晚一个 clk_in 周期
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
        else if (v & ~err_w & (multi | full_w)) begin err_w <= 1'b1; cause_w <= multi & v; end

    reg [1:0] es = 2'b00;
    always @(posedge clk)
        if (rst_out) es <= 2'b00; else es <= {es[0], err_w};
    assign err_r   = es[1];
    assign cause_r = cause_w;
endmodule

// 源数据存储：查表。表从 pinyin.jkm.json 推出（gen_rom_v.py 按 JKRD8 §3.3 生成 build/rom_table.vh）：
// 存储位 j = ROM_MASKS 第 j 段（N 位）中各入口的线取或，ROM_INV 第 j 位为 1 时再取反（存的是这一列为 0 的入口；每批只有一根线，两者等价）
(* keep_hierarchy *)
module rom_src (input wire clk, input wire [496:0] lines, output reg [28:0] q = 0);
    `include "rom_table.vh"
    wire [NV-1:0] qn;
    genvar j;
    generate
        for (j = 0; j < NV; j = j + 1) begin : bit_
            assign qn[j] = ROM_INV[j] ^ (|(lines & ROM_MASKS[j*N +: N]));
        end
    endgenerate
    always @(posedge clk) q <= qn;      // 每拍都记；没有请求或多根线时 q 无意义，但第二拍 ok 为 0，不会写入 FIFO
endmodule

// FIFO 队列：与 ascii-rom 相同，宽度改为 NV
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

// 输出：变长 ASCII 帧。d 是还原出的 data 48 位（d[47] 是第 1 字节的最高位，常量位由 rom_expand.vh 补上），
// nbytes = 非 0x00 字节数（字符串不含 0x00 且连续，等于末尾去掉 0x00 后的字节数）；
// 帧 = 前 nbytes 个字节（高位在前）＋ done=1，共 8·nbytes+1 位（9—49 位）。每位 2 个 50 MHz 周期，clk_out 低时换 sdo；
// 帧间空 4 个周期；报错时等 FIFO 空后发 50 位报错帧（49 个 1 加原因位），之后停止
(* keep_hierarchy *)
module out_tx (
    input wire clk, input wire rst, input wire empty, input wire [28:0] rdata, output reg pop,
    input wire err, input wire cause, output reg clk_out, output reg sdo
);
    wire [47:0] d;
    `include "rom_expand.vh"
    wire [5:0] nz;
    genvar k;
    generate for (k = 0; k < 6; k = k + 1) begin : byte_
        assign nz[k] = |d[47 - 8*k -: 8];
    end endgenerate
    wire [2:0] nbytes = nz[0] + nz[1] + nz[2] + nz[3] + nz[4] + nz[5];

    reg        busy = 0, ph = 0, halt = 0, efr = 0;
    reg [5:0]  last = 0, bitc = 0;     // last = 帧长 - 1
    reg [49:0] sr = 0;                 // 移位寄存器，sr[49] 先发
    reg [2:0]  gap = 0;
    always @(posedge clk) begin
        if (rst) begin
            busy <= 0; ph <= 0; halt <= 0; efr <= 0; last <= 0; bitc <= 0; sr <= 0; gap <= 0; pop <= 0; clk_out <= 0; sdo <= 0;
        end else begin
            pop <= 0;
            if (!busy) begin
                clk_out <= 0; sdo <= 0;
                if (gap != 0) gap <= gap - 3'd1;
                else if (!halt && !empty) begin
                    busy <= 1; efr <= 0; bitc <= 0; ph <= 0;
                    sr <= {d, 2'b00}; last <= {nbytes, 3'b000};          // 8·nbytes 位数据，再加 done
                end else if (!halt && err) begin
                    busy <= 1; efr <= 1; bitc <= 0; ph <= 0;
                    sr <= {49'h1FFFFFFFFFFFF, cause}; last <= 6'd49;
                end
            end else if (!ph) begin
                sdo <= (!efr && bitc == last) ? 1'b1 : sr[49];           // 正常帧的最后一位是 done = 1
                clk_out <= 0; ph <= 1;
            end else begin
                clk_out <= 1; ph <= 0; sr <= {sr[48:0], 1'b0};
                if (bitc == last) begin
                    busy <= 0; gap <= 3'd4;
                    if (efr) halt <= 1; else pop <= 1;
                end else bitc <= bitc + 6'd1;
            end
        end
    end
endmodule
