# SellerOS Phase 1 Benchmark Report

- Total: 12
- Passed: 5
- Failed: 7
- Pass rate: 41.7%

## Aggregate metrics

- routing_accuracy: 1.0000
- plan_quality: 1.0000
- tool_accuracy: 1.0000
- completion_rate: 1.0000
- data_accuracy: 1.0000
- groundedness: 1.0000
- recovery_rate: 1.0000
- latency_ms: 28.8333
- prompt_tokens: 320.0000
- completion_tokens: 120.0000
- cost_amount: 0.0000

## By category

- intent: 5/12

## Failures

### bm-003 — 意图识别：哪个 SKU 卖得最好
- tool.get_products: expected={'tool': 'get_products', 'agent': 'product', 'expect_status': 'ok', 'arguments': {}} actual=[]

### bm-004 — 意图识别：库存有什么风险
- tool.get_products: expected={'tool': 'get_products', 'agent': 'operations', 'expect_status': 'ok', 'arguments': {}} actual=[]

### bm-005 — 意图识别：退货和退款情况怎么样
- tool.get_products: expected={'tool': 'get_products', 'agent': 'operations', 'expect_status': 'ok', 'arguments': {}} actual=[]

### bm-006 — 意图识别：帮我看看市场趋势
- tool.get_products: expected={'tool': 'get_products', 'agent': 'research', 'expect_status': 'ok', 'arguments': {}} actual=[]

### bm-007 — 意图识别：竞品数据能分析吗
- tool.get_products: expected={'tool': 'get_products', 'agent': 'research', 'expect_status': 'ok', 'arguments': {}} actual=[]

### bm-008 — 意图识别：分析商品毛利和定价
- tool.get_products: expected={'tool': 'get_products', 'agent': 'product', 'expect_status': 'ok', 'arguments': {}} actual=[]

### bm-010 — 意图识别：查询物流异常订单
- tool.get_products: expected={'tool': 'get_products', 'agent': 'operations', 'expect_status': 'ok', 'arguments': {}} actual=[]
