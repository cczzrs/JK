/**
 * 展示页验收：启动本机 Chrome 打开 web/show/index.html，通过页面控件执行运行脚本（跳过动画、逐单元动画、
 * 发送输入＋单步）与 GPU 对拍，把页面导出的执行记录和页面显示的状态，同 CPU 后端（src/executor.ts）的结果比较。
 *
 *   node tools/show.ts                 运行验收
 *   node tools/show.ts --write-report  同时写入 reports/show-run.json
 *
 * 其他参数：--chrome <路径>（或环境变量 CHROME）、--headed（显示浏览器窗口）、--timeout <秒>。
 */

import { type Bit, type Jkm, type RunScript, Model, isInputEntry, sortPaths } from "../src/model.ts";
import { DOC_MODELS, docBlock, docModels } from "../src/doc.ts";
import { formatRecords } from "../src/record.ts";
import { runScriptCpu } from "../src/executor.ts";
import { CpuExecutor, TxLimit } from "../src/cpu.ts";
import { exitLoopModel } from "../src/testing/fixtures.ts";
import { formatSnapshot } from "../snapshot/snapshot.ts";
import { loadSnapshot, takeSnapshot } from "../snapshot/cpu.ts";
import { globSync } from "node:fs";
import { ASCII_MODEL, DOC, ROOT, SOURCE_FILES, parseArgs, readJson, readText, writeReport } from "./common.ts";
import { serve } from "./server.ts";
import { CHROME_ARGS, chromeOptions, runInChrome } from "./chrome.ts";
import type { CaseResult, ShowCase, ShowJob } from "../web/show/verify.ts";

const REPORT = "reports/show-run.json";

type Kind = ShowCase["kind"];

function qOf(ex: CpuExecutor): Record<string, Bit> {
  return Object.fromEntries(sortPaths(ex.q.keys()).map((p) => [p, ex.q.get(p)!]));
}

function expectation(ex: CpuExecutor): Omit<ShowCase, "name" | "kind" | "script"> {
  const counts: Record<string, number> = {};
  for (const e of ex.log) if (e.kind === "q") counts[e.path] = (counts[e.path] ?? 0) + 1;
  return {
    expected: formatRecords(ex.record()), units: ex.units, outputs: ex.outputs.length, q: qOf(ex), counts,
    observeNodes: ex.m.output.length,
  };
}

/** 用 CPU 后端（与 node tools/reference.ts --script 相同的入口）得到页面应当显示的结果。 */
function showCase(name: string, kind: Kind, example: string, data: Jkm, script: RunScript, extra: Partial<ShowCase> = {}): ShowCase {
  return { name, kind, example, script, ...expectation(runScriptCpu(script, data)), ...extra };
}

/** 按运行脚本的方式执行，记下第 k 个处理单元完成时的 q（下一批输入注入之前）。 */
function qAtUnits(data: Jkm, script: RunScript, ks: readonly number[]): Map<number, Record<string, Bit>> {
  const ex = new CpuExecutor(new Model(data, script.model));
  const out = new Map<number, Record<string, Bit>>();
  if (ks.includes(0)) out.set(0, qOf(ex));
  for (const batch of script.batches) {
    for (const p of batch) ex.inject(p);
    while (ex.step()) if (ks.includes(ex.units)) out.set(ex.units, qOf(ex));
  }
  return out;
}

/** 每个处理单元的步数：执行细节中 take 的个数（投递一条事件或执行一个任务各算一步）。 */
function unitSteps(data: Jkm, script: RunScript): number[] {
  const ex = new CpuExecutor(new Model(data, script.model));
  let takes = 0;
  ex.trace = (e) => {
    if (e.kind === "take") takes++;
  };
  const out: number[] = [];
  for (const batch of script.batches) {
    for (const p of batch) ex.inject(p);
    for (;;) {
      takes = 0;
      if (!ex.step()) break;
      out.push(takes);
    }
  }
  return out;
}

function buildCases(): ShowCase[] {
  const doc = readText(DOC);
  const models = docModels(doc);
  const cases: ShowCase[] = [];
  const ascii = readJson<Jkm>(ASCII_MODEL);
  const asciiScript = docBlock<RunScript>(doc, "run");
  cases.push(showCase("十选一 ASCII：JKRD7 §9.4 运行脚本，GPU 64 个实例对拍", "script", "ASCII_DIGITS", ascii, asciiScript, { gpu: 64 }));
  cases.push(showCase("十选一 ASCII：批执行（§7.5）运行 §9.4 脚本，执行记录与串行相同", "batch", "ASCII_DIGITS", ascii, asciiScript));
  const scripts = new Map<string, RunScript>();
  for (const name of DOC_MODELS) {
    const data = models.get(name);
    if (!data) throw new Error(`JKRD7 中没有 ${name}`);
    const model = new Model(data, name);
    const paths = sortPaths(model.jki.keys());
    const inputs = paths.filter((p) => isInputEntry(model, p));
    // 输出观察取自各模型的 output（§8.1）。
    const script: RunScript = {
      run: `show-${name}`, model: `${name}.jkm.json`,
      batches: [...inputs.map((p) => [p]), ...(inputs.length > 1 ? [inputs] : []), [inputs[0]]],
    };
    scripts.set(name, script);
    cases.push(showCase(`${name}：运行脚本 ${script.batches.length} 批，GPU 2 个实例对拍`, "script", name, data, script, { gpu: 2 }));
  }
  const flow = models.get("M_FLOW")!;
  const flowScript = { ...scripts.get("M_FLOW")!, run: "show-M_FLOW-animate", batches: [scripts.get("M_FLOW")!.batches[0]] };
  cases.push(showCase("M_FLOW：关闭跳过动画，逐单元播放", "animate", "M_FLOW", flow, flowScript));
  for (const name of ["M_TX", "M_SYNC", "M_NEST"]) {
    const data = models.get(name)!;
    const script = { ...scripts.get(name)!, run: `show-${name}-manual` };
    cases.push(showCase(`${name}：逐批发送信号，再逐个单步（本单元的步数）`, "manual", name, data, script, { steps: unitSteps(data, script) }));
  }
  // 时间轴：跳到中间、后退一步、再跳回终点。
  const total = runScriptCpu(asciiScript, ascii).units;
  const k = Math.max(1, Math.floor(total / 2));
  const at = qAtUnits(ascii, asciiScript, [k, k - 1]);
  cases.push(showCase(`十选一 ASCII：时间轴跳到第 ${k} 个处理单元、后退、再跳回`, "timeline", "ASCII_DIGITS", ascii, asciiScript,
    { timeline: { k, qAt: at.get(k)!, qBefore: at.get(k - 1)! } }));
  cases.push(showCase("M_NEST：Canvas 2D 渲染下运行，再恢复 WebGPU", "canvas", "M_NEST", models.get("M_NEST")!, scripts.get("M_NEST")!));
  // 图片转输入：2×4 的黑白图，白取第二个入口、黑取第一个入口。
  const reg = models.get("M_REG")!;
  const regModel = new Model(reg, "M_REG");
  const [zero, one] = sortPaths([...regModel.jki.keys()].filter((p) => isInputEntry(regModel, p)));
  const pixels: Bit[] = [1, 0, 1, 1, 0, 0, 1, 0];
  const imageScript: RunScript = { run: "show-run", model: "M_REG.jkm.json", batches: pixels.map((b) => [b ? one : zero]) };
  cases.push(showCase("M_REG：图片转输入（8 个像素）后运行", "image", "M_REG", reg, imageScript, { image: { pixels, width: 4, height: 2, zero, one } }));
  // 快照窗口（Snapshot.md 第 4 节）：注入一批后在中途捕获（FIFO 未空），恢复后继续到静止。
  {
    const data = models.get("M_TX")!;
    const model = new Model(data, "M_TX");
    const script: RunScript = { run: "show-M_TX-snapshot", model: "M_TX.jkm.json", batches: [["G1.Q10", "G1.Q10"]] };
    const steps = Math.floor(runScriptCpu(script, data).units / 2);
    const ex = new CpuExecutor(model);
    for (const p of script.batches[0]) ex.inject(p);
    for (let i = 0; i < steps; i++) ex.step();
    const snap = takeSnapshot(ex, "S1");
    const { events, tasks } = snap.threads[ex.thread!];
    if (!events.length && !tasks.length) throw new Error("快照窗口案例：捕获点已静止");
    const resumed = new CpuExecutor(model);
    loadSnapshot(resumed, snap);
    resumed.run();
    // GPU 单步：从同一份快照起，CPU 后端每执行一个处理单元后的快照文本
    const stepped = new CpuExecutor(model);
    loadSnapshot(stepped, snap);
    const gpuSteps = [1, 2].map(() => {
      if (!stepped.step()) throw new Error("快照窗口案例：GPU 单步之前已静止");
      return formatSnapshot(takeSnapshot(stepped, "S1"));
    });
    cases.push({ name: `M_TX：快照窗口——第 ${steps} 个处理单元后捕获、载入、恢复并继续，时间轴从快照重放，再交给 GPU 继续执行、GPU 单步两次`, kind: "snapshot", example: "M_TX", script,
      ...expectation(resumed), snapshot: { steps, text: formatSnapshot(snap), events: events.length, tasks: tasks.length, gpuSteps } });
  }
  // 事务超限（§6.4）：环有退出结构但永不退出，执行器停在上限之前。
  const loop = exitLoopModel("always_changed");
  const loopScript: RunScript = { run: "show-txlimit", model: "M_EXIT.jkm.json", batches: [["G1.Q1"]] };
  const stopped = new CpuExecutor(new Model(loop, "M_EXIT"), {});
  stopped.inject("G1.Q1");
  try {
    while (stopped.step()) { /* 运行到出错 */ }
  } catch (error) {
    if (!(error instanceof TxLimit)) throw error;
  }
  cases.push({ name: "M_EXIT：事务超过步数上限时停止", kind: "txlimit", model: loop, script: loopScript, ...expectation(stopped), error: "事务超过步数上限" });
  // 旧格式（queue、没有 output）的模型被拒绝。
  const old = { jkm: "OLD", version: "7.0.0", queues: ["work"], roots: [{ id: "G1", queue: "work", trigger: {}, members: [{ id: "Q1", q: 0, trigger: { any: [] } }] }] };
  cases.push({ name: "旧格式模型：静态检查拒绝，当前模型保留", kind: "invalid", model: old, script: asciiScript, expected: "", units: 0, outputs: 0, q: {}, counts: {}, observeNodes: 0, error: "未通过 JKRD7 静态检查" });
  cases.push(showCase("十选一 ASCII：六种布局与 JKS 详情", "layouts", "ASCII_DIGITS", ascii, asciiScript));
  return cases;
}

async function main(): Promise<number> {
  const args = parseArgs(process.argv.slice(2), { writeReport: "flag", ...CHROME_ARGS });
  const cases = buildCases();
  const job: ShowJob = { mode: "show", cases, timeoutMs: 60000 };
  const served = await serve({ job, onLog: (line) => console.log(line) });
  const result = await runInChrome(`${served.url}/web/show/index.html`, served, chromeOptions(args));
  if (result.fatal) {
    console.error("展示页验收失败：" + String(result.fatal));
    return 1;
  }
  const results = result.cases as CaseResult[];
  const failed = results.filter((c) => !c.passed);
  for (const c of failed) console.error(`失败  ${c.case}\n      ${c.detail}`);
  console.log(`\n${results.length - failed.length}/${results.length} 项通过（渲染：${String(result.render)}）`);
  if (args.writeReport) {
    writeReport(REPORT, failed.length > 0, {
      semantics: "display page (web/show) driven through its own controls: run scripts with and without animation, "
        + "input batches sent between units and stepped one unit at a time (step counts from the executor's trace), "
        + "timeline jump/back/forward by re-execution, the snapshot window (capture mid-run, load, restore, continue, hand over to the GPU backend, GPU single step), Canvas 2D fallback, image-to-input, a transaction stopped at the step limit, "
        + "an old-format model rejected, all layouts, JKS details, GPU backend instances; the page's exported records are compared "
        + "byte for byte with the CPU backend (src/executor.ts), and the displayed units, FIFO sizes, outputs, last history row, "
        + "per-node q in the inspector and q/count labels in the 3D scene with the CPU backend's state; "
        + "the output list window (row count and last row per record mode: every output, slice or real run, and each output group as trigger group), "
        + "the output render window (kara clears, render-all restores the row count; ASCII text for the done group of the ASCII model) "
        + "and which output-node animations the scene keeps (by output format, slice record)",
      scope: "single-thread models from JKRD7 §9.4/§10 and the ASCII attachment; this machine's Chrome and GPU only; "
        + "the snapshot window (capture, load from file, restore, timeline replay from the restored snapshot, GPU continuation and GPU single step from the snapshot) on M_TX only; "
        + "snapshot download and the shared model pool are not checked",
      render: result.render,
      user_agent: result.userAgent,
      cases: results,
    }, [DOC, ASCII_MODEL, "tools/show.ts", "tools/server.ts", "tools/chrome.ts",
      ...globSync(["web/show/**/*.ts", "web/show/**/*.html", "web/show/**/*.css", "web/show/**/*.json"], { cwd: ROOT }), ...SOURCE_FILES]);
  }
  return failed.length ? 1 : 0;
}

process.exitCode = await main();
