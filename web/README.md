# SellerOS Web (Phase 1D Dashboard)

Next.js + TypeScript + Ant Design + ECharts 前端。

## 运行

```bash
cd web
npm install
npm run dev     # http://localhost:3000
```

后端需要同时运行在 `http://localhost:8000`（`uvicorn apps.api.main:app --reload`）。

## 配置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `NEXT_PUBLIC_API_BASE` | `http://localhost:8000/api/v1` | 后端 API 地址 |
| `NEXT_PUBLIC_DEMO_TENANT` | `1` | Demo 租户 ID（JWT 上线前的临时 Header） |

## 页面

| 路径 | 内容 |
|---|---|
| `/` | Overview：KPI、GMV/订单趋势、币种拆分 |
| `/products` | Product Analytics：AOV 趋势、店铺×日期排行 |
| `/analyst` | AI Business Analyst：自然语言提问 → 计划/证据/报告 |
| `/workspace` | Agent Workspace：任务 DAG、实时 SSE 事件、工具审计、评估、报告 |
| `/reports` | Daily Reports：历史 Workflow 与报告产物 |

## 数据原则

所有数字来自后端真实查询（Semantic Layer / Workflow Trace）。请求失败或数据缺失时页面显式提示"数据不可用"，绝不显示编造的数字。
