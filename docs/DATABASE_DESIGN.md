# SellerOS 数据库设计（PostgreSQL 单一数据库）

- **版本：** Phase 1（v1.1，已统一为 PostgreSQL）
- **状态：** 待审阅
- **范围：** PostgreSQL 16 + pgvector 单库设计、Redis 用途、Alembic 迁移策略

---

## 1. 设计原则

1. **PostgreSQL 是业务、Agent、Workflow 数据的唯一事实来源。**
2. **RAG 向量数据也放在同一个 PostgreSQL 实例中**（独立的 `knowledge` schema），用 pgvector 扩展；向量数据是可重建索引，由知识文档派生。
3. 所有业务表都有 `tenant_id`（建索引）；租户查询的联合索引以 `tenant_id` 开头。
4. 保留外部平台 ID（`external_id`），同时记录 `source` 和 `synced_at`。
5. 金额使用 `NUMERIC(20,4)`，并且永远带 `currency` 列。**禁止使用 Float / Real。**
6. 订单同时保存原值和标准化值：原始币种/时区金额、UTC 时间戳，以及汇率和换算金额。
7. 外部 API 写入通过唯一键保证幂等。
8. 单一数据库意味着**可以用本地事务保证一致性**；Outbox 仅用于向外部系统（Redis、Webhook、通知）传播事件。
9. 单一 Alembic 迁移环境。
10. 仅在业务需要时软删除（`deleted_at`）；审计数据只追加。

## 2. 命名与类型约定（PostgreSQL）

| 约定 | 规则 |
|---|---|
| 表名 | snake_case，复数 |
| Schema | 业务表在 `public`；RAG 相关表在 `knowledge`；LangGraph Checkpoint 表在 `checkpoint` schema |
| 主键 | 业务表用 `BIGINT GENERATED ALWAYS AS IDENTITY`；对外暴露的 Agent/Workflow 运行 ID 用 `UUID`（`gen_random_uuid()`，需 `pgcrypto`） |
| 租户列 | `tenant_id BIGINT NOT NULL` |
| 时间戳 | `created_at`、`updated_at` 统一 `TIMESTAMPTZ`（UTC 存储，展示时按店铺时区换算） |
| 币种 | `currency CHAR(3)`（ISO 4217） |
| 外部 ID | `external_id VARCHAR(128)` + `source VARCHAR(32)` |
| 枚举 | 存 `TEXT` + `CHECK` 约束或 Pydantic 校验（避免枚举扩展时重建类型） |
| 金额 | `NUMERIC(20,4)` |
| JSON | `JSONB`（可索引），用于灵活载荷，不用于可查询的业务字段 |
| 日期聚合 | `metric_date DATE` + `timezone TEXT`（显式记录业务时区） |
| 文本 | `TEXT`（PostgreSQL 中与 VARCHAR(n) 性能相同） |
| 大小写不敏感匹配 | `CITEXT` 扩展（邮箱等）或 `lower()` 索引 |

需要启用的扩展：

```sql
CREATE EXTENSION IF NOT EXISTS vector;    -- pgvector
CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS citext;    -- 大小写不敏感邮箱
CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- 模糊搜索（可选）
```

## 3. 业务 Schema（`public`）

### 3.1 Identity（身份与租户）

```text
tenants
  id, name, slug (unique), status, plan, created_at, updated_at

users
  id, tenant_id, email CITEXT (unique per tenant), name, password_hash (nullable for SSO),
  status, locale, last_login_at, created_at, updated_at

tenant_members
  id, tenant_id, user_id, role_id, status, created_at, updated_at
  UNIQUE (tenant_id, user_id)

roles
  id, tenant_id (nullable for system roles), name, permissions JSONB, created_at

shops
  id, tenant_id, platform ('tiktok_shop'), platform_shop_id,
  name, market ('TH','VN','ID',...), country_code, currency, timezone, language,
  authorization_status ('pending','authorized','expired','revoked'),
  data_source ('platform','demo'),
  created_at, updated_at
  UNIQUE (tenant_id, platform, platform_shop_id)

shop_authorizations
  id, tenant_id, shop_id, access_token_enc, refresh_token_enc, token_type,
  scope, access_expires_at, refresh_expires_at, last_refreshed_at, created_at, updated_at
```

### 3.2 Ecommerce（电商业务）

```text
products
  id, tenant_id, shop_id, external_id, source, title, description, category_id,
  status, currency, price_amount NUMERIC(20,4), image_url, synced_at, created_at, updated_at
  UNIQUE (tenant_id, shop_id, source, external_id)

product_skus
  id, tenant_id, product_id, external_id, sku_code, title, price_amount, currency,
  stock_quantity, synced_at, created_at, updated_at
  UNIQUE (tenant_id, product_id, external_id)

orders
  id, tenant_id, shop_id, external_id, order_no, status, cancel_reason,
  payment_status, buyer_country, currency, original_amount, fx_rate, fx_source,
  converted_amount, converted_currency, ordered_at_utc TIMESTAMPTZ, ordered_at_original,
  original_timezone, synced_at, created_at, updated_at
  UNIQUE (tenant_id, shop_id, external_id)
  INDEX (tenant_id, shop_id, ordered_at_utc)

order_items
  id, tenant_id, order_id, product_id, sku_id, external_item_id, quantity,
  unit_price_amount, currency, discount_amount, platform_subsidy_amount,
  item_gmv_amount, item_revenue_amount, created_at

inventory
  id, tenant_id, shop_id, sku_id, warehouse_code, available_quantity,
  reserved_quantity, inbound_quantity, safety_stock, synced_at, updated_at
  UNIQUE (tenant_id, shop_id, sku_id, warehouse_code)

shipments
  id, tenant_id, order_id, external_id, carrier, tracking_no, status,
  shipped_at, delivered_at, created_at, updated_at

returns
  id, tenant_id, order_id, external_id, status, reason, refund_amount, currency,
  requested_at, resolved_at, created_at, updated_at

settlements
  id, tenant_id, shop_id, external_id, settlement_amount, currency, platform_fee,
  shipping_fee, period_start, period_end, status, synced_at, created_at
```

### 3.3 Marketing（预留）

```text
creators, creator_metrics, creator_products, videos, video_metrics,
ad_campaigns, ad_metrics
```

Phase 1 只在真正用到时创建对应迁移，不提前建空表。

### 3.4 Analytics（分析与报告）

```text
metric_definitions
  id, tenant_id (nullable for global), code (unique), name, description,
  formula_type ('sql','python'), expression, data_source, filters JSONB,
  currency_rule, timezone_rule, update_frequency, version, is_active, created_at

daily_shop_metrics
  id, tenant_id, shop_id, metric_date DATE, timezone, currency,
  gmv_amount, revenue_amount, orders_count, units_sold, aov_amount,
  refund_amount, refund_rate, cancellation_rate, created_at
  UNIQUE (tenant_id, shop_id, metric_date, timezone)

daily_product_metrics
  id, tenant_id, shop_id, product_id, metric_date, currency,
  gmv_amount, units_sold, orders_count, refund_amount, contribution_rate,
  inventory_quantity, created_at
  UNIQUE (tenant_id, shop_id, product_id, metric_date)

anomaly_events
  id, tenant_id, shop_id, metric_code, severity, direction,
  expected_value, actual_value, deviation, window_start, window_end,
  explanation, source_ref, detected_at, created_at

insight_reports
  id, tenant_id, shop_id, workflow_id, report_type ('daily','ad_hoc','product'),
  title, summary, content JSONB, evidence JSONB, confidence, data_source_summary JSONB,
  generated_at, created_at
```

> 日聚合指标由 Semantic Layer 计算生成，是 Dashboard 的快速路径；原始表仍是事实来源。

### 3.5 Agent（Agent 运行记录）

```text
agent_registry
  id, tenant_id (nullable for built-in), name, version, agent_type, model_alias,
  capabilities JSONB, tools JSONB, is_active, created_at

agent_runs
  id UUID, tenant_id, workflow_id UUID, task_id TEXT, agent_name, status,
  model_alias, model_name, input_ref JSONB, output_ref JSONB, error JSONB,
  started_at, finished_at, latency_ms, prompt_tokens, completion_tokens,
  cost_amount, cost_currency

agent_messages
  id, tenant_id, agent_run_id UUID, role, content TEXT, tool_calls JSONB, created_at
  INDEX (agent_run_id, id)

agent_tool_calls
  id, tenant_id, agent_run_id UUID, tool_name, risk_level, arguments_sanitized JSONB,
  result_ref JSONB, status, latency_ms, idempotency_key, created_at
  INDEX (tenant_id, agent_run_id)

agent_evaluations
  id, tenant_id, workflow_id UUID, agent_run_id UUID, evaluator_type ('rule','llm_judge'),
  score, passed, dimensions JSONB, issues JSONB, feedback TEXT, created_at
```

### 3.6 Workflow（工作流）

```text
workflows
  id UUID, tenant_id, user_id, shop_id, market, currency, user_query,
  task_type, status ('queued','planning','running','evaluating','replanning',
  'awaiting_approval','completed','failed','cancelled'),
  execution_plan JSONB, final_report_id, retry_count, replan_count,
  approval_status, error JSONB, created_at, updated_at, completed_at
  INDEX (tenant_id, status, created_at)

workflow_tasks
  id UUID, workflow_id UUID, tenant_id, task_key, agent_name, description,
  dependencies JSONB, status ('pending','ready','running','completed','failed','skipped','cancelled'),
  attempt, max_attempts, timeout_seconds, result_ref JSONB, error JSONB,
  started_at, finished_at, created_at
  INDEX (workflow_id, status)

workflow_events
  id, workflow_id UUID, tenant_id, event_type, payload JSONB, created_at
  INDEX (workflow_id, id)

workflow_approvals
  id, workflow_id UUID, tenant_id, task_id, requested_by_agent, action_type,
  risk_level, payload JSONB, status ('pending','approved','rejected','expired'),
  decided_by, decision_note, decided_at, expires_at, created_at
```

### 3.7 Knowledge 文档元数据（向量在 `knowledge` schema）

```text
knowledge_documents
  id, tenant_id, title, doc_type ('sop','case','faq','policy','market_note'),
  source_url, content_sha256, file_ref, status ('pending','indexed','failed'),
  created_at, updated_at

prompt_templates
  id, tenant_id (nullable), name, agent_name, version, template TEXT, variables JSONB,
  is_active, created_at
```

### 3.8 Integration（集成与审计）

```text
api_integrations
  id, tenant_id, provider ('tiktok_shop','qwen','deepseek','bocha','feishu'),
  status, config_enc JSONB, last_verified_at, created_at, updated_at

webhook_events
  id, tenant_id, provider, external_event_id, event_type, payload JSONB,
  signature_valid, status ('received','processed','failed'), processed_at, created_at
  UNIQUE (provider, external_event_id)

sync_jobs
  id, tenant_id, shop_id, resource_type, cursor, status, items_synced,
  started_at, finished_at, error JSONB

audit_logs
  id, tenant_id, user_id, actor_type ('user','agent','system'), action,
  resource_type, resource_id, ip_address, user_agent, detail JSONB, created_at

api_usage_logs
  id, tenant_id, provider, model, agent_name, workflow_id UUID, prompt_tokens,
  completion_tokens, total_tokens, cost_amount, cost_currency, latency_ms,
  status, created_at

outbox_events
  id, tenant_id, aggregate_type, aggregate_id, event_type, payload JSONB,
  status ('pending','published','failed'), published_at, created_at
```

> `outbox_events` 仅用于需要对外传播的副作用（推送通知、刷新缓存、调用 Webhook），不再用于跨数据库同步。

## 4. RAG Schema（`knowledge`）与 pgvector

```sql
CREATE SCHEMA IF NOT EXISTS knowledge;
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE knowledge.knowledge_chunks (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id BIGINT NOT NULL,
  document_id BIGINT NOT NULL,          -- 引用 public.knowledge_documents.id（同库，可加外键）
  chunk_index INT NOT NULL,
  content TEXT NOT NULL,
  token_count INT,
  metadata JSONB,
  embedding vector(1024),              -- 维度取决于嵌入模型
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX ON knowledge.knowledge_chunks
  USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON knowledge.knowledge_chunks (tenant_id, document_id);

CREATE TABLE knowledge.sop_documents (id, tenant_id, title, content, metadata JSONB, created_at);
CREATE TABLE knowledge.case_library  (id, tenant_id, title, situation, resolution, metadata JSONB, created_at);
```

- 向量维度是配置项，与嵌入模型绑定；更换模型需要重建索引。
- 向量行是可丢弃数据：重建 Worker 可从知识文档重新生成。
- 嵌入生成可以走异步任务，避免阻塞 API 请求。

## 5. Checkpoint Schema

```sql
CREATE SCHEMA IF NOT EXISTS checkpoint;
-- checkpoint, checkpoint_blobs, checkpoint_writes（由 LangGraph Checkpointer 管理）
```

- 与业务表隔离在同一数据库的不同 schema 中。
- PostgreSQL 是 LangGraph 官方支持的 Checkpointer 后端，**这是统一数据库后的一个重要收益**：不再需要为 MySQL 自研 Checkpointer。

## 6. Redis 键空间

```text
selleros:{env}:{tenant_id}:cache:metrics:{shop_id}:{date_range}
selleros:{env}:{tenant_id}:lock:workflow:{workflow_id}
selleros:{env}:{tenant_id}:ratelimit:{user_id}
selleros:{env}:workflow:{workflow_id}:events        （SSE 短期缓冲）
celery broker:  redis://.../1
celery backend: redis://.../2
```

除 Celery 结构外，所有键都必须设置 TTL。

## 7. 数据流转

```text
TikTokShopAdapter（mock/real）
   → 同步服务（幂等写入：商品、订单、库存、退货）
   → PostgreSQL 原始表
   → Semantic Layer 聚合任务
   → daily_shop_metrics / daily_product_metrics
   → Dashboard + Agent

Agent 输出 → agent_runs/messages/tool_calls → insight_reports
知识文档 → 分块+嵌入 Worker → knowledge.knowledge_chunks（pgvector）
```

## 8. 迁移策略（单一 Alembic 环境）

- 一个 Alembic 环境，连接 PostgreSQL；`target_metadata` 汇总全部模型。
- 迁移命名：`YYYYMMDD_NNNN_描述`。
- Schema 初始化：`CREATE EXTENSION` / `CREATE SCHEMA` 放在第一个迁移中（需要数据库超级用户或已预装扩展）。
- 每次 Schema 变更必须同时交付：模型修改、迁移、种子/Fixture 更新、Repository 测试。
- Demo 种子脚本幂等，在迁移之后运行。
- 回滚：autogenerate 结果必须人工审查；破坏性变更拆成两个迁移（先扩展，再收缩）。

## 9. 数据质量与安全规则

- 所有平台来源的行都带 `source` + `synced_at`。
- 订单/退款状态必须通过按市场的状态映射表转换，不能随意使用字符串。
- 指标必须可复现：给定原始数据和指标定义版本，计算结果完全一致。
- Demo 数据用固定随机种子生成，并标注 `data_source='demo'`。
- 应用层 Repository 强制 `tenant_id` 过滤；后续可加 PostgreSQL Row-Level Security 作为纵深防御（需要在连接上设置 `SET app.tenant_id`）。
- 只读查询使用单独的只读角色，仅授权白名单视图。

## 10. 实体关系总览（文字版 ER 图）

```text
tenants 1─* users（经 tenant_members）*─1 roles
tenants 1─* shops 1─* shop_authorizations
shops   1─* products 1─* product_skus
shops   1─* orders 1─* order_items *─1 products
shops   1─* inventory *─1 product_skus
orders  1─* shipments, returns
tenants 1─* workflows 1─* workflow_tasks / workflow_events / workflow_approvals
workflows 1─* agent_runs 1─* agent_messages / agent_tool_calls
workflows 1─* agent_evaluations
tenants 1─* insight_reports
tenants 1─* knowledge_documents 1─* knowledge.knowledge_chunks（同库，pgvector）
```
