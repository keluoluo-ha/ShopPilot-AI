# SellerOS 开发路线（Phase 1）

- **版本：** Phase 1（v1.0 草案）
- **状态：** 待审阅
- **阶段划分：** 1A 基础设施 → 1B 数据接入 → 1C 多 Agent → 1D Dashboard → 1E 日报与通知

每个阶段都遵循：**设计 → 实现 → 测试 → 更新文档 → 验收**，每个模块结束后系统都必须保持可运行。

---

## Phase 1A：基础设施

### 目标
可运行的工程骨架：Monorepo、FastAPI、PostgreSQL（含 pgvector）、Redis、Docker Compose、基础数据模型、ModelRouter、Mock TikTok Shop 适配器。

### 任务清单
| # | 任务 | 产出 |
|---|---|---|
| 1A-1 | Git 仓库初始化、`.gitignore`、`.env.example`、`pyproject.toml`（uv）、ruff/mypy/pytest 配置 | 工程脚手架 |
| 1A-2 | `compose.yaml`：postgres(pgvector)、redis、adminer/tools profile | 可运行的基础设施 |
| 1A-3 | FastAPI app factory、配置（`pydantic-settings`）、结构化日志、统一错误响应、请求 ID 中间件 | `apps/api`、`backend/core` |
| 1A-4 | PostgreSQL 的 Engine/Session（asyncpg）；健康检查端点检查数据库与 Redis | `backend/core/db.py` |
| 1A-5 | 单一 Alembic 环境（PostgreSQL），首个迁移包含扩展与 Schema 初始化 | `database/migrations` |
| 1A-6 | 基础模型：identity、ecommerce（最小集）、integration 日志表 | `database/models` |
| 1A-7 | 带租户范围的 Repository + 测试 | `database/repositories` |
| 1A-8 | Demo 种子脚本（泰/越店铺、商品、订单、库存、退货） | `database/seeds` |
| 1A-9 | ModelRouter：别名注册表、OpenAI 兼容基类、Qwen/DeepSeek/GLM 适配器、Fake Provider、重试/降级/用量统计 | `backend/services/model_router` |
| 1A-10 | Mock TikTok Shop 适配器 + Fixture + 适配器 ABC | `backend/integrations/tiktok_shop` |
| 1A-11 | README、`docs/` 规划文档、运行说明 | 文档 |
| 1A-12 | 单元 + 集成测试，完整本地运行验证 | tests |

### 验收标准
- [ ] `docker compose up -d` 启动 PostgreSQL（pgvector）和 Redis，状态全部 healthy。
- [ ] `uv sync` 安装依赖；`uv run pytest` 离线单元测试全部通过。
- [ ] `GET /api/v1/health` 返回应用、PostgreSQL、Redis 状态。
- [ ] `alembic upgrade head` 成功；种子脚本幂等。
- [ ] ModelRouter 能解析别名、失败时降级、记录用量（FakeProvider + respx 测试）。
- [ ] Mock 适配器返回泰/越 Demo 数据，并标注 `demo_data: true`。
- [ ] 代码中无密钥；lint 与类型检查通过。

### 1A 风险
- pgvector 镜像标签在 Docker Hub 上是否可用（使用官方 `pgvector/pgvector:pg16`）。
- asyncpg 与 SQLAlchemy 2.0 异步接口的兼容性（安装时验证）。
- 缺少 Qwen/DeepSeek API Key → 测试必须能只靠 FakeProvider 运行。

---

## Phase 1B：数据接入

### 目标
真实数据接入路径：OAuth 流程、店铺数据同步、Semantic Layer、指标计算。

### 任务清单
| # | 任务 | 产出 |
|---|---|---|
| 1B-1 | OAuth 授权/回调端点、state 校验、Token 加密存储 | `backend/integrations/tiktok_shop/oauth.py` |
| 1B-2 | 签名请求客户端（按官方文档 HMAC） | `real.py` |
| 1B-3 | 同步服务：店铺、商品、订单、库存、退货；游标 + 幂等写入 | `backend/services/sync` |
| 1B-4 | 同步任务表 + Celery 任务接入 | `backend/workers` |
| 1B-5 | Semantic Layer：指标注册表、YAML 定义、编译为 SQL 视图 | `backend/services/semantic_layer` |
| 1B-6 | 只读查询执行器（白名单视图、租户过滤、行数限制、超时） | `backend/services/query` |
| 1B-7 | 聚合任务 → daily_shop_metrics / daily_product_metrics | `backend/services/metrics` |
| 1B-8 | Webhook 端点 + 事件存储 | `backend/api/v1/endpoints/webhooks.py` |
| 1B-9 | 测试：契约、同步幂等、指标正确性、租户隔离 | tests |

### 验收标准
- [x] OAuth 回调加密存储 Token（Mock 路径完整测试）。
- [x] 同步幂等：执行两次不会产生重复数据。
- [x] Semantic Layer 中每个指标都有已知输入的单元测试。
- [x] 只读执行器能拦截非白名单 SQL 和跨租户访问。
- [x] 日聚合结果与从原始数据重算的结果一致。
- [x] 若真实 API 不可用，Mock 路径满足全部测试，文档明确说明状态。

### 1B 实现状态（2026-12-13）
- **已完成并在 Mock 路径下验证：** OAuth（state 单次有效、AES-256-GCM Token 加密）、HMAC 签名客户端（端点路径全部外置到 `config/tiktok_shop_endpoints.yaml`，未填写时抛 `NotConfiguredError`）、幂等同步服务（游标记录在 `sync_jobs`）、Celery 任务、Semantic Layer（YAML 指标 → `semantic` 视图）、只读查询执行器（白名单 + 强制租户过滤 + 行数上限 + 语句超时）、日聚合（`daily_shop_metrics` / `daily_product_metrics`）、Webhook（验签 + 幂等入库）。
- **未验证：** 真实 TikTok Shop Partner API 调用。官方接口地址、参数和响应结构必须以官方文档为准，当前配置为空，`TIKTOK_SHOP_PROVIDER=real` 时相关调用会明确报错而不是猜测。
- **测试：** `71 passed`（单元 62 + 集成 9），ruff/mypy strict 全部通过。

---

## Phase 1C：多 Agent

### 目标
Supervisor + Analytics/Product/Research/Operations，动态 DAG、并行执行、共享状态、Evaluator、Replanner、Checkpoint/Resume。

### 任务清单
| # | 任务 | 产出 |
|---|---|---|
| 1C-1 | `SellerOSState`、任务模型、Reducer | `backend/orchestration/state.py` |
| 1C-2 | DAG 校验器（环路、深度、数量、白名单）+ 测试 | `orchestration/dag.py` |
| 1C-3 | Planner 节点 + `PlanSchema` | `backend/agents/supervisor/planner.py` |
| 1C-4 | Supervisor 图（意图 → 计划 → 分发 → 收集 → 评估 → 重规划 → 整合） | `orchestration/supervisor.py` |
| 1C-5 | Tool Gateway：Registry、权限策略、执行器、审计（L0/L1） | `backend/tools` |
| 1C-6 | Analytics Agent 子图 + 工具 | `backend/agents/analytics` |
| 1C-7 | Product Agent 子图 + 工具 | `backend/agents/product` |
| 1C-8 | Research Agent 子图 + 搜索适配器 | `backend/agents/research` |
| 1C-9 | Operations Agent 子图 + 工具 | `backend/agents/operations` |
| 1C-10 | Evaluator（规则 + LLM Judge）、有界 Replanner | `orchestration/evaluator.py` |
| 1C-11 | Checkpointer（MySQL）+ resume/cancel API | `orchestration/checkpoint.py` |
| 1C-12 | Workflow 持久化：运行、消息、工具调用、评估、事件 | `backend/services/workflows` |
| 1C-13 | SSE 事件流 + Trace 端点 | `api/v1/endpoints/workflows.py` |
| 1C-14 | 用录制 LLM Trace 的 Workflow 测试；Agent 契约测试 | tests |

### 验收标准
- [ ] Demo 3 问题在 Mock 模式下端到端完成，产出带证据的报告。
- [ ] 并行分支不丢结果（强制交错写入的 Reducer 测试）。
- [ ] 非法计划（环路/重复/未知 Agent）被确定性拒绝。
- [ ] 评估失败时最多重规划 `MAX_REPLANS` 次，然后输出带原因的局部报告。
- [ ] 中途终止的 Workflow 可从最近 Checkpoint 恢复，不重复已完成任务。
- [ ] Trace 中包含计划、Agent 运行、工具调用和评估结果。

---

## Phase 1D：Dashboard

### 目标
Next.js 界面：Overview、Product Analytics、AI Business Analyst、Agent Workspace、Daily Reports。

### 任务清单
| # | 任务 |
|---|---|
| 1D-1 | Next.js + TS + Ant Design + ECharts 脚手架、API 客户端、认证上下文 |
| 1D-2 | Overview 页面（KPI 卡片、趋势、国家拆分、异常） |
| 1D-3 | Product Analytics 页面 |
| 1D-4 | AI Business Analyst 对话，展示查询计划/计算口径/数据来源 |
| 1D-5 | Agent Workspace：DAG 视图、运行时间线、工具调用、评估、报告 |
| 1D-6 | Daily Reports 页面 |
| 1D-7 | E2E 冒烟测试（可选 Playwright） |

### 验收标准
- [x] 4 个 Demo 都能在 UI 中看到，并带 Demo 数据标注。
- [x] 自然语言问数展示解析后的计划、指标定义、来源和时间范围。
- [x] Agent Workspace 实时渲染 SSE 事件和最终 Trace。
- [x] 数据不可用时任何页面都不显示编造的数字。

### 1D 实现状态（2026-12-16）
- **已完成：** `web/`（Next.js 16 App Router + TypeScript + Ant Design 6 + ECharts），5 个页面：Overview（KPI、GMV/订单趋势、币种拆分）、Product Analytics（AOV 趋势、店铺×日期排行）、AI Business Analyst（提问 → 计划/证据/报告）、Agent Workspace（DAG、实时 SSE 事件、工具审计、评估、报告）、Daily Reports（历史运行）。
- **新增后端端点：** `GET /api/v1/workflows`（租户范围内最近运行列表），供 Daily Reports 页面使用。
- **验证：** `npm run build` 与 `npm run lint` 通过；后端 `102 passed`，ruff / mypy strict 通过。
- **说明：** 前端使用 Ant Design 的 cssinjs，与 Next 16 的 Cache Components 预渲染检查冲突，因此在 `next.config.ts` 中关闭了 `cacheComponents`。

---

## Phase 1E：日报与通知

### 目标
定时生成日报，带评估，并推送飞书。

### 任务清单
| # | 任务 |
|---|---|
| 1E-1 | Celery app，Beat 调度（按租户/市场配置执行时间） |
| 1E-2 | 日报 Workflow（数据 → Agent → Evaluator → 报告生成器） |
| 1E-3 | 报告结构与持久化（insight_reports） |
| 1E-4 | 飞书适配器（文本 + 卡片），无凭证时 Mock |
| 1E-5 | 异常预警任务 |
| 1E-6 | 测试：报告章节、unavailable 指标、通知 Mock |

### 验收标准
- [x] Mock 模式下定时任务生成完整日报。
- [x] `unavailable` 指标显式标注，绝不编造。
- [x] 飞书 Mock 记录投递；配置凭证后可真实推送。
- [x] 日报出现在 Daily Reports 页面。

### 1E 实现状态（2026-12-16）
- **已完成：** `config/reports.yaml` 声明式调度与阈值；Celery Beat 按租户/市场从本地时间换算 UTC 定时触发 `selleros.generate_daily_report`；日报 Workflow 复用多 Agent Supervisor 生成叙述章节；KPI 与预警由规则引擎从 `daily_shop_metrics` 计算。
- **持久化：** `insight_reports` / `notification_deliveries` 表 + Alembic 迁移；报告含 `unavailable` 标记、证据章节、评估结果与 Workflow 关联。
- **通知：** 飞书文本/卡片适配器，未配置凭证时走 Mock 并记录 payload；`POST /reports/{id}/notify` 可手动重发。
- **API：** `GET /reports`、`GET /reports/{id}`、`POST /reports/generate`、`POST /reports/{id}/notify`。
- **前端：** Daily Reports 页面改为读取真实报告，展示 KPI、unavailable、预警、Agent 分析章节及手动通知按钮。
- **验证：** 后端 `113 passed`，ruff / mypy strict 通过；前端 `npm run lint` / `npm run build` 通过。

---

## 横切：评估体系

与 1C–1E 并行推进：
- 50+ 条 Benchmark 用例（意图、BI 数值、商品诊断、决策报告章节、失败场景）。
- 确定性检查 + LLM Judge 评分标准。
- 追踪指标：路由准确率、规划质量、工具准确率、完成率、数据准确性、有据可查率（Groundedness）、报告质量、延迟、Token、成本、恢复率。
- 每次运行生成 Benchmark 报告并作为产物保存。

---

## 里程碑

| 里程碑 | 定义 | 演示 |
|---|---|---|
| M1 | 1A 完成 | API 健康检查 + 模型调用 + Demo 店铺数据 |
| M2 | 1B 完成 | 真实/Mock 数据同步 + Semantic 指标 |
| M3 | 1C 完成 | 完整多 Agent Workflow + Trace |
| M4 | 1D 完成 | 覆盖全部 Demo 的 Dashboard |
| M5 | 1E 完成 | 自动日报 + 飞书推送 |
| M6 | 评估套件全绿 | Benchmark 报告 |

## 下一步

这套规划文档确认后，从 **Phase 1A-1 … 1A-4**（脚手架、Compose、核心、API 骨架）开始，每完成一段先汇报结果再继续。
