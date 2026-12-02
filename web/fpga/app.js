/*
 * JKRD8 FPGA 实例页：读取 fpga/<实例>/layout.json（extract.py 生成）与 page.json（实例说明），
 * 分标签页展示 3D 布局布线、rom 表查询、各部分、测试、资源、布局布线比较与数据。
 * 只做展示（JKRD8 第 14 节）：查表用的是 gen_rom_v.py 推出、已与仿真逐帧比对的表，不在页面里求值。
 */
(function () {
  var INSTANCES = [{ id: 'ascii-rom', label: 'ASCII 查表' }, { id: 'pinyin', label: '拼音查表' }, { id: 'rom', label: 'ASCII＋拼音级联' }, { id: 'rom-fast', label: '级联·提速' }, { id: 'rom-1wire', label: '级联·单线' }, { id: 'rom-2wire', label: '级联·两线' }];
  var COLORS = { input: '--c-input', sched: '--c-sched', src: '--c-src', fifo: '--c-fifo', out: '--c-out', front: '--c-front', clock: '--c-clock' };
  var PARTS = ['input', 'sched', 'src', 'fifo', 'out'];
  var $ = function (id) { return document.getElementById(id); };
  var css = function (n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); };
  var pct = function (a, b) { var p = a / b * 100; return (p < 1 ? p.toFixed(2) : p.toFixed(1)) + '%'; };
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var li = function (ul, items) { items.forEach(function (t) { var e = document.createElement('li'); e.textContent = t; ul.appendChild(e); }); };

  // ---------- 实例与标签页（实例放在 ?i=，标签页放在 #） ----------
  var q = new URLSearchParams(location.search).get('i');
  var inst = INSTANCES.filter(function (x) { return x.id === q; })[0] || INSTANCES[0];
  var base = '../../fpga/' + inst.id + '/';
  $('inst').innerHTML = INSTANCES.map(function (x) {
    return '<a href="?i=' + x.id + '"' + (x === inst ? ' aria-current="page"' : '') + '>' + x.label + '</a>';
  }).join('');
  $('inst').addEventListener('click', function (e) { var a = e.target.closest('a'); if (a) a.href = a.getAttribute('href').split('#')[0] + location.hash; });

  var tabs = Array.prototype.slice.call(document.querySelectorAll('#tabs button'));
  function showTab(name) {
    if (!tabs.some(function (b) { return b.dataset.tab === name; })) name = 'layout';
    tabs.forEach(function (b) { var on = b.dataset.tab === name; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; });
    Array.prototype.forEach.call(document.querySelectorAll('.panel'), function (p) { p.classList.toggle('on', p.dataset.panel === name); });
    if (location.hash.slice(1) !== name) history.replaceState(null, '', '#' + name);
  }
  tabs.forEach(function (b, i) {
    b.addEventListener('click', function () { showTab(b.dataset.tab); });
    b.addEventListener('keydown', function (e) {
      var d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0; if (!d) return;
      var n = tabs[(i + d + tabs.length) % tabs.length]; n.focus(); showTab(n.dataset.tab);
    });
  });
  showTab(location.hash.slice(1));
  window.__showTab = showTab;

  var rawText = '';
  Promise.all([
    fetch(base + 'layout.json').then(function (r) { if (!r.ok) throw new Error('layout.json ' + r.status); return r.text(); }),
    fetch(base + 'page.json').then(function (r) { if (!r.ok) throw new Error('page.json ' + r.status); return r.json(); })
  ]).then(function (v) { rawText = v[0]; build(JSON.parse(v[0]), v[1]); })
    .catch(function (e) {
      var m = '没有读到 ' + base + '（' + e.message + '）：要从仓库根目录起本地服务，再打开 /web/fpga/。';
      $('title').textContent = inst.label; $('loading').textContent = m; $('json').textContent = m;
    });

  $('btn-copy').addEventListener('click', function () {
    var s = $('copied');
    if (!rawText) { s.textContent = '数据还没读到'; return; }
    var fallback = function () {
      var r = document.createRange(); r.selectNodeContents($('json'));
      var sel = getSelection(); sel.removeAllRanges(); sel.addRange(r); s.textContent = '复制被拒绝，已选中摘要';
    };
    try { navigator.clipboard.writeText(rawText).then(function () { s.textContent = '已复制完整 JSON（' + Math.round(rawText.length / 1024) + ' KB）'; }, fallback); } catch (e) { fallback(); }
  });

  function build(D, P) {
    var blocks = D.blocks, byId = {};
    blocks.forEach(function (b, i) { b.index = i; byId[b.id] = b; });
    var design = blocks.filter(function (b) { return PARTS.indexOf(b.id) >= 0; });
    var util = D.utilization, T = D.tests || {}, O = D.optimization, EST = P.estimate;
    var sum = function (f) { return design.reduce(function (a, b) { return a + f(b); }, 0); };
    var dComb = sum(function (b) { return b.placed.comb; }), dFF = sum(function (b) { return b.placed.ff; });
    var fill = function (s) { return s.replace('{tiles}', D.pfu.tiles).replace('{mixed}', D.pfu.mixed).replace('{wires}', D.metal.wires.length).replace('{vias}', D.metal.vias.length); };

    document.title = P.name + ' · JKRD8 FPGA 实例';
    $('eyebrow').textContent = P.eyebrow;
    $('title').textContent = P.name + '的芯片资源分布';
    $('lede').textContent = P.lede;

    // ---------- 测试行（指标与测试页共用） ----------
    var trs = [];
    (T.model_check || []).forEach(function (l) { if (l !== '全部通过') trs.push(['模型核对', true, l]); });
    ((T.sim && T.sim.cases) || []).forEach(function (c) { trs.push([c.name, c.ok, c.detail + (c.requests !== undefined ? '；请求 ' + c.requests + ' 次，收到 ' + c.frames + ' 帧（仿真结束时缓冲中可能还有没发完的）' : '；收到 ' + c.frames + ' 帧（期望 ' + c.expected + '）')]); });
    var fm = D.fmax, pu = D.pfu;
    // 外部时钟（rom 实例的 ext_clk）的约束只是布局布线的目标，不算要求：报告它能到的最高频率即读侧的最高速度
    var ext = function (k) { return k.indexOf('ext_clk') >= 0; };
    var fmaxOk = Object.keys(fm).every(function (k) { return ext(k) || fm[k].achieved_mhz >= fm[k].constraint_mhz; });
    trs.push(['布局布线', pu.mixed === 0 && fmaxOk,
      '每个 PFU 只放一个部分（' + pu.tiles + ' 个 PFU，混放 ' + pu.mixed + '）；' + Object.keys(fm).map(function (k) { return k + ' 最高 ' + fm[k].achieved_mhz + ' MHz'; }).join('，') + '，约束 50 MHz' + (Object.keys(fm).some(ext) ? '（ext_clk 不设下限，报告的最高频率就是读侧的最高速度）' : '')]);
    var passed = trs.filter(function (r) { return r[1]; }).length;

    // ---------- 指标 ----------
    var kpi = function (label, val, sub, cls) { return '<div class="kpi' + (cls ? ' ' + cls : '') + '"><span>' + label + '</span><b>' + val + '</b><small>' + sub + '</small></div>'; };
    var fk = Object.keys(fm);
    $('kpis').innerHTML =
      kpi('测试', passed + ' / ' + trs.length, passed === trs.length ? '全部通过' : '有失败项', passed === trs.length ? 'ok' : 'bad') +
      kpi('rom 表', (T.table || []).length + ' 行', '入口 → 最终输出值') +
      fk.map(function (k) { return kpi(k + ' 最高频率', fm[k].achieved_mhz + ' MHz', '约束 ' + fm[k].constraint_mhz + ' MHz', fm[k].achieved_mhz >= fm[k].constraint_mhz ? 'ok' : 'bad'); }).join('') +
      kpi('rom 逻辑单元', dComb, '触发器 ' + dFF + ' · EBR ' + util.DP16KD.used + '（不含前置调用）') +
      kpi('PFU 混放', pu.mixed, pu.tiles + ' 个 PFU', pu.mixed === 0 ? 'ok' : 'bad');

    // ---------- 测试页 ----------
    $('tests-h').textContent = T.model ? T.model.split('/').pop() + ' 测试结果' : '测试结果';
    $('testintro').textContent = '模型 ' + T.model + '；流程（fpga/' + inst.id + '/build.sh）：生成并按 JKRD8 第 9 节核对模型 → 按 §3.3 从模型推出 rom 表' +
      (T.rom ? '（' + T.rom.rows + ' 行；data ' + T.rom.data_cols + ' 列中常量 ' + T.rom.const_cols + ' 列，其余 ' + T.rom.var_cols + ' 列里不同的 ' + T.rom.stored_cols + ' 列存入 FIFO，其中 ' + T.rom.inverted + ' 列存反相）' : '、生成 Verilog 查表') +
      ' → iverilog 功能仿真逐帧比对 → yosys 综合、nextpnr 布局布线、ecppack 位流。';
    $('testrows').innerHTML = trs.map(function (r) { return '<tr><td>' + esc(r[0]) + '</td><td class="' + (r[1] ? 'pass">通过' : 'fail">失败') + '</td><td>' + esc(r[2]) + '</td></tr>'; }).join('');
    $('sample-legend').textContent = P.sample_legend || '';

    // ---------- rom 表：统一成 [入口, 显示文字, 字节数组] ----------
    var CTRL = 'NUL SOH STX ETX EOT ENQ ACK BEL BS HT LF VT FF CR SO SI DLE DC1 DC2 DC3 DC4 NAK SYN ETB CAN EM SUB ESC FS GS RS US'.split(' ');
    var ROWS = (T.table || []).map(function (r) {
      if (typeof r[1] === 'number') return { e: r[0], s: String.fromCharCode(r[1]), show: r[1] < 32 ? CTRL[r[1]] : r[1] === 127 ? 'DEL' : r[1] === 32 ? '空格' : String.fromCharCode(r[1]), bytes: [r[1]] };
      var bytes = r[2] ? r[2].split(' ').map(function (h) { return parseInt(h, 16); }) : [];
      var c = r[1].length === 1 ? r[1].charCodeAt(0) : -1;
      return { e: r[0], s: r[1], show: c >= 0 && c < 32 ? CTRL[c] : c === 127 ? 'DEL' : r[1] === ' ' ? '空格' : r[1], bytes: bytes };
    });
    var hex = function (b) { return b.map(function (x) { return ('0' + x.toString(16).toUpperCase()).slice(-2); }).join(' '); };
    // P.frame === 'ddr'（rom-fast）：帧里不发 done，空帧（单字符 0x00）发一个 0x00 字节
    var DDR = P.frame === 'ddr', B4 = P.frame === '4b5b' || P.frame === 'text';   // text（rom-2wire）同样只发数据字节   // 4b5b（rom-1wire）：帧里只有数据字节，单字符 0x00 是空帧
    var frameBits = function (bytes) { var s = ''; (DDR && !bytes.length ? [0] : bytes).forEach(function (x) { s += ('0000000' + x.toString(2)).slice(-8); }); return (DDR || B4) ? s : s + '1'; };
    var bySt = {}; ROWS.forEach(function (r) { bySt[r.s] = r; });
    var ts = $('tablesample');
    var multi = P.lookup.kind !== 'ascii';
    if (multi) ts.style.gridTemplateColumns = 'repeat(4, minmax(150px, 1fr))';
    ts.innerHTML = (P.samples || []).map(function (k) { var r = ROWS[k]; return r ? '<span><b>' + esc(r.e.replace('G1.', '')) + (multi ? ' “' + esc(r.show) + '”' : '') + '</b>' + (multi ? hex(r.bytes) : '0x' + hex(r.bytes)) + '</span>' : ''; }).join('');
    if (!T.model) $('tests-h').parentNode.hidden = true;

    // ---------- 查表 ----------
    $('lk-hint').textContent = P.lookup.hint + '。';
    function requests(text) {
      var out = [];
      if (P.lookup.kind === 'rom') {           // 整词：从当前位置取最长的入口（同 fpga/gen_demo.py rom）
        var i = 0, s = Array.from(text);
        while (i < s.length) {
          var best = null;
          for (var j = Math.min(s.length, i + 6); j > i; j--) { var w = s.slice(i, j).join(''); if (bySt[w]) { best = w; break; } }
          if (!best) { out.push({ inp: s[i], row: null }); i++; continue; }
          out.push({ inp: best === ' ' ? '空格' : best, row: bySt[best] }); i += Array.from(best).length;
        }
      } else if (P.lookup.kind === 'ascii') {
        Array.from(text).forEach(function (ch) { out.push({ inp: ch === ' ' ? '空格' : ch, row: bySt[ch] || null }); });
      } else {
        var cur = '';
        Array.from(text.toLowerCase().replace(/ü/g, 'v')).forEach(function (ch) {
          if (bySt[ch] && /[1-5 ']/.test(ch)) { out.push({ inp: ch === ' ' ? '空格' : ch, row: bySt[ch] }); cur = ''; return; }
          cur += ch; out.push({ inp: cur, row: bySt[cur] || null });
        });
      }
      return out;
    }
    function bitsHtml(bits, nData) {
      var h = '';
      for (var i = 0; i < bits.length; i++) {
        if (i && i % 8 === 0 && i < nData) h += '<i class="gap"></i>';
        h += '<i class="' + (!DDR && !B4 && i === bits.length - 1 ? 'done' : bits[i] === '1' ? 'one' : '') + '">' + bits[i] + '</i>';
      }
      return h;
    }
    function runLookup() {
      var rs = requests($('lk-in').value), bitsTotal = 0, ok = 0;
      $('lk-out').innerHTML = rs.map(function (r) {
        if (!r.row) return '<div class="frame miss"><div class="in">' + esc(r.inp) + '</div><div class="ent">无此入口</div><div class="bytes">' + (P.lookup.kind === 'pinyin' ? '不是拼音前缀，也不是结束符' : '不是 7 位 ASCII 字符') + '</div></div>';
        var b = frameBits(r.row.bytes); bitsTotal += b.length; ok++;
        return '<div class="frame"><div class="in">' + esc(r.inp) + '</div><div class="ent">' + esc(r.row.e) + '</div><div class="bits">' + bitsHtml(b, b.length - 1) + '</div><div class="bytes">data ' + hex(r.row.bytes) + ' · 帧 ' + b.length + ' 位</div></div>';
      }).join('');
      // 每位 2 个 50 MHz 周期，帧间空 4 个周期（输出部分的说明）；rom 实例每位 1 个 50 MHz 周期，帧间 2 个周期
      if (P.frame === 'text') { $('lk-sum').textContent = rs.length ? ok + ' 次请求' + (rs.length > ok ? '（另有 ' + (rs.length - ok) + ' 个输入没有对应入口）' : '') + '，共 ' + bitsTotal + ' 位；门控 clk_out＋sdo，50 MHz 每周期一位、首尾相接，发完约 ' + (bitsTotal / 50).toFixed(2) + ' µs。' : ''; return; }
      if (B4) { $('lk-sum').textContent = rs.length ? ok + ' 次请求' + (rs.length > ok ? '（另有 ' + (rs.length - ok) + ' 个输入没有对应入口）' : '') + '，数据共 ' + bitsTotal + ' 位；单线 4B5B＋NRZI，每帧 10n＋20 个符号（J K、数据、T R），100 MBd 下发完约 ' + ((bitsTotal / 8 * 10 + ok * 20) / 100).toFixed(2) + ' µs。' : ''; return; }
      if (DDR) { $('lk-sum').textContent = rs.length ? ok + ' 次请求' + (rs.length > ok ? '（另有 ' + (rs.length - ok) + ' 个输入没有对应入口）' : '') + '，共 ' + bitsTotal + ' 位；读侧 100 MHz 双沿每周期两位、帧间 1 个周期，发完约 ' + ((bitsTotal / 2 + ok) / 100).toFixed(2) + ' µs。' : ''; return; }
      if (P.lookup.kind === 'rom') { $('lk-sum').textContent = rs.length ? ok + ' 次请求' + (rs.length > ok ? '（另有 ' + (rs.length - ok) + ' 个输入没有对应入口）' : '') + '，共 ' + bitsTotal + ' 位；按每位 1 个 50 MHz 周期、帧间 2 个周期，发完约 ' + ((bitsTotal + ok * 2) / 50).toFixed(2) + ' µs。' : ''; return; }
      $('lk-sum').textContent = rs.length ? ok + ' 次请求' + (rs.length > ok ? '（另有 ' + (rs.length - ok) + ' 个输入没有对应入口）' : '') + '，共 ' + bitsTotal + ' 位；按每位 2 个 50 MHz 周期、帧间 4 个周期，发完约 ' + ((bitsTotal * 2 + ok * 4) / 50).toFixed(2) + ' µs。' : '';
    }
    $('lk-in').placeholder = P.lookup.example;
    $('lk-in').addEventListener('input', runLookup);
    $('lk-ex').addEventListener('click', function () { $('lk-in').value = P.lookup.example; runLookup(); });
    $('lk-clear').addEventListener('click', function () { $('lk-in').value = ''; runLookup(); $('lk-in').focus(); });

    $('tb-h').innerHTML = '<tr><th>入口</th><th>' + (P.lookup.kind === 'ascii' ? '字符' : '字符串') + '</th><th>data（十六进制）</th><th class="n">帧长（位）</th><th>串行帧</th></tr>';
    var tbRows = ROWS.map(function (r) { var b = frameBits(r.bytes); return { key: (r.e + ' ' + r.show + ' ' + hex(r.bytes)).toLowerCase(), html: '<tr><td>' + esc(r.e) + '</td><td>' + esc(r.show) + '</td><td>' + hex(r.bytes) + '</td><td class="n">' + b.length + '</td><td>' + b + '</td></tr>' }; });
    function renderTable() {
      var f = $('tb-f').value.trim().toLowerCase(), list = f ? tbRows.filter(function (r) { return r.key.indexOf(f) >= 0; }) : tbRows;
      $('tb-b').innerHTML = list.map(function (r) { return r.html; }).join('');
      $('tb-n').textContent = '显示 ' + list.length + ' / ' + tbRows.length + ' 行。';
    }
    $('tb-f').addEventListener('input', renderTable); renderTable();

    // ---------- 资源 ----------
    var tot = $('totals');
    [['逻辑单元 TRELLIS_COMB', util.TRELLIS_COMB], ['触发器 TRELLIS_FF', util.TRELLIS_FF], ['块 RAM DP16KD', util.DP16KD],
     ['引脚 TRELLIS_IO', util.TRELLIS_IO], ['全局时钟 DCCA', util.DCCA]].forEach(function (m) {
      var d = document.createElement('div'); d.className = 'meter';
      d.innerHTML = '<div class="row"><span>' + m[0] + '</span><em>' + m[1].used + ' / ' + m[1].available.toLocaleString() + '（' + pct(m[1].used, m[1].available) + '）</em></div><div class="bar"><i style="width:' + Math.max(m[1].used / m[1].available * 100, 0.6) + '%"></i></div>';
      tot.appendChild(d);
    });
    var kv = document.createElement('dl'); kv.className = 'kv';
    kv.innerHTML = fk.map(function (k) { var f = fm[k]; return '<dt>' + k + ' 最高频率</dt><dd>' + f.achieved_mhz + ' MHz <span class="pill">' + (k.indexOf('ext_clk') >= 0 ? '目标 ' + f.constraint_mhz + ' MHz，不设下限：这就是读侧的最高速度' : '约束 ' + f.constraint_mhz + ' MHz ' + (f.achieved_mhz >= f.constraint_mhz ? '通过' : '未过')) + '</span></dd>'; }).join('') +
      '<dt>rom 设计（不含前置调用）</dt><dd>' + dComb + ' 逻辑单元 · ' + dFF + ' 触发器 · ' + util.DP16KD.used + ' 块 EBR</dd>';
    tot.appendChild(kv);

    $('rows-h').innerHTML = '<tr><th>部分</th><th>实例</th><th class="n">LUT4</th><th class="n">CCU2C</th><th class="n">PFUMX／L6MUX</th><th class="n">触发器</th><th class="n">EBR</th><th class="n">占用切片</th><th class="n">线网</th><th>位置范围（X, Y）</th>' + (EST ? '<th class="n">此前估算 LUT4</th>' : '') + '</tr>';
    var rows = $('rows');
    blocks.forEach(function (b) {
      var s = b.synth, tr = document.createElement('tr'); tr.dataset.id = b.id; tr.tabIndex = 0;
      var bb = b.bbox ? 'X' + b.bbox[0] + '–' + b.bbox[2] + ', Y' + b.bbox[1] + '–' + b.bbox[3] : '—';
      tr.innerHTML = '<td><span class="sw" style="background:var(' + COLORS[b.id] + ')"></span>' + b.name + '</td><td>' + (b.instance || '—') + '</td>' +
        '<td class="n">' + (s.LUT4 || 0) + '</td><td class="n">' + (s.CCU2C || 0) + '</td><td class="n">' + ((s.PFUMX || 0) + (s.L6MUX21 || 0)) + '</td>' +
        '<td class="n">' + b.placed.ff + '</td><td class="n">' + (b.placed.ebr || '—') + '</td><td class="n">' + b.placed.slices + '</td><td class="n">' + b.nets + '</td><td>' + bb + '</td>' +
        (EST ? '<td class="n">' + (EST[b.id] !== undefined ? EST[b.id] : '—') + '</td>' : '');
      var go = function () { showTab('layout'); select(b.id); };
      tr.addEventListener('click', go);
      tr.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
      rows.appendChild(tr);
    });
    var ds = function (k) { return design.reduce(function (a, b) { return a + (b.synth[k] || 0); }, 0); };
    $('foot').innerHTML = '<tr><td>rom 设计合计</td><td>不含前置调用</td><td class="n">' + ds('LUT4') + '</td><td class="n">' + ds('CCU2C') + '</td><td class="n">' + (ds('PFUMX') + ds('L6MUX21')) + '</td><td class="n">' + dFF + '</td><td class="n">' + util.DP16KD.used + '</td><td class="n">' + sum(function (b) { return b.placed.slices; }) + '</td><td class="n">' + sum(function (b) { return b.nets; }) + '</td><td></td>' + (EST ? '<td class="n">' + EST.total + '</td>' : '') + '</tr>';
    li($('notes'), P.notes.map(fill));

    // ---------- 布局布线比较 ----------
    if (O && O.top) {
      var w = function (r) { var g = r.regions; return ['u_out', 'u_sched', 'u_fifo', 'u_src', 'u_input', 'u_front'].map(function (n) { return g[n][2] - g[n][0] + 1; }).join(' · '); };
      $('opthead').innerHTML = '<tr><th>运行</th><th>各带列数（输出·调度·FIFO·源数据·输入·前置）</th><th class="n">外接框（格）</th><th class="n">PFU</th><th class="n">混放</th><th class="n">总跳数</th><th class="n">绕行率</th><th class="n">' + (inst.id.indexOf('rom-') === 0 ? 'clk_rd' : 'clk_in') + ' MHz</th><th class="n">50 MHz 域 MHz</th></tr>';
      $('optrows').innerHTML = O.top.map(function (r) {
        return '<tr' + (r.name === O.chosen ? ' class="on"' : '') + '><td>' + r.name + (r.name === O.chosen ? '（选定）' : '') + '</td><td>' + w(r) + '</td><td class="n">' + r.area + '</td><td class="n">' + r.pfu + '</td><td class="n">' + r.mixed + '</td><td class="n">' + r.hops + '</td><td class="n">' + r.detour + '</td><td class="n">' + (r.fmax.clk_in || r.fmax.clk_rd || '—') + '</td><td class="n">' + r.fmax.clk50 + '</td></tr>';
      }).join('');
      $('optchosen').textContent = '表中是得分最好的 ' + O.top.length + ' 次；共 ' + O.runs + ' 次布局布线，' + O.ok_runs + ' 次成功。' + O.method + '。外接框含 FIFO 所在的 EBR 行（Y25）。';
      li($('optnotes'), O.findings);
    } else if (O && P.opt_stages) {
      var cols = P.opt_stages.map(function (s) { return O[s[0]] || O.final; });
      var bx = function (b) { return 'X' + b.box[0] + '–' + b.box[2] + '、Y' + b.box[1] + '–' + b.box[3]; };
      var rowsO = [
        ['占用范围（格）', function (b) { return b.area_tiles; }, '全部 rom 逻辑（含 EBR）的外接框面积；当前 ' + bx(O.final)],
        ['有单元的格', function (b) { return b.occupied_tiles; }, '外接框内真正放了单元的格数'],
        ['混放的 PFU 格', function (b, i) { return i === 0 || b.pfu_mixed == null ? '—' : b.pfu_mixed; }, '放了两个以上部分的 PFU 格数；为 0 即每个 PFU 只放一个部分'],
        ['总跳数', function (b) { return b.hops; }, '跨格走线的段数之和'],
        ['HPWL 之和', function (b) { return b.hpwl; }, '每条线网端点外接框半周长之和，是走线至少要跨的格数'],
        ['clk_in 最高频率（MHz）', function (b) { return b.fmax_mhz.clk_in; }, '约束 50 MHz'],
        ['50 MHz 时钟域最高频率（MHz）', function (b) { return b.fmax_mhz.clk50; }, '约束 50 MHz']
      ];
      $('opthead').innerHTML = '<tr><th>指标</th>' + P.opt_stages.map(function (s) { return '<th class="n">' + s[1] + '</th>'; }).join('') + '<th>含义</th></tr>';
      $('optrows').innerHTML = rowsO.map(function (r) { return '<tr><td>' + r[0] + '</td>' + cols.map(function (b, i) { return '<td class="n">' + r[1](b, i) + '</td>'; }).join('') + '<td>' + r[2] + '</td></tr>'; }).join('');
      $('optchosen').textContent = '选定：' + O.chosen + '。共比较 ' + O.runs + ' 次布局布线。' + O.method + '。';
      li($('optnotes'), O.findings);
    } else { $('opt').hidden = true; }

    // ---------- JSON 摘要 ----------
    var summary = {
      schema: D.schema, source: D.source, device: { part: D.device.part, package: D.device.package, board: D.device.board, cols: D.device.cols, rows: D.device.rows, tiles: '（' + D.device.tiles.length + ' 个格，见完整数据）' },
      tools: D.tools, utilization: D.utilization, fmax: D.fmax, blocks: D.blocks.map(function (b) { var o = {}; for (var k in b) if (k !== 'index') o[k] = b[k]; return o; }),
      cells: '（' + D.cells.length + ' 个单元：[X, Y, 切片 0—3, 序号, 类型, 部分序号, 实例名]）',
      routes: '（' + D.routes.segments.length + ' 段：[X1, Y1, X2, Y2, 部分序号]）',
      balls_used: D.balls.filter(function (b) { return b[4]; }),
      tests: T.model ? { model: T.model, model_check: T.model_check, sim: T.sim, rom: T.rom, table: '（' + T.table.length + ' 行，见“查表”）' } : null,
      metal: { layers: D.metal.layers, per_layer: D.metal.per_layer, wires: '（' + D.metal.wires.length + ' 根）', vias: '（' + D.metal.vias.length + ' 个）', note: D.metal.note },
      pfu: { tiles: D.pfu.tiles, mixed: D.pfu.mixed },
      optimization: D.optimization
    };
    $('json').textContent = JSON.stringify(summary, null, 2);
    $('json-note').textContent = '下面是摘要（去掉了 ' + D.device.tiles.length + ' 个格、' + D.cells.length + ' 个单元与全部走线段）；完整数据是 fpga/' + inst.id + '/layout.json，复制按钮复制的是完整数据（' + Math.round(rawText.length / 1024) + ' KB）。';

    // ---------- 明细 ----------
    function showDetail(b) {
      var s = b.synth, d = $('detail');
      d.innerHTML = '<h2><span class="sw" style="background:var(' + COLORS[b.id] + ')"></span>' + b.name + '</h2>' +
        '<dl class="kv"><dt>实例</dt><dd>' + (b.instance || '—') + (b.module ? '（' + b.module + '）' : '') + '</dd>' +
        '<dt>综合</dt><dd>' + (Object.keys(s).map(function (k) { return k + ' ' + s[k]; }).join(' · ') || '—') + '</dd>' +
        '<dt>布局后</dt><dd>组合 ' + b.placed.comb + ' · 触发器 ' + b.placed.ff + ' · 切片 ' + b.placed.slices + (b.placed.ebr ? ' · EBR ' + b.placed.ebr : '') + (b.placed.io ? ' · 引脚 ' + b.placed.io : '') + (b.placed.dcc ? ' · DCCA ' + b.placed.dcc : '') + '</dd>' +
        '<dt>线网</dt><dd>' + b.nets + '</dd>' +
        '<dt>位置</dt><dd>' + (b.bbox ? 'X' + b.bbox[0] + '–' + b.bbox[2] + '，Y' + b.bbox[1] + '–' + b.bbox[3] + '；重心 (' + b.centroid.join(', ') + ')' : '—') + '</dd>' +
        (EST && EST[b.id] !== undefined ? '<dt>此前估算</dt><dd>LUT4 ' + EST[b.id] + '</dd>' : '') + '</dl>' +
        (P.parts[b.id] ? '<p>' + P.parts[b.id].text[0] + '</p>' : '');
    }

    // ---------- 各部分（五个部分与前置调用）的说明与 PFU 内分布 ----------
    $('parts-intro').textContent = P.parts_intro;
    var pfuOf = {};
    D.pfus.forEach(function (t, ti) { pfuOf[t.x + ',' + t.y] = ti; });
    var partsEl = $('parts');
    PARTS.concat(P.parts.front ? ['front'] : []).forEach(function (id) {
      var b = byId[id], R = D.regions[id], DESC = P.parts[id], tiles = D.pfus.map(function (t, ti) { return [t, ti]; }).filter(function (p) { return D.blocks[p[0].blocks[0]].id === id; });
      var st = { sl: 0, lut: 0, ff: 0, ccu: 0, f5: 0, f6: 0, ins: [0, 0, 0, 0, 0], clkIn: 0, clk50: 0, ce: 0, lsr: 0, fill: [0, 0, 0, 0, 0, 0, 0, 0, 0] };
      tiles.forEach(function (p) {
        var nL = 0;
        p[0].slices.forEach(function (s) {
          if (s.k[0] || s.k[1] || s.ff[0] || s.ff[1]) st.sl++;
          s.k.forEach(function (k) { if (!k) return; st.lut++; nL++; st.ins[k.in.length]++; if (k.mode === 'CCU2') st.ccu++; if (k.mux === 'F5') st.f5++; if (k.mux === 'F6') st.f6++; });
          s.ff.forEach(function (f) { if (!f) return; st.ff++; if (f.clk !== '50 MHz') st.clkIn++; else st.clk50++; if (f.ce) st.ce++; if (f.lsr) st.lsr++; });
        });
        st.fill[nL]++;
      });
      var n = tiles.length, regTiles = (R[2] - R[0] + 1) * (R[3] - R[1] + 1);
      var card = document.createElement('article'); card.className = 'card part'; card.style.setProperty('--c', 'var(' + COLORS[id] + ')');
      var maxIns = Math.max.apply(null, st.ins) || 1;
      var hist = st.ins.map(function (v, i) { return '<div><span>' + v + '</span><i style="height:' + Math.round(v / maxIns * 28) + 'px"></i><span>' + i + ' 入</span></div>'; }).join('');
      var cols = R[2] - R[0] + 1, cells = '';
      for (var y = R[1]; y <= R[3]; y++) for (var x = R[0]; x <= R[2]; x++) {
        var ti = pfuOf[x + ',' + y], t = ti != null ? D.pfus[ti] : null;
        if (!t || D.blocks[t.blocks[0]].id !== id) { cells += '<button type="button" class="none" tabindex="-1" title="X' + x + ' Y' + y + '：未用" aria-hidden="true"></button>'; continue; }
        var nl = 0, nf = 0; t.slices.forEach(function (s) { nl += (s.k[0] ? 1 : 0) + (s.k[1] ? 1 : 0); nf += (s.ff[0] ? 1 : 0) + (s.ff[1] ? 1 : 0); });
        cells += '<button type="button" data-ti="' + ti + '" style="--f:' + (0.15 + nl / 8 * 0.85).toFixed(2) + ';--g:' + (nf / 8).toFixed(2) + '" title="X' + x + ' Y' + y + '：LUT ' + nl + '/8，触发器 ' + nf + '/8">' + nl + '<i></i></button>';
      }
      card.innerHTML = '<h3><span class="sw" style="background:var(' + COLORS[id] + ')"></span>' + b.name + '<small>' + b.instance + '（' + b.module + '）</small></h3>' +
        DESC.text.map(function (t) { return '<p>' + t + '</p>'; }).join('') + '<p class="io">' + DESC.io + '</p>' +
        '<dl class="stats">' +
        '<dt>分区</dt><dd>X' + R[0] + '–' + R[2] + '、Y' + R[1] + '–' + R[3] + '（' + regTiles + ' 格）</dd>' +
        '<dt>PFU</dt><dd>' + n + ' 个；切片 ' + st.sl + ' / ' + n * 4 + '</dd>' +
        '<dt>LUT</dt><dd>' + st.lut + ' / ' + n * 8 + '（' + Math.round(st.lut / (n * 8) * 100) + '%）' + (st.ccu ? '；其中进位模式 ' + st.ccu : '') + '</dd>' +
        '<dt>多路器</dt><dd>F5 ' + st.f5 + ' · F6 ' + st.f6 + '</dd>' +
        '<dt>触发器</dt><dd>' + st.ff + ' / ' + n * 8 + '（' + Math.round(st.ff / (n * 8) * 100) + '%）' + (st.ff ? '；' + (inst.id.indexOf('rom-') === 0 ? 'clk_rd ' : 'clk_in ') + st.clkIn + ' · 50 MHz ' + st.clk50 + ' · 带使能 ' + st.ce + ' · 带复位 ' + st.lsr : '') + '</dd>' +
        '<dt>每 PFU 的 LUT</dt><dd>' + st.fill.map(function (v, i) { return v ? i + ' 个×' + v : ''; }).filter(Boolean).join(' · ') + '</dd>' +
        (b.placed.ebr ? '<dt>EBR</dt><dd>' + b.placed.ebr + ' 块（DP16KD，不在 PFU 内）</dd>' : '') +
        (b.placed.io ? '<dt>引脚</dt><dd>' + b.placed.io + ' 个</dd>' : '') +
        '</dl>' +
        '<div><div class="maplegend">LUT 输入数分布（个）</div><div class="hist">' + hist + '</div></div>' +
        '<div><div class="maplegend">PFU 分布图（左上为 X' + R[0] + ' Y' + R[1] + '；数字为 LUT 数，细条为触发器数；点格跳到 3D 图）</div>' +
        '<div class="tablewrap"><div class="pmap" style="grid-template-columns:repeat(' + cols + ', 34px)">' + cells + '</div></div></div>';
      partsEl.appendChild(card);
    });
    partsEl.addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-ti]'); if (!btn) return;
      showTab('layout');
      window.__showPfu && window.__showPfu(+btn.dataset.ti, true);
    });

    window.__renderPfu = function (ti) {
      var t = D.pfus[ti], b = D.blocks[t.blocks[0]], el = $('pfu');
      Array.prototype.forEach.call(document.querySelectorAll('.pmap button'), function (x) { x.classList.toggle('on', +x.dataset.ti === ti); });
      var nl = 0, nf = 0, rows = '';
      var cols = t.slices.map(function (s, si) {
        var L = 'ABCD'[si];
        var kk = s.k.map(function (k, i) {
          if (!k) return '<div class="bel">K' + i + ' 空</div>';
          nl++;
          rows += '<tr><td>' + L + '.K' + i + '</td><td class="nm">' + k.n + '</td><td>' + (k.mode === 'CCU2' ? '进位 CCU2' : 'LUT4') + ' · 真值表 ' + k.init + ' · 输入 ' + (k.in || '无') + (k.mux ? ' · 接 ' + k.mux : '') + '</td></tr>';
          return '<div class="bel used' + (k.mode === 'CCU2' ? ' ccu' : '') + '" style="--c:var(' + COLORS[D.blocks[k.b].id] + ')" title="' + k.n + '">K' + i + ' ' + k.init + '</div>';
        }).join('');
        var mx = s.k.map(function (k) { return k && k.mux; }).filter(Boolean);
        var mux = '<div class="bel' + (mx.length ? ' mux' + (mx.indexOf('F6') >= 0 ? ' f6' : '') : '') + '">' + (mx.length ? mx.join('+') : '无多路器') + '</div>';
        var ff = s.ff.map(function (f, i) {
          if (!f) return '<div class="bel">FF' + i + ' 空</div>';
          nf++;
          rows += '<tr><td>' + L + '.FF' + i + '</td><td class="nm">' + f.n + '</td><td>' + f.clk + (f.ce ? ' · 使能' : '') + (f.lsr ? ' · ' + (f.set === 'SET' ? '置位' : '复位') : '') + ' · D 来自 ' + (f.d === 'DI' ? '本片 LUT' : 'M 输入') + '</td></tr>';
          return '<div class="bel used" style="--c:var(' + COLORS[D.blocks[f.b].id] + ')" title="' + f.n + '">FF' + i + ' ' + (f.clk === '50 MHz' ? '50' : f.clk === 'clk_rd' ? 'rd' : 'in') + '</div>';
        }).join('');
        return '<div class="slice"><b>切片 ' + L + '</b>' + kk + mux + ff + '</div>';
      }).join('');
      el.innerHTML = '<h2><span class="sw" style="background:var(' + COLORS[b.id] + ')"></span>PFU X' + t.x + ' Y' + t.y + ' · ' + b.name + '</h2>' +
        '<p class="status">LUT ' + nl + ' / 8 · 触发器 ' + nf + ' / 8 · 只含一个部分</p>' +
        '<div class="slices">' + cols + '</div>' +
        '<div class="tablewrap"><table class="pfutable"><thead><tr><th>位置</th><th>单元</th><th>设置</th></tr></thead><tbody>' + rows + '</tbody></table></div>';
    };

    scene3d(D, byId, showDetail);

    function select(id) { window.__selectBlock && window.__selectBlock(id); }
  }

  function scene3d(D, byId, showDetail) {
    var loading = document.getElementById('loading');
    if (!window.THREE) { loading.textContent = '3D 库未能加载；下方表格与 JSON 不受影响'; return; }
    loading.hidden = true;
    var view = document.getElementById('view'), cv = document.getElementById('cv'), layer = document.getElementById('labels');
    var COLS = D.device.cols, ROWS = D.device.rows, OX = (COLS - 1) / 2, OZ = (ROWS - 1) / 2;
    var X = function (x) { return x - OX; }, Z = function (y) { return y - OZ; };

    var renderer = new THREE.WebGLRenderer({ canvas: cv, antialias: true, preserveDrawingBuffer: true, logarithmicDepthBuffer: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    // 颜色按写定的 sRGB 值直接输出，避免二次伽马把硅片洗成浅色
    renderer.outputEncoding = THREE.LinearEncoding;
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    var scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0a0e13);
    scene.fog = new THREE.Fog(0x0a0e13, 160, 340);
    var camera = new THREE.PerspectiveCamera(36, 1.6, 0.003, 800);

    // 摄影棚环境光：用几块发光面生成反射环境，让金属与硅片有真实的高光
    (function () {
      var env = new THREE.Scene(), pm = new THREE.PMREMGenerator(renderer);
      env.background = new THREE.Color(0x121820);
      var panel = function (w, h, x, y, z, c, ry, rx) {
        var m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: c, side: THREE.DoubleSide }));
        m.position.set(x, y, z); m.rotation.y = ry || 0; m.rotation.x = rx || 0; env.add(m);
      };
      panel(60, 20, 0, 40, 0, 0xffffff, 0, Math.PI / 2);
      panel(30, 30, -50, 15, 10, 0x9fc3ff, Math.PI / 2);
      panel(30, 30, 50, 10, -20, 0xffd7a8, -Math.PI / 2);
      panel(200, 200, 0, -30, 0, 0x1a2027, 0, Math.PI / 2);
      scene.environment = pm.fromScene(env, 0.02).texture;
    })();
    scene.add(new THREE.HemisphereLight(0xcfe0ff, 0x1a1f26, 0.35));
    var key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(-60, 110, 70); key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    Object.assign(key.shadow.camera, { left: -70, right: 70, top: 70, bottom: -70, near: 10, far: 300 });
    scene.add(key);
    var rim = new THREE.DirectionalLight(0x9fc3ff, 0.5); rim.position.set(80, 40, -90); scene.add(rim);

    // 封装：基板、裸片（示意尺寸）
    var PKG = 96, SUB_T = 3, DIE_T = 1.1, TOP = SUB_T + DIE_T;
    var sub = new THREE.Mesh(new THREE.BoxGeometry(PKG, SUB_T, PKG), new THREE.MeshStandardMaterial({ color: 0x1d3b2c, roughness: 0.7, metalness: 0.05, envMapIntensity: 0.3 }));
    sub.position.y = SUB_T / 2; sub.receiveShadow = true; scene.add(sub);
    var gold = new THREE.MeshStandardMaterial({ color: 0xc9a14a, roughness: 0.25, metalness: 1 });
    for (var i = 0; i < 4; i++) {
      var ring = new THREE.Mesh(new THREE.BoxGeometry(i % 2 ? 1 : COLS + 8, 0.06, i % 2 ? ROWS + 8 : 1), gold);
      ring.position.set(i === 1 ? -(COLS / 2 + 4) : i === 3 ? COLS / 2 + 4 : 0, SUB_T + 0.03, i === 0 ? -(ROWS / 2 + 4) : i === 2 ? ROWS / 2 + 4 : 0); scene.add(ring);
    }
    var die = new THREE.Mesh(new THREE.BoxGeometry(COLS + 1.2, DIE_T, ROWS + 1.2), new THREE.MeshStandardMaterial({ color: 0x1b222c, roughness: 0.3, metalness: 0.5, envMapIntensity: 0.4 }));
    die.position.y = SUB_T + DIE_T / 2; die.castShadow = true; die.receiveShadow = true; scene.add(die);

    // 器件网格：Trellis tilegrid 的真实格，按类别着色
    var CAT = D.device.tile_categories;
    var catLook = { plc: [0x2a3546, 0.6, 0.2], ebr: [0x4a3a66, 0.55, 0.2], dsp: [0x47552f, 0.6, 0.2], pll: [0x24606b, 0.55, 0.2], io: [0x7c6838, 0.45, 0.3], clk: [0x24606b, 0.55, 0.2], other: [0x1f2733, 0.7, 0.1] };
    var tileGeo = new THREE.BoxGeometry(0.86, 0.12, 0.86), dummy = new THREE.Object3D(), tileMeshes = {};
    CAT.forEach(function (c, ci) {
      var list = D.device.tiles.filter(function (t) { return t[2] === ci; });
      if (!list.length) return;
      var lk = catLook[c] || catLook.other;
      var mesh = new THREE.InstancedMesh(tileGeo, new THREE.MeshStandardMaterial({ color: lk[0], roughness: Math.max(lk[1], 0.55), metalness: Math.min(lk[2], 0.3), envMapIntensity: 0.25 }), list.length);
      list.forEach(function (t, k) { dummy.position.set(X(t[0]), TOP + 0.06, Z(t[1])); dummy.updateMatrix(); mesh.setMatrixAt(k, dummy.matrix); });
      mesh.receiveShadow = true; scene.add(mesh); tileMeshes[c] = mesh;
    });

    // 真实单元：每格 4 个切片（A—D），每片 2 个组合单元（下层）与 2 个触发器（上层）
    var blockColor = {};
    D.blocks.forEach(function (b) { blockColor[b.id] = new THREE.Color(css(COLORS[b.id])); });
    var SL = [[-0.21, -0.21], [0.21, -0.21], [-0.21, 0.21], [0.21, 0.21]];
    var groups = {};
    D.blocks.forEach(function (b) {
      groups[b.id] = { meshes: [], lines: null, mats: [] };
    });
    var bucket = {};
    D.cells.forEach(function (c) {
      var b = D.blocks[c[5]].id, k = b + ':' + c[4];
      (bucket[k] = bucket[k] || []).push(c);
    });
    var geoIO = new THREE.BoxGeometry(0.7, 0.6, 0.7), geoEBR = new THREE.BoxGeometry(2.6, 0.7, 0.9), geoDCC = new THREE.BoxGeometry(0.6, 0.5, 0.6);

    // ---- PFU 内部：每个用到的 PFU 画出切片 A—D；每片前排是 LUT K0、K1（高度 = 用到的输入数），
    //      LUT 顶上的横条是 F5（PFUMX）或 F6（L6MUX）多路器，后排是触发器 FF0、FF1，进位模式的切片前缘有进位链；空位画成暗色。
    //      格内的摆放是为了看清而排的示意，所在的格、切片与 K0/K1/FF0/FF1 槽位是真实的 ----
    var pfuMeshes = [];
    var SXW = 0.22, LUTW = 0.15, FFW = 0.15;
    var sx = function (t, si) { return X(t.x) - 0.33 + si * SXW; };
    var pb = {};
    function put(key, x, y, z, h, ti) { (pb[key] = pb[key] || []).push([x, y, z, h, ti]); }
    D.pfus.forEach(function (t, ti) {
      var owner = D.blocks[t.blocks[0]].id;
      t.slices.forEach(function (s, si) {
        var x = sx(t, si);
        [0, 1].forEach(function (k) {
          var c = s.k[k], z = Z(t.y) - 0.3 + k * 0.17;
          if (c) {
            var h = 0.08 + c.in.length * 0.075;
            put('lut:' + D.blocks[c.b].id + ':' + c.mode, x, TOP + 0.15 + h / 2, z, h, ti);
            if (c.mux) put('mux:' + D.blocks[c.b].id + ':' + c.mux, x, TOP + 0.15 + h + 0.03, z, 1, ti);
          } else put('elut:' + owner, x, TOP + 0.17, z, 1, ti);
          var f = s.ff[k], fz = Z(t.y) + 0.1 + k * 0.17;
          if (f) put('ff:' + D.blocks[f.b].id + ':' + f.clk, x, TOP + 0.15 + 0.09, fz, 1, ti);
          else put('eff:' + owner, x, TOP + 0.17, fz, 1, ti);
        });
        if ((s.k[0] && s.k[0].mode === 'CCU2') || (s.k[1] && s.k[1].mode === 'CCU2')) put('carry:' + owner, x, TOP + 0.16, Z(t.y) - 0.43, 1, ti);
      });
    });
    var geoLut = new THREE.BoxGeometry(0.17, 1, LUTW), geoFf = new THREE.BoxGeometry(0.17, 0.18, FFW), geoEmpty = new THREE.BoxGeometry(0.17, 0.04, 0.15);
    var geoMux = new THREE.BoxGeometry(0.19, 0.05, 0.05), geoCarry = new THREE.BoxGeometry(SXW + 0.005, 0.05, 0.04);
    Object.keys(pb).forEach(function (key) {
      var parts = key.split(':'), kind = parts[0], bid = parts[1], list = pb[key], geo, mat;
      if (kind === 'lut') {
        geo = geoLut; mat = new THREE.MeshStandardMaterial({ color: blockColor[bid], roughness: 0.4, metalness: 0.15, emissive: blockColor[bid], emissiveIntensity: 0.08, transparent: true, opacity: 1 });
        if (parts[2] === 'CCU2') mat.color.offsetHSL(0, 0, -0.18);
      } else if (kind === 'ff') {
        geo = geoFf; mat = new THREE.MeshStandardMaterial({ color: blockColor[bid], roughness: 0.25, metalness: 0.2, emissive: blockColor[bid], emissiveIntensity: 0.08, transparent: true, opacity: 1 });
        mat.color.offsetHSL(parts[2] !== '50 MHz' ? 0 : 0.03, -0.05, parts[2] !== '50 MHz' ? 0.1 : 0.17);
      } else if (kind === 'elut' || kind === 'eff') {
        geo = geoEmpty; mat = new THREE.MeshStandardMaterial({ color: 0x3a4554, roughness: 0.8, metalness: 0, transparent: true, opacity: 0.7 });
      } else if (kind === 'mux') {
        var f6 = parts[2] === 'F6';
        geo = geoMux; mat = new THREE.MeshStandardMaterial({ color: f6 ? 0xff8a3d : 0xffd24a, emissive: f6 ? 0xff8a3d : 0xffd24a, emissiveIntensity: 0.35, roughness: 0.3, transparent: true, opacity: 1 });
      } else {
        geo = geoCarry; mat = new THREE.MeshStandardMaterial({ color: 0xff6a3d, emissive: 0xff6a3d, emissiveIntensity: 0.5, roughness: 0.3, transparent: true, opacity: 1 });
      }
      var mesh = new THREE.InstancedMesh(geo, mat, list.length);
      list.forEach(function (p, i) {
        dummy.position.set(p[0], p[1], p[2]); dummy.scale.set(1, kind === 'lut' ? p[3] : 1, 1); dummy.updateMatrix(); mesh.setMatrixAt(i, dummy.matrix);
      });
      dummy.scale.set(1, 1, 1);
      mesh.castShadow = kind === 'lut' || kind === 'ff';
      mesh.userData.ti = list.map(function (p) { return p[4]; });
      mesh.userData.block = bid;
      scene.add(mesh); pfuMeshes.push(mesh);
      groups[bid].meshes.push(mesh); groups[bid].mats.push(mat);
    });

    Object.keys(bucket).forEach(function (k) {
      var parts = k.split(':'), bid = parts[0], kind = parts[1], list = bucket[k].filter(function (c) { return c[2] < 0; });
      if (!list.length) return;
      var geo = kind === 'io' ? geoIO : kind === 'ebr' ? geoEBR : geoDCC;
      var m = new THREE.MeshStandardMaterial({ color: blockColor[bid], roughness: kind === 'ff' ? 0.25 : 0.4, metalness: kind === 'io' ? 0.8 : 0.2, emissive: blockColor[bid], emissiveIntensity: 0.08, transparent: true, opacity: 1 });
      if (kind === 'ff') m.color.offsetHSL(0, -0.05, 0.12);
      var mesh = new THREE.InstancedMesh(geo, m, list.length);
      list.forEach(function (c, i) {
        var x = X(c[0]), z = Z(c[1]), y = TOP + 0.12;
        if (c[2] >= 0) { x += SL[c[2]][0] + (c[3] ? 0.09 : -0.09); z += SL[c[2]][1]; y += kind === 'ff' ? 0.42 : 0.15; }
        else if (kind === 'io') { x -= 0.4; y += 0.3; }
        else if (kind === 'ebr') { x += 0.8; y += 0.35; }
        else { y += 0.25; }
        dummy.position.set(x, y, z); dummy.updateMatrix(); mesh.setMatrixAt(i, dummy.matrix);
      });
      mesh.castShadow = true; mesh.userData.block = bid; scene.add(mesh);
      groups[bid].meshes.push(mesh); groups[bid].mats.push(m);
    });

    // 每个 PFU 格的归属：格面淡淡染成所属部分的颜色（每格只属于一个部分）
    var owners = {};
    Object.keys(D.pfu.owner).forEach(function (k) { var b = D.blocks[D.pfu.owner[k]].id; (owners[b] = owners[b] || []).push(k.split(',').map(Number)); });
    var plateGeo = new THREE.BoxGeometry(0.92, 0.02, 0.92);
    Object.keys(owners).forEach(function (bid) {
      var m = new THREE.MeshStandardMaterial({ color: blockColor[bid], roughness: 0.5, metalness: 0.1, transparent: true, opacity: 0.45 });
      var mesh = new THREE.InstancedMesh(plateGeo, m, owners[bid].length);
      owners[bid].forEach(function (t, i) { dummy.position.set(X(t[0]), TOP + 0.13, Z(t[1])); dummy.rotation.set(0, 0, 0); dummy.scale.set(1, 1, 1); dummy.updateMatrix(); mesh.setMatrixAt(i, dummy.matrix); });
      mesh.userData.ti = owners[bid].map(function (t) { var k = -1; D.pfus.forEach(function (p, pi) { if (p.x === t[0] && p.y === t[1]) k = pi; }); return k; });
      mesh.userData.block = bid;
      scene.add(mesh); groups[bid].meshes.push(mesh); groups[bid].mats.push(m); m.userData.plate = true;
    });

    // 金属走线层：每根布线资源按线名还原的真实起止画成一条金属线，按线型分层（层次是示意），pip 处画过孔
    var MT = D.metal, LAYERS = MT.layers;
    var LH = function (l) { return l === 0 ? TOP + 0.52 : TOP + 0.8 + (l - 1) * 0.26; };
    var metalTone = [0x8a8f96, 0xb5703a, 0xbc7840, 0xc48448, 0xca8f52, 0xd09b5e, 0xd5a66b, 0xc2c6cc, 0xccd0d5, 0xe8d98a];
    var metal = [], vianodes = [];
    var stripGeo = new THREE.BoxGeometry(1, 0.05, 0.075), viaGeo = new THREE.CylinderGeometry(0.035, 0.035, 1, 8);
    var off = function (t) { return ((t % 8) - 3.5) * 0.095; };
    var wb = {};
    MT.wires.forEach(function (w) { var k = w[4] + ':' + w[6]; (wb[k] = wb[k] || []).push(w); });
    Object.keys(wb).forEach(function (k) {
      var L = +k.split(':')[0], bi = +k.split(':')[1], list = wb[k], bid = D.blocks[bi].id;
      var mat = new THREE.MeshStandardMaterial({ color: metalTone[L], metalness: 0.75, roughness: 0.3, emissive: metalTone[L], emissiveIntensity: 0.18, envMapIntensity: 0.8, transparent: true, opacity: 1 });
      var mesh = new THREE.InstancedMesh(stripGeo, mat, list.length);
      list.forEach(function (w, i) {
        var dx = w[2] - w[0], dz = w[3] - w[1], horiz = Math.abs(dx) >= Math.abs(dz), o = L === 9 ? 0 : off(w[5]);
        var ax = X(w[0]) + (horiz ? 0 : o), az = Z(w[1]) + (horiz ? o : 0), bx = X(w[2]) + (horiz ? 0 : o), bz = Z(w[3]) + (horiz ? o : 0);
        var len = Math.max(Math.hypot(bx - ax, bz - az), 0.3);
        dummy.position.set((ax + bx) / 2, LH(L), (az + bz) / 2);
        dummy.rotation.set(0, -Math.atan2(bz - az, bx - ax), 0); dummy.scale.set(len + 0.05, L === 9 ? 1.6 : 1, L === 9 ? 1.6 : 1); dummy.updateMatrix();
        mesh.setMatrixAt(i, dummy.matrix);
      });
      mesh.castShadow = true; scene.add(mesh);
      metal.push({ mesh: mesh, mat: mat, layer: L, block: bid });
    });
    var vb = {};
    MT.vias.forEach(function (v) { (vb[v[4]] = vb[v[4]] || []).push(v); });
    Object.keys(vb).forEach(function (bi) {
      var list = vb[bi], bid = D.blocks[bi].id;
      var mat = new THREE.MeshStandardMaterial({ color: 0xa3a8ae, metalness: 0.85, roughness: 0.35, transparent: true, opacity: 1 });
      var mesh = new THREE.InstancedMesh(viaGeo, mat, list.length);
      list.forEach(function (v, i) {
        var y0 = LH(v[2]), y1 = LH(v[3]), o = off(v[5]);
        dummy.position.set(X(v[0]) + o, (y0 + y1) / 2, Z(v[1]) + o); dummy.rotation.set(0, 0, 0); dummy.scale.set(1, Math.max(y1 - y0, 0.05), 1); dummy.updateMatrix();
        mesh.setMatrixAt(i, dummy.matrix);
      });
      scene.add(mesh); vianodes.push({ mesh: mesh, mat: mat, block: bid, layers: list.map(function (v) { return [v[2], v[3]]; }) });
    });
    dummy.rotation.set(0, 0, 0); dummy.scale.set(1, 1, 1);

    var layerOn = LAYERS.map(function () { return true; }), byBlockColor = false, routesOn = true;
    function refreshMetal() {
      var frontOn = document.getElementById('t-front').getAttribute('aria-pressed') === 'true';
      metal.forEach(function (m) {
        m.mesh.visible = routesOn && layerOn[m.layer] && (frontOn || m.block !== 'front');
        m.mat.color.set(byBlockColor ? blockColor[m.block] : new THREE.Color(metalTone[m.layer]));
        m.mat.opacity = !selected || m.block === selected ? 1 : 0.1;
      });
      vianodes.forEach(function (v) {
        v.mesh.visible = routesOn && (frontOn || v.block !== 'front');
        v.mat.opacity = !selected || v.block === selected ? 1 : 0.1;
      });
    }
    var lc = document.getElementById('layers');
    LAYERS.forEach(function (name, L) {
      if (L === 0) return;
      var n = MT.wires.filter(function (w) { return w[4] === L; }).length;
      var row = document.createElement('label'); row.className = 'layer';
      row.innerHTML = '<input type="checkbox" id="layer-' + L + '" checked> <span class="sw" style="background:#' + metalTone[L].toString(16).padStart(6, '0') + '"></span>' + name + '<em>' + n + '</em>';
      row.querySelector('input').addEventListener('change', function (e) { layerOn[L] = e.target.checked; refreshMetal(); draw(); });
      lc.appendChild(row);
    });
    var vn = document.createElement('p'); vn.className = 'status'; vn.style.margin = '0';
    vn.textContent = '过孔 ' + MT.vias.length + ' 个。从低到高按线型分层是示意：Lattice 没有公开每种布线资源在哪一层金属上；每根线的起止格、方向与轨道号是真实的。';
    lc.appendChild(vn);

    // 实际占用范围：rom 逻辑单元的外接框（虚线）
    if (D.optimization) {
      var bx = D.optimization.final.box, y0 = TOP + 0.2;
      var x0 = X(bx[0]) - 0.5, x1 = X(bx[2]) + 0.5, z0 = Z(bx[1]) - 0.5, z1 = Z(bx[3]) + 0.5;
      var fg = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(x0, y0, z0), new THREE.Vector3(x1, y0, z0), new THREE.Vector3(x1, y0, z1), new THREE.Vector3(x0, y0, z1), new THREE.Vector3(x0, y0, z0)]);
      var frame = new THREE.Line(fg, new THREE.LineDashedMaterial({ color: 0xffffff, dashSize: 0.6, gapSize: 0.35, transparent: true, opacity: 0.85 }));
      frame.computeLineDistances(); scene.add(frame);
    }

    // 焊球（CABGA256 的 16 × 16 行列；尺寸与间距是示意）
    var LET = 'ABCDEFGHJKLMNPRT', pitch = PKG / 17;
    var ballGeo = new THREE.SphereGeometry(pitch * 0.28, 20, 14), solder = new THREE.MeshStandardMaterial({ color: 0xb9bec4, roughness: 0.2, metalness: 1 });
    var usedBall = {};
    D.balls.forEach(function (b) { if (b[4]) usedBall[b[0]] = b; });
    var ballPos = {};
    var balls = new THREE.InstancedMesh(ballGeo, solder, 256), bk = 0;
    for (var r = 0; r < 16; r++) for (var cc = 0; cc < 16; cc++) {
      var nm = LET[r] + (cc + 1), bx = (cc - 7.5) * pitch, bz = (r - 7.5) * pitch;
      ballPos[nm] = new THREE.Vector3(bx, -pitch * 0.2, bz);
      dummy.position.set(bx, -pitch * 0.12, bz); dummy.updateMatrix(); balls.setMatrixAt(bk++, dummy.matrix);
    }
    scene.add(balls);
    Object.keys(usedBall).forEach(function (nm) {
      var b = usedBall[nm], blk = { clk: 'clock', ext_clk: 'clock', button: 'front', led: 'front', clk_out: 'out', sdo: 'out', frame: 'out' }[b[4].split('[')[0]] || 'clock';
      var hl = new THREE.Mesh(new THREE.SphereGeometry(pitch * 0.3, 20, 14), new THREE.MeshStandardMaterial({ color: blockColor[blk], emissive: blockColor[blk], emissiveIntensity: 0.6, roughness: 0.3, metalness: 0.4 }));
      hl.position.copy(ballPos[nm]).setY(-pitch * 0.12); scene.add(hl);
    });

    // ---------- 标签：每个部分一个，用引线连到它的重心 ----------
    var order = ['input', 'src', 'front', 'sched', 'fifo', 'out', 'clock'];
    var anchors = [];
    var leadMat = new THREE.LineBasicMaterial({ color: 0x8d9aa8, transparent: true, opacity: 0.6 });
    order.forEach(function (id, k) {
      var b = byId[id]; if (!b || !b.bbox) return;
      var from = new THREE.Vector3(X(b.centroid[0]), TOP + 0.8, Z(b.centroid[1]));
      var to = new THREE.Vector3(X(22), TOP + 4 + k * 0.2, Z(4 + k * 5.6));
      var g = new THREE.BufferGeometry().setFromPoints([from, new THREE.Vector3(to.x - 6, to.y, to.z), to]);
      var ln = new THREE.Line(g, leadMat); scene.add(ln);
      var el = document.createElement('div'); el.className = 'tag'; el.tabIndex = 0; el.style.setProperty('--c', 'var(' + COLORS[id] + ')');
      var s = b.synth, lut = (s.LUT4 || 0) + (s.CCU2C ? ' + CCU2C ' + s.CCU2C : '');
      el.innerHTML = '<b>' + b.name + '</b><span>' + (b.id === 'clock' ? 'DCCA ' + b.placed.dcc + ' · 时钟引脚 ' + b.placed.io : 'LUT4 ' + lut + ' · FF ' + b.placed.ff + (b.placed.ebr ? ' · EBR ' + b.placed.ebr : '') + (b.placed.io ? ' · 引脚 ' + b.placed.io : '')) + '</span>';
      el.addEventListener('click', function () { selectBlock(id); });
      el.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); selectBlock(id); } });
      layer.appendChild(el); anchors.push({ id: id, pos: to, el: el, lead: ln });
    });
    var pinTags = D.balls.filter(function (b) { return b[4]; }).map(function (b) {
      var el = document.createElement('div'); el.className = 'tag pin'; el.style.setProperty('--c', '#9aa6b3');
      el.textContent = b[4] + ' · ' + b[0]; layer.appendChild(el);
      return { pos: ballPos[b[0]].clone().setY(-pitch * 0.9), el: el, bottom: true };
    });
    var ioTags = D.balls.filter(function (b) { return b[4]; }).map(function (b) {
      var el = document.createElement('div'); el.className = 'tag pin'; el.style.setProperty('--c', '#9aa6b3');
      el.textContent = b[4] + '（X' + b[1] + ' Y' + b[2] + '）'; layer.appendChild(el);
      return { pos: new THREE.Vector3(X(b[1]) - 5, TOP + 0.8, Z(b[2]) + (b[3] === 'D' ? 1.2 : -0.2)), el: el, bottom: false };
    });

    // ---------- 交互 ----------
    var selected = null;
    function selectBlock(id) {
      selected = id; showDetail(byId[id]);
      Object.keys(groups).forEach(function (gid) {
        var on = gid === id, gr = groups[gid];
        gr.mats.forEach(function (m) {
          if (m.userData.plate) { m.opacity = on ? 0.6 : 0.15; return; }
          m.opacity = on ? 1 : 0.28; m.emissiveIntensity = on ? 0.45 : 0.04;
        });
      });
      refreshMetal();
      anchors.forEach(function (a) { a.el.classList.toggle('on', a.id === id); });
      Array.prototype.forEach.call(document.getElementById('rows').children, function (tr) { tr.classList.toggle('on', tr.dataset.id === id); });
      draw();
    }
    window.__selectBlock = selectBlock;

    var ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), downAt = null;
    var target = new THREE.Vector3(), cam = {};
    var views = {
      // 已用区域：对准 rom 逻辑的外接框，距离按框的大小定
      used: (function (b) { return { t: [X((b[0] + b[2]) / 2), TOP + 1.5, Z((b[1] + b[3]) / 2)], az: -0.5, el: 0.85, dist: Math.max(b[2] - b[0], b[3] - b[1]) * 2.2 + 12 }; })(D.optimization ? D.optimization.final.box : [0, 0, COLS - 1, ROWS - 1]),
      chip: { t: [0, TOP, 0], az: -0.6, el: 0.9, dist: 150 },
      bottom: { t: [0, 0, 0], az: -0.4, el: -0.75, dist: 150 }
    };
    function go(v) { var p = views[v]; target.set(p.t[0], p.t[1], p.t[2]); cam = { az: p.az, el: p.el, dist: p.dist }; draw(); }
    function placeCamera() {
      camera.position.set(target.x + cam.dist * Math.cos(cam.el) * Math.sin(cam.az), target.y + cam.dist * Math.sin(cam.el), target.z + cam.dist * Math.cos(cam.el) * Math.cos(cam.az));
      camera.lookAt(target);
    }
    var drag = null, pointers = {};
    cv.addEventListener('contextmenu', function (e) { e.preventDefault(); });
    cv.addEventListener('pointerdown', function (e) {
      pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
      drag = { x: e.clientX, y: e.clientY, az: cam.az, el: cam.el, pan: e.button === 2 || e.shiftKey, t: target.clone() };
      downAt = { x: e.clientX, y: e.clientY }; cv.setPointerCapture(e.pointerId);
    });
    cv.addEventListener('pointermove', function (e) {
      var ids = Object.keys(pointers);
      if (ids.length === 2 && pointers[e.pointerId]) {
        var o = pointers[ids[0] == e.pointerId ? ids[1] : ids[0]];
        var d0 = Math.hypot(pointers[e.pointerId].x - o.x, pointers[e.pointerId].y - o.y), d1 = Math.hypot(e.clientX - o.x, e.clientY - o.y);
        if (d0 > 0) cam.dist = Math.min(320, Math.max(2, cam.dist * d0 / d1));
        pointers[e.pointerId] = { x: e.clientX, y: e.clientY }; draw(); return;
      }
      if (pointers[e.pointerId]) pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
      if (!drag) return;
      var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (drag.pan) {
        var s = cam.dist * 0.0016, right = new THREE.Vector3(Math.cos(cam.az), 0, -Math.sin(cam.az)), fwd = new THREE.Vector3(Math.sin(cam.az), 0, Math.cos(cam.az));
        target.copy(drag.t).addScaledVector(right, -dx * s).addScaledVector(fwd, -dy * s);
      } else {
        cam.az = drag.az - dx * 0.007;
        cam.el = Math.min(1.5, Math.max(-1.5, drag.el + dy * 0.006));
      }
      draw();
    });
    function up(e) {
      delete pointers[e.pointerId];
      if (downAt && Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y) < 4) pick(e);
      drag = null; downAt = null;
    }
    cv.addEventListener('pointerup', up);
    cv.addEventListener('pointercancel', function (e) { delete pointers[e.pointerId]; drag = null; });
    cv.addEventListener('wheel', function (e) { e.preventDefault(); cam.dist = Math.min(320, Math.max(2, cam.dist * (1 + e.deltaY * 0.0012))); draw(); }, { passive: false });
    function pick(e) {
      var r = cv.getBoundingClientRect(); ndc.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
      ray.setFromCamera(ndc, camera);
      var meshes = []; Object.keys(groups).forEach(function (g) { meshes = meshes.concat(groups[g].meshes.filter(function (m) { return m.visible; })); });
      var hit = ray.intersectObjects(meshes)[0];
      if (!hit) return;
      var tis = hit.object.userData.ti;
      if (tis && hit.instanceId != null && tis[hit.instanceId] >= 0) showPfu(tis[hit.instanceId], false);
      else selectBlock(hit.object.userData.block);
    }
    document.getElementById('v-used').addEventListener('click', function () { go('used'); });
    document.getElementById('v-chip').addEventListener('click', function () { go('chip'); });
    document.getElementById('v-bottom').addEventListener('click', function () { go('bottom'); });
    function toggle(btn, fn) { btn.addEventListener('click', function () { var on = btn.getAttribute('aria-pressed') !== 'true'; btn.setAttribute('aria-pressed', String(on)); fn(on); draw(); }); }
    toggle(document.getElementById('t-routes'), function (on) { routesOn = on; refreshMetal(); });
    toggle(document.getElementById('t-color'), function (on) { byBlockColor = on; refreshMetal(); });
    toggle(document.getElementById('t-front'), function (on) {
      groups.front.meshes.forEach(function (m) { m.visible = on; }); refreshMetal();
    });

    var tmp = new THREE.Vector3(), camDir = new THREE.Vector3();
    function place(el, p, w, h) {
      tmp.copy(p).project(camera);
      var vis = tmp.z < 1 && tmp.x > -1.05 && tmp.x < 1.05 && tmp.y > -1.05 && tmp.y < 1.05;
      el.style.display = vis ? '' : 'none';
      el.style.left = ((tmp.x + 1) / 2 * w) + 'px'; el.style.top = ((1 - tmp.y) / 2 * h) + 'px';
    }
    function resize() { var w = view.clientWidth, h = view.clientHeight; renderer.setSize(w, h, false); camera.aspect = w / h; camera.fov = w < 560 ? 48 : 36; camera.updateProjectionMatrix(); }
    function draw() {
      placeCamera(); renderer.render(scene, camera);
      var w = view.clientWidth, h = view.clientHeight, below = camera.position.y < 0;
      anchors.forEach(function (a) { if (below) a.el.style.display = 'none'; else place(a.el, a.pos, w, h); a.lead.visible = !below; });
      pinTags.forEach(function (t) { if (!below) t.el.style.display = 'none'; else place(t.el, t.pos, w, h); });
      ioTags.forEach(function (t) { if (below || cam.dist > 90) t.el.style.display = 'none'; else place(t.el, t.pos, w, h); });
    }
    // ---- PFU 详情：点 PFU 内的单元、或下方分布图中的格，显示 4 个切片的全部单元 ----
    var pfuSel = new THREE.Mesh(new THREE.BoxGeometry(0.98, 0.04, 0.98), new THREE.MeshBasicMaterial({ color: 0xffffff, wireframe: true, transparent: true, opacity: 0.7 }));
    pfuSel.visible = false; scene.add(pfuSel);
    function showPfu(ti, focus) {
      var t = D.pfus[ti]; if (!t) return;
      pfuSel.position.set(X(t.x), TOP + 0.16, Z(t.y)); pfuSel.visible = true;
      if (focus) {
        target.set(X(t.x), TOP + 0.3, Z(t.y)); cam.dist = 3.6; cam.el = 0.75; cam.az = -0.45;
        routesOn = false; document.getElementById('t-routes').setAttribute('aria-pressed', 'false');   // 近看 PFU 时先收起金属走线，按钮可再打开
      }
      window.__renderPfu && window.__renderPfu(ti);
      selectBlock(D.blocks[t.blocks[0]].id);
    }
    window.__showPfu = showPfu;

    new ResizeObserver(function () { resize(); draw(); }).observe(view);
    resize(); refreshMetal(); go('used');
  }
})();
