# SellerOS

SellerOS 是面向 TikTok Shop 东南亚跨境卖家的多 Agent 商业智能系统。它把店铺数据、指标查询、商品分析、内容生产、视频任务、财务分析和每日报告放在同一套工作流中。

当前项目以 Demo/Mock 数据为默认运行方式，支持在配置完成后接入真实 TikTok Shop、Seedance、搜索服务和飞书通知。

## 架构总览

![SellerOS 当前项目架构图](docs/assets/selleros-architecture.png)

可编辑的架构图源文件位于 [docs/architecture-assets/selleros-architecture.svg](docs/architecture-assets/selleros-architecture.svg)。重新生成命令如下：

```bash
python scripts/generate_architecture_diagram.py
node scripts/render_architecture.cjs
```

## 已完成能力

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 1A–1E | FastAPI、PostgreSQL、Redis、OAuth、同步、指标、Supervisor、Dashboard、日报和通知 | ✅ |
| Phase 1.5 | Demo 全链路验收、SSE Workflow、Benchmark | ✅ |
| Phase 3A | Content、Influencer、Ads Agent 与内容工具链 | ✅ |
| Phase 3B | Mock 视频任务、Content API、Growth Studio | ✅ |
| Phase 3C | Seedance 创建、状态查询和视频下载适配器 | ✅ 默认 Mock，真实账号待联调 |
| Phase 3D–3E | Growth Studio 完整闭环与内容质量 Benchmark | ✅ |
| Phase 4A–4D | Finance Agent、财务只读工具、工作流报告、Finance Dashboard | ✅ |
| Phase 4E | Finance Benchmark 与最终验收 | ✅ |
| Phase 5 | TK 运营手册 PostgreSQL 知识库，Analytics 独占 `search_knowledge` | ✅ 代码与 Benchmark 完成；PG 实导入待 Docker 恢复后补跑 |

## 主要页面

- `/` 经营概览
- `/products` 商品分析
- `/analyst` AI 经营问答
- `/workspace` Agent 工作台、SSE 事件、Trace 和工具审计
- `/content` Growth Studio 内容方案与视频任务
- `/finance` 财务只读分析看板
- `/reports` 每日报告和通知记录

## 9 个 Agent

系统当前注册 9 个 Agent，并由 Supervisor 统一识别意图、规划任务、调度 DAG、评估结果和汇总报告：

| Agent | 职责 |
|---|---|
| `supervisor` | 总控、意图识别、规划、调度、评估和汇总 |
| `analytics` | 店铺指标、趋势、异常和 GMV 分析；独占 PostgreSQL 手册知识检索 `search_knowledge` |
| `product` | 商品、SKU、库存和商品诊断 |
| `research` | 市场、类目背景和 Web 检索 |
| `operations` | 订单、退货、库存和物流风险 |
| `content` | 短视频脚本、分镜和爆款结构 |
| `influencer` | 达人类型、合作角度和优先级 |
| `ads` | 广告标题、钩子、创意角度和风险 |
| `finance` | 结算、费用、退款成本和现金流的只读分析 |

## 技术结构

- 后端：Python、FastAPI、SQLAlchemy Async、LangGraph、Celery
- 前端：Next.js App Router、TypeScript、Ant Design、ECharts
- 数据：PostgreSQL、pgvector、Redis
- 编排：Supervisor、Planner、Evaluator、有限次 Replanner
- 外部适配：TikTok Shop、Seedance、搜索服务、飞书通知
- 安全边界：租户范围、工具白名单、只读查询、参数校验、请求追踪和数据缺失标记

## 本地运行

```bash
docker compose up -d postgres redis
alembic upgrade head
python -m database.seeds.seed_demo
uvicorn apps.api.main:app --reload
```

另开终端启动前端：

```bash
cd web
npm install
npm run dev
```

默认地址：

- API：<http://localhost:8000/api/v1>
- Web：<http://localhost:3000>
- 健康检查：<http://localhost:8000/api/v1/health>

日报任务需要时可以额外启动：

```bash
celery -A backend.workers.celery_app:celery_app worker -l info
celery -A backend.workers.celery_app:celery_app beat -l info
```

## 配置说明

配置模板见 [.env.example](.env.example)。本地密钥放在 `.env`，不要提交到 Git。

- `TIKTOK_SHOP_PROVIDER=mock` 使用本地演示数据
- `VIDEO_PROVIDER=mock` 使用 Mock 视频任务
- `NOTIFICATION_PROVIDER=mock` 记录通知而不发送外部消息
- `NEXT_PUBLIC_API_BASE` 配置前端 API 地址
- `NEXT_PUBLIC_DEMO_TENANT` 选择演示租户

Seedance 真实模式需要配置 `VIDEO_PROVIDER=seedance`、`SEEDANCE_API_KEY` 和 `SEEDANCE_MODEL`。真实视频任务可能产生费用，默认配置不会调用付费服务。

## 验证命令

```bash
\.venv\Scripts\python.exe -m pytest tests/unit -q
\.venv\Scripts\python.exe -m ruff check .
\.venv\Scripts\python.exe -m mypy backend apps database
\.venv\Scripts\python.exe -m scripts.benchmark --out artifacts/benchmark/report_phase4_final.json
cd web
npm run lint
npx tsc --noEmit
npm run build
```

当前验收结果：单元测试 190 passed，Benchmark 68/68 passed（含手册知识库 `handbook_knowledge` 5/5），Ruff（本次范围）和 Mypy 均通过。完整集成测试与手册 PostgreSQL 实导入需要本机 Docker PostgreSQL 和 Redis 正常运行。

手册导入（PostgreSQL 启动并 `alembic upgrade head` 后）：

```bash
python -m scripts.import_handbook --tenant-id 1
```

## 数据和财务原则

系统对缺失数据统一标记为 `unavailable`，不会虚构费用、毛利、回款或平台账单。Finance 页面只做只读分析，报告中的建议不会自动改价、补货、发券、退款或写入 ERP/WMS。

## 当前边界

- TikTok Shop 真实接口需要官方凭据和 endpoint 配置后联调
- Seedance 真实接口需要已开通的模型和密钥
- 当前租户识别使用 `X-Tenant-ID`，正式上线需要 JWT 或其他正式认证
- 真实平台账单、商品进货成本和回款流水未接入时，相关财务指标会显示不可用
- 受控写操作、HITL 审批、Customer Agent 和 Operations 自动执行暂不包含在当前版本

## 文档

- [项目架构说明](docs/ARCHITECTURE.md)
- [Agent 设计](docs/AGENT_DESIGN.md)
- [API 与外部服务接入](docs/API_INTEGRATION.md)
- [数据库设计](docs/DATABASE_DESIGN.md)
- [PRD 产品需求文档](docs/PRD_产品需求文档.md)
- [开发路线图](docs/ROADMAP.md)

## 许可证

当前仓库未声明开源许可证，使用和分发前请先确认项目所有者的授权范围。
