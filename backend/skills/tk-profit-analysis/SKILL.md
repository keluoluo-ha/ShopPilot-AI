---
name: tk-profit-analysis
description: 利润与结算成本分析
metadata:
  triggers: "利润 毛利 保本 财务结算 现金流 profit"
  agents: "finance analytics"
  reference_when: "保本"
  risk_level: L0
---

# 利润与结算成本分析



1. 确认店铺、币种、日期范围、订单范围，以及需求是单品、单日还是单月利润。
3. 查询店铺真实的收入、订单、退款、广告、成本和币种指标。
4. 只根据已有字段计算，清楚区分业务假设和店铺实测值。
5. 分别列出平台结算费用、可协商的供应链成本、退款和拒收成本、仓储成本、样品、广告及其他成本。
6. 核对总额并展示缺失字段，不得编造费用、利润率、现金流或税务结论。
涉及保本时读取[专项检查](references/check.md)。形成建议时使用[输出模板](templates/report.md)，沿用代理的结构化报告字段。仅输出分析或草案。

按订单与结算明细对齐币种和退款日期；按店铺实际合作条款核对达人佣金、样品和广告支出，避免重复扣费。区分开放合作与定向合作，按当地后台记录核实费率。[达人合作设置示例（美国站）](https://seller-us.tiktok.com/university/essay?knowledge_id=6837873164896001)
