"use client";

import { Alert, Card, Empty, Skeleton, Typography } from "antd";

// Every page that shows numbers uses this wrapper so a backend failure or
// missing data renders an explicit message - never an invented figure.
export function DataPanel({
  title,
  loading,
  error,
  empty,
  extra,
  children,
}: {
  title: React.ReactNode;
  loading?: boolean;
  error?: string | null;
  empty?: boolean;
  extra?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <Card title={title} extra={extra}>
      {loading ? (
        <Skeleton active paragraph={{ rows: 5 }} />
      ) : error ? (
        <Alert type="warning" showIcon message="数据不可用" description={error} />
      ) : empty ? (
        <Empty description="暂无数据" />
      ) : (
        children
      )}
    </Card>
  );
}

export function DemoTag() {
  return (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
      Demo 数据
    </Typography.Text>
  );
}

export function formatMoney(value: string | number, currency = "THB"): string {
  const n = Number(value);
  if (!Number.isFinite(n)) return "-";
  return `${currency} ${n.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
}
