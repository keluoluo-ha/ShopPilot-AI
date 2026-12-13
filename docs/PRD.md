# SellerOS 产品需求文档（PRD）

- **项目：** SellerOS
- **版本：** Phase 1（v1.0 草案）
- **目标市场：** 东南亚 TikTok Shop（优先泰国、越南）
- **文档负责人：** 产品 + AI 工程
- **状态：** 待审阅

---

## 1. 项目背景

东南亚 TikTok Shop 卖家的经营工具是割裂的：

- 平台数据分散在卖家中心、广告、财务、履约等不同页面。
- 经营决策依赖 Excel 和经验直觉。
- 市场情报工具经常把「估算数据」和「平台官方数据」混在一起展示，不标注来源。
- 现有「AI 助手」只能回答问题，不能规划、交叉验证、自评估，也拿不出可审计的经营决策。

SellerOS 是面向跨境卖家的**多 Agent 商业智能操作系统（Multi-Agent Business Intelligence Operating System）**。Phase 1 构建「AI 经营分析团队」：由 Supervisor 统领 Analytics、Product、Research、Operations 四个专业 Agent，读取店铺数据、发现问题与机会、自我校验，并输出可执行的经营报告。

> 工作区文件夹名为 `ShopPilot AI`，但产品名和所有内部命名统一使用 **SellerOS**。

## 2. 问题定义

对于一个泰/越 TikTok Shop 卖家：

1. 「这周 GMV 为什么跌了？」需要人工合并订单、退款、广告、库存数据才能回答。
2. 「该推哪些商品？」既需要内部销售数据，也需要外部市场信息。
3. 「明天该做什么？」仪表盘只给图表，不给答案。
4. 信任缺失：不同工具的 GMV 数字对不上，因为指标口径各不相同。

## 3. 产品愿景与定位

**愿景：** 一个把杂乱的电商数据变成可信、可解释、可执行决策的 AI 操作系统。

**Phase 1 定位：**

- 不是聊天机器人：每个回答都有查询计划、数据来源、评估结果和完整 Trace 支撑。
- 不是 ERP：Phase 1 只做只读分析和建议，不自动退款、改价、投放广告或采购。
- 不是造假演示：拿不到的数据明确显示为 `unavailable`。

### 核心价值支柱

| 支柱 | 含义 |
|---|---|
| 数字可信 | 所有指标来自 Semantic Layer + 确定性 SQL/Python 计算 |
| 多 Agent 深度 | 动态规划、并行领域 Agent、评估与重规划 |
| 可解释 | 每条洞察都带证据、数据来源、时间范围和计算口径 |
| 市场感知 | 泰/越本地化：币种、时区、语言、市场规则都放在适配器与配置中 |
| 可执行 | 按优先级排序的行动建议 + 每日经营日报 |

## 4. 目标用户

| 角色 | 描述 | 核心需求 |
|---|---|---|
| 店主 / 运营者 | 1–5 家店，跨境，亲力亲为 | 每日健康检查、增长机会、异常提醒 |
| 运营负责人 | 管库存和履约 | 库存风险、异常订单、行动优先级 |
| 增长 / 内容负责人 | 负责商品和营销 | 商品排名、市场趋势、竞品研究 |
| 内部分析师 | 验证 AI 输出 | 可追溯性、指标定义、数据来源 |

**Phase 1 租户模型：** 一个租户可拥有多个市场的多家店铺；用户只能看到所属租户范围内的店铺。

## 5. 市场与本地化

- **主要市场：** 泰国（THB，Asia/Bangkok，泰语）、越南（VND，Asia/Ho_Chi_Minh，越南语）。
- **配置驱动：** 国家代码、币种、时区、语言、平台费率规则、订单状态映射、市场专属适配器都必须是配置，不能把某一市场的业务逻辑硬编码进核心系统。
- **币种：** 金额用 `Decimal` 存储，保留原始币种、汇率、汇率来源和换算金额。未经明确换算，禁止跨币种求和。
- **时间：** 存 UTC 时间，保留原始时区；日聚合按店铺业务时区计算，并显式记录 `metric_date` + `timezone`。
- **语言：** UI 与报告输出支持本地化；Agent Prompt 以英文为主，输出时再做本地化渲染。

## 6. 核心用户旅程

### J1 自然语言问数
> 「过去 7 天店铺 GMV 是多少？和前 7 天相比增长了多少？」

解析时间范围 → 生成受约束的查询计划 → Semantic Layer → 只读 SQL → 确定性计算 → 图表 + 计算口径 + 数据来源。

### J2 商品诊断
> 「帮我分析哪些商品表现最好，哪些商品有增长潜力。」

Product Agent 分析内部表现，Analytics 提供指标，Research 补充外部市场信息，输出带证据的排名。

### J3 经营决策
> 「分析我的店铺过去 7 天表现，找出 3 个最重要的增长机会，并制定行动计划。」

Supervisor 规划动态 DAG，并行执行 Agent，Evaluator 检查，必要时 Replanner 重新规划，最终整合成报告。

### J4 每日日报
按配置时间定时执行：刷新数据 → 多 Agent 分析 → 评估 → 报告写入 MySQL → 可选推送飞书。

## 7. 范围

### 本期范围（Phase 1）

- Monorepo 骨架、FastAPI 后端、MySQL + PostgreSQL/pgvector + Redis。
- ModelRouter（Qwen / DeepSeek / GLM / 豆包，统一接口）。
- Mock TikTok Shop 适配器（明确标注 Demo 数据）；真实适配器接口 + OAuth 流程设计。
- Semantic Layer 与受约束的自然语言问数。
- Supervisor + Analytics + Product + Research + Operations，动态 DAG、并行执行、共享状态、评估器、重规划、断点续跑。
- Tool Gateway 权限与风险检查（仅 L0/L1）。
- Dashboard：Overview、Product Analytics、AI Business Analyst、Agent Workspace、Daily Reports。
- 基于 Celery 的每日日报 + 飞书通知适配器（无凭证时优雅降级）。
- 至少 50 条 Benchmark 用例的评估体系。

### 不在本期范围

AI 视频生成、达人建联、自动广告投放、自动订单处理、退款、采购、改价、完整 ERP/物流、写操作（L2/L3）、ClickHouse OLAP、Kubernetes、移动端。

## 8. 功能需求

优先级：**P0** = Phase 1 必须；**P1** = Phase 1 应当；**P2** = 后续。

### 8.1 数据与集成

| 编号 | 优先级 | 需求 |
|---|---|---|
| FR-D1 | P0 | 提供 `TikTokShopAdapter` 接口和 Mock 实现，生成泰/越 Demo 店铺、商品、订单、库存、退货。 |
| FR-D2 | P0 | 所有 Demo 数据标记 `data_source=demo`，API/UI 中返回 `demo_data=true`。 |
| FR-D3 | P0 | 设计并记录真实 OAuth 授权流程；Token 加密存储。 |
| FR-D4 | P1 | 增量同步任务，幂等写入 + 同步游标。 |
| FR-D5 | P1 | Webhook 接收端点，含签名校验（设计 + Mock 校验）。 |
| FR-D6 | P2 | 第三方市场数据（Kalodata、FastMoss），授权确认后通过适配器接入。 |

### 8.2 Semantic Layer 与分析

| 编号 | 优先级 | 需求 |
|---|---|---|
| FR-A1 | P0 | 定义指标：GMV、Revenue、Orders、Units Sold、AOV、ASP、Refund Amount、Refund Rate、Cancellation Rate、Product Sales Contribution、Inventory Quantity、Inventory Risk。 |
| FR-A2 | P0 | 每个指标定义包含：名称、业务定义、SQL/Python 表达式、数据源、币种/时区规则、过滤规则、更新频率。 |
| FR-A3 | P0 | 自然语言问数必须编译成受约束的查询计划（指标、维度、过滤、时间范围、对比），绝不允许 LLM 直接写任意 SQL。 |
| FR-A4 | P0 | 查询使用只读数据库账号，只访问白名单视图；强制行数限制、超时和租户过滤。 |
| FR-A5 | P0 | 数值结果（GMV、AOV、增长率）由确定性计算得出，LLM 只负责解释。 |
| FR-A6 | P1 | 异常检测（z-score / IQR / 环比对比），带严重程度和原因说明。 |
| FR-A7 | P1 | 环比分析（周环比、日环比），明确处理不完整周期。 |

### 8.3 Agent

| 编号 | 优先级 | 需求 |
|---|---|---|
| FR-G1 | P0 | Supervisor 解析意图，生成动态任务 DAG（任务数量可变、有依赖关系、检测环路）。 |
| FR-G2 | P0 | 独立任务并行执行；共享状态使用显式 Reducer，避免写入丢失。 |
| FR-G3 | P0 | Analytics、Product、Research、Operations 各有类型化输入/输出契约，可独立测试。 |
| FR-G4 | P0 | Evaluator 结合确定性检查和 LLM-as-judge，返回结构化 `EvaluationResult`。 |
| FR-G5 | P0 | Replanner 受最大重规划次数和最大重试次数约束。 |
| FR-G6 | P0 | Workflow 支持断点保存，失败后可恢复，支持人工审核中断。 |
| FR-G7 | P0 | Agent 运行、消息、工具调用、评估结果持久化，可按 Workflow ID 追溯。 |
| FR-G8 | P1 | 每个 Workflow/Agent 有 Token 与成本预算，超限即停止。 |

### 8.4 Tool Gateway

| 编号 | 优先级 | 需求 |
|---|---|---|
| FR-T1 | P0 | 每个工具必须有：name、description、输入/输出 Schema、provider、权限、风险等级、超时、重试策略、幂等键。 |
| FR-T2 | P0 | 权限检查在 Gateway 中强制执行，而不是写在 Prompt 里。 |
| FR-T3 | P0 | Phase 1 只允许 L0（只读）和 L1（分析/报告）工具。 |
| FR-T4 | P0 | 工具参数执行前用 Pydantic 校验。 |
| FR-T5 | P1 | 记录工具调用的耗时、状态、脱敏参数和结果引用。 |

### 8.5 Dashboard 与报告

| 编号 | 优先级 | 需求 |
|---|---|---|
| FR-U1 | P0 | Overview：GMV、Revenue、Orders、AOV、销售/订单趋势、国家拆分、Top 商品、异常、增长机会。 |
| FR-U2 | P0 | Product Analytics：排名、趋势、贡献度、增长/下滑、库存风险。 |
| FR-U3 | P0 | AI Business Analyst：自然语言提问、解析后的查询计划、所用指标定义、数据来源、时间范围、计算结果、追问。 |
| FR-U4 | P0 | Agent Workspace：运行状态、任务 DAG、Agent 日志、工具调用、评估结果、失败重试、最终报告。 |
| FR-U5 | P0 | Daily Reports：每日日报、历史日报、增长机会、异常记录、建议行动。 |
| FR-U6 | P1 | 飞书推送日报和异常预警（无凭证时适配器为空操作）。 |

## 9. 非功能需求

| 类别 | 要求 |
|---|---|
| 多租户 | 所有业务表含 `tenant_id`；Repository 层始终注入租户范围；跨租户访问拒绝并记日志。 |
| 性能 | Demo 数据下仪表盘查询 < 2 秒；Mock 数据 + 远程 LLM 下单个业务 Workflow < 3 分钟。 |
| 可靠性 | 退避重试、所有外部调用有超时、幂等写入、Workflow 可恢复。 |
| 安全 | 密钥走环境变量/密钥管理；OAuth Token 加密；审计日志；防 Prompt Injection；限流。 |
| 可观测 | 结构化 JSON 日志，含 request/workflow ID；Prometheus 指标 + Grafana 看板；OpenTelemetry Trace。 |
| 可测试 | 单元、集成、Agent 契约、Workflow 测试 + Benchmark 评估。 |
| 可移植 | Docker Compose 支持 Windows/macOS/Linux；Phase 1 不用 Kubernetes。 |
| 数据质量 | 来源标注（`platform`/`third_party_estimate`/`public_web`/`llm_inference`）、新鲜度时间戳、显式 `unavailable`。 |

## 10. 数据来源与置信度模型

每条展示给用户的洞察都必须携带：

```text
source_type: platform | third_party_estimate | public_web | llm_inference
provider: tiktok_shop | bocha | kalodata(placeholder) | internal
url / document reference (for external sources)
as_of: timestamp
confidence: high | medium | low
```

规则：

- 平台数据只能来自店铺适配器/数据库。
- 第三方估算数据绝不冒充 TikTok Shop 官方数据。
- LLM 推理结论标注为推断，而非事实。
- 缺失数据标为 `unavailable`，绝不静默估算。

## 11. 安全与合规

- 租户与店铺隔离在 Repository 和 API 两层实现。
- OAuth access/refresh token 加密存储（AES-GCM，密钥来自环境变量/密钥管理）。
- 代码或 Prompt 中不得出现 API Key。
- 工具权限在服务端强制校验。
- 防 Prompt Injection：外部内容视为不可信，用分隔符包裹，绝不当作指令；Agent 只允许使用白名单工具。
- 按租户限流；按 Workflow 限制 Token 和步数预算。
- 审计：登录、工具调用、报告生成、数据访问。
- PII 最小化，日志脱敏。

## 12. 成功指标

| 指标 | Phase 1 目标 |
|---|---|
| Benchmark 通过率 | ≥ 80%（50+ 用例） |
| BI Demo 数值准确率 | 确定性校验 100% |
| 报告结论有据可查（Groundedness） | ≥ 90% |
| Workflow 完成率（Mock 数据） | ≥ 95% |
| Workflow 延迟中位数 | < 3 分钟 |
| 单 Workflow 成本 | 可追踪；Mock 数据下目标 < ¥1 |
| 跨租户隔离测试 | 100% 通过 |

## 13. 验收 Demo

### Demo 1：自然语言问数
「过去 7 天店铺 GMV 是多少？和前 7 天相比增长了多少？」
→ 正确解析时间范围、Semantic 查询、确定性 GMV、环比、图表、计算口径与数据来源。

### Demo 2：商品诊断
「帮我分析哪些商品表现最好，哪些商品有增长潜力。」
→ 商品排名、证据、外部信息标注来源、增长建议。

### Demo 3：经营决策
「分析我的店铺过去 7 天表现，找出 3 个最重要的增长机会，并制定行动计划。」
→ Supervisor DAG、并行 Agent、Evaluator、Replanner、带证据和优先级的报告。

### Demo 4：每日日报
定时运行 → 分析 → 评估 → 报告入库 → 飞书推送（未配置时明确记录为空操作）。

所有 Demo 必须支持 Mock 数据模式，并清楚标注数据来源。

## 14. 风险

| 风险 | 影响 | 应对 |
|---|---|---|
| TikTok Shop API 授权/权限不可用 | 真实数据阶段受阻 | Mock 适配器先行；适配器接口稳定；记录已验证的权限范围 |
| LLM 规划输出不稳定 | DAG 质量差 | 结构化输出 + Schema 校验 + 确定性兜底计划 |
| 指标口径漂移 | 决策错误 | Semantic Layer 作为唯一口径来源；每个指标有测试 |
| 多币种计算错误 | 财务不准 | Decimal + 显式汇率表；禁止跨币种求和 |
| 范围蔓延 | MVP 做不完 | 严格执行 Phase 1 范围外清单 |
| 第三方数据授权 | 法律风险 | 不抓取；只保留适配器占位 |

## 15. 待确认问题

1. 本项目可用的 TikTok Shop 开发者账号类型和市场权限有哪些？
2. 是否有可用的飞书应用租户做真实推送测试？
3. 博查 API Key 是否可用？不可用时是否用 `web_search` Mock Provider？
4. Demo 部署在哪里（本地 Docker Compose 还是云服务器）？
5. Phase 1 是否需要越/泰语 UI 本地化，还是只做报告输出本地化？
