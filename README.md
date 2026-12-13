# SellerOS

**Multi-Agent Business Intelligence Operating System for TikTok Shop sellers**  
面向东南亚 TikTok Shop 跨境卖家的多 Agent 商业智能操作系统（优先泰国、越南市场）。

> 工作区文件夹名为 `ShopPilot AI`，产品与代码内部命名统一为 **SellerOS**。

![status](https://img.shields.io/badge/status-Phase%201A%20complete-brightgreen)
![python](https://img.shields.io/badge/python-3.12%2B-blue)
![fastapi](https://img.shields.io/badge/FastAPI-async-009688)
![postgres](https://img.shields.io/badge/PostgreSQL%2016%2B-pgvector-336791)
![langgraph](https://img.shields.io/badge/LangGraph-planned-lightgrey)

> ⚠️ **Demo Data Notice**：在 Phase 1B 接入 TikTok Shop Partner API 之前，店铺、商品、订单数据全部为 **Mock / Demo 数据**，所有接口响应均带 `demo_data: true`，不得当作真实经营数据。

---

## 目录

- [项目定位](#项目定位)
- [当前进度](#当前进度)
- [系统架构](#系统架构)
- [主要能力](#主要能力)
- [技术栈](#技术栈)
- [快速开始](#快速开始)
- [API](#api)
- [配置说明](#配置说明)
- [项目结构](#项目结构)
- [开发路线](#开发路线)
- [测试与质量检查](#测试与质量检查)
- [文档](#文档)
- [常见问题](#常见问题)

---

## 项目定位

SellerOS 不是聊天机器人，而是一个能「规划 → 执行 → 评估 → 恢复 → 审批」的业务执行系统：

- **不是 Chatbot**：每个回答都有查询计划、数据来源、评估结果和完整 Trace。
- **不是 ERP**：Phase 1 只做只读分析与建议，不自动退款、改价、投放广告或采购。
- **不造假**：拿不到的数据明确显示为 `unavailable`，绝不编造。

核心价值：

1. 理解复杂电商经营任务
2. 动态拆解与规划（Dynamic Task DAG）
3. 多个专业 Agent 协作（Supervisor + 领域 Agent）
4. 基于真实数据确定性计算指标（Semantic Layer）
5. Evaluator 自校验、Replanner 有界重规划
6. 全程可追溯的 Agent Trace

## 当前进度

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 1A | 基础设施：FastAPI、PostgreSQL+pgvector、Redis、Docker Compose、数据模型、ModelRouter、Mock 适配器 | ✅ 已完成 |
| Phase 1B | 数据接入：OAuth、同步服务、Semantic Layer、指标计算 | ✅ 已完成 |
| Phase 1C | 多 Agent：Supervisor、4 个领域 Agent、动态 DAG、Evaluator、Checkpoint | ✅ 已完成 |
| Phase 1D | Dashboard：Next.js 前端 | ⬜ 待开始 |
| Phase 1E | 日报与飞书通知 | ⬜ 待开始 |

## 系统架构

```text
┌─────────────────────────────────────────────────────────────┐
│ Next.js Dashboard (Phase 1D)                                │
└──────────────────────────▲──────────────────────────────────┘
                           │ REST / SSE
┌──────────────────────────┴──────────────────────────────────┐
│ FastAPI Gateway  (apps/api)                                  │
│  请求ID / 统一响应 / 异常映射 / 租户上下文                     │
├─────────────────────────────────────────────────────────────┤
│ LangGraph Supervisor (Phase 1C)                              │
│   ├── Analytics Agent   商品/经营指标分析                     │
│   ├── Product Agent     商品表现与增长机会                     │
│   ├── Research Agent    市场/竞品研究                         │
│   └── Operations Agent  订单/库存/履约异常                     │
├─────────────────────────────────────────────────────────────┤
│ Tool Gateway (仅 L0 只读 / L1 分析)                            │
├─────────────────────────────────────────────────────────────┤
│ Adapters: TikTok Shop │ LLM(Qwen/DeepSeek/GLM) │ Bocha │ 飞书 │
├─────────────────────────────────────────────────────────────┤
│ PostgreSQL 16 + pgvector          Redis                      │
│ 业务数据 / RAG / Checkpoint       缓存 / 锁 / Celery / 限流     │
└─────────────────────────────────────────────────────────────┘
```

## 主要能力

### 已实现（Phase 1A）

- **应用骨架**：FastAPI 工厂、请求 ID 中间件、统一 `{code, message, data, request_id}` 响应、领域异常映射。
- **单一 PostgreSQL 数据库**：业务表、`knowledge`（pgvector RAG）、`checkpoint` 三个 Schema 共存。
- **多租户数据模型**：所有业务表带 `tenant_id` 索引；Repository 在构造时强制注入租户范围。
- **ModelRouter**：业务代码只使用逻辑别名（`supervisor` / `fast` / `reasoning` / `embedding`），支持重试、主备降级、Token 与成本统计。
- **TikTok Shop 适配器**：统一 ABC + 确定性 Mock 实现 + 显式未实现的 Real 桩。
- **健康检查**：应用 / PostgreSQL / Redis 三项状态。

### 规划中

- Semantic Layer 与自然语言问数（受约束查询计划，禁止 LLM 直接执行 SQL）
- 动态任务 DAG、并行执行、Evaluator / Replanner
- LangGraph Checkpoint / Resume、Human-in-the-loop 审批
- Agent Workspace、经营日报与飞书推送

## 技术栈

| 类别 | 选型 |
|---|---|
| 语言 | Python 3.12+ |
| Web | FastAPI、Uvicorn、Pydantic v2 |
| 数据访问 | SQLAlchemy 2.0（async）、asyncpg、Alembic |
| 数据库 | PostgreSQL 16+（pgvector）、Redis |
| Agent 框架 | LangChain / LangGraph（Phase 1C） |
| 大模型 | 阿里云百炼 Qwen、DeepSeek、智谱 GLM（OpenAI 兼容接口） |
| 前端 | Next.js、TypeScript、React、Ant Design、ECharts（Phase 1D） |
| 任务队列 | Celery + Redis（Phase 1E） |
| 可观测 | Prometheus 指标、Grafana 看板、OpenTelemetry、structlog |
| 部署 | Docker、Docker Compose、Nginx |

## 快速开始

### 前置要求

- Python 3.12+
- Docker Desktop

### 步骤

```powershell
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 2. 启动基础设施（PostgreSQL + pgvector、Redis）
docker compose up -d postgres redis

# 3. 执行数据库迁移
.\.venv\Scripts\python.exe -m alembic upgrade head

# 4. 写入 Demo 数据（幂等，可重复执行）
.\.venv\Scripts\python.exe -m database.seeds.seed_demo

# 5. 编译语义层视图（指标定义见 config/metrics/*.yaml）
.\.venv\Scripts\python.exe -m backend.services.semantic_layer.compiler

# 6. 启动 API
.\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --reload
```

打开 <http://127.0.0.1:8000/docs> 查看接口文档。

> macOS / Linux 用户把 `.\.venv\Scripts\python.exe` 换成 `.venv/bin/python`。

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/health` | 应用、PostgreSQL、Redis 状态 |
| GET | `/api/v1/shops` | Demo 店铺列表（泰国、越南） |
| GET | `/api/v1/shops/{shop_id}` | 店铺详情 |
| GET | `/api/v1/shops/{shop_id}/products` | 商品列表（游标分页，`limit` 1–100） |
| GET | `/api/v1/shops/{shop_id}/orders` | 订单列表（游标分页） |
| GET | `/api/v1/auth/tiktok/authorize` | 返回 OAuth 授权链接（需 `X-Tenant-ID` 头） |
| GET | `/api/v1/auth/tiktok/callback` | OAuth 回调，加密保存 Token |
| POST | `/api/v1/sync/shops/{shop_id}` | 同步店铺/商品/订单/库存/退货（幂等，可传 `full=true`） |
| POST | `/api/v1/sync/shops/{shop_id}/aggregate` | 按日期区间聚合日指标 |
| GET | `/api/v1/metrics` | 语义层指标目录（口径、粒度、来源表） |
| POST | `/api/v1/metrics/query` | 只读查询（仅白名单语义视图，强制租户过滤与行数上限） |
| POST | `/api/v1/webhooks/tiktok-shop` | TikTok Shop Webhook（验签、幂等入库） |

> `X-Tenant-ID` 是 JWT 鉴权上线前的临时租户标识。

统一响应格式：

```json
{
  "code": 0,
  "message": "ok",
  "data": { "demo_data": true, "items": [], "next_cursor": null, "total": 12 },
  "request_id": null
}
```

## 配置说明

复制 `.env.example` 为 `.env`：

```powershell
Copy-Item .env.example .env
```

| 变量 | 默认值（本地） | 说明 |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://selleros:selleros@localhost:5432/selleros` | PostgreSQL 连接串 |
| `REDIS_URL` | `redis://localhost:6380/0` | Redis（宿主机 6380，避免与本机已有 Redis 冲突） |
| `TIKTOK_SHOP_PROVIDER` | `mock` | `mock` 使用 Demo 数据；`real` 需配置官方凭证 |
| `TOKEN_ENCRYPTION_KEY` | 空 | OAuth Token 的 AES-256-GCM 密钥（base64url，32 字节）；空值时无法保存/读取加密 Token |
| `TIKTOK_SHOP_APP_KEY` / `TIKTOK_SHOP_APP_SECRET` | 空 | 真实 API 与 Webhook 验签凭证 |
| `TIKTOK_SHOP_ENDPOINTS_FILE` | `config/tiktok_shop_endpoints.yaml` | 官方接口路径（必须按文档填写，代码中不硬编码） |
| `MODEL_CONFIG_PATH` | `config/models.yaml` | 模型别名配置 |
| `LLM_DEFAULT_ALIAS` | `fast` | 默认模型别名 |

生成加密密钥：

```powershell
.\.venv\Scripts\python.exe -c "from backend.core.crypto import generate_key; print(generate_key())"
```

模型别名到具体模型（Qwen / DeepSeek / GLM）的映射在 `config/models.yaml` 中配置，业务代码中不出现供应商名称。

## 项目结构

```text
.
├── apps/
│   └── api/                     FastAPI 应用（入口、v1 路由、端点）
├── backend/
│   ├── core/                    配置、日志、异常、数据库、Redis、加密
│   ├── services/
│   │   ├── model_router/         模型路由（别名 → 供应商 → 降级）
│   │   ├── sync/                 TikTok Shop 幂等同步
│   │   ├── semantic_layer/       指标定义、注册表、编译为 SQL 视图
│   │   ├── query/               只读查询执行器（白名单、租户过滤、超时）
│   │   └── metrics/             日指标聚合
│   ├── integrations/tiktok_shop/ 适配器接口、Mock、Real、OAuth、签名客户端
│   ├── workers/                 Celery 应用与任务
│   ├── agents/                  （Phase 1C 领域 Agent）
│   ├── orchestration/           （Phase 1C LangGraph 编排）
│   └── tools/                   （Phase 1C Tool Gateway）
├── database/
│   ├── models/                  SQLAlchemy 模型
│   ├── repositories/            租户隔离的数据访问
│   ├── migrations/              Alembic
│   └── seeds/                   Demo 数据
├── config/
│   ├── models.yaml              模型别名配置
│   ├── metrics/                 语义层指标定义（YAML）
│   └── tiktok_shop_endpoints.yaml  官方接口路径
├── tests/                       单元与集成测试
├── docs/                        规划文档（中文）
├── infrastructure/docker/       PostgreSQL 初始化脚本
├── compose.yaml
├── pyproject.toml
└── README.md
```

## 开发路线

Phase 1 分五个阶段推进（详见 [docs/ROADMAP.md](docs/ROADMAP.md)）：

```text
1A 基础设施 ──→ 1B 数据接入 ──→ 1C 多 Agent ──→ 1D Dashboard ──→ 1E 日报通知
   ✅ 完成         ✅ 完成         待开始          待开始          待开始
```

## 测试与质量检查

```powershell
# 集成测试（需要 Docker 里的 PostgreSQL）
.\.venv\Scripts\python.exe -m pytest -m integration

# 代码风格
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .

# 类型检查（strict）
.\.venv\Scripts\python.exe -m mypy .
```

当前状态：`71 passed`（单元 62 + 集成 9），ruff/mypy 全部通过。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/PRD.md](docs/PRD.md) | 产品需求、用户旅程、验收 Demo |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 系统架构、分层、架构决策（ADR） |
| [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | 单一 PostgreSQL 数据库设计 |
| [docs/AGENT_DESIGN.md](docs/AGENT_DESIGN.md) | 多 Agent 设计、共享状态、Evaluator |
| [docs/API_INTEGRATION.md](docs/API_INTEGRATION.md) | TikTok Shop / LLM / 博查 / 飞书接入指南 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phase 1A–1E 任务与验收标准 |

## 常见问题

**Q: 为什么 Redis 端口是 6380？**  
A: 本地已有 Redis 占用 6379，Compose 中映射到 6380 避免冲突；可自行修改 `compose.yaml` 和 `REDIS_URL`。

**Q: 为什么 `uv` 没有使用？**  
A: 本机安装 `uv` 时网络下载卡住，改用 `venv + pip`，效果等价。

**Q: 数据是真实的吗？**  
A: 不是。当前全部为 Demo 数据（`data_source='demo'`），接口返回 `demo_data: true`。

**Q: 如何切换真实 TikTok Shop 数据？**  
A: Phase 1B 完成 OAuth 与 Partner API 接入后，设置 `TIKTOK_SHOP_PROVIDER=real`；当前该路径会返回 `NotConfiguredError`。

---

## License

私有项目，暂未开源授权。
