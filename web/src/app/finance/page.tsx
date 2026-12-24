"use client";

import { FileTextOutlined, ReloadOutlined, ShopOutlined } from "@ant-design/icons";
import { Alert, Button, Card, DatePicker, Empty, Select, Skeleton, Space, Tag } from "antd";
import zhCN from "antd/es/date-picker/locale/zh_CN";
import dayjs from "dayjs";
import "dayjs/locale/zh-cn";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { FinanceReport } from "@/components/finance-report";
import { api } from "@/lib/api";
import type { FinancePreview } from "@/lib/types";
import { type FinanceFilter, useWorkflowStore } from "@/lib/workflow-store";
import { FinanceOverview } from "./overview";
import styles from "./page.module.css";

const steps: Record<string, string> = {
  intent_parsed: "已识别问题", plan_created: "已生成计划", task_started: "正在查询指标",
  task_finished: "已完成分析", aggregated: "正在汇总", evaluated: "已完成评估", report_ready: "正在读取报告",
};
const statuses: Record<string, string> = {
  completed: "已完成", failed: "失败", cancelled: "已取消", partial: "部分完成",
};

export default function FinancePage() {
  const { exchanges, startQuery, openWorkflow, financeFilter: filter, setFinanceFilter } = useWorkflowStore();
  const [data, setData] = useState<FinancePreview>();
  const [failure, setFailure] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const reportPanel = useRef<HTMLDivElement>(null);

  function load(next: FinanceFilter) {
    setData(undefined);
    setFailure("");
    // Refresh and retry must also trigger the preview request for unchanged filters.
    setFinanceFilter({ ...next });
  }

  useEffect(() => {
    const controller = new AbortController();
    api.financePreview(filter.shop, filter.range, controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) setData(response);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setFailure(error instanceof Error ? error.message : "无法获取财务数据");
      });
    return () => controller.abort();
  }, [filter]);

  const shop = data?.shops.find((s) => s.id === data.shop_id);
  const section = data?.section;
  const range = section?.time_range;
  const query = range
    ? `请分析 ${range.start} 至 ${range.end} 的财务结算、平台费用、退款成本、毛利和现金流风险，生成财务报告。`
    : "";
  const run = exchanges.find((item) => item.shopId === shop?.id && item.question === query);
  const reports = run?.report?.sections.filter((item) => item.agent === "finance") ?? [];
  const running = submitting || !!run?.streaming;
  const progress = submitting ? "正在启动" : run?.streaming
    ? steps[run.log.at(-1)?.event ?? ""] ?? "运行中"
    : run ? statuses[run.status] ?? run.status : "未生成";

  async function generate() {
    if (!shop || !query || running) return;
    setSubmitting(true);
    reportPanel.current?.scrollIntoView({ block: "start" });
    try {
      await startQuery(query, shop.id, shop.currency, shop.market);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <div className={styles.title}>
          <h1>财务分析</h1>
          <Tag color="blue">只读</Tag>
          {shop?.data_source === "demo" && <Tag>演示数据</Tag>}
        </div>
        <Space wrap size={10}>
          <Select
            aria-label="选择店铺" className={styles.shop}
            prefix={<ShopOutlined />} placeholder="选择店铺"
            options={data?.shops.map((s) => ({ value: s.id, label: s.name }))}
            value={shop?.id} onChange={(id) => load({ shop: id })}
            disabled={!data?.shops.length || submitting}
          />
          <DatePicker.RangePicker
            locale={zhCN} allowClear={false} disabled={!range || submitting}
            value={range ? [dayjs(range.start), dayjs(range.end)] : null}
            disabledDate={(day, info) =>
              (!!shop?.first && day.isBefore(shop.first, "day")) ||
              (!!shop?.last && day.isAfter(shop.last, "day")) ||
              (!!info.from && Math.abs(day.diff(info.from, "day")) >= 366)
            }
            onChange={(_, dates) => load({ shop: shop?.id, range: dates })}
          />
          <Button aria-label="刷新财务数据" title="刷新财务数据" icon={<ReloadOutlined />}
            onClick={() => load(filter)} disabled={!data} />
          <Button type="primary" icon={<FileTextOutlined />} loading={running}
            disabled={!data?.series.length} onClick={() => void generate()}>
            {running ? progress : run?.report ? "重新生成报告" : "生成财务报告"}
          </Button>
        </Space>
      </header>

      {failure ? (
        <Alert type="error" showIcon title="财务数据加载失败" description={failure}
          action={<Button onClick={() => load(filter)}>重试</Button>} />
      ) : !data ? (
        <Card><Skeleton active paragraph={{ rows: 7 }} /></Card>
      ) : !shop || !section ? (
        <Card><Empty description={shop ? "该店铺还没有日指标，请先完成数据同步和指标聚合。" : "当前租户没有店铺。"} /></Card>
      ) : (
        <>
          <div className={styles.caption}>
            <span>结算概览 · {shop.market} / {section.currency === "unavailable" ? shop.currency : section.currency}</span>
            <span>店铺当地下单日 · 数据截至 {shop.last}</span>
          </div>
          {data.series.length > 0 ? (
            <FinanceOverview section={section} series={data.series} />
          ) : (
            <Alert type="warning" showIcon title="所选日期无法汇总"
              description={section.unavailable?.period ?? section.unavailable?.currency ?? "请检查数据来源，或选择其他日期。"} />
          )}

          <div ref={reportPanel} className={styles.report}>
            <Card
              title={<Space wrap>财务报告<Tag color={running ? "processing" : run?.status === "completed" ? "green" : "default"}>{progress}</Tag></Space>}
              extra={run?.workflowId && (
                <Link href="/workspace" onClick={() => void openWorkflow(run.workflowId!)}>
                  查看运行过程
                </Link>
              )}
            >
              <div role="status" aria-live="polite">
                {running ? (
                  <Space><Tag color="processing">Finance Agent</Tag>{progress} · 已收到 {run?.log.length ?? 0} 个事件</Space>
                ) : run?.error ? (
                  <Alert type="error" showIcon title="报告生成失败" description={run.error} />
                ) : reports.length ? (
                  reports.map((item) => <FinanceReport key={item.task_key} section={item} />)
                ) : run ? (
                  <Alert type="warning" showIcon title="本次工作流未返回财务报告，请查看运行过程。" />
                ) : (
                  <div className={styles.note}>点击“生成财务报告”，查看所选期间的异常、核查建议和数据来源。不会执行退款或修改订单。</div>
                )}
              </div>
            </Card>
          </div>
        </>
      )}
    </main>
  );
}
