"use client";

import { SendOutlined } from "@ant-design/icons";
import {
  Alert,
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
import { useState } from "react";

import { api } from "@/lib/api";
import type { WorkflowStartResult } from "@/lib/types";

const SHOP_OPTIONS = [
  { value: 1, label: "Shop 1（Demo）" },
  { value: 2, label: "Shop 2（Demo）" },
];

interface Exchange {
  question: string;
  result?: WorkflowStartResult;
  error?: string;
}

export default function AnalystPage() {
  const [question, setQuestion] = useState("");
  const [shopId, setShopId] = useState(1);
  const [currency, setCurrency] = useState("THB");
  const [busy, setBusy] = useState(false);
  const [exchanges, setExchanges] = useState<Exchange[]>([]);

  async function ask() {
    const q = question.trim();
    if (!q) return;
    const entry: Exchange = { question: q };
    setExchanges((prev) => [entry, ...prev]);
    setQuestion("");
    setBusy(true);
    try {
      const result = await api.startWorkflow({ query: q, shop_id: shopId, market: "TH", currency });
      setExchanges((prev) => prev.map((e) => (e === entry ? { ...e, result } : e)));
    } catch (e) {
      const error = e instanceof Error ? e.message : "请求失败";
      setExchanges((prev) => prev.map((ex) => (ex === entry ? { ...ex, error } : ex)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        AI Business Analyst
      </Typography.Title>
      <Card style={{ marginBottom: 16 }}>
        <Space.Compact style={{ width: "100%" }}>
          <Select
            value={shopId}
            onChange={setShopId}
            options={SHOP_OPTIONS}
            style={{ width: 160 }}
          />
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
            style={{ padding: "0 16px", cursor: busy ? "wait" : "pointer", display: "flex", alignItems: "center" }}
          />
        </Space.Compact>
      </Card>

      {busy && (
        <Card style={{ marginBottom: 16 }}>
          <Spin tip="Supervisor 正在规划并调度领域 Agent…">
            <div style={{ height: 60 }} />
          </Spin>
        </Card>
      )}

      <List
        dataSource={exchanges}
        renderItem={(exchange) => (
          <Card style={{ marginBottom: 12 }} title={exchange.question}>
            {exchange.error && <Alert type="warning" showIcon message={exchange.error} />}
            {exchange.result && (
              <>
                <Descriptions size="small" column={3} style={{ marginBottom: 12 }}>
                  <Descriptions.Item label="Workflow">
                    <Typography.Text code>{exchange.result.workflow_id}</Typography.Text>
                  </Descriptions.Item>
                  <Descriptions.Item label="状态">
                    <Tag color={exchange.result.status === "completed" ? "green" : "orange"}>
                      {exchange.result.status}
                    </Tag>
                  </Descriptions.Item>
                  <Descriptions.Item label="重规划次数">
                    {exchange.result.replan_count}
                  </Descriptions.Item>
                </Descriptions>
                {exchange.result.final_report?.sections.map((section) => (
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
                    <Typography.Paragraph>{section.summary}</Typography.Paragraph>
                    {section.findings.length > 0 && (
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
              </>
            )}
          </Card>
        )}
      />
    </>
  );
}
