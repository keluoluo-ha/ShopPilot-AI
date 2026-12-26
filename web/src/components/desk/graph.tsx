import {
  CheckCircleFilled,
  ClockCircleOutlined,
  CloseCircleFilled,
  LoadingOutlined,
  CaretRightFilled,
  PauseOutlined,
} from "@ant-design/icons";
import { useEffect, useRef, useState } from "react";
import { team } from "./team";
import type { TraceEvent, WorkflowTrace, FinalReport } from "@/lib/types";

export type Task = {
  task_key: string;
  agent: string;
  description?: string;
  dependencies: string[];
  status: string;
  summary?: string;
};
export const example: Task[] = [
  ["analytics", "退款率从 4% 升至 8%"],
  ["operations", "5 笔退款提到尺寸偏小"],
  ["product", "核实成品高度为 8 厘米"],
  ["finance", "退款额增加 48 万越南盾", "analytics"],
  ["content", "开头用手掌对比成品大小", "operations", "product"],
].map(([agent, summary, ...dependencies]) => ({
  agent,
  task_key: agent,
  summary,
  dependencies,
  status: "completed",
}));
export const states: Record<string, string> = {
  running: "进行中",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
  pending: "待处理",
  skipped: "已跳过",
  partial: "部分完成",
  ready: "就绪",
};
export function buildTasks(log: TraceEvent[], trace?: WorkflowTrace, report?: FinalReport | null) {
  const tasks = new Map<string, Task>();
  function plan(list: unknown) {
    if (!Array.isArray(list)) return;
    tasks.clear();
    for (const t of list)
      tasks.set(t.task_key, { ...t, dependencies: t.dependencies ?? [], status: t.status ?? "pending" });
  }
  plan(trace?.execution_plan?.tasks);
  for (const { event, payload: p } of log) {
    if (event === "plan_created") plan(p.tasks);
    if (event !== "task_started" && event !== "task_finished") continue;
    const key = String(p.task_key);
    const prev = tasks.get(key);
    tasks.set(key, {
      dependencies: [],
      ...prev,
      task_key: key,
      agent: String(p.agent ?? prev?.agent),
      status: event === "task_started" ? "running" : String(p.status ?? "completed"),
      summary: String(p.summary ?? ""),
    });
  }
  for (const item of [...(trace?.agent_runs ?? []), ...(report?.sections ?? [])]) {
    const prev = tasks.get(item.task_key);
    if (tasks.size && !prev && log.some((e) => e.event === "plan_created")) continue;
    tasks.set(item.task_key, {
      dependencies: [],
      ...prev,
      agent: item.agent,
      task_key: item.task_key,
      summary: item.summary || prev?.summary,
      status: "status" in item ? item.status : prev?.status === "failed" ? "failed" : "completed",
    });
  }
  return [...tasks.values()];
}
export function layout(tasks: Task[], status: string) {
  const start: Task = {
    task_key: "@plan",
    agent: "supervisor",
    description: "总控分工",
    dependencies: [],
    status: "completed",
    summary: "拆成 " + tasks.length + " 项子任务",
  };
  const levels: Task[][] = [[start]];
  const seen = new Set<string>();
  let rest = tasks;
  while (rest.length) {
    const ready = rest.filter((t) => t.dependencies.every((k) => seen.has(k)));
    if (!ready.length) {
      levels.push(rest);
      break;
    }
    levels.push(ready);
    ready.forEach((t) => seen.add(t.task_key));
    rest = rest.filter((t) => !seen.has(t.task_key));
  }
  const used = new Set(tasks.flatMap((t) => t.dependencies));
  const end: Task = {
    task_key: "@report",
    agent: "supervisor",
    description: "总控汇总",
    dependencies: tasks.filter((t) => !used.has(t.task_key)).map((t) => t.task_key),
    status:
      status === "running" && tasks.some((t) => ["running", "pending", "ready"].includes(t.status))
        ? "pending"
        : status,
    summary: status === "completed" ? "复核并汇总建议" : undefined,
  };
  levels.push([end]);
  return levels;
}
export const label = (task: Task) =>
  task.task_key.startsWith("@") ? task.description : (team[task.agent]?.name ?? task.agent);

export function Graph({
  tasks,
  status,
  onPick,
}: {
  tasks: Task[];
  status: string;
  onPick: (t: Task) => void;
}) {
  const [step, play] = useState<number | null>(null);
  const [width, resize] = useState(0);
  const board = useRef<HTMLDivElement>(null);
  const columns = layout(tasks, status);
  const n = columns.length;
  useEffect(() => {
    const el = board.current!;
    const observer = new ResizeObserver(([entry]) => resize(entry.contentRect.width));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (step === null) return;
    const timer = setTimeout(() => play(step >= n - 1 ? null : step + 1), 1150);
    return () => clearTimeout(timer);
  }, [step, n]);
  const rows = Math.max(2, ...columns.map((col) => col.length));
  const height = rows * 108 + 62;
  const unit = width / (n * 1.16 - 0.32);
  
  const nodes = columns.flatMap((col, i) => {
    const size = unit * (i === 0 || i === n - 1 ? 1 : 1.16);
    const left = unit * (i === 0 ? 0.13 : i * 1.16 - 0.03);
    
    return col.map((t, j) => ({
      t,
      i,
      left,
      w: size - unit * 0.26,
      y: 40 + rows * 54 + (j - (col.length - 1) / 2) * 108,
    }));
  });
  const count = new Set(nodes.map((p) => p.t.agent)).size;
  return (
    <section className="panel">
      <div className="bar">
        <h2>协作过程</h2>
        <span>{count} 位 Agent 参与</span>
        <small>点击节点查看交接内容</small>
        {status !== "running" && (
          <button className="outline" onClick={() => play(step === null ? 0 : null)}>
            {step === null ? (
              <>
                <CaretRightFilled />
                回放协作
              </>
            ) : (
              <>
                <PauseOutlined />
                结束回放
              </>
            )}
          </button>
        )}
      </div>
      <div className="scrollGraph" tabIndex={0} aria-label="任务依赖图，可横向滚动">
        <div ref={board} className="board" style={{ minWidth: n * 205, height }}>
          <svg width="100%" height="100%" aria-hidden>
            <defs>
              <marker id="arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">
                <path d="M0 0 L6 3 L0 6Z" fill="#729ee0" />
              </marker>
            </defs>
            {nodes.map(
              ({ t, i, left, y }) =>
                i > 0 &&
                (t.dependencies.length ? t.dependencies : ["@plan"]).map((dep) => {
                  const from = nodes.find((p) => p.t.task_key === dep);
                  if (!from) return null;
                  const a = from.left + from.w,
                    b = from.y,
                    m = (a + left) / 2;
                  const via =
                    i - from.i > 1
                      ? "H" + (a + 16) + " V" + (height - 12) + " H" + (left - 16) + " V" + y
                      : "H" + m + " V" + y;
                  return (
                    <path
                      key={dep}
                      d={"M" + a + " " + b + " " + via + " H" + (left - 2)}
                      fill="none"
                      stroke="#729ee0"
                      strokeLinejoin="round"
                      strokeWidth="1.65"
                      markerEnd="url(#arrow)"
                      opacity={step !== null && step < i ? 0.16 : 1}
                    />
                  );
                }),
            )}
          </svg>
          {nodes.map(({ t, i, left, w, y }) => {
            const Icon = (team[t.agent] ?? team.supervisor).icon;
            const State =
              t.status === "completed"
                ? CheckCircleFilled
                : t.status === "running"
                  ? LoadingOutlined
                  : t.status === "failed"
                    ? CloseCircleFilled
                    : ClockCircleOutlined;
            const text = t.summary || t.description || states[t.status];
            return (
              <div key={t.task_key}>
                {columns[i][0] === t && (
                  <b className="phase" style={{ left, width: w }}>
                    {String(i + 1).padStart(2, "0")}{" "}
                    {i === 0
                      ? "拆解任务"
                      : i === n - 1
                        ? "汇总结果"
                        : i > 1
                          ? "接力协作"
                          : columns[i].length > 1
                            ? "并行处理"
                            : "执行任务"}
                  </b>
                )}
                <button
                  title={text}
                  onClick={() => onPick(t)}
                  style={{ left, width: w, top: y, opacity: step !== null && step < i ? 0.22 : 1 }}
                  className={
                    "node " +
                    (t.agent === "supervisor" ? "boss " : "") +
                    t.status +
                    (step === i ? " playing" : "")
                  }
                >
                  <b>
                    <Icon />
                    {label(t)}
                    <State aria-label={states[t.status] ?? t.status} />
                  </b>
                  <span>
                    {t.status === "failed"
                      ? "执行失败 · 查看详情"
                      : t.status === "pending"
                        ? "等待上游任务"
                        : text}
                  </span>
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}

