"use client";

import { ReloadOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Descriptions, Empty, Space, Tag, Typography } from "antd";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";

interface WorkflowSummary {
  workflow_id: string;
  status: string;
  query: string;
  replan_count: number;
  started_at: string;
  finished_at: string | null;
  has_report: boolean;
}

const STATUS_COLOR: Record<string, string> = {
  completed: "green",
  partial: "orange",
  failed: "red",
  running: "blue",
  cancelling: "gold",
};

export default function ReportsPage() {
  const [runs, setRuns] = useState<WorkflowSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setRuns(await api.listWorkflows());
    } catch (e) {
      setError(e instanceof Error ? e.message : "请求失败");
    } finally {
      setLoading(false);
    }
  }, []);

  // Data comes from an external system: fetch on mount, setState in the callback.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await api.listWorkflows();
        if (!cancelled) setRuns(data);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "请求失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        Daily Reports
      </Typography.Title>
      <Space style={{ marginBottom: 16 }}>
        <Button
          icon={<ReloadOutlined />}
          onClick={() => {
            setLoading(true);
            void load();
          }}
          loading={loading}
        >
          刷新
        </Button>
        <Typography.Text type="secondary">
          定时日报由 Phase 1E 的 Celery Beat 生成；这里展示每次 Workflow 的报告产物。
        </Typography.Text>
      </Space>
      {error && <Alert style={{ marginBottom: 16 }} type="warning" showIcon message={error} />}
      {!loading && runs.length === 0 ? (
        <Empty description="还没有运行记录。先去 AI Business Analyst 提一个问题。" />
      ) : (
        runs.map((run) => (
          <Card
            key={run.workflow_id}
            style={{ marginBottom: 12 }}
            title={
              <Space>
                <Tag color={STATUS_COLOR[run.status] ?? "default"}>{run.status}</Tag>
                {run.query}
              </Space>
            }
            extra={run.has_report ? <Tag color="green">报告已生成</Tag> : <Tag>无报告</Tag>}
          >
            <Descriptions size="small" column={3}>
              <Descriptions.Item label="Workflow">
                <Typography.Text code>{run.workflow_id}</Typography.Text>
              </Descriptions.Item>
              <Descriptions.Item label="开始">{run.started_at}</Descriptions.Item>
              <Descriptions.Item label="结束">{run.finished_at ?? "-"}</Descriptions.Item>
              <Descriptions.Item label="重规划">{run.replan_count}</Descriptions.Item>
            </Descriptions>
          </Card>
        ))
      )}
    </>
  );
}
