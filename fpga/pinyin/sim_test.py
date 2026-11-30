#!/usr/bin/env python3
"""功能测试：用 iverilog 仿真 top.v，把串行口收到的每一帧与期望逐帧比对，结果写 build/test.json。

期望帧由 assets/pinyin/entries.json 的字符串用 str.encode('ascii') 独立算出（不经过 rom 表）：字符串的字节（高位在前）＋ done=1。
用例：
1. 正常：clk_in 10 MHz，连续 497 次请求（入口 Q1—Q497），期望 497 帧依次对应各字符串。
2. 回绕：连续 600 次（满 497 回到 Q1）。
3. 缓冲满：clk_in 约 41.7 MHz，连续 1500 次请求，快于发送速率；期望先收到不少于 1020 个正确帧，
   再收到一帧 50 位报错帧（49 个 1 ＋ 原因位 0 = 溢出），之后不再有帧（JKRD8 §11.3）。
需要 iverilog、vvp；先运行 gen_rom_v.py。
"""
import json, os, subprocess, time
from gen_jkm import TABLE

HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.join(HERE, 'build')
ERR = '1' * 49 + '0'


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
            frames.append(b[-int(n):])
    return frames, round(time.time() - t, 1)


def main():
    S = json.load(open(TABLE, encoding='utf-8'))['entries']
    expect = [''.join('{:08b}'.format(x) for x in s.encode('ascii')) + '1' for s in S]
    first = lambda f, e: next(((i, a, b) for i, (a, b) in enumerate(zip(f, e)) if a != b), ('长度', len(f), len(e)))
    res = []

    frames, sec = sim('normal', 50, 497, 700)
    ok = frames == expect
    res.append({'name': '正常：497 次请求（clk_in 10 MHz）', 'ok': ok, 'frames': len(frames), 'expected': 497,
                'detail': '逐帧与期望一致' if ok else '第一处不同：%s' % (first(frames, expect),),
                'sample': [{'request': 'Q%d' % (k + 1), 'string': S[k], 'frame': frames[k] if k < len(frames) else None}
                           for k in (0, S.index('zh'), S.index('zhong'), S.index('zhuang'), 492, 495)],
                'seconds': sec})

    frames, sec = sim('wrap', 50, 600, 800)
    exp = [expect[k % 497] for k in range(600)]
    ok = frames == exp
    res.append({'name': '回绕：600 次请求（满 497 回到 Q1）', 'ok': ok, 'frames': len(frames), 'expected': 600,
                'detail': '逐帧与期望一致' if ok else '第一处不同：%s' % (first(frames, exp),), 'seconds': sec})

    frames, sec = sim('overflow', 12, 1500, 1400)
    good = 0
    while good < len(frames) and frames[good] == expect[good % 497]:
        good += 1
    rest = frames[good:]
    ok = good >= 1020 and rest == [ERR]
    res.append({'name': '缓冲满：1500 次请求（clk_in 约 41.7 MHz）', 'ok': ok, 'frames': len(frames),
                'expected': '≥1020 个正确帧 ＋ 1 个 50 位报错帧',
                'detail': '前 %d 帧与期望一致，之后 %s' % (good, '报错帧（49 个 1 ＋ 原因位 0：溢出），然后停止' if rest == [ERR] else '其余：%s' % rest[:3]),
                'seconds': sec})

    lens = {}
    for e in expect:
        lens[len(e)] = lens.get(len(e), 0) + 1
    json.dump({'tool': 'iverilog（RTL 仿真，EBR 用行为模型）', 'frame_bits': dict(sorted(lens.items())), 'cases': res},
              open(os.path.join(B, 'test.json'), 'w'), ensure_ascii=False, indent=1)
    for r in res:
        print(('通过' if r['ok'] else '失败'), r['name'], '—', r['detail'], '（%s 秒）' % r['seconds'])
    if not all(r['ok'] for r in res):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
