"use client";

import Link from "next/link";
import {
  CheckCircleOutlined,
  FileTextOutlined,
  PictureOutlined,
  PlayCircleOutlined,
  SettingOutlined,
  SoundOutlined,
  VideoCameraOutlined,
} from "@ant-design/icons";
import { Alert, Button, Card, Collapse, Descriptions, Empty, Input, List, Select, Space, Spin, Steps, Table, Tag, Timeline, Typography } from "antd";
import { useEffect, useMemo, useRef, useState } from "react";

import { api } from "@/lib/api";
import {
  extractAngles,
  extractBeats,
  extractScript,
  extractStoryboard,
} from "@/lib/growth";
import { saveGrowthState, useGrowthStudio } from "@/lib/growth-store";
import type { ContentJob, ContentJobEvent } from "@/lib/types";
import { useWorkflowStore } from "@/lib/workflow-store";

const AGENT_LABELS: Record<string, string> = {
  content: "Content Agent",
  influencer: "Influencer Agent",
  ads: "Ads Agent",
  analytics: "Analytics Agent",
  product: "Product Agent",
  research: "Research Agent",
  operations: "Operations Agent",
};

type Lane = "text" | "image" | "video" | "audio" | "params";

const LANES: { id: Lane; label: string; count: string; icon: typeof FileTextOutlined }[] = [
  { id: "text", label: "文本脚本", count: "1", icon: FileTextOutlined },
  { id: "image", label: "参考图片", count: "0/9", icon: PictureOutlined },
  { id: "video", label: "参考视频", count: "0/3", icon: VideoCameraOutlined },
  { id: "audio", label: "参考音频", count: "0/3", icon: SoundOutlined },
  { id: "params", label: "商品参数", count: "1", icon: SettingOutlined },
];

function statusTag(status: string) {
  const color = status === "completed" ? "green" : status === "running" ? "processing" : status === "failed" ? "red" : "default";
  return <Tag color={color}>{status}</Tag>;
}

export default function GrowthStudioPage() {
  const { draft, setDraft, workflowId, jobId, setJobId, selectWorkflow, clearWorkflow, trace, report, streaming, refresh } = useGrowthStudio();
  const { startQuery, busy } = useWorkflowStore();
  const [provider, setProvider] = useState<{ provider: string; max_duration: number } | null>(null);
  const [job, setJob] = useState<ContentJob | null>(null);
  const [jobEvents, setJobEvents] = useState<ContentJobEvent[]>([]);
  const [jobs, setJobs] = useState<ContentJob[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loadingJob, setLoadingJob] = useState(false);
  const [lane, setLane] = useState<Lane>("text");
  const [prompt, setPrompt] = useState("");
  const [showArtifacts, setShowArtifacts] = useState(true);
  const streamRef = useRef<AbortController | null>(null);

  const sections = useMemo(() => report?.sections ?? [], [report]);
  const beats = useMemo(() => extractBeats(sections, trace), [sections, trace]);
  const script = useMemo(() => extractScript(sections, trace), [sections, trace]);
  const storyboard = useMemo(() => extractStoryboard(trace), [trace]);
  const influencerAngles = useMemo(() => extractAngles(sections, "influencer"), [sections]);
  const adAngles = useMemo(() => extractAngles(sections, "ads"), [sections]);
  const tasks = trace?.agent_runs ?? [];
  const dagTasks = (trace?.execution_plan?.tasks ?? []) as { task_key: string; agent: string; dependencies: string[] }[];

  useEffect(() => {
    void api.contentProvider().then(setProvider).catch(() => setError("无法获取视频服务配置"));
    void api
      .listContentJobs()
      .then((list) => {
        setJobs(list);
        if (!jobId && list.length > 0) {
          const mostRecent = list[0];
          setJob(mostRecent);
          saveGrowthState({ jobId: mostRecent.job_id });
          setJobId(mostRecent.job_id);
        }
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (script && !prompt) setPrompt(script);
  }, [script, prompt]);

  useEffect(() => {
    if (!jobId) return;
    streamRef.current?.abort();
    const controller = new AbortController();
    streamRef.current = controller;
    void api
      .streamContentEvents(
        jobId,
        (event) => setJobEvents((prev) => [...prev, event]),
        controller.signal,
      )
      .then(async () => {
        const final = await api.getContentJob(jobId);
        setJob(final);
        setJobs((prev) => prev.map((item) => (item.job_id === final.job_id ? final : item)));
      })
      .catch((e: unknown) => {
        if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "视频事件流中断");
      });
    return () => controller.abort();
  }, [jobId]);

  function generate() {
    if (busy) return;
    setError(null);
    const query = `请为商品 ${draft.productId} 生成 ${draft.duration} 秒带货短视频方案，重点：${draft.goal}。请拆解爆款视频结构、生成脚本和分镜，并给出达人合作角度和广告素材建议。`;
    void startQuery(query, draft.shopId, draft.currency, draft.market).then(({ id, error }) => {
      if (id) void selectWorkflow(id);
      else setError(error ?? "启动失败");
    });
  }

  async function renderVideo() {
    if (!provider || !script.trim()) return;
    if (provider.provider === "seedance" && !window.confirm("将脚本发送至火山方舟生成视频，可能产生费用。确认提交？")) return;
    setLoadingJob(true);
    setError(null);
    try {
      const scenes = extractStoryboard(trace);
      const created = await api.createContentJob({
        expected_provider: provider.provider,
        script,
        storyboard: scenes.length > 0
          ? scenes
          : beats.length > 0
            ? beats.map((beat, i) => ({ scene: i + 1, beat, visual: beat, caption: beat }))
            : [],
        duration_seconds: Math.min(draft.duration, provider.max_duration),
        product_id: draft.productId,
        market: draft.market,
        currency: draft.currency,
      });
      setJob(created);
      setJobEvents([]);
      setJobs((prev) => [created, ...prev]);
      saveGrowthState({ jobId: created.job_id });
      setJobId(created.job_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "创建视频任务失败");
    } finally {
      setLoadingJob(false);
    }
  }

  const failed = job?.status === "failed" || job?.status === "cancelled";
  const currentStep = failed ? 1 : Math.max(0, ["queued", "rendering", "completed"].indexOf(job?.status ?? "queued"));

  return (
    <div className="studioPage">
      <div className="studioHero">
        <div className="studioEyebrow">SELLEROS · CREATIVE STUDIO</div>
        <h1>开始与一位视频导演合作</h1>
        <p>把商品脚本、参考图片与视频交给 Agent，一起完成分镜创意与 Seedance 成片</p>
      </div>

      {error && <Alert type="warning" showIcon message={error} className="studioAlert" />}

      <section className="studioComposer">
        <div className="studioComposerBar">
          <span className="studioChip studioChipPrimary">文字转视频</span>
          <span className="studioChip">图片</span>
          <span className="studioChip">视频</span>
          <span className="studioBarRight">
            <span className="studioProviderTag">{provider?.provider ?? "检测视频服务"}</span>
            <span className="studioStatus"><i />本地持久化</span>
          </span>
        </div>

        <div className="studioComposerGrid">
          <div className="studioLanes">
            {LANES.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`studioLane${lane === item.id ? " active" : ""}`}
                  onClick={() => setLane(item.id)}
                >
                  <span className="studioLaneMain">
                    <span className="studioLaneIcon"><Icon /></span>
                    <span>{item.label}</span>
                  </span>
                  <span className="studioLaneCount">{item.count}</span>
                </button>
              );
            })}
            <div className="studioLaneDivider" />
            <div className="studioLaneNote">
              {workflowId ? `当前工作流 · ${workflowId}` : "尚未关联内容工作流"}
              <br />
              {script ? "内容脚本已带入创作台" : "生成内容方案后自动带入脚本"}
            </div>
          </div>

          <div className="studioEditor">
            <Input.TextArea
              className="studioPrompt"
              rows={5}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="描述视频场景、镜头运动和动态动作……"
            />

            {lane === "text" && (
              <div className="studioLaneDetail">
                <Typography.Text type="secondary">
                  脚本来自 Content Agent 的最新工作流，也可在此直接修改后生成视频。
                </Typography.Text>
              </div>
            )}

            {lane === "image" && (
              <div className="studioLaneDetail">
                <Typography.Text type="secondary">
                  参考图片 0–9 张 · 公网 URL、asset:// 或本地转 Base64，单张 &lt; 30MB
                </Typography.Text>
                <Input placeholder="https://.../product-front.png" />
                <Input placeholder="data:image/png;base64,..." />
              </div>
            )}

            {lane === "video" && (
              <div className="studioLaneDetail">
                <Typography.Text type="secondary">
                  参考视频 0–3 个 · 公网 URL 或 asset://，mp4/mov，单段 2–15 秒
                </Typography.Text>
                <Input placeholder="https://.../camera-motion.mp4" />
              </div>
            )}

            {lane === "audio" && (
              <div className="studioLaneDetail">
                <Typography.Text type="secondary">
                  参考音频 0–3 段 · wav/mp3，不可单独传入，需搭配图片或视频
                </Typography.Text>
                <Input placeholder="https://.../background-beat.mp3" />
              </div>
            )}

            {lane === "params" && (
              <div className="studioLaneDetail studioParams">
                <Space wrap size={8}>
                  <Input
                    value={draft.productId.toString()}
                    onChange={(e) => setDraft({ productId: Number(e.target.value) || 1 })}
                    addonBefore="商品 ID"
                    style={{ width: 180 }}
                  />
                  <Select
                    value={draft.duration}
                    onChange={(duration) => setDraft({ duration })}
                    options={[15, 30, 60].map((v) => ({ value: v, label: `${v} 秒` }))}
                    style={{ width: 110 }}
                  />
                </Space>
                <Input.TextArea
                  rows={2}
                  value={draft.goal}
                  onChange={(e) => setDraft({ goal: e.target.value })}
                  placeholder="例如：突出高性价比和夏季使用场景"
                />
                <Button type="primary" loading={busy} disabled={!draft.goal.trim()} onClick={generate}>
                  生成内容方案
                </Button>
              </div>
            )}

            <div className="studioEditorFoot">
              <span className="studioChip studioChipSoft">参考素材</span>
              <span className="studioEditorCount">{prompt.length} / 20000</span>
            </div>
          </div>
        </div>

        <div className="studioComposerFoot">
          <div className="studioFootStatus">
            <span className="studioDot" />
            <span>当前模型 · 参考图 0–9 · 参考视频 0–3</span>
          </div>
          <div className="studioFootControls">
            <Select
              value={Math.min(draft.duration, provider?.max_duration ?? 15)}
              onChange={(duration) => setDraft({ duration })}
              options={Array.from(new Set([5, 10, 15, 30, provider?.max_duration ?? 15]))
                .filter((v) => v <= (provider?.max_duration ?? 15))
                .sort((a, b) => a - b)
                .map((v) => ({ value: v, label: `持续时间 ${v} 秒` }))}
              style={{ width: 150 }}
            />
            <Select defaultValue="9:16" options={[{ value: "9:16", label: "宽高比 9:16（竖屏）" }, { value: "16:9", label: "宽高比 16:9（宽屏）" }]} style={{ width: 170 }} />
            <Select defaultValue="720p" options={[{ value: "480p", label: "分辨率 480p" }, { value: "720p", label: "分辨率 720p" }]} style={{ width: 130 }} />
            <Button
              type="primary"
              className="studioGenerateBtn"
              loading={loadingJob}
              disabled={!script.trim() || !provider}
              onClick={() => void renderVideo()}
            >
              <PlayCircleOutlined /> 生成视频
            </Button>
          </div>
          <div className="studioFootHint">
            <span>· 输出保存到 workplace 本地目录</span>
            <span>· 参考素材以 role 传入 content</span>
            {workflowId && (
              <Typography.Text code copyable className="studioWorkflowId">{workflowId}</Typography.Text>
            )}
          </div>
        </div>
      </section>

      <div className="studioSectionHead">
        <strong>工作流与视频产物</strong>
        <span>刷新或退出后仍可恢复</span>
        <Button type="link" size="small" onClick={() => setShowArtifacts(!showArtifacts)}>
          {showArtifacts ? "收起最近任务" : "查看最近视频任务"}
        </Button>
      </div>

      {showArtifacts && (
        <div className="studioArtifacts">
          <Card title="内容工作流" size="small" extra={streaming ? <Spin size="small" /> : workflowId ? <CheckCircleOutlined /> : undefined}>
            {workflowId ? (
              <>
                <Descriptions size="small" column={1} style={{ marginBottom: 12 }}>
                  <Descriptions.Item label="Workflow">{workflowId}</Descriptions.Item>
                  <Descriptions.Item label="报告状态">{report?.status ?? "运行中"}</Descriptions.Item>
                </Descriptions>
                <Steps size="small" current={report ? 4 : tasks.length > 0 ? 2 : 1} items={[{ title: "规划" }, { title: "执行" }, { title: "评估" }, { title: "报告" }]} />
                <Space style={{ marginTop: 12 }}>
                  <Link href={"/?run=" + encodeURIComponent(workflowId)}>查看协作</Link>
                  <Button size="small" onClick={() => void refresh()}>刷新</Button>
                  <Button size="small" onClick={clearWorkflow}>清除</Button>
                </Space>
              </>
            ) : <Empty description="提交目标后展示 Agent 协同状态" />}
          </Card>

          <Card title="本地视频路径" size="small" extra={job ? statusTag(job.status) : undefined}>
            {job ? (
              <>
                <Steps size="small" status={failed ? "error" : undefined} current={currentStep} items={[{ title: "queued" }, { title: "rendering" }, { title: "completed" }]} />
                <div className="studioArtifactPath">
                  {job.artifact_url?.startsWith("https://")
                    ? <a href={job.artifact_url} target="_blank" rel="noreferrer">打开视频并下载（24 小时内）</a>
                    : job.artifact_url?.endsWith(".mp4")
                      ? <Typography.Text code copyable>{job.artifact_url}</Typography.Text>
                      : <Typography.Text type={failed ? "danger" : undefined}>{job.artifact_url ?? job.detail}</Typography.Text>}
                  {job.provider_task_id && <Typography.Text copyable> {job.provider_task_id}</Typography.Text>}
                </div>
                <Timeline items={jobEvents.map((event, i) => ({ key: `${event.sequence}-${i}`, color: event.status === "completed" ? "green" : failed ? "red" : "blue", children: <Space><Tag>{event.event_type}</Tag>{event.message}</Space> }))} />
              </>
            ) : <Empty description="生成脚本后可渲染视频" />}
          </Card>
        </div>
      )}

      <Collapse
        className="studioDetail"
        items={[
          {
            key: "tasks",
            label: "Agent 协同明细",
            children: tasks.length === 0 ? <Empty description="暂无任务" /> : (
              <List
                size="small"
                dataSource={tasks}
                renderItem={(task) => (
                  <List.Item>
                    <Space wrap>
                      {statusTag(task.status)}
                      <Tag color="blue">{AGENT_LABELS[task.agent] ?? task.agent}</Tag>
                      <Typography.Text code>{task.task_key}</Typography.Text>
                      <Typography.Text type="secondary">{task.summary}</Typography.Text>
                    </Space>
                  </List.Item>
                )}
              />
            ),
          },
          {
            key: "dag",
            label: "任务 DAG 与爆款结构",
            children: (
              <div className="studioTwoCols">
                <div>
                  <strong>任务 DAG</strong>
                  {dagTasks.length === 0 ? <Empty description="暂无计划" /> : (
                    <Timeline items={dagTasks.map((task) => ({
                      children: (
                        <Space direction="vertical" size={0}>
                          <Space><Tag color="blue">{AGENT_LABELS[task.agent] ?? task.agent}</Tag><strong>{task.task_key}</strong></Space>
                          {task.dependencies.length > 0 && <Typography.Text type="secondary">依赖：{task.dependencies.join(", ")}</Typography.Text>}
                        </Space>
                      ),
                    }))} />
                  )}
                </div>
                <div>
                  <strong>爆款结构</strong>
                  {beats.length === 0 ? <Empty description="生成后展示" /> : <Timeline items={beats.map((beat) => ({ children: beat }))} />}
                </div>
              </div>
            ),
          },
          {
            key: "script",
            label: "脚本与分镜",
            children: (
              <>
                <Typography.Paragraph>{script || "生成后展示脚本"}</Typography.Paragraph>
                {storyboard.length === 0 ? <Empty description="暂无分镜" /> : (
                  <Table size="small" rowKey={(r, i) => String(r.scene ?? i)} pagination={false} dataSource={storyboard} columns={[
                    { title: "镜头", dataIndex: "scene" },
                    { title: "Beat", dataIndex: "beat" },
                    { title: "画面", dataIndex: "visual" },
                    { title: "字幕", dataIndex: "caption" },
                    { title: "时长", dataIndex: "duration_seconds" },
                  ]} />
                )}
              </>
            ),
          },
          {
            key: "growth",
            label: "达人角度与广告素材",
            children: (
              <div className="studioTwoCols">
                <div><strong>达人角度</strong>{influencerAngles.length ? influencerAngles.map((a, i) => <Typography.Paragraph key={i}>{a}</Typography.Paragraph>) : "生成后展示"}</div>
                <div><strong>广告素材</strong>{adAngles.length ? adAngles.map((a, i) => <Typography.Paragraph key={i}>{a}</Typography.Paragraph>) : "生成后展示"}</div>
              </div>
            ),
          },
          {
            key: "report",
            label: "评估报告",
            children: sections.length === 0 ? <Empty description="工作流结束后生成" /> : sections.map((section) => (
              <Card key={section.task_key} type="inner" size="small" title={<Space><Tag color="blue">{AGENT_LABELS[section.agent] ?? section.agent}</Tag>{section.task_key}</Space>}>
                <Typography.Paragraph>{section.summary}</Typography.Paragraph>
                {section.findings.map((finding) => (
                  <Typography.Paragraph key={finding.claim}>{finding.claim} {finding.evidence_refs.map((ref) => <Tag key={ref}>{ref}</Tag>)}</Typography.Paragraph>
                ))}
              </Card>
            )),
          },
          {
            key: "recent",
            label: "最近视频任务",
            children: (
              <Table rowKey="job_id" size="small" dataSource={jobs} pagination={{ pageSize: 8 }} columns={[
                { title: "Job", dataIndex: "job_id" },
                { title: "状态", dataIndex: "status", render: (v: string) => statusTag(v) },
                { title: "时长", dataIndex: "duration_seconds", render: (v: number) => `${v}s` },
                { title: "Provider", dataIndex: "provider" },
                { title: "视频", dataIndex: "artifact_url", render: (url: string | null) => url?.startsWith("https://") ? <a href={url} target="_blank" rel="noreferrer">打开视频</a> : url?.endsWith(".mp4") ? <Typography.Text code copyable>{url}</Typography.Text> : "—" },
                { title: "创建时间", dataIndex: "created_at" },
                { title: "操作", render: (_, record) => <Button size="small" onClick={() => setJobId(record.job_id)}>查看</Button> },
              ]} />
            ),
          },
        ]}
      />
    </div>
  );
}
