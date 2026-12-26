"use client";

import Link from "next/link";
import { CheckCircleOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Col, Collapse, Descriptions, Empty, Input, List, Row, Select, Space, Spin, Steps, Table, Tag, Timeline, Typography } from "antd";
import { useEffect, useMemo, useRef, useState } from "react";

import { api } from "@/lib/api";
import {
  extractAngles,
  extractBeats,
  extractScript,
  extractStoryboard,
} from "@/lib/growth";
import { useGrowthStudio } from "@/lib/growth-store";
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
    void api.listContentJobs().then(setJobs).catch(() => undefined);
  }, []);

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
    void startQuery(query, draft.shopId, draft.currency, draft.market).then(({id, error}) => { if (id) void selectWorkflow(id); else setError(error ?? "启动失败");
    });
  }

  async function renderVideo() {
    if (!provider || !script.trim()) return;
    if (provider.provider === "seedance" && !window.confirm("将脚本发送至火山方舟生成视频，可能产生费用。确认提交？")) return;
    setLoadingJob(true);
    setError(null);
    try {
      const created = await api.createContentJob({
        expected_provider: provider.provider,
        script,
        storyboard: storyboard.length > 0 ? storyboard : beats.map((beat, i) => ({ scene: i + 1, beat, visual: beat, caption: beat })),
        duration_seconds: Math.min(draft.duration, provider.max_duration),
        product_id: draft.productId,
        market: draft.market,
        currency: draft.currency,
      });
      setJob(created);
      setJobEvents([]);
      setJobs((prev) => [created, ...prev]);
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
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        视频制作 <Tag color={provider?.provider === "seedance" ? "orange" : "blue"}>{provider?.provider ?? "检测视频服务"}</Tag>
      </Typography.Title>
      {error && <Alert type="warning" showIcon message={error} style={{ marginBottom: 16 }} />}

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={8}>
          <Card title="内容生成输入" style={{ marginBottom: 16 }}>
            <Space direction="vertical" style={{ width: "100%" }} size={12}>
              <Space wrap>
                <Input value={draft.productId.toString()} onChange={(e) => setDraft({ productId: Number(e.target.value) || 1 })} prefix="商品 ID" style={{ width: 150 }} />
                <Select value={draft.duration} onChange={(duration) => setDraft({ duration })} options={[15, 30, 60].map((v) => ({ value: v, label: `${v} 秒` }))} style={{ width: 110 }} />
              </Space>
              <Input.TextArea rows={4} value={draft.goal} onChange={(e) => setDraft({ goal: e.target.value })} placeholder="例如：突出高性价比和夏季使用场景" />
              <Button type="primary" block loading={busy} disabled={!draft.goal.trim()} onClick={generate}>生成内容方案</Button>
              <Button block loading={loadingJob} disabled={!script.trim() || !provider} onClick={() => void renderVideo()}>
                {provider?.provider === "seedance" ? "生成 Seedance 视频" : "渲染 Mock 视频"}
              </Button>
              {workflowId && <Typography.Text type="secondary" copyable code>{workflowId}</Typography.Text>}
            </Space>
          </Card>

          <Card title="内容工作流" size="small">
            {workflowId ? (
              <Space>
                <Link href={"/?run="+encodeURIComponent(workflowId)}>查看协作</Link><Button size="small" onClick={() => void refresh()}>刷新</Button>
                <Button size="small" onClick={clearWorkflow}>清除</Button>
              </Space>
            ) : (
              <Empty description="尚未生成内容方案" />
            )}
          </Card>
        </Col>

        <Col xs={24} lg={16}>
          <Card title="Agent 协同" style={{ marginBottom: 16 }} extra={streaming ? <Spin size="small" /> : workflowId ? <CheckCircleOutlined /> : undefined}>
            {workflowId ? (
              <>
                <Descriptions size="small" column={2} style={{ marginBottom: 12 }}>
                  <Descriptions.Item label="Workflow">{workflowId}</Descriptions.Item>
                  <Descriptions.Item label="报告状态">{report?.status ?? "运行中"}</Descriptions.Item>
                </Descriptions>
                <Steps size="small" current={report ? 4 : tasks.length > 0 ? 2 : 1} items={[{ title: "规划" }, { title: "执行" }, { title: "评估" }, { title: "报告" }]} />
                <List
                  size="small"
                  style={{ marginTop: 16 }}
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
              </>
            ) : (
              <Empty description="提交目标后展示 Content / Influencer / Ads Agent 实时状态" />
            )}
          </Card>

          <Row gutter={[16, 16]}>
            <Col xs={24} md={12}>
              <Card title="任务 DAG" size="small" style={{ marginBottom: 16 }}>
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
              </Card>
            </Col>
            <Col xs={24} md={12}>
              <Card title="爆款结构" size="small" style={{ marginBottom: 16 }}>
                {beats.length === 0 ? <Empty description="生成后展示" /> : <Timeline items={beats.map((beat) => ({ children: beat }))} />}
              </Card>
            </Col>
          </Row>

          <Collapse
            style={{ marginBottom: 16 }}
            items={[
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
                  <Row gutter={16}>
                    <Col span={12}><Typography.Title level={5}>达人角度</Typography.Title>{influencerAngles.length ? influencerAngles.map((a, i) => <Typography.Paragraph key={i}>{a}</Typography.Paragraph>) : "生成后展示"}</Col>
                    <Col span={12}><Typography.Title level={5}>广告素材</Typography.Title>{adAngles.length ? adAngles.map((a, i) => <Typography.Paragraph key={i}>{a}</Typography.Paragraph>) : "生成后展示"}</Col>
                  </Row>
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
            ]}
          />
        </Col>
      </Row>

      <Card title="视频任务" style={{ marginTop: 16 }}>
        {job ? (
          <>
            <Steps size="small" status={failed ? "error" : undefined} current={currentStep} items={[{ title: "queued" }, { title: "rendering" }, { title: "completed" }]} />
            <Typography.Paragraph style={{ marginTop: 16 }}>
              {job.artifact_url?.startsWith("https://") ? <a href={job.artifact_url} target="_blank" rel="noreferrer">打开视频并下载（24 小时内）</a> : <Typography.Text type={failed ? "danger" : undefined}>{job.artifact_url ?? job.detail}</Typography.Text>}
              {job.provider_task_id && <Typography.Text copyable> {job.provider_task_id}</Typography.Text>}
            </Typography.Paragraph>
            <Timeline items={jobEvents.map((event, i) => ({ key: `${event.sequence}-${i}`, color: event.status === "completed" ? "green" : failed ? "red" : "blue", children: <Space><Tag>{event.event_type}</Tag>{event.message}</Space> }))} />
          </>
        ) : <Empty description="生成脚本后可渲染视频" />}
      </Card>

      <Card title="最近视频任务" style={{ marginTop: 16 }}>
        <Table rowKey="job_id" size="small" dataSource={jobs} pagination={{ pageSize: 8 }} columns={[
          { title: "Job", dataIndex: "job_id" },
          { title: "状态", dataIndex: "status", render: (v: string) => statusTag(v) },
          { title: "时长", dataIndex: "duration_seconds", render: (v: number) => `${v}s` },
          { title: "Provider", dataIndex: "provider" },
          { title: "视频", dataIndex: "artifact_url", render: (url: string | null) => url?.startsWith("https://") ? <a href={url} target="_blank" rel="noreferrer">打开视频</a> : "—" },
          { title: "创建时间", dataIndex: "created_at" },
          { title: "操作", render: (_, record) => <Button size="small" onClick={() => setJobId(record.job_id)}>查看</Button> },
        ]} />
      </Card>
    </>
  );
}


