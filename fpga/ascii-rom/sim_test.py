#!/usr/bin/env python3
"""功能测试：用 iverilog 仿真 top.v，把串行口收到的每一帧与 ASCII.jkm.json 推出的表逐帧比对，结果写 build/test.json。

用例：
1. 正常：clk_in 10 MHz，连续 128 次请求（入口 Q1—Q128），期望 128 帧，依次为表中各行（B7…B0、done）。
2. 连续 300 次（满 128 回绕），检查回绕后仍与表相同。
3. 缓冲满：clk_in 40 MHz，连续 1500 次请求，快于发送速率；期望先收到若干正确的帧（不少于 1020 个），
   再收到一帧 10 位的报错帧 1111111110（原因位 0 = 溢出），之后不再有帧（JKRD8 §11.3）。
需要 OSS CAD Suite 的 iverilog、vvp；先运行 gen_rom_v.py 生成 build/rom_table.vh 与 build/rom_table.json。
"""
import json, os, subprocess, time

HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.join(HERE, 'build')


def sim(name, half, nreq, tail_us):
    out = os.path.join(B, 'sim_' + name)
    t = time.time()
    subprocess.run(['iverilog', '-g2012', '-I', B, '-o', out, '-P', 'tb_top.CLKIN_HALF=%d' % half,
                    '-P', 'tb_top.NREQ=%d' % nreq, '-P', 'tb_top.TAIL_US=%d' % tail_us,
                    os.path.join(HERE, 'tb', 'tb_top.v'), os.path.join(HERE, 'top.v')], check=True)
    r = subprocess.run(['vvp', '-n', out], capture_output=True, text=True, check=True)
    frames = []
    for line in r.stdout.splitlines():
        if line.startswith('FRAME'):
            _, n, b = line.split()
            frames.append(b.zfill(int(n))[-int(n):])
    return frames, round(time.time() - t, 1)


def main():
    rows = json.load(open(os.path.join(B, 'rom_table.json')))['rows']
    expect = [''.join(map(str, r['data'] + r['done'])) for r in rows]
    res = []

    frames, sec = sim('normal', 50, 128, 80)
    ok = frames == expect
    res.append({'name': '正常：128 次请求（clk_in 10 MHz）', 'ok': ok, 'frames': len(frames), 'expected': 128,
                'detail': '逐帧与表一致' if ok else '第一处不同：%s' % next((i, f, e) for i, (f, e) in enumerate(zip(frames, expect)) if f != e) if frames else '没有收到帧',
                'sample': [{'request': rows[k]['entry'], 'frame': frames[k] if k < len(frames) else None} for k in (0, 0x30, 0x41, 0x7F)],
                'seconds': sec})

    frames, sec = sim('wrap', 50, 300, 160)
    exp = [expect[k % 128] for k in range(300)]
    ok = frames == exp
    res.append({'name': '回绕：300 次请求（满 128 回到 Q1）', 'ok': ok, 'frames': len(frames), 'expected': 300,
                'detail': '逐帧与表一致' if ok else '不一致', 'seconds': sec})

    frames, sec = sim('overflow', 12, 1500, 600)
    good = 0
    while good < len(frames) and len(frames[good]) == 9 and frames[good] == expect[good % 128]:
        good += 1
    rest = frames[good:]
    ok = good >= 1020 and rest == ['1111111110']
    res.append({'name': '缓冲满：1500 次请求（clk_in 约 41.7 MHz）', 'ok': ok, 'frames': len(frames),
                'expected': '≥1020 个正确帧 ＋ 1 个报错帧',
                'detail': '前 %d 帧与表一致，之后 %s' % (good, ('报错帧 ' + rest[0] + '（原因位 0：溢出），然后停止') if rest == ['1111111110'] else ('其余：%s' % rest[:3])),
                'seconds': sec})

    json.dump({'tool': 'iverilog（RTL 仿真，EBR 用行为模型）', 'cases': res}, open(os.path.join(B, 'test.json'), 'w'), ensure_ascii=False, indent=1)
    for r in res:
        print(('通过' if r['ok'] else '失败'), r['name'], '—', r['detail'], '（%s 秒）' % r['seconds'])
    if not all(r['ok'] for r in res):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
