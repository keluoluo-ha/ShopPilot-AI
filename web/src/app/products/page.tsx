"use client";

import { Col, Row, Table, Tag, Typography } from "antd";
import type { EChartsOption } from "echarts";
import { useEffect, useState } from "react";

import { Chart } from "@/components/chart";
import { DataPanel, DemoTag } from "@/components/data-panel";
import { api } from "@/lib/api";
import type { MetricsQueryResult } from "@/lib/types";

// Ranking by the semantic view keeps the UI on the same numbers as the backend.
const RANK_SQL = `SELECT shop_id, metric_date, gmv, units_sold, paid_orders
FROM semantic.order_daily ORDER BY gmv DESC LIMIT 20`;
const CONVERSION_SQL = `SELECT metric_date, gmv, paid_orders,
CASE WHEN paid_orders = 0 THEN 0 ELSE ROUND(gmv / paid_orders, 2) END AS aov
FROM semantic.order_daily ORDER BY metric_date`;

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

export default function ProductsPage() {
  const [rank, setRank] = useState<MetricsQueryResult | null>(null);
  const [conversion, setConversion] = useState<MetricsQueryResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [r, c] = await Promise.all([api.querySql(RANK_SQL), api.querySql(CONVERSION_SQL)]);
        if (!cancelled) {
          setRank(r);
          setConversion(c);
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

  const rankRows = rowsToObjects(rank);
  const conversionRows = rowsToObjects(conversion);

  const aovOption: EChartsOption = {
    tooltip: { trigger: "axis" },
    grid: { left: 60, right: 30, top: 30, bottom: 40 },
    xAxis: { type: "category", data: conversionRows.map((r) => String(r.metric_date)) },
    yAxis: { type: "value", name: "AOV" },
    series: [
      {
        type: "line",
        smooth: true,
        data: conversionRows.map((r) => Number(r.aov ?? 0)),
        itemStyle: { color: "#46515a" },
      },
    ],
  };

  const columns = [
    { title: "店铺", dataIndex: "shop_id", key: "shop_id" },
    { title: "日期", dataIndex: "metric_date", key: "metric_date" },
    { title: "GMV", dataIndex: "gmv", key: "gmv" },
    { title: "售出件数", dataIndex: "units_sold", key: "units_sold" },
    { title: "订单", dataIndex: "paid_orders", key: "paid_orders" },
  ];

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        商品与店铺 <DemoTag />
      </Typography.Title>
      <Row gutter={[16, 16]}>
        <Col span={24}>
          <DataPanel
            title="日均客单价（AOV）趋势"
            loading={loading}
            error={error}
            empty={!conversionRows.length}
            extra={<Tag>口径：GMV / 有效订单数</Tag>}
          >
            <Chart option={aovOption} />
          </DataPanel>
        </Col>
        <Col span={24}>
          <DataPanel
            title="店铺 × 日期 GMV 排行"
            loading={loading}
            error={error}
            empty={!rankRows.length}
            extra={<Tag>来源：semantic.order_daily</Tag>}
          >
            <Table
              size="small"
              rowKey={(r) => `${r.shop_id}-${r.metric_date}`}
              scroll={{ x: 540 }} columns={columns}
              dataSource={rankRows}
              pagination={{ pageSize: 10 }}
            />
          </DataPanel>
        </Col>
      </Row>
    </>
  );
}
