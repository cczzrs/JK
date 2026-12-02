#!/usr/bin/env python3
"""两个实例共用的功能测试（各实例的 sim_test.py 调用）：用 iverilog 仿真 top.v ＋ front_call.v（tb_call.v），检查
- 前置调用：四种模式的请求顺序（从 lines 读出）、慢速时每帧之后的暂停长度与暂停时 LED 全灭、LED 的闪烁顺序、每个周期至多一根线；
- 端到端：串行口收到的帧与“请求的入口 → 期望帧”逐帧一致（期望帧由各实例给出，不经过 rom 表或独立算出）；
- 缓冲：最高速度连续运行不报错（背压）；BP=0 时缓冲满报错（JKRD8 §11.3）。
仿真中消抖为 2^4 个周期，LED 每 2^10 个周期走一步，暂停 1 秒、10 秒缩为 P1、P10 个周期。
fpga/rom（rom=True）：在 clk_out 下降沿按 frame 取帧；4 档暂停（P5 = 5 秒档）；LED 步长随档位变
（2^(9+档位) 个周期）、暂停时照常闪。
"""
import json, os, subprocess, time

HERE = os.path.dirname(os.path.abspath(__file__))
P1, P5, P10 = 5000, 25000, 50000


def sim(inst, n, name, mp=0, sp=0, bp=1, run=100000, rom=False):
    d = os.path.join(HERE, inst)
    b = os.path.join(d, 'build')
    out = os.path.join(b, 'sim_' + name)
    t = time.time()
    args = ['N=%d' % n, 'MP=%d' % mp, 'SP=%d' % sp, 'BP=%d' % bp, 'RUN=%d' % run, 'P1=%d' % P1, 'P10=%d' % P10]
    defs, extra = [], []
    if rom:
        args.append('P5=%d' % P5)
        defs = ['-DEXT'] + (['-DFAST'] if inst == 'rom-fast' else []) + (['-DONEWIRE'] if inst == 'rom-1wire' else []) + (['-DGATED'] if inst == 'rom-2wire' else [])
        extra = [os.path.join(b, 'rom_src.v')]
    subprocess.run(['iverilog', '-g2012', '-I', b, '-o', out] + defs + sum([['-P', 'tb_call.' + a] for a in args], []) +
                   [os.path.join(HERE, 'tb_call.v'), os.path.join(d, 'top.v'), os.path.join(HERE, 'front_call.v')] + extra, check=True)
    r = subprocess.run(['vvp', '-n', out], capture_output=True, text=True, check=True)
    ev = {'REQ': [], 'MODE': [], 'SPEED': [], 'LED': [], 'FRAME': [], 'MULTI': [], 'BYTE': []}
    for line in r.stdout.splitlines():
        p = line.split()
        if p and p[0] in ev:
            if p[0] == 'REQ':
                ev['REQ'].append((int(p[1]), int(p[2])))
            elif p[0] in ('MODE', 'SPEED'):
                ev[p[0]].append((int(p[1]), int(p[2])))
            elif p[0] == 'LED':
                ev['LED'].append((int(p[1]), int(p[2], 2)))
            elif p[0] == 'BYTE':
                ev['BYTE'].append((int(p[1]), p[2]))
            elif p[0] == 'FRAME':
                k = int(p[2]); ev['FRAME'].append((int(p[1]), p[3] if p[3].startswith(('ERR', 'BAD')) else '' if p[3] == '-' else p[3].zfill(k)[-k:]))
            else:
                ev['MULTI'].append(int(p[1]))
    ev['seconds'] = round(time.time() - t, 1)
    return ev


def after(xs, c):
    return [x for x in xs if x[0] > c]


def frames_ok(ev, expect, err):
    """全部请求依次映射为期望帧；收到的帧必须是它的前缀（仿真结束时缓冲里可能还有没发完的）"""
    exp = [expect(k) for _, k in ev['REQ']]
    got = [f for _, f in ev['FRAME']]
    good = 0
    while good < len(got) and good < len(exp) and got[good] == exp[good]:
        good += 1
    return good, got[good:], len(exp)


def led_ok(leds, mode):
    v = [x for _, x in leds]
    if len(v) < 6:
        return False
    v = v[1:]       # 切换后的第一步可能接着上一模式的位置
    if mode == 0:
        return all(b == (1 if a == 16 else a << 1) for a, b in zip(v, v[1:]))
    if mode == 1:
        return all(b == (16 if a == 1 else a >> 1) for a, b in zip(v, v[1:]))
    if mode == 2:
        return all(x in (1, 2, 4, 8, 16) for x in v) and len(set(v)) >= 3
    return all(x in (0, 31) for x in v) and all(a != b for a, b in zip(v, v[1:]))


def split_stream(ev, expect):
    """rom-2wire 的输出是连续文本、不标边界：按请求顺序与期望长度把字节流切回每次请求的帧（帧的时刻取它最后一个字节）。
    字节的最高位为 1 时是报错（0xFF 与原因字节），作为一帧。切出来的帧再与期望逐帧比较，等于核对整条文本"""
    s = ''.join(b for _, b in ev['BYTE'])
    t = [c for c, _ in ev['BYTE']]
    out, pos = [], 0
    for _, k in ev['REQ']:
        if pos < len(s) and s[pos] == '1':
            out.append((t[min(pos // 8 + 1, len(t) - 1)], s[pos:pos + 16])); break
        e = expect(k)
        if pos + len(e) > len(s):
            break
        pos += len(e)
        out.append((t[pos // 8 - 1] if pos else 0, e and s[pos - len(e):pos]))
    else:
        if pos < len(s) and s[pos] == '1':
            out.append((t[min(pos // 8 + 1, len(t) - 1)], s[pos:pos + 16]))
    return out


def led_step(leds, c0, c1):
    """[c0, c1) 内 LED 相邻两次变化的间隔（周期）"""
    ts = [t for t, _ in leds if c0 < t < c1]
    return [b - a for a, b in zip(ts, ts[1:])]


def run_all(inst, n, expect, err, demo, sweep, sample, rom=False):
    """expect(k)：入口 k 的期望帧；err：报错帧；demo：示例的入口顺序；sweep：最高速度一遍的大约周期数；rom：fpga/rom 实例"""
    res = []
    _sim = globals()['sim']

    def sim(*a, **k):
        ev = _sim(*a, rom=rom, **k)
        if inst == 'rom-2wire':
            ev['FRAME'] = split_stream(ev, expect)
        return ev

    def add(name, ok, detail, ev, **kw):
        r = {'name': name, 'ok': bool(ok), 'detail': detail, 'requests': len(ev['REQ']), 'frames': len(ev['FRAME']), 'seconds': ev['seconds']}
        r.update(kw); res.append(r)

    def common(ev, mode):
        """模式切换后的请求、端到端帧、LED、单根线"""
        c = ev['MODE'][-1][0] if ev['MODE'] else 0
        idx = [k for _, k in after(ev['REQ'], c)]
        good, rest, ne = frames_ok(ev, expect, err)
        fine = not rest and not ev['MULTI'] and good >= ne - 1100
        leds = after(ev['LED'], c)
        return idx, fine, good, led_ok(leds, mode), leds

    # 1 正序：按 4 次模式键回到正序；连续运行到请求数超过缓冲深度，检验背压
    ev = sim(inst, n, 'forward', mp=4, run=int(9100 + sweep * 1.5))
    idx, fine, good, lok, _ = common(ev, 0)
    seq = idx == [k % n for k in range(len(idx))] and len(idx) >= 2 * n
    add('正序：按 4 次模式键（0→1→2→3→0），最高速度', seq and fine and lok,
        '切换后 %d 次请求依次为入口 0…%d 循环；%d 帧与请求逐帧一致，没有报错帧（%d 次请求超过缓冲深度 1024，靠背压不报错）；LED 0→4 依次闪' % (len(idx), n - 1, good, len(ev['REQ']))
        if seq and fine and lok else '不一致：顺序 %s、帧 %s、LED %s' % (seq, fine, lok), ev,
        sample=sample({k: f for (_, k), (_, f) in zip(ev['REQ'], ev['FRAME'])}))

    # 2 倒序
    ev = sim(inst, n, 'reverse', mp=1, run=int(8000 + sweep * 1.2))
    idx, fine, good, lok, _ = common(ev, 1)
    seq = idx == [n - 1 - k % n for k in range(len(idx))] and len(idx) >= 2 * n
    add('倒序：按 1 次模式键', seq and fine and lok,
        '切换后 %d 次请求依次为入口 %d…0 循环；帧逐帧一致；LED 4→0 依次闪' % (len(idx), n - 1) if seq and fine and lok else '不一致：顺序 %s、帧 %s、LED %s' % (seq, fine, lok), ev)

    # 3 随机：每遍是全部入口的一个排列，两遍的顺序不同
    ev = sim(inst, n, 'random', mp=2, run=int(8000 + sweep * 1.2))
    idx, fine, good, lok, _ = common(ev, 2)
    sw = [idx[i:i + n] for i in range(0, len(idx) - n + 1, n)]
    perm = len(sw) >= 2 and all(sorted(s) == list(range(n)) for s in sw) and sw[0] != sw[1] and sw[0] != list(range(n))
    add('随机：按 2 次模式键', perm and fine and lok,
        '切换后 %d 遍，每遍 %d 次请求恰好是全部入口各一次，两遍顺序不同；帧逐帧一致；LED 随机闪' % (len(sw), n) if perm and fine and lok
        else '不一致：排列 %s、帧 %s、LED %s' % (perm, fine, lok), ev, first=sw[0][:12] if sw else [])

    # 4 示例
    ev = sim(inst, n, 'demo', mp=3, run=20000)
    idx, fine, good, lok, _ = common(ev, 3)
    dl = len(demo)
    seq = len(idx) >= 2 * dl and idx == [demo[k % dl] for k in range(len(idx))]
    if rom:                                              # 暂停 0 档：LED 每 2^9 个周期走一步
        st = led_step(ev['LED'], ev['MODE'][-1][0] + 1100, 10 ** 9)
        lok = lok and len(st) >= 3 and all(s == 512 for s in st)
    add(('固定' if rom else '示例') + '：按 3 次模式键', seq and fine and lok,
        '切换后 %d 次请求按%s的 %d 个入口循环；帧逐帧一致；5 个 LED 一起闪%s' % (len(idx), '固定文字' if rom else '示例', dl, '，每 512 个周期一步（暂停 0 档）' if rom else '')
        if seq and fine and lok else '不一致：顺序 %s、帧 %s、LED %s' % (seq, fine, lok), ev)

    # 5、6 暂停：示例模式下按速度键。先等缓冲里的帧发完；之后每个请求的帧发完 done 位，暂停 P 个周期再发下一个，暂停时 LED 全灭
    def led_at(t, leds):
        v = 0
        for c0, x in leds:
            if c0 > t:
                break
            v = x
        return v

    pauses = ((1, P1, '1 秒'), (2, P5, '5 秒'), (3, P10, '10 秒')) if rom else ((1, P1, '1 秒'), (2, P10, '10 秒'))
    for sp, p, label in pauses:
        ev = sim(inst, n, 'pause%d' % sp, mp=3, sp=sp, run=int(1100 * sweep / n + 2.6 * p + 4000))
        c = max(ev['SPEED'][-1][0], ev['MODE'][-1][0])
        rq = ev['REQ']
        slow = [b for a, b in zip(rq, rq[1:]) if b[0] > c and b[0] - a[0] > p // 2]   # 暂停之后发出的请求
        fends = [t for t, _ in ev['FRAME']]
        waits, dark, one = [], True, True
        for r in slow:
            f = max(t for t in fends if t < r[0])                         # 前一帧结束（done 位之后 5 个周期打印）
            waits.append(r[0] - f)
            if rom:                                      # 暂停时照常闪，步长 2^(9+档位)
                st = led_step(ev['LED'], f, r[0])
                dark &= len(st) >= 2 and all(s == 2 ** (9 + sp) for s in st)
            else:
                dark &= all(x == 0 for t, x in ev["LED"] if f < t < r[0] - 5) and led_at(f + p // 2, ev['LED']) == 0
        for a, b in zip(slow, slow[1:]):
            one &= sum(1 for t in fends if a[0] < t < b[0]) == 1
        order = all(demo[(demo.index(a[1]) + 1) % len(demo)] == b[1] for a, b in zip(slow, slow[1:])) if len(set(demo)) == len(demo) else True
        ok = len(waits) >= 2 and all(p - 10 <= w <= p + 10 for w in waits) and dark and one and order
        add('暂停 %s：%s模式，按 %d 次速度键' % (label, '固定' if rom else '示例', sp), ok,
            '缓冲里的帧发完后，每个请求的帧结束（tb %s记下）到下一个请求相隔 %s 个周期（仿真中 %s 缩为 %d 个周期），两次请求之间恰好一帧，%s，请求按%s顺序继续' %
            (('在这一项的最后一个字节收到时' if inst == 'rom-2wire' else '在接收方解出 R 时' if inst == 'rom-1wire' else '在 frame 落下后的 clk_out 上升沿' if inst == 'rom-fast' else '在 frame 落下后的 clk_out 下降沿') if rom else '在最后一个 clk_out 上升沿后 5 个周期', '、'.join(map(str, waits)), label, p,
             '暂停时 LED 照常闪、每 %d 个周期一步' % 2 ** (9 + sp) if rom else '暂停时 LED 全灭', '固定文字' if rom else '示例')
            if ok else '间隔 %s、LED %s、一帧 %s、顺序 %s' % (waits, dark, one, order), ev, waits=waits)

    # 7 缓冲满：BP=0 不看将满，最高速度每个周期一次请求
    ev = sim(inst, n, 'overflow', bp=0, run=int(1150 * sweep / n + 4000))   # 约 1100 次请求灌满缓冲，再按平均帧长发完
    good, rest, ne = frames_ok(ev, expect, err)
    ok = good >= 1000 and rest == [err]
    add('缓冲满：BP=0（不看缓冲将满），每个周期一次请求', ok,
        '前 %d 帧与请求逐帧一致，之后是报错帧（原因位 0：溢出），然后停止（JKRD8 §11.3）' % good if ok else '前 %d 帧一致，其余：%s' % (good, rest[:2]), ev)

    b = os.path.join(HERE, inst, 'build')
    json.dump({'tool': 'iverilog（RTL 仿真，EBR 用行为模型；前置调用 front_call.v，消抖、LED 步长与暂停按参数缩短）', 'cases': res},
              open(os.path.join(b, 'test.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for r in res:
        print(('通过' if r['ok'] else '失败'), r['name'], '—', r['detail'], '（%s 秒）' % r['seconds'])
    if not all(r['ok'] for r in res):
        raise SystemExit(1)
