// 前置调用：代替前置 JKM（JKRD8 尚未定义 JKM 调用）在板上产生请求，两个 rom 实例共用，见 FPGA.md 本文 3.7。
// 资源单独统计，不算进 rom 设计。每次请求让 lines 中恰好一根线为 1 一个周期（独热注入，JKRD8 §3.3 第 6 条）。
//
// 按钮 A（button[0]）循环切换调用模式 mode：
//   0 正序：入口 0、1、…、N−1；LED 0→4 依次闪
//   1 倒序：入口 N−1、…、0；LED 4→0 依次闪
//   2 随机：每遍把全部 N 个入口各调用一次，顺序随机（W 位 LFSR 的 2^W−1 个非零值加上 0，再异或每遍随机取的 mask，
//           是 0…2^W−1 的一个排列，跳过 ≥N 的编号）；LED 随机闪
//   3 示例：按 demo_seq.vh（gen_demo.py 由示例文字生成）的入口顺序调用；5 个 LED 一起闪
// 按钮 B（button[1]）循环切换速度 speed（用户 2026-11-30 改定）：
//   0 最高速度连续循环；
//   1、2 一次只发一个请求：等这一帧最后的 done 位发出（fdone），暂停 1 秒或 10 秒，再发下一个；暂停时 LED 不亮。
//   NSPD = 4 时（fpga/rom，用户 2026-11-30）共 4 档：0、1、5、10 秒，档位 2 是 5 秒。
//   LEDSPD = 1 时（fpga/rom）：LED 步长随档位变（2^(LEDW−1+speed) 个周期，暂停越长闪得越慢），暂停时照常闪。
//   从最高速度切过来时，先等缓冲里已有的帧全部发完（outstanding 为 0）再按上面的节奏走。
// 切换模式时从这一模式的第一步重新开始；暂停中切换速度，按新速度的暂停长度计。
//
// 最高速度：缓冲将满（afull）时等待，不发请求，所以前置调用不会让输出缓冲满而报错（JKRD8 §11.3 的报错只在请求到达时缓冲已满才发生）。
// BP=0 时不看 afull，只用于仿真测试缓冲满报错。
// LED 每 2^LEDW 个周期走一步（50 MHz 下约 0.17 秒），与调用速度无关：最高速度时一遍只要几十到几百微秒，跟着调用走就看不见。
(* keep_hierarchy *)
module front_call #(
    parameter N = 128,                 // 输入入口数
    parameter W = 7,                   // 入口编号位数，2^W ≥ N
    parameter DEB = 19,                // 按钮每 2^DEB 个周期（约 10 毫秒，长于按钮抖动）采样一次，DEB ≤ LEDW
    parameter LEDW = 23,               // LED 每步 2^LEDW 个周期
    parameter [29:0] P1 = 30'd50000000,    // 暂停 1 秒（50 MHz）
    parameter [29:0] P10 = 30'd500000000,  // 暂停 10 秒
    parameter [29:0] P5 = 30'd250000000,   // 暂停 5 秒（NSPD = 4 时用）
    parameter NSPD = 3,                    // 速度档数：3（0、1、10 秒）或 4（0、1、5、10 秒）
    parameter LEDSPD = 0,                  // 1：LED 步长随档位变、暂停时照常闪；0：步长固定、暂停时全灭
    parameter BP = 1
) (
    input  wire         clk, input wire rst,
    input  wire         btn_mode_n, input wire btn_speed_n,   // 按下为 0（官方 LPF 上拉）
    input  wire         afull,
    input  wire         fdone,                        // 输出发完一帧的 done 位（out_tx 的 pop）；读侧在别的时钟域时由顶层先做脉冲同步
    output reg  [N-1:0] lines = 0,
    output wire [4:0]   led,
    output reg  [1:0]   mode = 0,
    output reg  [1:0]   speed = 0
);
    `include "demo_seq.vh"             // localparam DL（示例的请求数）与 function demo_at(i)：第 i 步的入口编号

    reg [LEDW+1:0] lc = 0;                           // 自由运行的计数器：低 DEB 位给按钮采样，低 LEDW 位（LEDSPD 时随档位）给 LED 步长
    always @(posedge clk) lc <= lc + 1'b1;
    wire tick = &lc[DEB-1:0];
    wire pm, ps;
    debounce u_dm (.clk(clk), .tick(tick), .b_n(btn_mode_n), .press(pm));
    debounce u_ds (.clk(clk), .tick(tick), .b_n(btn_speed_n), .press(ps));

    // 自由运行的 16 位 LFSR：每遍的随机 mask 与随机 LED 都取它
    reg [15:0] r16 = 16'hACE1;
    always @(posedge clk) r16 <= {r16[14:0], r16[15] ^ r16[13] ^ r16[12] ^ r16[10]};

    // W 位最长 LFSR（周期 2^W−1，不含 0）
    function [W-1:0] lf_next(input [W-1:0] x);
        case (W)
            7: lf_next = {x[5:0], x[6] ^ x[5]};          // x^7 + x^6 + 1
            9: lf_next = {x[7:0], x[8] ^ x[4]};          // x^9 + x^5 + 1
            10: lf_next = {x[8:0], x[9] ^ x[6]};         // x^10 + x^7 + 1
            default: lf_next = {x[W-2:0], x[W-1] ^ x[W-2]};
        endcase
    endfunction

    localparam [10:0] RL = (1 << W) - 1;             // 随机模式一遍的最后一步
    reg [10:0]  pos = 0;                             // 本遍第几步
    reg [W-1:0] lf = 1, mask = 0;
    reg         pause = 0;
    reg [29:0]  pc = 0;
    reg [10:0]  outstanding = 0;                     // 已发出、帧还没发完的请求数

    // 本步的入口编号、是否发请求（随机模式跳过 ≥N 的编号）、是否本遍最后一步
    wire [W-1:0] idx = (mode == 2'd0) ? pos[W-1:0]
                     : (mode == 2'd1) ? N - 1 - pos[W-1:0]
                     : (mode == 2'd2) ? ((pos == RL) ? mask : (lf ^ mask))
                     : demo_at(pos);
    wire valid = (mode != 2'd2) | (idx < N);
    wire endp  = (mode == 2'd2) ? (pos == RL) : (mode == 2'd3) ? (pos == DL - 1) : (pos == N - 1);

    wire hold = (speed != 2'd0) & (outstanding != 0);     // 慢速时等上一帧发完
    wire go   = ~pause & ~hold & (~valid | (BP == 0) | ~afull);  // 跳过的编号不发请求，不必等缓冲
    wire fire = go & valid;
    wire [29:0] lim = (speed == 2'd1) ? P1 : (speed == 2'd2 && NSPD == 4) ? P5 : P10;

    always @(posedge clk) begin
        if (rst) begin
            mode <= 0; speed <= 0; pos <= 0; lf <= 1; mask <= 0; pause <= 0; pc <= 0;
        end else if (pm) begin
            mode <= mode + 2'd1; pos <= 0; lf <= 1; mask <= r16[W-1:0]; pause <= 0; pc <= 0;
        end else begin
            if (ps) speed <= (speed == NSPD - 1) ? 2'd0 : speed + 2'd1;
            if (pause) begin
                pc <= pc + 30'd1;
                if (speed == 2'd0 || pc >= lim - 30'd1) pause <= 0;
            end else if (speed != 2'd0 && fdone && outstanding == 11'd1) begin
                pause <= 1; pc <= 0;                    // 最后一个在途请求的 done 位刚发出
            end else if (go) begin
                if (endp) begin
                    pos <= 0; lf <= 1; mask <= r16[W-1:0];
                end else begin
                    pos <= pos + 11'd1;
                    if (mode == 2'd2) lf <= lf_next(lf);
                end
            end
        end
    end

    // 译码分两拍：先把编号的高位、低 4 位各译成独热，再逐线相与；lines 由触发器直接驱动
    localparam HB = W - 4;
    reg [(1<<HB)-1:0] hi = 0;
    reg [15:0]        lo = 0;
    always @(posedge clk) begin
        hi <= (fire & ~rst & ~pm) ? ({{((1<<HB)-1){1'b0}}, 1'b1} << idx[W-1:4]) : 0;
        lo <= 16'd1 << idx[3:0];
    end
    genvar i;
    generate for (i = 0; i < N; i = i + 1) begin : ln
        always @(posedge clk) lines[i] <= hi[i >> 4] & lo[i & 15];
    end endgenerate

    // 在途请求数：发出加 1，一帧发完减 1
    always @(posedge clk)
        if (rst) outstanding <= 0;
        else outstanding <= outstanding + {10'd0, fire & ~pm} - {10'd0, fdone & (outstanding != 0)};

    // LED：每 2^LEDW 个周期走一步，暂停时不亮；LEDSPD 时每 2^(LEDW−1+speed) 个周期走一步，暂停时照常闪
    reg [4:0] ledr = 0;
    assign led = (pause && LEDSPD == 0) ? 5'b00000 : ledr;
    wire step = (LEDSPD == 0) ? &lc[LEDW-1:0]
              : (speed == 2'd0) ? &lc[LEDW-2:0] : (speed == 2'd1) ? &lc[LEDW-1:0] : (speed == 2'd2) ? &lc[LEDW:0] : &lc[LEDW+1:0];
    reg [2:0] lp = 0;
    reg       blink = 0;
    wire [2:0] rnd = (r16[2:0] >= 3'd5) ? r16[2:0] - 3'd5 : r16[2:0];
    always @(posedge clk) begin
        if (rst) begin lp <= 0; ledr <= 0; blink <= 0; end
        else if (step) begin
            case (mode)
                2'd0: begin lp <= (lp == 3'd4) ? 3'd0 : lp + 3'd1; ledr <= 5'd1 << lp; end
                2'd1: begin lp <= (lp == 3'd0) ? 3'd4 : lp - 3'd1; ledr <= 5'd1 << lp; end
                2'd2: ledr <= 5'd1 << rnd;
                default: begin blink <= ~blink; ledr <= blink ? 5'b11111 : 5'b00000; end
            endcase
        end
    end
endmodule

// 按钮消抖：两级同步后每个 tick 采样一次；上次采样为 1、这次为 0 就是一次按下，press 为 1 一个周期。
// 采样间隔长于按钮抖动，抖动期间至多采到一次变化
module debounce (input wire clk, input wire tick, input wire b_n, output reg press = 0);
    reg s1 = 1'b1, s2 = 1'b1, last = 1'b1;
    always @(posedge clk) begin
        s1 <= b_n; s2 <= s1; press <= 1'b0;
        if (tick) begin last <= s2; if (last & ~s2) press <= 1'b1; end
    end
endmodule
