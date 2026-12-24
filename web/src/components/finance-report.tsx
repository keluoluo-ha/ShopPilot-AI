import { Collapse, Table, Tag, Typography } from "antd";

import type { WorkflowSection } from "@/lib/types";

export function FinanceReport({ section }: { section: WorkflowSection }) {
  const gaps = [...new Set(Object.values(section.unavailable ?? {}))];
  const refs = section.evidence_refs ?? [];
  const summary = section.summary.split("\nunavailable：")[0];
  return (
    <div style={{ overflowWrap: "anywhere" }}>
      <Typography.Paragraph style={{ whiteSpace: "pre-line" }}>
        <Tag color="blue">财务分析 · 只读</Tag>{summary}
      </Typography.Paragraph>
      {section.anomalies?.map(({ signal, reason }) => (
        <Typography.Paragraph key={signal}>
          <Tag color="orange">{signal}</Tag>{reason}
        </Typography.Paragraph>
      ))}
      {!!section.products?.length && (
        <Table
          size="small"
          rowKey="product_id"
          dataSource={section.products}
          pagination={false}
          scroll={{ x: 460 }}
          columns={[
            { title: "商品 ID", dataIndex: "product_id" },
            { title: "销量", dataIndex: "units" },
            { title: "退款前收入", dataIndex: "revenue_before_refunds" },
            { title: "分摊退款", dataIndex: "allocated_refund" },
          ]}
        />
      )}
      {gaps.length > 0 && (
        <Typography.Paragraph type="secondary" style={{ marginTop: 8 }}>
          <Typography.Text strong>数据限制　</Typography.Text>{gaps.join("。")}。
        </Typography.Paragraph>
      )}
      {section.recommendations.length > 0 && (
        <>
          <Typography.Text strong>人工核查建议</Typography.Text>
          <ul style={{ paddingInlineStart: 20, marginTop: 6 }}>
            {section.recommendations.map(({ action, rationale }) => (
              <li key={action}>{action}。{rationale}</li>
            ))}
          </ul>
        </>
      )}
      {refs.length > 0 && (
        <Collapse
          size="small"
          items={[{
            key: "evidence",
            label: `统计口径与数据来源（${refs.length}）`,
            children: (
              <>
                {[...new Set(section.findings.map((item) => item.claim))].map((claim) => (
                  <Typography.Paragraph key={claim}>{claim}</Typography.Paragraph>
                ))}
                {refs.map((ref) => <div key={ref}><Typography.Text code>{ref}</Typography.Text></div>)}
              </>
            ),
          }]}
        />
      )}
    </div>
  );
}
