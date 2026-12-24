# SellerOS Agent 设计

- **版本：** Phase 1（v1.0 草案）
- **状态：** 待审阅
- **相关文档：** [系统架构](./ARCHITECTURE.md)、[产品需求](./PRD.md)

---

## 1. 设计目标

1. 分层 Supervisor + 领域子图 + **动态任务 DAG**。
2. 并行执行，且**共享状态带 Reducer，防止写入覆盖**。
3. LLM 判断之前先做确定性验证。
4. 有界恢复：最大重试、最大重规划、最大深度。
5. 每个决策可追溯：为什么选这个 Agent、为什么用这个工具、用了什么数据、得出了什么结论。

## 2. Agent 清单（Phase 1）

| Agent | 模型别名 | 可用工具（仅 L0/L1） | 输出 |
|---|---|---|---|
| Supervisor | `supervisor` | 只有规划/报告类工具，无原始数据工具 | 计划、路由、最终报告 |
| Analytics | `reasoning` | `query_metrics`、`calculate_*`、`decompose_gmv_change`、`detect_anomalies`、`generate_business_report` | 指标、趋势、异常、解释 |
| Product | `fast` | `get_products`、`get_product_detail`、`compare_products`、`calculate_profit_margin`、`generate_product_report` | 商品排名、增长/下滑、库存风险 |
| Research | `fast` | `search_web`（博查）、`get_category_trends`、`get_competitor_info` | 带来源的市场发现 |
| Operations | `fast` | `get_orders`、`get_abnormal_orders`、`get_inventory`、`get_low_stock_products`、`get_shipping_status`、`get_returns` | 运营问题、行动优先级 |

模型别名到具体模型的映射在 `config/models.yaml` 中；Agent 代码中绝不出现供应商名称。

## 3. 共享状态

```python
class TaskStatus(str, Enum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class TaskNode(BaseModel):
    task_key: str
    agent: str
    description: str
    dependencies: list[str] = []
    status: TaskStatus = TaskStatus.PENDING
    attempt: int = 0
    max_attempts: int = 2
    timeout_seconds: int = 180
    result_ref: dict | None = None  # 引用（数据库 ID / 产物 ID），不存完整内容
    error: dict | None = None


class AgentResultRef(BaseModel):
    agent: str
    task_key: str
    run_id: str  # agent_runs.id
    status: str
    summary: str
    artifact_ref: str | None  # insight_report id / 存储 key
    confidence: str = "medium"


class EvaluationResult(BaseModel):
    task_completed: bool
    data_accuracy: float
    evidence_score: float
    business_logic_valid: bool
    missing_information: list[str] = []
    issues: list[str] = []
    should_replan: bool = False
    feedback: str = ""


class SellerOSState(TypedDict, total=False):
    workflow_id: str
    tenant_id: str
    user_id: str
    shop_id: str
    market: str
    currency: str
    user_query: str
    user_context: dict

    intent: dict  # 任务类型、实体、时间范围、置信度
    execution_plan: dict
    task_dag: list[TaskNode]
    active_tasks: list[str]
    completed_tasks: list[str]
    failed_tasks: list[str]

    agent_results: dict[str, AgentResultRef]  # 以 task_key 为键
    tool_calls: list[dict]
    evaluation_results: list[EvaluationResult]
    evaluation_passed: bool

    retry_count: int
    replan_count: int
    requires_replanning: bool
    approval_status: str | None

    final_report: dict | None
    errors: list[dict]
    created_at: str
    updated_at: str
```

### Reducer 规则（并行执行的关键）

| 字段 | Reducer | 原因 |
|---|---|---|
| `agent_results` | 按 key 合并 dict，同一 key 后写覆盖 | 并行 Agent 写不同的 task_key |
| `tool_calls` | 追加（`operator.add`） | 并发工具调用不能互相覆盖 |
| `completed_tasks` / `failed_tasks` / `active_tasks` | 追加 + 差集辅助函数 | 并发状态更新 |
| `errors` | 追加 | 错误永不丢失 |
| `evaluation_results` | 追加 | 保留多次重规划的历史 |
| 标量字段（`retry_count`、`replan_count`、`final_report`） | 取最后值，只由 Supervisor 节点写入 | 避免并发写 |

规则：
- 领域 Agent 绝不写 Supervisor 拥有的标量字段。
- 每个并行分支只写自己的 `agent_results[task_key]`。
- 大载荷存数据库/OSS，State 里只保留引用。

## 4. Supervisor 图

```text
START
  → intent_parse          （结构化输出：任务类型、时间范围、店铺、需要的 Agent）
  → plan                  （LLM Planner → JSON 计划 → DAG 校验）
  → validate_plan         （有环？深度？任务数？Agent 是否可用？）
      ├─ 不合法 → replan_or_fail
      ▼
  → dispatch_ready_tasks  （根据 DAG 计算就绪任务集合）
  → [Send(...) 每个任务] → 任务子图（每个 Agent）
  → collect_results       （合并结果，更新 DAG 状态）
  → dag_complete? ── 否 ──→ dispatch_ready_tasks
      │ 是
  → aggregate
  → evaluate              （先规则，后 LLM Judge）
      ├─ 通过 → synthesize → persist_report → END
      └─ 不通过 → replan ──(replan_count < max)──→ plan
                     └─(耗尽)──→ fail_with_partial_report → END
```

### 节点职责

| 节点 | 作用 | 是否用 LLM |
|---|---|---|
| `intent_parse` | 分类任务、提取时间范围与实体 | 是（结构化） |
| `plan` | 生成带 Agent、依赖、描述的任务列表 | 是（结构化）+ 启发式兜底 |
| `validate_plan` | 环路检测（DFS）、最大深度、任务数、Agent 白名单 | 否 |
| `dispatch_ready_tasks` | 拓扑排序得到就绪集合 | 否 |
| `collect_results` | 更新状态、记录失败 | 否 |
| `evaluate` | 规则检查 + Judge | 混合 |
| `replan` | 根据评估反馈新增/修正任务 | 是（结构化） |
| `synthesize` | 合并各 Agent 摘要生成报告 | 是 |

## 5. 动态任务 DAG

- Planner 输出 JSON，由 Pydantic（`PlanSchema`）校验；未知 Agent/工具直接拒绝。
- DAG 校验：key 唯一、依赖存在、无环、最大任务数（如 12）、最大深度（如 3）。
- 执行：就绪任务在 `Send` 扇出（或受限 asyncio 池）下用 `asyncio.gather` 并发执行。
- 每个任务有超时和 `max_attempts`。
- 失败策略（每个任务可配置，默认 `retry_then_skip_noncritical`）：

| 失败类型 | 处理动作 |
|---|---|
| 超时 / 临时 API 错误 | 退避重试 |
| 模型错误 / 限流 | 切换备用模型 |
| 工具 Schema 错误 | 带错误信息重新提示一次，仍失败则任务失败 |
| 数据不可用 | 标记 `skipped` 并记录原因；非关键任务继续 |
| 关键失败 / 评估分数低 | 重规划 |
| 风险操作 | 中断等待人工审批（Phase 2 写操作） |

- 并发上限（如 4 个并行任务），保护 API 限流。

## 6. 领域子图

每个 Agent 是一个小图：

```text
START → load_context → select_tools（白名单）→ tool_loop（有界）
      → reason/format（结构化输出）→ self_check → END
```

- `tool_loop` 有上限（如最多 8 次工具调用）。
- 工具白名单由 Prompt 和 Tool Gateway 双重强制。
- 输入：任务描述 + 限定上下文（店铺、市场、时间范围、上游任务结果引用）。
- 输出：`AgentOutput`（摘要、发现、证据、置信度；产物载荷存数据库/存储）。

### Agent 契约

```python
class AgentInput(BaseModel):
    workflow_id: str
    tenant_id: str
    shop_id: str
    market: str
    currency: str
    task_key: str
    description: str
    time_range: TimeRange
    upstream_results: list[AgentResultRef] = []


class AgentOutput(BaseModel):
    task_key: str
    agent: str
    status: Literal["completed", "failed", "skipped"]
    summary: str
    findings: list[Finding]  # 每条含 claim、evidence_refs、source_type
    metrics: dict[str, Decimal] = {}
    recommendations: list[Recommendation] = []
    confidence: Literal["high", "medium", "low"]
    error: str | None = None
```

### Finance 只读工具（Phase 4B）

只有 `finance` 可以调用下列 6 个 L0 工具。模型负责选择工具，服务端从工具返回值提取数字和证据，忽略模型直接给出的金额。草稿仅在内存中生成，不写业务表，也不调用支付、ERP 或客户系统。

| 工具 | 数据与限制 |
|---|---|
| `get_settlement_summary` | 汇总 GMV、有效订单、退款和净收入。实际结算金额需要平台账单。 |
| `get_fee_breakdown` | 标注缺失的平台费、佣金和物流成本。不能用 GMV 减净收入倒推费用。 |
| `get_profit_by_product` | 按商品 ID 列出销量、退款前收入和分摊退款。缺少进货成本时不做毛利排名。可传 `limit`，默认 10，最多 20。 |
| `analyze_refund_cost` | 退款率等于退款订单数除以有效订单数。分母为零时标记不可用。运费和处理成本另列为缺失项。 |
| `get_cashflow_risk` | 与紧邻的上一个等长周期比较，提示净收入下降或退款率上升。缺少到账记录时无法判断实际回款风险。 |
| `draft_finance_report_section` | 以店铺指标生成本地中文草稿，注明比较结果和数据缺口。 |

所有工具都需要店铺当地的起止日期，如 `{"start":"2026-11-01","end":"2026-11-30"}`，含首尾，最多 366 天。租户与店铺取自 `ToolContext`，币种取自日指标表。店铺日数据不完整或混合币种时不返回该周期合计。没有可比历史时仍可查看当前周期数据。

工具结果包含 `source`、`evidence_refs`、`currency`、`metrics`、`basis` 和 `unavailable`。金额以十进制字符串返回，缺失项及原因写入 `unavailable`，不以零代替。证据引用按表、租户、店铺、日期和币种定位，未取到可核实的数据时可以为空。

店铺日表 `daily_shop_metrics.net_revenue_amount` 已扣退款，不能重复扣减。商品日表 `daily_product_metrics.net_revenue_amount` 和语义视图 `semantic.order_daily.net_revenue` 均为退款前收入。商品退款由现有聚合器按一笔订单中的不同商品均摊。

### Finance 工作流和报告（Phase 4C）

在 AI Business Analyst 中选店铺，输入“分析 2026-11-01 至 2026-11-30 的结算、退款成本和现金流风险，生成财务报告”。点“查看运行过程”可在 Agent Workspace 查看任务、工具和评估。示例日期需要对应店铺有日指标数据。

复用 `POST /api/v1/workflows`，传入 `shop_id` 和 `query`。后续查询都使用同一租户的 `X-Tenant-ID` 和返回的工作流 ID。

| 路径后缀 | 内容 |
|---|---|
| `/{id}/events` | SSE 推送意图、计划、任务开始及完成、聚合、评估、报告就绪和流结束。可用 `after` 从指定序号之后继续。 |
| `/{id}/snapshot` | 查看当前任务状态和最终报告。 |
| `/{id}/trace` | 查看时间线、Agent 运行、工具调用及其证据、评估过程和最终报告。 |

财务章节位于 `final_report.sections`，按 `agent == "finance"` 查找。章节包含时间范围、币种、指标、数据缺口、证据、异常判断和人工核查建议。商品分析还会返回已核实的商品数据。所有建议仅供人工参考，工作流不执行写操作。

明确的日期优先于模型推断。“本月”从月初算到店铺当地今天，“最近 N 天”含今天。无法确定查询范围时，系统提示补充日期。模型未返回工具调用时，系统可按问题中的财务关键词选择本地工具。纯财务任务使用规则评估，缺失账单等数据记录在 `missing_information`，不会为补齐缺失金额反复请求模型。任务完成只表示查询和分析结束，数据是否齐全应查看 `unavailable`。

### 财务看板（Phase 4D）

打开 `/finance`，选择店铺和日期即可查看成交总额、净收入、退款和有效订单。默认选中当前租户下首个有日指标的店铺，展示截至该店铺最新指标日的最近 14 天。上期指紧邻本期的等长时段。

看板通过 `GET /api/v1/metrics/finance` 只读查询。可传 `shop_id`，自定义日期需同时传 `start` 和 `end`，含首尾最多 366 天。切换筛选和刷新都不会启动工作流或调用模型。净收入与平台实际回款分开显示，缺少进货成本时不计算毛利，也不生成毛利排名。

点击“生成财务报告”才会按当前店铺和日期启动上述工作流。点击“查看运行过程”进入工作台，可核对工具调用和证据。在同一页面会话内返回看板会保留筛选，并按店铺和日期匹配报告。

## 7. Evaluator 与 Replanner

### 确定性检查（先执行）
- 必需指标齐全且为数值。
- SQL 成功执行，返回行数在合理范围。
- 币种一致：无跨币种求和。
- 时间范围与意图一致。
- 报告完整：必需章节齐全。
- 证据：每个数值结论都引用了指标/工具结果。

### LLM Judge（仅在确定性检查通过后）
- 按评分标准打分：业务逻辑正确性、解释质量、可执行性、有据可查（Groundedness）。
- 返回结构化 `EvaluationResult`，含 `should_replan`。

### 边界限制
- `MAX_RETRIES = 2`（每任务）、`MAX_REPLANS = 2`（每 Workflow）、`MAX_TASKS = 12`、`MAX_TOOL_CALLS_PER_AGENT = 8`、每 Workflow 的 `MAX_TOKEN_BUDGET`。
- 重规划只针对缺失信息新增任务；已完成的任务直接复用。

## 8. Checkpoint 与恢复

- LangGraph Checkpointer 以 `thread_id = workflow_id` 在每个节点后保存 State。
- MySQL 版 Saver 保证持久性；Redis 可选做热缓存。
- API：`POST /workflows/{id}/resume`、`POST /workflows/{id}/cancel`。
- Interrupt（`interrupt()`）用于审批门（Phase 2 写操作），Phase 1 只读流程不需要。
- 幂等：节点副作用（数据库写入）以 `workflow_id + task_key + attempt` 为键。

## 9. Prompt 策略

- 每个 Agent 的 System Prompt 放在 `prompts/<agent>/`，是可带变量的版本化模板。
- 模型支持时强制 JSON Schema 输出，否则 JSON 模式 + Pydantic 校验 + 一次修复重试。
- 工具描述简短、精确，并写明使用限制。
- 外部内容（网页、商品标题）用不可信分隔符包裹，绝不当作指令。

## 10. Agent 可观测性

每个 Workflow 持久化：
- 计划和 DAG 版本（初始及每次重规划后）。
- 每次 Agent 运行：模型、输入/输出 Token、成本、耗时。
- 工具调用：名称、脱敏参数、状态、耗时、结果引用。
- 评估：分数、问题、反馈。
- 最终报告及证据引用。

`GET /api/v1/workflows/{id}/trace` 返回这条时间线，供 Agent Workspace UI 展示。

## 11. 测试策略

| 层级 | 方法 |
|---|---|
| 契约 | 每个 Agent 输出用 Fixture LLM 响应验证是否符合 `AgentOutput` |
| 单元 | DAG 校验器（环路、深度、重复）、Reducer、评估规则 |
| 子图 | 用 Fake 模型和 Fake 工具运行单个 Agent 图 |
| Workflow | 用录制的 LLM Trace 完整跑 Supervisor（确定性） |
| 评估 | Benchmark 用例，检查预期意图、指标和评分 |

## 12. 扩展点

- 新增 Agent：实现 `agents/<name>/`，注册到 Agent Registry 和 `config/agents.yaml`，把工具加入白名单，添加 Prompt 模板和测试。
- 新增工具：在 `tools/registry` 定义 Schema/风险/权限，在 `integrations` 实现供应商调用，添加契约测试。
- 新增模型：在 `config/models.yaml` 添加 Provider 适配器条目、能力标志和契约测试。
