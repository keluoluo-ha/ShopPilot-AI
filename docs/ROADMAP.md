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
| 1A-9 | ModelRouter：别名注册表、OpenAI 兼容基类、DeepSeek 适配器、Fake Provider、重试/降级/用量统计 | `backend/services/model_router` |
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
- 缺少 DeepSeek API Key → 测试必须能只靠 FakeProvider 运行。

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
- [x] Demo 3 问题在 Mock 模式下端到端完成，产出带证据的报告。
- [x] 并行分支不丢结果（强制交错写入的 Reducer 测试）。
- [x] 非法计划（环路/重复/未知 Agent）被确定性拒绝。
- [x] 评估失败时最多重规划 `MAX_REPLANS` 次，然后输出带原因的局部报告。
- [x] 中途终止的 Workflow 可从最近 Checkpoint 恢复，不重复已完成任务。
- [x] Trace 中包含计划、Agent 运行、工具调用和评估结果。

### 1C 验收补齐（2026-12-18）
- **录制 LLM Trace 回放：** `tests/workflow/test_1c_acceptance.py` 回放 intent → plan → run_task → collect → evaluate → synthesize，验证完整执行路径与调用次数。
- **Agent 契约测试：** 验证每个并行任务的 `task_key`、agent 白名单、summary、证据引用和 confidence 字段。
- **并行 Reducer 测试：** 给两个独立任务注入不同延时，强制交错写回；断言三个任务的 agent_results 和 completed_tasks 均不丢失且无重复。
- **Checkpoint / Resume：** 用 `MemorySaver` 检查线程快照中的 `workflow_id` 与已完成任务，并验证已完成状态从最新 checkpoint 恢复时不重复。
- **Benchmark Trace：** `tests/unit/test_benchmark_harness.py` 的 54 条用例覆盖意图、BI 数值、商品诊断、报告章节和失败场景。
- **验证：** 新增 6 条测试全部通过；完整测试套件 127 passed。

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

### 实现状态（2026-12-18）
- **已完成：** `backend/evaluation/`（用例模型、录制 LLM Trace 路由器、脚本化工具真值、确定性检查、Judge 回放、指标追踪、JSON + Markdown 报告），`scripts/benchmark.py` CLI，`tests/unit/test_benchmark_harness.py`。
- **用例覆盖：** 54 条，分为意图识别（12）、BI 数值（14）、商品诊断（12）、报告章节（8）、失败场景（8）；运行真实 Supervisor Graph，检查意图/计划/任务状态/工具审计/指标真值/报告章节/证据/失败与重规划行为。
- **运行方式：** `python -m scripts.benchmark --out artifacts/benchmark/report.json`（支持 `--category`、`--case`）。
- **验证结果：** 54/54 通过；ruff / mypy 通过。
- **说明：** LLM Judge 采用录制 Trace 回放，确定性检查为权威判定；脚本化工具使用已验证的 Demo 数据真值，避免 Benchmark 依赖外部 API 或实时数据库状态。

---

## Phase 1.5：Demo 全链路验收（2026-12-19）

### 目标

在不接入真实 TikTok Shop 数据的前提下，确认 Phase 1 已形成稳定、可复现、可演示的完整闭环。

### 验收结果

- [x] 后端回归：`pytest` 127/127 通过；`ruff check .` 通过；`mypy backend apps database` 通过。
- [x] Benchmark 回归：54/54 通过，报告输出到 `artifacts/benchmark/report_phase15.json` / `.md`。
- [x] 前端回归：`npm run lint` 与 `npm run build` 通过；`/`、`/products`、`/analyst`、`/workspace`、`/reports` 五个页面路由均可访问。
- [x] 基础设施：`GET /api/v1/health` 返回 app/postgres/redis 全部 ok；Docker Compose 中 PostgreSQL 与 Redis 容器健康。
- [x] Demo 数据：`GET /api/v1/shops` 返回两家 Demo 店铺并标记 `demo_data=true`；指标查询与报告/工作流列表返回持久化数据。
- [x] 多 Agent Workflow：`POST /api/v1/workflows` 可启动真实 Supervisor 运行，生成意图、计划、Agent 任务、工具调用、评估与最终报告。
- [x] SSE 实时事件：事件链 `intent_parsed → plan_created → task_started → task_finished → aggregated → evaluated → report_ready → stream_end` 完整下发。
- [x] 生成的架构图脚本通过格式与静态检查，文档生成脚本不再阻塞全仓 `ruff check .`。

### 当前边界

- TikTok Shop 仍保持 `TIKTOK_SHOP_PROVIDER=mock`，真实 API 尚未联调。
- JWT 认证尚未落地，租户通过 `X-Tenant-ID` 临时区分。
- 真实平台接入、ClickHouse 与 Phase 3B 视频任务仍属于后续阶段。

---

## Phase 3A：内容三 Agent 与 Mock 工具链（2026-12-19）

### 目标

保持 Mock-first，建立从商品事实到脚本、分镜、达人角度和广告素材的可演示内容生产链路，不接真实视频 API。

### 实现内容

- 新增 `content`、`influencer`、`ads` 三个 Agent，并接入现有 Supervisor / DAG / AgentRunner。
- Planner prompt 和启发式路由支持“脚本 / 视频 / 分镜 / 爆款 / 达人 / 广告素材”等内容类请求。
- 新增 6 个受 Tool Gateway 权限控制的工具：
    - `get_product_content_inputs`
    - `analyze_viral_pattern`
    - `generate_script`
    - `generate_storyboard`
    - `suggest_influencer_angle`
    - `generate_ad_creative`
- 所有生成类工具均为确定性 Mock，不虚构商品销量、价格、达人数或 ROAS。
- Benchmark 新增 `content_generation` 分类，覆盖单 Agent 与三 Agent 协作场景。

### 验收结果

- [x] 新增 3 条 Phase 3A 单元测试，验证路由、工具执行和权限拒绝。
- [x] Benchmark 58/58 通过，其中内容生成 4/4 通过。
- [x] `ruff check .`、`mypy backend apps database` 通过。
- [x] 完整回归通过。

### 当前边界

- 没有 Seedance / 视频供应商 API 调用；视频状态机与 `/content` 页面已在 Phase 3B 完成。
- 达人建议只给类型和角度，不含具体达人身份或历史表现。
- 内容产物复用 Workflow report sections 展示，独立内容产物在 Phase 3B 中通过 Redis 任务状态提供。

---

## Phase 3B：Mock 视频任务与 Growth Studio（2026-12-19）

### 目标

把 Phase 3A 生成的脚本和分镜接到异步 Mock 视频工作流，并在独立页面演示任务状态流转。

### 实现内容

- 新增 `backend/integrations/video/`：定义 `VideoProvider`，实现确定性 `MockVideoProvider`。
- 新增 `backend/services/content/jobs.py`：Redis 支撑的任务状态机、事件时间线和状态流。
- 新增 API：
    - `POST /api/v1/content/jobs`
    - `GET /api/v1/content/jobs`
    - `GET /api/v1/content/jobs/{job_id}`
    - `GET /api/v1/content/jobs/{job_id}/events`
- 新增前端 `/content`（Growth Studio）页面，支持提交脚本与分镜、查看 `queued → rendering → completed` 事件流和最近任务列表。
- 前端导航加入 Growth Studio。

### 验收结果

- [x] 新增内容任务状态机单元测试。
- [x] Content API 与前端代码通过静态检查。
- [x] 视频生成全程 Mock，不调用外部付费 API。
- [x] `ruff check .`、`mypy backend apps database` 通过。

---

## Phase 3C：复用内容工作流并接入 Seedance（2026-12-19）

### 使用流程

1. 继续用 `POST /api/v1/workflows` 提交脚本、爆款结构拆解、达人合作角度或广告创意问题。进度、快照、运行记录沿用 `/workflows/{id}/events`、`/snapshot`、`/trace`。创意工具仍使用模拟模板。提问不会触发视频计费。
2. 将确认过的脚本和分镜粘贴到 Growth Studio（`/content`），检查当前供应商和时长。真实模式会将脚本和分镜作为文本发送至火山方舟，提交前页面会提示可能计费。
3. 页面通过 `GET /api/v1/content/provider` 获取实际供应商及单段时长上限。通过 `POST /api/v1/content/jobs` 创建任务，用 `GET /api/v1/content/jobs/{job_id}/events` 订阅和回放状态，用 `GET /api/v1/content/jobs/{job_id}` 获取结果。历史列表沿用 `GET /api/v1/content/jobs`。这些接口使用现有的 `X-Tenant-ID` 请求头。

### 本地配置

默认 `VIDEO_PROVIDER=mock`，产物为演示地址，不生成文件。使用真实服务时，在后端本机 `.env` 设置以下三项并重启 API。密钥仅放在后端，不提交到版本库。

```dotenv
VIDEO_PROVIDER=seedance
SEEDANCE_API_KEY=替换为火山方舟北京区密钥
SEEDANCE_MODEL=替换为已开通的文生视频模型ID
```

地址和路径默认使用方舟北京区。若旧配置里有空的 `SEEDANCE_BASE_URL`、`SEEDANCE_CREATE_PATH` 或 `SEEDANCE_QUERY_PATH`，删除这些空行或按 `.env.example` 填写。缺配置时回退 Mock，错误的目标地址会被拒绝。启用真实服务前请确认页面显示 Seedance。当前租户头仅适用于可信演示环境，请勿将付费接口直接暴露在公网。

创建任务时可指定时长，省略时默认取 30 秒和当前服务上限中的较小值。以下请求在真实模式下会提交付费任务。

```json
{
  "expected_provider": "seedance",
  "script": "晨光下，一个透明玻璃杯缓缓转动，展示杯身纹理。",
  "storyboard": [{"scene": 1, "visual": "先全景，再推近到杯沿"}],
  "duration_seconds": 5
}
```

`expected_provider` 可选，用于防止页面展示的模式与提交时不一致。建议直接调用接口时也带上。当前采用竖屏 9:16 单段文生视频。项目支持 5 至 15 秒，识别到 doubao-seedance-2-5- 或 doubao-seedance-2-6- 系列模型 ID 时上限为 30 秒。超出范围会在提交前拒绝。30 秒脚本可独立生成，无需渲染。

### 查询和获取视频

- 服务只提交一次创建请求，保存方舟任务号 `provider_task_id`。查询遇到网络错误、429 或 5xx 时继续轮询。默认间隔 5 秒、最长等待 1800 秒，可用 `SEEDANCE_POLL_SECONDS` 和 `SEEDANCE_TIMEOUT_SECONDS` 调整。
- 任务从 queued 进入 rendering。方舟返回 succeeded 且存在有效 HTTPS 视频地址后才标为 completed。页面可通过 `artifact_url` 打开并下载 MP4，链接有效期 24 小时。服务不长期托管文件。failed、expired 映射为 failed，cancelled 保留取消状态。
- Redis 保存任务及事件 24 小时。轮询在 API 进程内执行，进程重启会中断轮询。超时或中断不代表方舟已取消，请到方舟控制台按任务号核对，避免重复付费。
- 离线验收运行 `python -m pytest tests/unit/test_video_provider_factory.py tests/unit/test_content_jobs.py tests/unit/test_phase3a_content.py -q`。真实付费验收需配置已开通的模型与密钥，提交短视频并核对实际播放。

官方参考：[创建视频任务](https://docs.volcengine.com/docs/ark/create-video-generation-task-api?lang=zh)、[查询任务及下载链接](https://docs.volcengine.com/docs/ark/get-video-generation-task-api?lang=zh)、[视频生成教程](https://docs.volcengine.com/docs/ark/video-generation-tutorial?lang=zh)。

---

## Phase 3D：Growth Studio 完整前端闭环（2026-12-20）

### 目标

把内容方案生成、多 Agent 协同可视化和视频渲染整合成一个可演示页面，并保证切换页面后工作流与视频任务状态不丢失。

### 实现内容

- 新增 `web/src/lib/growth-store.tsx`：以 `WorkflowProvider` 为执行状态源，使用 `localStorage` 持久化 Growth Studio 的商品、时长、目标、工作流 ID 和视频任务 ID。
- 新增 `web/src/lib/growth.ts`：从 workflow trace/report 中稳健提取爆款节奏、脚本、分镜、达人角度和广告角度。
- 重做 `/content`（Growth Studio）页面：
  - 左侧输入商品 ID、视频时长和创作目标，调用现有 `/workflows` 生成完整内容方案。
  - 展示 Planner 任务 DAG、Content/Influencer/Ads Agent 实时状态、爆款结构拆解。
  - 展示脚本文本、分镜表、达人合作角度、广告素材和最终评估报告。
  - 将生成结果提交到现有 `/content/jobs`，展示视频任务状态、事件时间和历史任务。
- 在根 `Providers` 中接入 `GrowthStudioProvider`，使 Growth Studio 状态跨页面保留。

### 验收结果

- [x] `npm run lint` 通过。
- [x] `npx tsc --noEmit` 通过。
- [x] `npm run build` 通过，`/content` 正常生成。
- [x] 后端 `pytest -q` 156 passed，`ruff check .` 与 `mypy` 通过。
- [x] 未新增后端接口；复用现有 workflow/content API。

---

## Phase 3E：Benchmark 与验收（2026-12-21）

### 目标

把 Phase 3 内容生成的质量、证据和端到端行为纳入确定性 Benchmark，完成 Growth & Content 阶段验收。

### 实现内容

- 在 `backend/evaluation/models.py` 新增 `ContentQualityExpectation`，并为 `Check` 增加 `category`，使内容质量检查可单独归档与统计。
- 在 `backend/evaluation/harness.py` 加入内容质量检查：
  - 脚本必须包含 hook、卖点、场景和 CTA。
  - 分镜至少 4 个镜头。
  - Content / Influencer / Ads 的 findings 必须带可信来源与 evidence refs。
  - 禁止出现“保证销量”“保证 ROAS”“粉丝数 100 万”等虚构或承诺性声明。
- 在 `backend/evaluation/cases.py` 新增 `bm-059`，并给 `bm-055` 增加内容质量断言。
- 新增 `tests/unit/test_phase3e_acceptance.py`：
  - 校验真实 Supervisor 图会为 Content / Influencer / Ads 发出 `task_started`、`task_finished`、`evaluated`、`report_ready` 事件。
  - 校验 Mock 视频任务完整流转 `queued → rendering → completed`，且 SSE 事件可回放。
- 归档报告：`artifacts/benchmark/report_phase3e_final.json` 与 `.md`。

### 验收结果

- [x] Benchmark：59/59 通过，内容生成分类 5/5。
- [x] 全量测试：`pytest -q` 156 passed。
- [x] `ruff check .` 与 `mypy backend apps database` 通过。
- [x] Growth Studio 前端 lint、类型检查与生产构建通过。
- [x] Phase 3A–3E 全部完成，Growth & Content 阶段验收通过。

---

## Phase 4：Finance-only Read-only（2026-12-24）

### 目标

在不实现 Customer Agent、Operations Agent 扩展、ERP / WMS Adapter、受控执行层或 HITL 写动作审批的前提下，补齐只读财务分析与验收闭环。

### 实现内容

- 新增 `finance` Agent、只读财务工具与财务报告输出，全部限定为 L0。
- `/finance` 页面展示结算概览、费用与毛利缺口、退款成本、现金流风险和财务报告。
- 明确 `unavailable`：未拆分费用、缺少商品进货成本、缺少平台结算单和回款记录时绝不推算或编造金额。
- 未新增 `/customers`、`/operations`、`/approvals`、`/automations`、`/audit` 页面，也未引入写动作执行链路。

### 验收结果

- [x] Benchmark 新增 `finance_analysis` 分类与 4 条用例（`bm-060`–`bm-063`），总计 63/63 通过。
- [x] `tests/unit/test_phase4e_acceptance.py` 校验财务只读约束、工具权限与 SSE 可见性。
- [x] `pytest tests/unit -q` 184 passed；全量 `pytest -q` 192 passed、17 项集成测试因本机 Docker PostgreSQL 未启动而报错。
- [x] `ruff check .` 与 `mypy backend apps database` 通过。
- [x] 前端 `npm run lint`、`npx tsc --noEmit`、`npm run build` 通过，`/finance` 正常生成。
- [x] 归档报告：`artifacts/benchmark/report_phase4_final.json` 与 `.md`。

### 当前边界

- 所有财务输出仅基于 Demo / 数据库中的订单日指标；平台账单、费用明细、商品进货成本与回款流水缺失时标为 `unavailable`。
- 不提供自动改价、补货、发券、ERP 写入或客户触达能力；HITL Approval 与受控执行层继续暂缓。

---

## Phase 5：TK 运营手册知识库（PostgreSQL 原文检索，2026-12-24）

### 目标

把单份 TK 运营手册做成可审计的原文检索知识库（RAG-lite），不做知识图谱；手册归 Analytics Agent 独占，运行时只读 PostgreSQL。

### 实现内容

- 手册归档为 `docs/knowledge/TK运营手册.md`（受版本管理，仅作导入源）；运行时检索只查 PostgreSQL 的 `knowledge_documents` / `knowledge_chunks`，按 `tenant_id` 隔离，只读当前 active 版本。
- 新增 Alembic 迁移 `a1b2c3d4e5f6`（head）：两张表 + `embedding vector(1536)` 预留列（无 Embedding 模型时为空，后续可直接在 PG 内补向量检索）。
- `backend/services/knowledge.py`：按标题层级 + 段落切块（保留章节路径与起止行号）、图片占位、链接去标记；导入按内容哈希幂等复用，新版本自动 supersede 旧版本；检索为 PG 内 ILIKE 召回 + 打分排序，返回 `knowledge:<文档>:L<起>[-<止>]` 证据引用。
- 新增 L0 工具 `search_knowledge`，注册给且仅给 `analytics`；Planner/Supervisor 路由把手册类问题（仓储、拒收、测品/复测、价值链、佣金设置等）规划为 analytics 的 `handbook_lookup` 任务，并与财务路由分流（手册口径不路由 finance）。
- Analytics 提示词要求：手册结论带行号引用、与店铺实时指标分开、佣金等冲突口径并列展示标“待确认”、无依据返回 `unavailable`。
- 导入脚本：`python -m scripts.import_handbook --tenant-id 1`（需先 `alembic upgrade head`）。

### 验收结果

- [x] Benchmark 新增 `handbook_knowledge` 分类与 5 条用例（`bm-064`–`bm-068`），总计 68/68 通过；报告：`artifacts/benchmark/report_handbook.json` / `.md`。
- [x] `tests/unit/test_handbook_knowledge.py`：切块行号/章节、Analytics 独占、脚本化检索命中、5 条用例、SSE 事件可见性。
- [x] `pytest tests/unit -q` 190 passed；`ruff`（本次范围）与 `mypy backend apps database` 通过（`scripts/generate_architecture_diagram.py` 既存 3 处行超长与本次无关）。
- [x] PostgreSQL 实导入验收（2026-12-25）：Docker Desktop 启动后 `docker compose up -d postgres redis` 健康检查通过，`alembic upgrade head` 已在 `a1b2c3d4e5f6`，`import_handbook --tenant-id 1` 导入 23 个切块（行号 3–536）且重复导入幂等复用同一文档；实库检索「仓储费」命中 `价值链计算 > 单月利润` L82-112、「复测 脚本」命中 `运营组 > 复测` L360-386，行号证据可用。

```bash
docker compose up -d postgres redis
alembic upgrade head
python -m scripts.import_handbook --tenant-id 1
```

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

Phase 1 与 Phase 1.5 Demo 全链路验收已完成，当前保持 `TIKTOK_SHOP_PROVIDER=mock`。

后续按条件推进：

1. **真实数据接入（Phase 2）：** 拿到 TikTok Shop Partner 应用凭证与官方接口文档后，补齐 `config/tiktok_shop_endpoints.yaml`，实现 `RealTikTokShopAdapter`，完成 OAuth、同步与真实数据联调。
2. **继续 Mock 演示线（Phase 3B）：** 增加视频任务状态机、内容产物 API 与 `/content` 页面，把 Phase 3A 的脚本/分镜结果接到异步视频工作流演示中。
