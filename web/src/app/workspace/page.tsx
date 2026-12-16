"use client";

import { ReloadOutlined } from "@ant-design/icons";
import {
  Alert,
  Button,
  Card,
  Col,
  Input,
  Row,
  Space,
  Steps,
  Table,
  Tag,
  Timeline,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import type { TraceEvent, WorkflowTrace } from "@/lib/types";

// Agent Workspace: start a workflow, watch its SSE timeline live, then inspect
// the persisted trace (plan, agent runs, tool calls, evaluations, report).
export default function WorkspacePage() {
  const [workflowId, setWorkflowId] = useState("");
  const [inputId, setInputId] = useState("");
  const [live, setLive] = useState<TraceEvent[]>([]);
  const [trace, setTrace] = useState<WorkflowTrace | null>(null);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const loadTrace = useCallback(async (id: string) => {
    try {
      setTrace(await api.getTrace(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "无法加载 Trace");
    }
  }, []);

  const open = useCallback(
    async (id: string) => {
      if (!id.trim()) return;
      abortRef.current?.abort();
      setWorkflowId(id.trim());
      setLive([]);
      setTrace(null);
      setError(null);
      await loadTrace(id.trim());
      const controller = new AbortController();
      abortRef.current = controller;
      try {
        await api.streamEvents(
          id.trim(),
          (event) => setLive((prev) => [...prev, event]),
          controller.signal,
        );
      } catch (e) {
        if (!controller.signal.aborted) {
          setError(e instanceof Error ? e.message : "事件流中断");
        }
      }
    },
    [loadTrace],
  );

  useEffect(() => () => abortRef.current?.abort(), []);

  const dagTasks = (trace?.execution_plan?.tasks as { task_key: string; agent: string; dependencies: string[] }[] | undefined) ?? [];
  const currentStep = (() => {
    const types = live.map((e) => e.event);
    if (trace?.status === "completed") return 5;
    if (types.includes("report_ready")) return 5;
    if (types.includes("evaluated")) return 4;
    if (types.includes("task_finished")) return 3;
    if (types.includes("plan_created")) return 2;
    if (types.length) return 1;
    return 0;
  })();

  const toolColumns: ColumnsType<WorkflowTrace["tool_calls"][number]> = [
    { title: "任务", dataIndex: "task_key" },
    { title: "Agent", dataIndex: "agent", render: (v: string) => <Tag color="blue">{v}</Tag> },
    { title: "工具", dataIndex: "tool" },
    { title: "状态", dataIndex: "status", render: (v: string) => <Tag color={v === "ok" ? "green" : "red"}>{v}</Tag> },
    { title: "耗时(ms)", dataIndex: "latency_ms" },
    { title: "参数", dataIndex: "arguments", render: (v: Record<string, unknown>) => <Typography.Text code>{JSON.stringify(v)}</Typography.Text> },
  ];

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        Agent Workspace
      </Typography.Title>
      <Card style={{ marginBottom: 16 }}>
        <Space.Compact style={{ width: "100%" }}>
          <Input
            placeholder="输入 workflow_id（如 wf_...）"
            value={inputId}
            onChange={(e) => setInputId(e.target.value)}
            onPressEnter={() => open(inputId)}
          />
          <Button type="primary" onClick={() => open(inputId)}>
            打开
          </Button>
          <Button icon={<ReloadOutlined />} onClick={() => workflowId && loadTrace(workflowId)}>
            刷新
          </Button>
        </Space.Compact>
      </Card>

      {error && <Alert style={{ marginBottom: 16 }} type="warning" showIcon message={error} />}

      {workflowId && (
        <Card style={{ marginBottom: 16 }} title={`运行状态：${workflowId}`}>
          <Steps
            size="small"
            current={currentStep}
            items={[
              { title: "意图" },
              { title: "计划" },
              { title: "执行" },
              { title: "收集" },
              { title: "评估" },
              { title: "报告" },
            ]}
          />
        </Card>
      )}

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card title="任务 DAG" style={{ minHeight: 300 }}>
            {dagTasks.length === 0 ? (
              <Typography.Text type="secondary">打开一个 Workflow 后显示计划任务。</Typography.Text>
            ) : (
              <Timeline
                items={dagTasks.map((t) => ({
                  children: (
                    <Space direction="vertical" size={0}>
                      <Space>
                        <Tag color="blue">{t.agent}</Tag>
                        <strong>{t.task_key}</strong>
                      </Space>
                      {t.dependencies.length > 0 && (
                        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                          依赖：{t.dependencies.join(", ")}
                        </Typography.Text>
                      )}
                    </Space>
                  ),
                }))}
              />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title={`实时事件（${live.length}）`} style={{ minHeight: 300 }}>
            <Timeline
              items={live.map((e, i) => ({
                key: `${e.sequence}-${i}`,
                color: e.event === "task_finished" ? "green" : "blue",
                children: (
                  <Space direction="vertical" size={0}>
                    <Tag>{e.event}</Tag>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {JSON.stringify(e.payload).slice(0, 220)}
                    </Typography.Text>
                  </Space>
                ),
              }))}
            />
          </Card>
        </Col>
        <Col span={24}>
          <Card title="工具调用审计" style={{ marginBottom: 16 }}>
            <Table
              size="small"
              rowKey={(r, i) => `${r.tool}-${r.task_key}-${i}`}
              columns={toolColumns}
              dataSource={trace?.tool_calls ?? []}
              pagination={{ pageSize: 8 }}
            />
          </Card>
        </Col>
        <Col span={24}>
          <Card title="评估结果">
            {(trace?.evaluations ?? []).length === 0 ? (
              <Typography.Text type="secondary">暂无评估记录。</Typography.Text>
            ) : (
              trace?.evaluations.map((ev) => (
                <Card key={ev.attempt} type="inner" size="small" style={{ marginBottom: 8 }}
                  title={`第 ${ev.attempt + 1} 次评估`}>
                  <Space wrap>
                    <Tag color={ev.task_completed ? "green" : "red"}>
                      完成：{String(ev.task_completed)}
                    </Tag>
                    <Tag>数据准确度 {ev.data_accuracy}</Tag>
                    <Tag>证据分 {ev.evidence_score}</Tag>
                    <Tag color={ev.should_replan ? "orange" : "green"}>
                      需重规划：{String(ev.should_replan)}
                    </Tag>
                  </Space>
                  <Typography.Paragraph style={{ marginTop: 8, marginBottom: 0 }}>
                    {ev.feedback}
                  </Typography.Paragraph>
                </Card>
              ))
            )}
          </Card>
        </Col>
        <Col span={24}>
          <Card title="最终报告">
            {!trace?.final_report ? (
              <Typography.Text type="secondary">工作流结束后生成。</Typography.Text>
            ) : (
              <>
                <Tag color={trace.final_report.status === "completed" ? "green" : "orange"}>
                  {trace.final_report.status}
                </Tag>
                {trace.final_report.sections.map((s) => (
                  <Card key={s.task_key} type="inner" size="small" style={{ marginTop: 8 }}
                    title={<Space><Tag>{s.agent}</Tag>{s.task_key}</Space>}>
                    <Typography.Paragraph style={{ marginBottom: 0 }}>{s.summary}</Typography.Paragraph>
                    {Object.entries(s.metrics).length > 0 && (
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        指标：{JSON.stringify(s.metrics)}
                      </Typography.Text>
                    )}
                  </Card>
                ))}
              </>
            )}
          </Card>
        </Col>
      </Row>
    </>
  );
}
