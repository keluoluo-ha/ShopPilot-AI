"use client";

import { PlayCircleOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Empty, Input, Select, Space, Steps, Table, Tag, Timeline, Typography } from "antd";
import { useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import type { ContentJob, ContentJobEvent } from "@/lib/types";

const STAGES = ["queued", "rendering", "completed"];

export default function ContentPage() {
  const [script, setScript] = useState("3s hook / problem / two selling points / proof shot / CTA");
  const [storyboardText, setStoryboardText] = useState(
    JSON.stringify([{ scene: 1, beat: "3s hook", visual: "Mock visual", caption: "钩子" }], null, 2),
  );
  const [duration, setDuration] = useState(30);
  const [provider, setProvider] = useState<{ provider: string; max_duration: number } | null>(null);
  const real = provider?.provider === "seedance";
  const [productId, setProductId] = useState<number | null>(1);
  const [job, setJob] = useState<ContentJob | null>(null);
  const [events, setEvents] = useState<ContentJobEvent[]>([]);
  const [jobs, setJobs] = useState<ContentJob[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const streamRef = useRef<AbortController | null>(null);

  useEffect(() => {
    void api.contentProvider().then((info) => {
      setProvider(info);
      setDuration(Math.min(30, info.max_duration));
    }).catch(() => setError("无法获取视频服务配置，请刷新重试"));
    void api.listContentJobs().then(setJobs).catch(() => undefined);
    return () => streamRef.current?.abort();
  }, []);

  async function submit() {
    if (!provider || !script.trim()) return;
    if (real && !window.confirm("将脚本和分镜发送至火山方舟生成视频，可能产生费用。确认提交？")) return;
    setError(null);
    setLoading(true);
    setEvents([]);
    streamRef.current?.abort();
    try {
      let storyboard: Record<string, unknown>[] = [];
      try {
        storyboard = JSON.parse(storyboardText) as Record<string, unknown>[];
      } catch {
        throw new Error("分镜必须是合法 JSON 数组");
      }
      const created = await api.createContentJob({
        expected_provider: provider.provider,
        script,
        storyboard,
        duration_seconds: duration,
        product_id: productId,
        market: "TH",
        currency: "THB",
      });
      setJob(created);
      setJobs((prev) => [created, ...prev]);
      const controller = new AbortController();
      streamRef.current = controller;
      await api.streamContentEvents(created.job_id, (event) => {
        setEvents((prev) => [...prev, event]);
        setJob((prev) => prev && { ...prev, status: event.status, detail: event.message });
      }, controller.signal);
      const final = await api.getContentJob(created.job_id);
      setJob(final);
      setJobs((prev) => prev.map((item) => (item.job_id === final.job_id ? final : item)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "创建内容任务失败");
    } finally {
      setLoading(false);
    }
  }

  const failed = job?.status === "failed" || job?.status === "cancelled";
  const currentStep = failed ? 1 : Math.max(0, STAGES.indexOf(job?.status ?? "queued"));

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        Growth Studio <Tag color={real ? "orange" : "blue"}>{provider ? real ? "Seedance · 可能计费" : "Mock 视频" : "检测视频服务"}</Tag>
      </Typography.Title>
      <Card title="内容生成输入" style={{ marginBottom: 16 }}>
        <Space direction="vertical" style={{ width: "100%" }} size={12}>
          <Input.TextArea
            rows={3}
            value={script}
            onChange={(e) => setScript(e.target.value)}
            placeholder="粘贴脚本或核心卖点"
          />
          <Input.TextArea
            rows={5}
            value={storyboardText}
            onChange={(e) => setStoryboardText(e.target.value)}
            placeholder="分镜 JSON 数组"
          />
          <Space wrap>
            <Select
              value={duration}
              onChange={setDuration}
              options={(real ? [5, 10, 15, 30] : [15, 30, 60])
                .filter((v) => v <= (provider?.max_duration ?? 60))
                .map((value) => ({ value, label: value + " 秒" }))}
              style={{ width: 120 }}
            />
            <Input
              value={productId?.toString() ?? ""}
              onChange={(e) => setProductId(e.target.value ? Number(e.target.value) : null)}
              placeholder="商品 ID"
              type="number"
              min={1}
              style={{ width: 140 }}
            />
            <Button type="primary" disabled={!provider || !script.trim()} icon={<PlayCircleOutlined />} loading={loading} onClick={() => void submit()}>
              {real ? "生成 Seedance 视频" : "渲染 Mock 视频"}
            </Button>
          </Space>
          {error && <Alert type="warning" showIcon message={error} />}
        </Space>
      </Card>

      {job && (
        <Card title={`任务 ${job.job_id}`} style={{ marginBottom: 16 }}>
          <Steps size="small" status={failed ? "error" : undefined} current={currentStep} items={STAGES.map((s) => ({ title: s }))} />
          <Typography.Paragraph style={{ marginTop: 16 }}>
            {job.artifact_url?.startsWith("https://") ?
              <a href={job.artifact_url} target="_blank" rel="noreferrer">打开视频并下载（24 小时内）</a> :
              <Typography.Text type={failed ? "danger" : undefined}>{job.artifact_url ?? job.detail}</Typography.Text>}
            {job.provider_task_id && <Typography.Text copyable> {job.provider_task_id}</Typography.Text>}
          </Typography.Paragraph>
          <Timeline
            items={events.map((event) => ({
              color: ["failed", "cancelled"].includes(event.status) ? "red" : event.status === "completed" ? "green" : "blue",
              children: (
                <Space>
                  <Tag>{event.event_type}</Tag>
                  <Typography.Text>{event.message}</Typography.Text>
                </Space>
              ),
            }))}
          />
        </Card>
      )}

      <Card title="最近任务">
        {jobs.length === 0 ? (
          <Empty description="还没有内容任务" />
        ) : (
          <Table
            rowKey="job_id"
            size="small"
            dataSource={jobs}
            pagination={{ pageSize: 8 }}
            columns={[
              { title: "Job", dataIndex: "job_id" },
              { title: "状态", dataIndex: "status", render: (v: string) => <Tag color={v === "completed" ? "green" : "processing"}>{v}</Tag> },
              { title: "时长", dataIndex: "duration_seconds", render: (v: number) => `${v}s` },
              { title: "Provider", dataIndex: "provider" },
              { title: "视频", dataIndex: "artifact_url", render: (url: string | null) =>
                url?.startsWith("https://") ? <a href={url} target="_blank" rel="noreferrer">打开视频</a> : "—" },
              { title: "创建时间", dataIndex: "created_at" },
            ]}
          />
        )}
      </Card>
    </>
  );
}
