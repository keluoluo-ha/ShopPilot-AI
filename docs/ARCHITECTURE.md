# SellerOS 系统架构

- **版本：** Phase 1（v1.0 草案）
- **状态：** 待审阅
- **相关文档：** [PRD](./PRD.md)、[数据库设计](./DATABASE_DESIGN.md)、[Agent 设计](./AGENT_DESIGN.md)、[第三方接入](./API_INTEGRATION.md)、[开发路线](./ROADMAP.md)

---

## 1. 架构目标

1. **分层多 Agent 系统**，使用 LangGraph 原生 Graph API 实现，而不是手写编排框架。
2. **动态规划**：任务数量、依赖关系和 Agent 选择都在运行时生成，不硬编码。
3. **数字确定**：指标来自 Semantic Layer；LLM 只做解释，绝不计算财务数值。
4. **适配器隔离**：TikTok Shop、大模型、飞书、搜索等外部系统全部在接口之后。
5. **天生的多租户**：处处有 `tenant_id`，在 Repository 层强制执行。
6. **可解释**：每个 Workflow 都保存计划、任务状态、工具调用、评估结果和报告证据。
7. **模块化单体（Modular Monolith）**：Monorepo，Docker Compose 部署，Phase 1 不用 Kubernetes。

## 2. 高层架构

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ apps/web  (Next.js + TS + Ant Design + ECharts)                           │
│  Overview │ Product Analytics │ AI Business Analyst │ Agent Workspace    │
│  Daily Reports                                                            │
└───────────────────────────────▲──────────────────────────────────────────┘
                                │ REST / SSE（Agent 实时事件流）
┌───────────────────────────────┴──────────────────────────────────────────┐
│ apps/api  (FastAPI, 异步)                                                  │
│  认证/租户中间件 → 限流 → 路由(v1) → 服务层                                │
│  SSE: /workflows/{id}/events                                              │
└───────────────▲──────────────┬───────────────────▲───────────────────────┘
                │              │                   │
    ┌───────────┴───┐  ┌───────┴────────┐  ┌───────┴─────────┐
    │ 编排层        │  │ Tool Gateway   │  │ 服务层          │
    │ (LangGraph)   │  │ Registry →     │  │ SemanticLayer   │
    │ Supervisor    │  │ Permission →   │  │ QueryPlanner    │
    │ + 子图        │  │ Policy → Call  │  │ MetricsCalc     │
    └───────┬───────┘  └───────┬────────┘  │ ReportGen       │
            │                  │           └───────┬─────────┘
            ▼                  ▼                   ▼
    ┌──────────────────────────────────────────────────────────┐
    │ 集成适配器：TikTokShop │ LLM │ Bocha │ Feishu            │
    └──────────────────────────────────────────────────────────┘
            │                  │                   │
            ▼                  ▼                   ▼
    ┌──────────────────────────────────┐  ┌──────────────┐
    │ PostgreSQL 16 + pgvector            │  │   Redis      │
    │ 业务唯一事实来源 + RAG 知识库      │  │ 缓存/锁/     │
    │ （knowledge schema, 可重建索引）   │  │ Celery/状态  │
    └──────────────────────────────────┘  └──────────────┘
                 ┌─────────────┐  ┌──────────────┐
                 │ Celery      │  │ Prometheus + │
                 │ (Redis)     │  │ Grafana      │
                 └─────────────┘  └──────────────┘
```

## 3. 分层结构

### 3.1 apps/api（FastAPI）
- 薄 HTTP 层：路由、认证依赖、请求校验、统一响应封装。
- 中间件：请求 ID、租户上下文、访问日志、限流、异常映射。
- 服务通过依赖注入提供；路由不直接访问数据库引擎。
- SSE 端点向 Agent Workspace 推送 Workflow 事件。

### 3.2 backend/orchestration（LangGraph）
- Supervisor 图 + 领域子图。
- 共享 `SellerOSState`（带 Reducer）。
- Planner / Evaluator / Replanner 节点。
- Checkpointer 持久化到 MySQL（持久）+ 可选 Redis（热缓存）。
- Workflow Runner 负责落库事件和 Agent 消息。

### 3.3 backend/agents
- 领域 Agent 模块：`supervisor`、`analytics`、`product`、`research`、`operations`。
- 每个 Agent 提供：Prompt 资产、类型化输入/输出、工具白名单和可独立测试的图工厂。

### 3.4 backend/tools（Tool Gateway）
- 工具定义（Schema、风险等级、权限、超时、重试、幂等）。
- Registry、权限策略、带审计日志的执行器封装。
- Phase 1 只允许 L0/L1。

### 3.5 backend/services
- `semantic_layer`：指标注册表与编译。
- `query_planner`：自然语言 → 受约束查询计划。
- `metrics`：确定性计算（基于 Decimal）。
- `reports`：报告组装 + 证据绑定。
- `sync`：店铺数据同步与幂等写入。

### 3.6 backend/integrations
- `tiktok_shop`：ABC + Mock + Real（OAuth、签名请求）+ 市场配置。
- `llm`：供应商适配器（Qwen、DeepSeek、GLM、豆包），基于 OpenAI 兼容基类。
- `search`：博查适配器 + Mock。
- `feishu`：消息适配器 + Mock。
- `storage`：开发环境本地文件系统，后续接 OSS。

### 3.7 backend/workers（Celery）
- 每日日报任务、同步任务，后续的视频异步任务。
- Beat 调度由配置驱动。

### 3.8 database
- `models/mysql`：identity、ecommerce、marketing、analytics、agent、workflow、integration。
- `models/postgres`：知识文档、分块、向量。
- `repositories`：每个聚合一个，始终带租户范围。
- `migrations`：Alembic，每个数据库一个环境。
- `schemas`：Pydantic 请求/响应模型。
- `seeds`：Demo 数据生成。

### 3.9 backend/core
- `config`、`logging`、`errors`、`db`（引擎/会话）、`redis`、`security`（加密、认证）、`telemetry`。

## 4. 数据存储与职责

| 存储 | 职责 | 归属模块 |
|---|---|---|
| PostgreSQL 16 + pgvector | 业务、Agent、Workflow 数据的唯一事实来源；RAG 知识库（`knowledge` schema）；LangGraph Checkpoint（`checkpoint` schema） | `database/models`、Repository 层 |
| Redis | 缓存、锁、Celery Broker、短期状态 | `backend/core/redis` |
| ClickHouse | OLAP（后期，非 Phase 1） | 规划中 |
| OSS / 本地存储 | 原始文件、报告、大型产物 | `backend/integrations/storage` |

**规则**

- 只有一个数据库引擎，业务数据与向量数据共享同一个 PostgreSQL 实例，各自使用不同 Schema。
- 单库内使用本地事务保证一致性；Outbox 仅用于向外部系统（Redis、Webhook、通知）传播副作用。
- 向量数据是派生索引（`knowledge` schema）：永远可以从知识文档重建。
- LangGraph Checkpoint 存在独立的 `checkpoint` schema 中，不与业务事务混用。PostgreSQL 是 LangGraph 官方支持的 Checkpointer 后端。

## 5. 多 Agent 运行时

```text
POST /api/v1/workflows
  → 创建 workflow 记录（status=queued）+ 初始 State
  → Runner 异步执行 Supervisor 图
      ├─ intent_parse（意图解析）
      ├─ plan → 校验 DAG（环路、深度、任务数）→ 持久化 workflow_tasks
      ├─ dispatch：就绪任务并行执行（asyncio gather）
      │     每个任务 → 领域子图 → 通过 Gateway 调用工具
      ├─ aggregate → evaluate →（通过 | 重规划 | 失败）
      ├─ synthesize → report → 保存 insight_reports
      └─ 每个节点后都 Checkpoint（可恢复）
  → SSE 事件实时推送到前端
```

详细设计见 [AGENT_DESIGN.md](./AGENT_DESIGN.md)。

## 6. 请求生命周期（自然语言问数）

```text
用户问题
  → 意图 + 时间范围解析（LLM 结构化输出）
  → QueryPlan（指标、维度、过滤、周期、对比）经 Pydantic 校验
  → Semantic Layer 编译为白名单视图 SQL
  → 只读执行器（租户过滤、行数限制、超时）
  → 确定性指标计算（Decimal）
  → LLM 基于计算结果做解释
  → 响应：结果 + 计算口径 + 指标定义 + 数据来源 + as_of
```

## 7. 横切关注点

- **配置：** `pydantic-settings` 读取环境变量；`config/` 存放声明式 YAML（市场、指标、模型），启动时加载并校验。
- **日志：** 生产环境 `structlog` JSON，开发环境彩色控制台；每行日志带 `request_id`，必要时带 `tenant_id`、`workflow_id`。
- **异常：** 领域异常体系，映射为统一 API 响应格式。
- **可观测：** Prometheus 采集指标（HTTP QPS/延迟/错误率、LLM Token 与成本、工具调用、Agent 任务成功率），Grafana 做看板；OpenTelemetry 提供 Trace；单次调用的完整明细保存在数据库 `agent_runs`/`agent_messages` 中。
- **安全：** JWT 认证、租户范围依赖、Token 加密、限流、Prompt Injection 隔离。
- **测试：** 单元（纯逻辑）、契约（respx/Mock）、集成（Docker 数据库）、Agent（Fixture LLM）、Workflow（录制 LLM Trace）、评估（Benchmark）。

## 8. 关键架构决策（ADR）

| 编号 | 决策 | 理由 | 备选方案 |
|---|---|---|---|
| ADR-01 | 模块化单体 Monorepo | 交付快、单次部署、模块边界清晰 | 微服务（否决：过早） |
| ADR-02 | LangGraph 原生 Graph API | 项目要求；自带 checkpoint/interrupt | 自研编排（否决） |
| ADR-03 | 单一 PostgreSQL + pgvector | 用户决策：一个数据库，减少运维与迁移复杂度；向量与业务同库不同 Schema | MySQL + 独立 Pg（早期方案，已否决） |
| ADR-04 | 确定性 Semantic Layer | 财务正确性与可审计性 | LLM 生成 SQL（否决：不安全） |
| ADR-05 | 所有集成走适配器 | 供应商无关、Mock 优先开发 | Agent 内直接用 SDK（否决） |
| ADR-06 | TikTok Shop Mock 优先 | 官方 API 权限可能未就绪 | 等真实 API（否决） |
| ADR-07 | Tool Gateway 服务端强制权限 | Prompt 控制权限不是安全措施 | 仅靠 Prompt（否决） |
| ADR-08 | Outbox 仅用于外部副作用 | 单库内本地事务已保证一致性 | 两阶段提交（否决：复杂） |
| ADR-09 | SSE 推送 Agent 事件 | 简单，兼容 Next.js 和 Nginx | WebSocket（单向事件没必要） |
| ADR-10 | Celery + Redis | 定时报告与同步的标准方案 | 仅 APScheduler（持久性差） |

## 9. 扩展路径

1. **Phase 1：** 单个 API 实例、单个 Celery Worker、Compose 部署。
2. **扩展读：** Redis 缓存、读副本、用 ClickHouse 做历史 OLAP。
3. **扩展 Workflow：** 独立 Runner Worker 池、按租户划分队列。
4. **扩展租户：** 按租户限流与预算；确有需要再分片。
5. **最后：** 在运维成本确实合理时才上托管服务 / Kubernetes。

## 10. 兼容性与实现风险

| 领域 | 风险 | 评估 / 对策 |
|---|---|---|
| MySQL vs LangGraph Checkpoint | ~~异步 Checkpointer 需面向 MySQL~~ | **已解决**：统一 PostgreSQL 后使用 LangGraph 官方 Postgres Checkpointer |
| 双数据库 | ~~两个引擎、两套迁移~~ | **已解决**：单一 PostgreSQL，单一 Alembic 环境 |
| TikTok Shop Partner API | Sandbox/市场权限是否开放未知 | Mock 适配器；只记录已验证的权限 |
| Qwen/DeepSeek 工具调用与结构化输出 | 能力各不相同 | Registry 中声明能力标志；按功能做契约测试；不支持时退回 JSON 模式 + 校验 |
| Windows 上的 Celery | 本地 Worker 不好用 | 只在 Docker（Linux）容器里跑 Celery |
| Next.js + FastAPI CORS/SSE | 需要代理配置 | Compose 中加 Nginx；开发环境配置 CORS 白名单 |
| 币种精度 | VND 无小数位，THB 两位小数 | 币种元数据表（`minor_units`）；处处用 Decimal |
| 时区 | 各市场日界线不同 | 每个店铺有业务时区；显式 `metric_date` |

## 11. 部署拓扑（Phase 1）

```text
docker compose:
  nginx   → 托管 web + 反向代理 /api
  web     → Next.js
  api     → FastAPI（uvicorn）
  worker  → Celery Worker
  beat    → Celery Beat
  postgres (pgvector)
  redis
  （profile: monitoring）Prometheus + Grafana 栈（可选）
```

本地开发时可以只在 Docker 里跑数据库，api/web 直接跑在宿主机上。
