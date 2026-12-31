"use client";
import {
  ArrowUpOutlined,
  CalendarOutlined,
  LinkOutlined,
  MessageOutlined,
  PlaySquareOutlined,
  ProductOutlined,
  RightOutlined,
  ShopOutlined,
} from "@ant-design/icons";
import { Drawer, Select, Spin } from "antd";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useWorkflowStore } from "@/lib/workflow-store";
import { saveGrowthState, useGrowthStudio } from "@/lib/growth-store";
import type { TraceEvent, WorkflowTrace } from "@/lib/types";
import { Graph, buildTasks, example, label, states, type Task } from "@/components/desk/graph";
import { contextMark, exampleTitle, Spark, team, titleOf } from "@/components/desk/team";
import { FinanceReport } from "@/components/finance-report";
import { useDeskShop } from "./providers";

const questions = [
  exampleTitle,
  "最近 30 天 GMV 为什么波动？找出需要关注的商品。",
  "分析本月结算、退款成本和现金流风险。",
  "为商品 1 生成短视频脚本，推荐达人和广告创意。",
];
const done = (status: string) => ["completed", "failed", "partial", "cancelled"].includes(status);
export default function Page() {
  const params = useSearchParams();
  const run = params.get("run") || "";
  const fresh = !run && params.has("new");
  return <Desk key={run || String(fresh)} run={run} fresh={fresh} />;
}

function Desk({ run, fresh }: { run: string; fresh: boolean }) {
  const router = useRouter();
  const demo = !run && !fresh;
  const { shop, shops, choose, error: shopError, reload } = useDeskShop();
  const { exchanges, conversationId: latestConversationId, startQuery } = useWorkflowStore();
  const { selectWorkflow, setDraft } = useGrowthStudio();
  const exchange = exchanges.find((e) => e.workflowId === run);
  const [trace, setTrace] = useState<WorkflowTrace>();
  const conversationId = trace?.workflow_id === run && trace?.conversation_id ? trace.conversation_id : latestConversationId;
  const [live, setLive] = useState<TraceEvent[]>([]);
  const [failure, fail] = useState("");
  const [version, retry] = useState(0);
  const [picked, pick] = useState<Task | "all">();
  const [conversation, setConversation] = useState<
    Awaited<ReturnType<typeof api.getConversation>> | null
  >(null);
  const [input, write] = useState("");
  const [pending, submit] = useState(false);
  const [sendError, setError] = useState("");
  const [target, select] = useState<number>();
  const localLive = !!exchange?.streaming;
  useEffect(() => {
    if (!run || localLive) return;
    const ctrl = new AbortController();
    async function read() {
      const first = await api.getTrace(encodeURIComponent(run));
      if (ctrl.signal.aborted) return;
      setTrace(first);
      if (done(first.status)) return;
      await api.streamEvents(
        encodeURIComponent(run),
        (event) => setLive((list) => [...list, event]),
        ctrl.signal,
      );
      const last = await api.getTrace(encodeURIComponent(run));
      if (!ctrl.signal.aborted) setTrace(last);
    }
    read().catch(() => {
      if (!ctrl.signal.aborted) fail("任务记录加载失败，请检查服务连接。");
    });
    return () => ctrl.abort();
  }, [localLive, run, version]);
  useEffect(() => {
    if (!conversationId || demo) return;
    const ctrl = new AbortController();
    api
      .getConversation(conversationId)
      .then((data) => {
        if (!ctrl.signal.aborted) setConversation(data);
      })
      .catch(() => undefined);
    return () => ctrl.abort();
  }, [conversationId, demo, version]);
  const turns = useMemo(
    () =>
      conversation?.turns.filter(
        (t) => t.workflow_id !== run && t.final_report?.sections?.length,
      ) ?? [],
    [conversation, run],
  );
  const report = trace?.final_report ?? exchange?.report;
  const query = trace?.user_query ?? exchange?.question ?? (demo ? exampleTitle : "");
  const status = demo ? "completed" : (trace?.status ?? exchange?.status ?? "running");
  const log = trace
    ? [...new Map([...trace.timeline, ...live].map((e) => [e.sequence, e])).values()]
    : (exchange?.log ?? []);
  const tasks = demo ? example : buildTasks(log, trace, report);
  const sections = report?.sections ?? [];
  const current =
    picked && picked !== "all" ? (tasks.find((t) => t.task_key === picked.task_key) ?? picked) : null;
  const key = current?.task_key;
  const all = !current || key === "@report";
  const store = shops.find((s) => s.id === (target ?? exchange?.shopId ?? (fresh ? shop?.id : undefined)));
  const period = (trace?.intent.time_range ??
    log.find((e) => e.event === "intent_parsed")?.payload.time_range) as
    | { start?: string; end?: string }
    | undefined;
  const reason =
    log.filter((e) => e.event === "plan_created").at(-1)?.payload.reasoning ??
    trace?.execution_plan.reasoning;
  async function ask() {
    if (!input.trim() || pending) return;
    if (!store) {
      setError("请先选择本次分析的店铺。");
      return;
    }
    const context = fresh
      ? ""
      : contextMark +
        (demo ? "示例场景，仅参考问题，不沿用示例金额与结论。" : "") +
        [
          ...turns.map((t) => `Q: ${titleOf(t.query)}`),
          titleOf(query) + (sections.length ? "\n" + sections.map((s) => s.summary).join("\n") : ""),
        ].join("\n") +
        "\n当前追问：";
    submit(true);
    setError("");
    const result = await startQuery(
      (input.trim() + context).slice(0, 4000),
      store.id,
      store.currency,
      store.market,
      fresh || demo ? undefined : conversationId ?? undefined,
    );
    if (result.id) router.push("/?run=" + encodeURIComponent(result.id));
    else {
      setError(result.error || "任务创建失败");
      submit(false);
    }
  }
  const selector = (
    <div className="chooser">
      <ShopOutlined />
      {shopError ? (
        <button onClick={reload}>{shopError} · 重新连接</button>
      ) : (
        <Select
          aria-label="本次分析店铺"
          variant="borderless"
          placeholder={shops.length ? "选择分析店铺" : "读取店铺中…"}
          loading={!shops.length}
          value={store?.id}
          options={shops.map((s) => ({
            label: s.name + " · " + s.currency + (s.data_source === "demo" ? " · 演示" : ""),
            value: s.id,
          }))}
          onChange={(id) => {
            select(id);
            choose(id);
            setError("");
          }}
        />
      )}
    </div>
  );
  const form = (
    <div className="askArea">
      {!fresh && (input || sendError) && selector}
      {sendError && <p role="alert">{sendError}</p>}
      <form
        className="ask"
        onSubmit={(e) => {
          e.preventDefault();
          void ask();
        }}
      >
        <MessageOutlined />
        <span>{fresh ? "新建任务" : "继续追问"}</span>
        <input
          aria-label="输入经营问题"
          maxLength={fresh ? 4000 : 3000}
          placeholder={
            fresh ? "描述你想解决的经营问题…" : demo ? "怎么验证改版后有没有改善？" : "基于这次分析继续提问…"
          }
          value={input}
          onChange={(e) => write(e.target.value)}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing && e.key === "Enter") e.preventDefault();
          }}
        />
        <button aria-label="发送" disabled={pending || !input.trim()}>
          {pending ? <Spin size="small" /> : <ArrowUpOutlined />}
        </button>
      </form>
    </div>
  );
  if (fresh)
    return (
      <main className="welcome">
        <Spark />
        <h1>今天想让团队一起解决什么问题？</h1>
        {selector}
        {form}
        <h3>试试这些任务</h3>
        {questions.map((q) => (
          <button key={q} onClick={() => write(q)}>
            {q}
            <RightOutlined />
          </button>
        ))}
        <Link href="/content">
          <PlaySquareOutlined /> 视频制作
        </Link>
      </main>
    );
  return (
    <main className="desk">
      <h1>{titleOf(query) || (failure ? "无法打开任务" : "正在读取任务…")}</h1>
      <div className="meta">
        {demo ? (
          <>
            <ProductOutlined />
            微颗粒积木套装
            <i />
            <CalendarOutlined />近 7 天对比前 7 天
          </>
        ) : (
          <>
            {exchange?.shopId && (
              <>
                <ShopOutlined />
                {shops.find((s) => s.id === exchange.shopId)?.name ?? "店铺 " + exchange.shopId}
                <i />
              </>
            )}
            {period?.start && (
              <>
                <CalendarOutlined />
                {period.start} 至 {period.end}
                <i />
              </>
            )}
            <span role="status">{states[status] ?? status}</span>
            {trace?.replan_count ? <span>重新规划 {trace.replan_count} 次</span> : null}
          </>
        )}
      </div>
      {(failure || (!trace && exchange?.error)) && (
        <p role="alert">
          {failure || exchange?.error}{" "}
          <button
            onClick={() => {
              fail("");
              setLive([]);
              retry((v) => v + 1);
            }}
          >
            重试
          </button>
        </p>
      )}
      {tasks.length > 0 ? (
        <Graph tasks={tasks} status={status} onPick={pick} />
      ) : (
        !failure && (
          <div className="panel wait">
            {done(status) ? (
              "未获取到任务计划"
            ) : (
              <>
                <Spin /> 总控正在拆解问题…
              </>
            )}
          </div>
        )
      )}
      <section className="panel answer">
        <div className="bar">
          <Spark />
          <h2>综合答复</h2>
          <button onClick={() => pick("all")}>
            <LinkOutlined /> 查看依据 <RightOutlined />
          </button>
        </div>
        {demo ? (
          <>
            <strong>退款额比上周多了 48 万越南盾，建议先核对视频里的尺寸展示。</strong>
            <p>8 笔退款中有 5 笔提到尺寸偏小。现有反馈只能提示可能的原因，还需要对照原视频核实。</p>
            <div className="quote">
              <b>视频开场</b>“这座积木小屋拼好只有 8 厘米高。放在手心里，给你看看它有多大。”
            </div>
          </>
        ) : (
          <>
            {!sections.length && (
              <p>
                {failure
                  ? "暂时无法读取答复。"
                  : done(status)
                    ? "本次任务未返回答复，请查看依据或重新提问。"
                    : "各项分析结束后，答复会显示在这里。"}
              </p>
            )}
            {report?.status === "partial" && <p role="alert">部分任务未通过评估，请核对依据。</p>}
            {sections.map((s, i) => (
              <div className="result" key={s.task_key}>
                <b>{team[s.agent]?.name ?? s.agent}</b>
                <div>
                  {i === 0 ? <strong>{s.summary}</strong> : s.summary}
                  {s.recommendations.map((r, j) => (
                    <p key={j}>
                      {r.action} · {r.rationale}
                    </p>
                  ))}
                </div>
              </div>
            ))}
            {sections.some((s) => s.agent === "content") && (
              <a
                href="/content"
                onClick={async (e) => {
                  e.preventDefault();
                  if (store) setDraft({ shopId: store.id, currency: store.currency, market: store.market });
                  saveGrowthState({ workflowId: run });
                  await selectWorkflow(run);
                  router.push("/content");
                }}
              >
                使用本次脚本制作视频 →
              </a>
            )}
          </>
        )}
      </section>
      {turns.length > 0 && (
        <details className="panel answer">
          <summary>同会话历史 · {turns.length} 轮</summary>
          {turns.map((t) => (
            <p key={t.workflow_id}>
              <Link href={"/?run=" + encodeURIComponent(t.workflow_id)}>{titleOf(t.query)}</Link>
            </p>
          ))}
        </details>
      )}
      {form}
      <Drawer
        open={!!picked}
        onClose={() => pick(undefined)}
        title={current ? label(current) + " · " + states[current.status] : "答复依据"}
        size="large"
      >
        <div className="proof">
          {demo && <p>示例数据 · 仅用于演示协作过程</p>}
          {current && (
            <>
              <h3>接收自</h3>
              {key === "@plan"
                ? titleOf(query)
                : current.dependencies.length
                  ? tasks
                      .filter((t) => current.dependencies.includes(t.task_key))
                      .map((t) => (
                        <p key={t.task_key}>
                          {label(t)} · {t.summary || states[t.status]}
                        </p>
                      ))
                  : "总控分工"}
              <h3>任务与结果</h3>
              {current.description}
              <p>{current.summary}</p>
              {key !== "@report" && (
                <>
                  <h3>交给</h3>
                  {tasks
                    .filter((t) =>
                      key === "@plan" ? !t.dependencies.length : t.dependencies.includes(current.task_key),
                    )
                    .map(label)
                    .join("、") || "总控汇总"}
                </>
              )}
            </>
          )}
          {(all || key === "@plan") && !!reason && <p>{String(reason)}</p>}
          {demo &&
            all &&
            example.map((t) => (
              <p key={t.task_key}>
                {label(t)} · {t.summary}
              </p>
            ))}
          {sections
            .filter((s) => all || s.task_key === key)
            .map((s) => (
              <article key={s.task_key}>
                <h3>
                  {team[s.agent]?.name ?? s.agent} · {s.confidence}
                </h3>
                {s.agent === "finance" && s.read_only ? (
                  <FinanceReport section={s} />
                ) : (
                  <>
                    {s.summary}
                    {s.findings.map((f, i) => (
                      <p key={i}>
                        {f.claim}
                        <br />
                        {f.evidence_refs.join(" · ")}
                      </p>
                    ))}
                    {Object.entries(s.metrics).map(([k, v]) => (
                      <p key={k}>
                        {k} · {String(v)}
                      </p>
                    ))}
                  </>
                )}
              </article>
            ))}
          {trace?.agent_runs
            .filter((a) => all || a.task_key === key)
            .map((a, i) => (
              <p key={i}>
                {a.agent} · {a.model} · {a.latency_ms} ms · {a.input_tokens + a.output_tokens} tokens{" "}
                {a.error}
              </p>
            ))}
          {trace?.tool_calls
            .filter((c) => all || c.task_key === key)
            .map((c, i) => (
              <details key={i}>
                <summary>
                  {c.tool} · {c.status}
                </summary>
                {c.error}
                <pre>{JSON.stringify(c.arguments, null, 2)}</pre>
                {c.evidence_refs?.join(" · ")}
              </details>
            ))}
          {all &&
            trace?.evaluations.map((e) => (
              <p key={e.attempt}>
                评估 {e.attempt} · 数据准确度 {e.data_accuracy} · 证据评分 {e.evidence_score}
                <br />
                {e.issues.join(" · ")} {e.feedback}
              </p>
            ))}
          {!demo && (
            <>
              <p>任务 ID · {run}</p>
              <details>
                <summary>运行记录 · {log.length}</summary>
                <pre>{JSON.stringify(log, null, 2)}</pre>
              </details>
            </>
          )}
        </div>
      </Drawer>
    </main>
  );
}
