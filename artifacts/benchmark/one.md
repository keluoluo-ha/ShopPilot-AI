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
- latency_ms: 35.0000
- prompt_tokens: 400.0000
- completion_tokens: 150.0000
- cost_amount: 0.0000

## By category

- failure_scenario: 0/1

## Failures

### bm-049 — 失败场景：环路计划被拒绝并重规划
- task.completed:shop_metrics: expected='shop_metrics' actual=['product_analysis']
- report.section:shop_metrics: expected='shop_metrics' actual=['product_analysis']
