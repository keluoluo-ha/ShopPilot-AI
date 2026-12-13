# SellerOS 第三方 API 接入指南

- **版本：** Phase 1（v1.0 草案）
- **状态：** 待审阅
- **原则：** 任何集成在真正实现并验证之前，都不能声称「已完成」。不可用的 API 一律用接口 + Mock 表示。

---

## 1. 集成原则

1. 所有外部服务都在 **适配器（Adapter）** 接口之后；Agent 绝不直接调用供应商 SDK。
2. 每次调用必须有超时、退避重试和错误映射。
3. Provider 能力（工具调用、结构化输出、分页方式、限流）按供应商逐一验证，不能假设一致。
4. 不虚构 API 地址、参数或响应结构。官方权限不可用时，只设计接口并实现 Mock。
5. 每个外部响应都带来源信息：provider、来源类型、时间戳、URL（网页）。

## 2. 集成总览

| 供应商 | 用途 | 阶段 | 优先级 | 接入状态 |
|---|---|---|---|---|
| TikTok Shop Partner API | 店铺/商品/订单/库存数据 | 1B | P0 | 需要开发者应用 + OAuth；先做 Mock |
| 阿里云百炼 Qwen | 大模型 | 1A | P0 | OpenAI 兼容端点 |
| DeepSeek | 大模型 | 1A | P0 | OpenAI 兼容端点 |
| 智谱 GLM | 大模型 | 1A | P0 | OpenAI 兼容端点 |
| 火山引擎豆包 | 大模型（可选） | 1A | P0 可选 | OpenAI 兼容端点 |
| 博查 AI Search | 联网研究 | 1C | P1 | 需要 API Key；无 Key 时用 Mock |
| 飞书开放平台 | 日报推送 | 1E | P1 | 需要应用凭证；无凭证时用 Mock |
| Kalodata | 市场数据 | 后期 | P2 | 商业 API 未确认 |
| FastMoss | 市场数据 | 后期 | P2 | 商业 API 未确认 |
| ClickHouse | OLAP | 后期 | P2 | 非 Phase 1 |

## 3. TikTok Shop Partner API

官方文档：https://partner.tiktokshop.com/docv2/api-document

### 3.1 接入前提（需要核实，不能假设）
- 开发者账号与应用创建。
- 按市场的应用审核 / Scope 审批。
- 卖家通过 OAuth 2.0 授权。
- 各接口的可用版本和限流。

### 3.2 OAuth 流程（设计）
```text
GET /authorize?app_key=...&redirect_uri=...&state=...
  → 卖家授权 → 回调 ?code=...&state=...
POST 换取 token（code → access_token、refresh_token、过期时间）
  → 加密后写入 shop_authorizations
过期前刷新；遇到 401 先刷新一次再重试。
```
- `state` 随机生成并存入 Redis 校验。
- Redirect URI 白名单。
- Token 使用 AES-GCM 加密（密钥来自环境变量/密钥管理）。

### 3.3 适配器接口

```python
class TikTokShopAdapter(ABC):
    async def get_shop_info(self, shop_id: str) -> ShopInfo: ...
    async def list_products(
        self, shop_id: str, *, cursor=None, updated_after=None
    ) -> Page[Product]: ...
    async def get_product(self, shop_id: str, product_id: str) -> Product: ...
    async def list_orders(
        self, shop_id: str, *, cursor=None, time_range=None, status=None
    ) -> Page[Order]: ...
    async def get_order(self, shop_id: str, order_id: str) -> Order: ...
    async def list_inventory(self, shop_id: str, *, cursor=None) -> Page[InventoryItem]: ...
    async def list_returns(self, shop_id: str, *, cursor=None) -> Page[ReturnItem]: ...
    async def get_analytics(self, shop_id: str, time_range: TimeRange) -> ShopAnalytics: ...
```

实现：`MockTikTokShopAdapter`（Fixture 数据，固定随机种子）与 `RealTikTokShopAdapter`（签名 HTTP 调用、注入 OAuth Token）。通过 `TIKTOK_SHOP_PROVIDER=mock|real` 切换。

### 3.4 Mock 数据要求
- 泰、越两家 Demo 店铺，币种和时区不同。
- 30+ 天的订单、商品、SKU、库存、退货。
- 边界情况：取消订单、退款订单、缺货 SKU、物流延迟。
- 每条记录 `data_source='demo'`；API 响应包含 `demo_data: true`。

### 3.5 同步策略（Phase 1B）
- 按 `update_time` 游标增量同步；以 `(tenant_id, shop_id, source, external_id)` 唯一键幂等写入。
- 分页方式以官方文档为准（cursor / page_token）。
- 每种资源对应一个同步任务记录：游标、条数、错误。
- 感知限流：429 退避，并发受限。

### 3.6 Webhook（设计）
- 端点 `POST /api/v1/webhooks/tiktok-shop`。
- 按官方文档验证签名后再处理。
- 原始事件写入 `webhook_events`（`external_event_id` 唯一），异步处理。

## 4. 大模型供应商

### 4.1 统一接口
`ModelRouter.get(alias) -> ProviderAdapter`，提供 `chat`、`stream`、`embed`。

### 4.2 供应商（OpenAI 兼容基类）
| 供应商 | Base URL 环境变量 | 需要核实 |
|---|---|---|
| Qwen | `QWEN_BASE_URL` | JSON Schema、工具调用、流式 |
| DeepSeek | `DEEPSEEK_BASE_URL` | reasoner 模型的工具调用限制 |
| GLM | `GLM_BASE_URL` | JSON 模式细节 |
| 豆包 | `DOUBAO_BASE_URL` | 模型 ID 命名 |

每个模型的能力标志写在 `config/models.yaml`：
```yaml
models:
  qwen/qwen-max: {supports_tools: true, supports_json_schema: true, context_window: 32768, price_in: 0, price_out: 0}
```
（价格字段填入已核实的供应商定价，绝不硬编码在代码里。）

### 4.3 容错
- 每次调用有超时（默认 60 秒），429/5xx/超时按指数退避重试，连续失败切换到备用别名。
- Token 统计和成本记录写入 `api_usage_logs`。
- 每个供应商独立限流器。

## 5. 博查 AI Search（Research Agent）

文档：https://docs.bocha.cn/api/web-search

```python
class SearchProvider(ABC):
    async def search(self, query: str, *, count: int = 5) -> list[SearchResult]

class SearchResult(BaseModel):
    title: str; url: str; snippet: str; source: str; published_at: str | None
```

- `BochaSearchProvider`（真实）、`MockSearchProvider`（Fixture 结果）。
- Research Agent 必须引用 URL + 标题 + 获取时间；结果标记为 `public_web`。
- 抓取的网页内容是**不可信输入**（做 Prompt Injection 隔离）。

## 6. 飞书开放平台

文档：https://open.feishu.cn/document/

```python
class NotificationProvider(ABC):
    async def send_text(self, chat_id: str, text: str) -> NotificationResult: ...
    async def send_card(self, chat_id: str, card: dict) -> NotificationResult: ...


class FeishuNotificationProvider(NotificationProvider): ...  # tenant_access_token + 消息 API


class MockNotificationProvider(NotificationProvider): ...  # 只打日志
```

- tenant access token 缓存在 Redis 中直到过期。
- 没有凭证时使用 Mock，报告标记为「未推送」。
- 日报由 SellerOS 生成，飞书只负责送达。

## 7. 其他适配器（占位）

- `MarketDataAdapter`（Kalodata/FastMoss）：只有接口；在商业 API 确认前抛出 `NotConfiguredError`。
- `StorageAdapter`：开发环境用本地文件系统；后续实现 OSS/S3。
- `ERPAdapter` / `LogisticsAdapter`：不在 Phase 1 范围内。

## 8. 错误映射

| 外部情况 | 领域异常 | HTTP |
|---|---|---|
| 401/403 Token 失效 | `ExternalAuthError` | 401/403 |
| 429 限流 | `ExternalRateLimitError`（已重试） | 429 |
| 5xx / 超时 | `ExternalServiceError` | 502/504 |
| 响应数据不合法 | `ExternalValidationError` | 502 |
| 未配置 | `NotConfiguredError` | 503 |

## 9. 配置（`.env.example` 节选）

```dotenv
# LLM
QWEN_API_KEY=
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
GLM_API_KEY=
GLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4
DOUBAO_API_KEY=
DOUBAO_BASE_URL=

# TikTok Shop
TIKTOK_SHOP_PROVIDER=mock
TIKTOK_SHOP_APP_KEY=
TIKTOK_SHOP_APP_SECRET=
TIKTOK_SHOP_REDIRECT_URI=http://localhost:8000/api/v1/auth/tiktok/callback

# Search / Notification
BOCHA_API_KEY=
FEISHU_APP_ID=
FEISHU_APP_SECRET=
FEISHU_CHAT_ID=
SEARCH_PROVIDER=mock
NOTIFICATION_PROVIDER=mock
```

> 最终 `.env.example` 只保留代码真正读取的变量。

## 10. 每个集成的验收清单

- [ ] 已阅读官方文档并记录接口版本。
- [ ] 凭证只从环境变量读取。
- [ ] 适配器接口 + Mock 已实现并测试。
- [ ] 契约测试（respx）验证请求结构。
- [ ] 可选的真实调用测试标记为 `@pytest.mark.live`。
- [ ] 已记录限流、分页方式和错误码。
- [ ] 输出已标注数据来源。
