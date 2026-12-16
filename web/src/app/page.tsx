"use client";

import { Col, Row, Statistic, Tag, Typography } from "antd";
import type { EChartsOption } from "echarts";
import { useEffect, useState } from "react";

import { Chart } from "@/components/chart";
import { DataPanel, DemoTag, formatMoney } from "@/components/data-panel";
import { api } from "@/lib/api";
import type { MetricsQueryResult } from "@/lib/types";

// Analytics pages only ever SELECT from whitelisted semantic views.
const DAILY_SQL = `SELECT metric_date, SUM(gmv) AS gmv, SUM(paid_orders) AS paid_orders
FROM semantic.order_daily GROUP BY metric_date ORDER BY metric_date`;
const CURRENCY_SQL = `SELECT currency, SUM(gmv) AS gmv FROM semantic.order_daily GROUP BY currency ORDER BY gmv DESC`;

function rowsToObjects(result: MetricsQueryResult | null): Record<string, string | number | null>[] {
  if (!result) return [];
  // The API returns rows as objects keyed by column; tolerate array rows too.
  return result.rows.map((row) => {
    if (row !== null && typeof row === "object" && !Array.isArray(row)) {
      return row as unknown as Record<string, string | number | null>;
    }
    const values = Array.isArray(row) ? row : [];
    return Object.fromEntries(
      result.columns.map((col, i) => [col, values[i] ?? null]),
    ) as Record<string, string | number | null>;
  });
}

export default function OverviewPage() {
  const [daily, setDaily] = useState<MetricsQueryResult | null>(null);
  const [category, setCategory] = useState<MetricsQueryResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [d, c] = await Promise.all([api.querySql(DAILY_SQL), api.querySql(CURRENCY_SQL)]);
        if (!cancelled) {
          setDaily(d);
          setCategory(c);
        }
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

  const dailyRows = rowsToObjects(daily);
  const categoryRows = rowsToObjects(category);
  const totalGmv = dailyRows.reduce((sum, r) => sum + Number(r.gmv ?? 0), 0);
  const totalOrders = dailyRows.reduce((sum, r) => sum + Number(r.paid_orders ?? 0), 0);
  const avgDaily = dailyRows.length ? totalGmv / dailyRows.length : 0;

  const trendOption: EChartsOption = {
    tooltip: { trigger: "axis" },
    legend: { data: ["GMV", "Paid orders"] },
    grid: { left: 60, right: 40, top: 40, bottom: 40 },
    xAxis: { type: "category", data: dailyRows.map((r) => String(r.metric_date)) },
    yAxis: [
      { type: "value", name: "GMV" },
      { type: "value", name: "Orders" },
    ],
    series: [
      {
        name: "GMV",
        type: "line",
        smooth: true,
        areaStyle: { opacity: 0.15 },
        data: dailyRows.map((r) => Number(r.gmv ?? 0)),
      },
      {
        name: "Paid orders",
        type: "bar",
        yAxisIndex: 1,
        data: dailyRows.map((r) => Number(r.paid_orders ?? 0)),
      },
    ],
  };

  const categoryOption: EChartsOption = {
    tooltip: { trigger: "item" },
    xAxis: { type: "category", data: categoryRows.map((r) => String(r.currency ?? "n/a")) },
    yAxis: { type: "value" },
    series: [
      {
        type: "bar",
        data: categoryRows.map((r) => Number(r.gmv ?? 0)),
        itemStyle: { color: "#1677ff" },
      },
    ],
  };

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        Overview <DemoTag />
      </Typography.Title>
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={8}>
          <DataPanel title="累计 GMV" loading={loading} error={error}>
            <Statistic value={totalGmv} precision={2} suffix="THB" />
          </DataPanel>
        </Col>
        <Col xs={24} sm={8}>
          <DataPanel title="付费订单" loading={loading} error={error}>
            <Statistic value={totalOrders} />
          </DataPanel>
        </Col>
        <Col xs={24} sm={8}>
          <DataPanel title="日均 GMV" loading={loading} error={error}>
            <Statistic value={avgDaily} precision={2} suffix="THB" />
          </DataPanel>
        </Col>
        <Col span={24}>
          <DataPanel title="GMV 与订单趋势" loading={loading} error={error} empty={!dailyRows.length}>
            <Chart option={trendOption} />
          </DataPanel>
        </Col>
        <Col span={24}>
          <DataPanel
            title="按币种 GMV"
            loading={loading}
            error={error}
            empty={!categoryRows.length}
            extra={<Tag>来源：semantic.order_daily</Tag>}
          >
            <Chart option={categoryOption} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              最高币种 {formatMoney(categoryRows[0]?.gmv ?? 0, String(categoryRows[0]?.currency ?? "THB"))}
            </Typography.Text>
          </DataPanel>
        </Col>
      </Row>
    </>
  );
}
