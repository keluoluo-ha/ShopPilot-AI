"use client";

import { CheckCircleOutlined, ReloadOutlined, SendOutlined } from "@ant-design/icons";
import {
  Alert,
  Button,
  Card,
  Collapse,
  Descriptions,
  Empty,
  message,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";
import type { InsightReport } from "@/lib/types";

const STATUS_COLOR: Record<string, string> = {
  generated: "green",
  partial: "orange",
  failed: "red",
};

export default function ReportsPage() {
  const [reports, setReports] = useState<InsightReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchReports = useCallback(async () => {
    setError(null);
    try {
      setReports(await api.listReports());
    } catch (e) {
      setError(e instanceof Error ? e.message : "请求失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await api.listReports();
        if (!cancelled) setReports(data);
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

  async function notify(report: InsightReport, messageType: "text" | "card") {
    try {
      const result = await api.notifyReport(report.id, messageType);
      if (result.status === "sent") {
        void message.success(`通知已投递（${result.provider_mode} 模式）`);
      } else {
        void message.warning(`通知失败：${result.status}`);
      }
    } catch (e) {
      void message.error(e instanceof Error ? e.message : "通知失败");
    }
  }

  const kpiColumns: ColumnsType<{ label: string; value: unknown }> = [
    { title: "指标", dataIndex: "label" },
    {
      title: "数值",
      dataIndex: "value",
      render: (value: unknown) =>
        value === "unavailable" ? <Tag color="orange">unavailable</Tag> : String(value),
    },
  ];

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
            void fetchReports();
          }}
          loading={loading}
        >
          刷新
        </Button>
        <Typography.Text type="secondary">
          定时日报由 Celery Beat 生成；未配置飞书凭证时通知走 Mock 并可在这里查看投递记录。
        </Typography.Text>
      </Space>
      {error && <Alert style={{ marginBottom: 16 }} type="warning" showIcon message={error} />}
      {!loading && reports.length === 0 ? (
        <Empty description="还没有日报。等待定时任务，或调用 POST /api/v1/reports/generate。" />
      ) : (
        reports.map((report) => {
          const kpi = report.sections.find((s) => s.key === "kpi");
          const alerts = report.sections.find((s) => s.key === "alerts");
          const agents = report.sections.filter((s) => s.key.startsWith("agent:"));
          return (
            <Card
              key={report.id}
              style={{ marginBottom: 16 }}
              title={
                <Space wrap>
                  <Tag color={STATUS_COLOR[report.status] ?? "default"}>{report.status}</Tag>
                  {report.title}
                  <Tag>{report.data_source}</Tag>
                </Space>
              }
              extra={
                <Space>
                  <Button
                    size="small"
                    icon={<SendOutlined />}
                    onClick={() => notify(report, "card")}
                  >
                    发送卡片
                  </Button>
                  <Button size="small" onClick={() => notify(report, "text")}>
                    发送文本
                  </Button>
                </Space>
              }
            >
              <Descriptions size="small" column={4} style={{ marginBottom: 12 }}>
                <Descriptions.Item label="日期">{report.report_date}</Descriptions.Item>
                <Descriptions.Item label="市场">{report.market}</Descriptions.Item>
                <Descriptions.Item label="币种">{report.currency}</Descriptions.Item>
                <Descriptions.Item label="Workflow">
                  {report.workflow_id ? (
                    <Typography.Text code>{report.workflow_id}</Typography.Text>
                  ) : (
                    "-"
                  )}
                </Descriptions.Item>
              </Descriptions>

              <Typography.Paragraph>{report.summary}</Typography.Paragraph>

              <Space direction="vertical" style={{ width: "100%" }} size={16}>
                {kpi && (
                  <Card type="inner" size="small" title={kpi.title}>
                    <Table
                      size="small"
                      pagination={false}
                      rowKey="label"
                      columns={kpiColumns}
                      dataSource={kpi.rows}
                    />
                  </Card>
                )}

                {alerts && (
                  <Card type="inner" size="small" title="异常预警">
                    {(alerts.alerts ?? []).length === 0 ? (
                      <Space>
                        <CheckCircleOutlined style={{ color: "#52c41a" }} /> 无异常
                      </Space>
                    ) : (
                      (alerts.alerts ?? []).map((alert: { type: string; message: string; severity: string }) => (
                        <Tag
                          key={alert.type}
                          color={alert.severity === "high" ? "red" : "orange"}
                          style={{ marginBottom: 4 }}
                        >
                          {alert.message}
                        </Tag>
                      ))
                    )}
                  </Card>
                )}

                {agents.length > 0 && (
                  <Collapse
                    size="small"
                    items={agents.map((section) => ({
                      key: section.key,
                      label: section.title,
                      children: (
                        <>
                          <Typography.Paragraph>{section.summary}</Typography.Paragraph>
                          {(section.findings ?? []).map(
                            (finding: { claim: string; evidence_refs: string[] }, i: number) => (
                              <Typography.Text key={i} style={{ display: "block" }}>
                                • {finding.claim}（{(finding.evidence_refs ?? []).join(", ")}）
                              </Typography.Text>
                            ),
                          )}
                          {(section.recommendations ?? []).map(
                            (rec: { action: string; rationale: string }, i: number) => (
                              <Typography.Text key={i} style={{ display: "block" }}>
                                → {rec.action}：{rec.rationale}
                              </Typography.Text>
                            ),
                          )}
                        </>
                      ),
                    }))}
                  />
                )}
              </Space>
            </Card>
          );
        })
      )}
    </>
  );
}
