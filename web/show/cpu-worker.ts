/**
 * 在 Worker 中用 CPU 后端运行运行脚本，作为 GPU 对拍的参考，不阻塞页面。
 * 带起始快照时先载入并运行到静止（snapshot/Snapshot.md 第 2 节），并交回结束时的快照文本；
 * 再给出 units 时载入后只执行这么多个处理单元（GPU 单步的参考）。
 */

import type { RunScript } from "../../src/model.ts";
import { runScriptCpu } from "../../src/executor.ts";
import type { CpuExecutor } from "../../src/cpu.ts";
import { formatRecords } from "../../src/record.ts";
import { type Snapshot, formatSnapshot } from "../../snapshot/snapshot.ts";
import { loadSnapshot, resumeSnapshot, takeSnapshot } from "../../snapshot/cpu.ts";

const scope = self as unknown as {
  onmessage: ((event: MessageEvent<{ id: number; script: RunScript; model: unknown; start?: Snapshot; units?: number }>) => void) | null;
  postMessage(message: unknown): void;
};

scope.onmessage = ({ data }) => {
  try {
    const started = performance.now();
    const { start, units } = data;
    const before = units === undefined
      ? (ex: CpuExecutor) => resumeSnapshot(ex, start!)
      : (ex: CpuExecutor) => {
        loadSnapshot(ex, start!);
        for (let k = 0; k < units && ex.step(); k++);
      };
    const ex = runScriptCpu(data.script, data.model, start && { before });
    const ms = performance.now() - started;
    scope.postMessage({ id: data.id, records: formatRecords(ex.record()), ms, snapshot: start && formatSnapshot(takeSnapshot(ex)) });
  } catch (error) {
    scope.postMessage({ id: data.id, error: error instanceof Error ? error.message : String(error) });
  }
};
