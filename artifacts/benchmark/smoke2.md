# SellerOS Phase 1 Benchmark Report

- Total: 1
- Passed: 0
- Failed: 1
- Pass rate: 0.0%

## Aggregate metrics

- routing_accuracy: 1.0000
- plan_quality: 1.0000
- tool_accuracy: 1.0000
- completion_rate: 1.0000
- data_accuracy: 1.0000
- groundedness: 1.0000
- recovery_rate: 1.0000
- latency_ms: 36.0000
- prompt_tokens: 320.0000
- completion_tokens: 120.0000
- cost_amount: 0.0000

## By category

- intent: 0/1

## Failures

### bm-004 — 意图识别：库存有什么风险
- tool.get_products: expected={'tool': 'get_products', 'agent': 'operations', 'expect_status': 'ok', 'arguments': {}} actual=[]
