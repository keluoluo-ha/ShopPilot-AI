import {
  ArrowDownOutlined, ArrowUpOutlined, DollarOutlined, FundOutlined,
  RollbackOutlined, ShoppingCartOutlined, WalletOutlined,
} from "@ant-design/icons";
import { Card, Segmented, Table, Tag } from "antd";
import type { EChartsOption } from "echarts";
import { useState } from "react";

import { Chart } from "@/components/chart";
import type { FinancePreview } from "@/lib/types";
import styles from "./page.module.css";

type Section = NonNullable<FinancePreview["section"]>;
type Series = FinancePreview["series"];
const numeric = (v?: string) => v != null && v.trim() !== "" && Number.isFinite(Number(v));
const value = (v?: string, digits = 2) =>
  numeric(v) ? Number(v).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }) : "—";
const rate = (v?: string) => numeric(v) ? (Number(v) * 100).toFixed(2) + "%" : "—";

function MiniTrend({ points }: { points: number[] }) {
  if (points.length < 2) return null;
  const low = Math.min(...points);
  const span = Math.max(...points) - low;
  const path = points.map((v, i) => `${i * 90 / (points.length - 1)},${span ? 27 - 24 * (v - low) / span : 15}`).join(" ");
  return (
    <svg width="84" height="30" viewBox="0 0 90 30" aria-hidden="true">
      <polygon points={`0,30 ${path} 90,30`} fill="currentColor" opacity=".08" />
      <polyline points={path} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
    </svg>
  );
}

function RevenueChart({ series, currency }: { series: Series; currency: string }) {
  const [mode, setMode] = useState("收入");
  const lines = mode === "收入"
    ? [{ key: "net_revenue", label: "净收入", color: "#2266e8" }, { key: "gmv", label: "GMV", color: "#0e9f98" }] as const
    : [{ key: "refund_amount", label: "退款金额", color: "#dc742d" }] as const;
  const option: EChartsOption = {
    tooltip: {
      trigger: "axis", confine: true,
      valueFormatter: (v) => value(String(v)) + " " + currency,
    },
    legend: { bottom: 0, icon: "circle", itemWidth: 9, itemHeight: 9, itemGap: 22 },
    grid: { left: 4, right: 12, top: 18, bottom: 42, containLabel: true },
    xAxis: {
      type: "category", data: series.map((row) => row.date),
      axisTick: { show: false }, axisLine: { lineStyle: { color: "#dce3ee" } },
      axisLabel: { color: "#64748b", formatter: (v: string) => v.slice(5), hideOverlap: true },
    },
    yAxis: {
      type: "value", splitNumber: 4, splitLine: { lineStyle: { color: "#e9edf4", type: "dashed" } },
      axisLabel: { color: "#64748b", formatter: (v: number) => v.toLocaleString("en-US", { notation: "compact" }) },
    },
    series: lines.map(({ key, label, color }, i) => ({
      name: label, type: "line", data: series.map((d) => Number(d[key])),
      symbol: "circle", symbolSize: 6, showSymbol: series.length <= 16,
      itemStyle: { color }, lineStyle: { width: 2.5, type: i ? "dashed" : "solid" },
      areaStyle: i ? undefined : {
        color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [
          { offset: 0, color: color + "40" }, { offset: 1, color: color + "03" },
        ] },
      },
    })),
  };
  return (
    <Card title={`每日趋势 · ${currency}`} extra={
      <Segmented options={["收入", "退款"]} value={mode} onChange={setMode} />
    }>
      <Chart height={248} option={option} />
    </Card>
  );
}

function Comparison({ label, current, previous, percent = false }: {
  label: string; current?: string; previous?: string; percent?: boolean;
}) {
  const format = percent ? rate : value;
  const comparable = numeric(current) && numeric(previous);
  const delta = Number(current) - Number(previous);
  const scale = Math.max(Math.abs(Number(current) || 0), Math.abs(Number(previous) || 0));
  return (
    <div className={styles.comparison}>
      <div className={styles.row}>
        <strong>{label}</strong>
        {comparable && delta !== 0 && (
          <span className={(percent ? delta > 0 : delta < 0) ? styles.warning : styles.good}>
            {delta > 0 ? <ArrowUpOutlined /> : <ArrowDownOutlined />}
            {percent ? `${(Math.abs(delta) * 100).toFixed(2)} 个百分点` : value(String(Math.abs(delta)))}
          </span>
        )}
        {comparable && delta === 0 && <span>持平</span>}
      </div>
      {[current, previous].map((v, i) => (
        <div key={i} className={styles.barRow}>
          <span>{i ? "上期" : "本期"}</span>
          <div className={styles.track}>
            {numeric(v) && <div style={{
              width: `${scale ? Math.abs(Number(v)) / scale * 100 : 0}%`,
              background: i ? "#cdd9ea" : percent ? "#db853c" : "#3778ed",
            }} />}
          </div>
          <b>{format(v)}</b>
        </div>
      ))}
    </div>
  );
}

export function FinanceOverview({ section, series }: { section: Section; series: Series }) {
  const { metrics: m, unavailable: missing = {}, products = [], anomalies = [] } = section;
  const currency = section.currency ?? "";
  const cards = [
    { key: "gmv", label: "成交总额", icon: <DollarOutlined />, color: "#2363dc", note: "GMV · 非取消订单" },
    { key: "net_revenue", label: "净收入", icon: <WalletOutlined />, color: "#00877a", note: "已扣除折扣与退款" },
    { key: "refund_amount", label: "退款金额", icon: <RollbackOutlined />, color: "#c56520", note: `退款率 ${rate(m.refund_rate)}` },
    { key: "paid_orders", label: "有效订单", icon: <ShoppingCartOutlined />, color: "#6852c7", note: `退款订单 ${value(m.refunded_orders, 0)} 笔` },
  ] as const;
  return (
    <>
      <div aria-label="结算概览" className={styles.kpis}>
        {cards.map(({ key, label, icon, color, note }) => (
          <div className={styles.kpi} key={key} style={{ color }}>
            <div className={styles.row}>
              <span className={styles.label}>{label}</span>
              <span className={styles.icon}>{icon}</span>
            </div>
            <strong title={m[key]}>{value(m[key], key === "paid_orders" ? 0 : 2)}
              <small>{key === "paid_orders" ? "笔" : currency}</small>
            </strong>
            <div className={styles.row}>
              <span className={styles.note}>{note}</span>
              <MiniTrend points={series.map((d) => Number(d[key]))} />
            </div>
          </div>
        ))}
      </div>
      <div className={styles.grid}>
        <RevenueChart series={series} currency={currency} />
        <Card title="现金流风险" extra={
          anomalies.length > 0 ? <Tag color="orange">{anomalies.length} 项需关注</Tag> : <Tag>经营指标</Tag>
        }>
          <Comparison label={`净收入 · ${currency}`} current={m.net_revenue} previous={m.previous_net_revenue} />
          <Comparison label="退款订单占比" current={m.refund_rate} previous={m.previous_refund_rate} percent />
          <div className={styles.note}>
            {missing.comparison ?? "上期为相邻等长时段"}。{missing.payout_risk ?? "请核对实际回款记录"}。
          </div>
        </Card>
      </div>
      <div className={styles.grid}>
        <Card title="商品毛利" extra={<Tag>按商品 ID 展示</Tag>}>
          <div className={styles.explain}>
            <FundOutlined /> {missing.gross_profit ?? "暂无毛利排名"}。商品收入为退款前金额，退款按订单内不同商品均摊。
          </div>
          <Table
            size="small" rowKey="product_id" dataSource={products}
            pagination={{ pageSize: 5, hideOnSinglePage: true, showSizeChanger: false }}
            scroll={{ x: 520 }} locale={{ emptyText: missing.products ?? "暂无商品数据" }}
            columns={[
              { title: "商品", ellipsis: true, render: (_, p) => p.title || `商品 #${p.product_id}` },
              { title: "销量", width: 74, align: "right", dataIndex: "units", sorter: (a, b) => a.units - b.units },
              { title: "退款前收入", width: 142, align: "right", dataIndex: "revenue_before_refunds",
                render: (v: string) => value(v), sorter: (a,b) => Number(a.revenue_before_refunds) - Number(b.revenue_before_refunds) },
              { title: "分摊退款", width: 113, align: "right", dataIndex: "allocated_refund", render: (v: string) => value(v) },
              { title: "毛利", width: 65, align: "right", render: () => "—" },
            ]}
          />
          <div className={styles.note}>单位 {currency} · 最多展示 20 件商品</div>
        </Card>
        <div className={styles.stack}>
          <Card title="平台费用拆分">
            {[["平台费", "platform_fee"], ["佣金", "commission"], ["物流成本", "shipping_cost"]].map(([label, key]) => (
              <div className={styles.detail} key={key}>
                <span>{label}</span>
                {numeric(m[key]) ? <b>{value(m[key])} {currency}</b> : <span className={styles.note}>{missing[key] ?? "数据不可用"}</span>}
              </div>
            ))}
          </Card>
          <Card title="退款成本分析">
            <div className={styles.detail}><span>退款金额</span><b>{value(m.refund_amount)} {currency}</b></div>
            <div className={styles.detail}><span>退款订单</span><b>{value(m.refunded_orders, 0)} / {value(m.paid_orders, 0)} 笔</b></div>
            <div className={styles.note}>{missing.refund_cost && `${missing.refund_cost}。`}退款已从净收入扣除。</div>
          </Card>
        </div>
      </div>
    </>
  );
}
