"use client";

import { SendOutlined } from "@ant-design/icons";
import {
  Alert,
  Badge,
  Card,
  Collapse,
  Descriptions,
  Input,
  List,
  Select,
  Space,
  Spin,
  Tag,
  Typography,
} from "antd";
import Link from "next/link";
import { useState } from "react";

import { FinanceReport } from "@/components/finance-report";
import type { TraceEvent } from "@/lib/types";
import type { AnalystExchange, TaskView } from "@/lib/workflow-store";
import { useWorkflowStore } from "@/lib/workflow-store";

const SHOP_OPTIONS = [
  { value: 1, label: "Shop 1（Demo）" },
  { value: 2, label: "Shop 2（Demo）" },
];

const TERMINAL = new Set(["completed", "partial", "failed", "cancelled"]);

const STATUS_TAG: Record<string, { color: string; label: string }> = {
  pending: { color: "default", label: "等待中" },
  running: { color: "processing", label: "运行中" },
  completed: { color: "success", label: "已完成" },
  failed: { color: "error", label: "失败" },
  skipped: { color: "warning", label: "跳过" },
};

function statusTag(status: string) {
  const meta = STATUS_TAG[status] ?? { color: "default", label: status };
  return <Tag color={meta.color}>{meta.label}</Tag>;
}

function EventLog({ log }: { log: TraceEvent[] }) {
  return (
    <List
      size="small"
      dataSource={log}
      renderItem={(event) => (
        <List.Item>
          <Space size={8}>
            <Typography.Text type="secondary" style={{ fontFamily: "monospace" }}>
              #{event.sequence}
            </Typography.Text>
            <Tag>{event.event}</Tag>
            <Typography.Text style={{ fontFamily: "monospace", fontSize: 12 }}>
              {JSON.stringify(event.payload).slice(0, 160)}
            </Typography.Text>
          </Space>
        </List.Item>
      )}
    />
  );
}

function AgentStatus({ tasks }: { tasks: TaskView[] }) {
  if (tasks.length === 0) return null;
  return (
    <List
      size="small"
      header={<Typography.Text strong>Agent 运行状态</Typography.Text>}
      dataSource={tasks}
      style={{ marginBottom: 12 }}
      renderItem={(task) => (
        <List.Item>
          <Space wrap>
            {statusTag(task.status)}
            <Tag color="blue">{task.agent ?? "agent"}</Tag>
            <Typography.Text code>{task.task_key}</Typography.Text>
            {task.summary && (
              <Typography.Text type="secondary" ellipsis style={{ maxWidth: 360 }}>
                {task.summary}
              </Typography.Text>
            )}
          </Space>
        </List.Item>
      )}
    />
  );
}

function ExchangeCard({ exchange }: { exchange: AnalystExchange }) {
  const { openWorkflow } = useWorkflowStore();
  return (
    <Card
      style={{ marginBottom: 12 }}
      title={
        <Space>
          {exchange.question}
          {exchange.streaming && <Spin size="small" />}
        </Space>
      }
    >
      {exchange.error && <Alert type="warning" showIcon message={exchange.error} />}
      {exchange.workflowId && (
        <Descriptions size="small" column={3} style={{ marginBottom: 12 }}>
          <Descriptions.Item label="Workflow">
            <Space wrap>
              <Typography.Text code>{exchange.workflowId}</Typography.Text>
              <Link href="/workspace" onClick={() => void openWorkflow(exchange.workflowId!)}>
                查看运行过程
              </Link>
            </Space>
          </Descriptions.Item>
          <Descriptions.Item label="状态">
            <Badge
              status={
                exchange.status === "running"
                  ? "processing"
                  : TERMINAL.has(exchange.status) &&
                      exchange.status !== "completed" &&
                      exchange.status !== "partial"
                    ? "error"
                    : "success"
              }
              text={exchange.status}
            />
          </Descriptions.Item>
          <Descriptions.Item label="重规划次数">{exchange.replanCount}</Descriptions.Item>
        </Descriptions>
      )}

      {exchange.reasoning && (
        <Typography.Paragraph type="secondary" style={{ marginBottom: 12 }}>
          <Typography.Text strong>规划思路：</Typography.Text>
          {exchange.reasoning}
        </Typography.Paragraph>
      )}

      <AgentStatus tasks={exchange.tasks} />

      {exchange.log.length > 0 && (
        <Collapse
          size="small"
          style={{ marginBottom: 12 }}
          items={[
            {
              key: "events",
              label: `事件时间线（${exchange.log.length}）`,
              children: <EventLog log={exchange.log} />,
            },
          ]}
        />
      )}

      {exchange.report?.sections.map((section) => (
        <Card
          key={section.task_key}
          type="inner"
          size="small"
          style={{ marginBottom: 8 }}
          title={
            <Space>
              <Tag color="blue">{section.agent}</Tag>
              {section.task_key}
              <Tag>{section.confidence}</Tag>
            </Space>
          }
        >
          {section.agent === "finance" && section.read_only ? (
            <FinanceReport section={section} />
          ) : (
            <Typography.Paragraph>{section.summary}</Typography.Paragraph>
          )}
          {!section.read_only && section.findings.length > 0 && (
            <Collapse
              size="small"
              items={[
                {
                  key: "f",
                  label: `依据（${section.findings.length} 条）`,
                  children: (
                    <List
                      size="small"
                      dataSource={section.findings}
                      renderItem={(f) => (
                        <List.Item>
                          {f.claim}{" "}
                          {f.evidence_refs.map((ref) => (
                            <Tag key={ref}>{ref}</Tag>
                          ))}
                        </List.Item>
                      )}
                    />
                  ),
                },
              ]}
            />
          )}
        </Card>
      ))}
    </Card>
  );
}

export default function AnalystPage() {
  const { exchanges, busy, startQuery } = useWorkflowStore();
  const [question, setQuestion] = useState("");
  const [shopId, setShopId] = useState(1);
  const [currency, setCurrency] = useState("THB");

  function ask() {
    const q = question.trim();
    if (!q || busy) return;
    setQuestion("");
    void startQuery(q, shopId, currency);
  }

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        AI Business Analyst
      </Typography.Title>
      <Card style={{ marginBottom: 16 }}>
        <Space.Compact style={{ width: "100%" }}>
          <Select value={shopId} onChange={setShopId} options={SHOP_OPTIONS} style={{ width: 160 }} />
          <Select
            value={currency}
            onChange={setCurrency}
            options={[
              { value: "THB", label: "THB" },
              { value: "VND", label: "VND" },
            ]}
            style={{ width: 100 }}
          />
          <Input
            placeholder="例如：最近 30 天 GMV 趋势如何，有哪些异常？"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onPressEnter={ask}
            disabled={busy}
          />
          <SendOutlined
            onClick={ask}
            style={{
              padding: "0 16px",
              cursor: busy ? "wait" : "pointer",
              display: "flex",
              alignItems: "center",
            }}
          />
        </Space.Compact>
      </Card>

      <List dataSource={exchanges} renderItem={(exchange) => <ExchangeCard exchange={exchange} />} />
    </>
  );
}
