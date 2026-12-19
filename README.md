# SellerOS 总览

SellerOS 是一个面向 TikTok Shop 东南亚跨境卖家的多 Agent 商业智能操作系统。仓库根目录是 Python 后端（`apps/api`、`backend`、`database`），前端位于 `web/`。

## 系统架构

![SellerOS 项目架构图](docs/assets/selleros-architecture.png)

## Phase 1 状态

| 阶段 | 内容 | 状态 |
|---|---|---|
| 1A | FastAPI / PostgreSQL(pgvector) / Redis / ModelRouter / Mock 适配器 | ✅ |
| 1B | OAuth / 同步 / Semantic Layer / 指标聚合 | ✅ |
| 1C | LangGraph Supervisor / 4 个领域 Agent / Tool Gateway / Trace | ✅ |
| 1D | Next.js Dashboard / Agent Workspace / SSE | ✅ |
| 1E | Celery Beat 日报 / 报告持久化 / 飞书 Mock 通知 | ✅ |
| 1.5 | Demo 全链路验收：127 测试 / 54 Benchmark / 前端构建 / SSE Workflow | ✅ |
| 3A | Content / Influencer / Ads Agent + Mock 内容工具链 | ✅ |
| 3B | Mock 视频任务状态机 / Content API / Growth Studio | ✅ |
| 3C | [Seedance 视频创建、状态查询与下载](docs/ROADMAP.md#本地配置)（默认 Mock） | 离线验证通过，待真实账号联调 |

## 关键入口

- API：`uvicorn apps.api.main:app --reload`（`http://localhost:8000/api/v1`）
- 前端：`cd web && npm run dev`（`http://localhost:3000`）
- Celery Worker：`celery -A backend.workers.celery_app:celery_app worker -l info`
- Celery Beat：`celery -A backend.workers.celery_app:celery_app beat -l info`
- 迁移：`alembic upgrade head`
- 种子：`python -m database.seeds.seed_demo`

## 配置

- `config/reports.yaml`：日报计划（租户 / 市场 / 本地时间）与预警阈值。
- `.env`：`NOTIFICATION_PROVIDER=feishu` 且 `FEISHU_WEBHOOK_URL=...` 时真实推送飞书；否则始终 Mock。
- 前端 `web/.env.local`：`NEXT_PUBLIC_API_BASE`、`NEXT_PUBLIC_DEMO_TENANT`。

## 验证

```bash
pytest -q                 # 134 tests
ruff check .
mypy backend apps database
python -m scripts.benchmark --out artifacts/benchmark/report.json   # 58/58
cd web && npm run lint && npm run build
```

数据缺失一律显示 `unavailable`，绝不编造数字。当前商家数据为 Demo Mock；真实 TikTok Shop 接入需补齐官方文档的 endpoint 配置与凭据。
