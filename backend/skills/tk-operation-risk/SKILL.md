---
name: tk-operation-risk
description: 退款拒收与履约风险排查
metadata:
  triggers: "拒收 仓储费 退款风险 履约风险 库存风险"
  agents: "operations analytics"
  reference_when: "拒收"
  risk_level: L0
---

# 退款拒收与履约风险排查



1. 确认市场、店铺、时间范围、商品和风险类型。
3. 查询真实订单、退款、库存、履约和仓储指标。
4. 将风险归类为平台、商家责任、仓库、物流、库存、达人、内容或数据覆盖范围问题。
5. 对照公开平台规则和实际指标，确定下一项人工复核事项。
6. 输出严重程度、依据、可能原因、检查项和人工处理方案。
涉及拒收时读取[专项检查](references/check.md)。形成建议时使用[输出模板](templates/report.md)，沿用代理的结构化报告字段。仅输出分析或草案。

先记录受影响站点、订单状态、事件时间和后台通知，再到当地卖家学院查对应政策的适用范围和生效日期。报告附条款链接及待核实事项，跨站点案例仅作排查线索。[卖家学院](https://seller.tiktokglobalshop.com/university/)
