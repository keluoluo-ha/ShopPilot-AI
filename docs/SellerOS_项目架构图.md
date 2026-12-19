# SellerOS 项目架构图

基于当前仓库代码整理的 Phase 1 逻辑架构。图中展示主要模块和调用关系，具体部署与配置以运行环境为准。

![SellerOS 项目架构图](architecture-assets/selleros-architecture.png)

## 如何阅读

1. **Web 与 API**。用户通过五个页面查看经营数据、提出分析问题或查看日报。FastAPI 接收请求，SSE 向页面发送工作流进度。
2. **业务与数据服务**。同步服务读取店铺数据，聚合服务计算日指标，语义层定义查询视图，日报服务整理指标和预警。
3. **多 Agent 编排**。Supervisor 规划任务，按需调用数据、商品、市场和运营角色。工具网关检查权限与参数后执行查询，评估环节可触发有限次数的重新规划。
4. **后台任务**。Celery Beat 按配置触发日报任务，Redis 传递任务，Worker 执行任务。同步和指标聚合也提供 Worker 任务。
5. **外部服务与存储**。TikTok Shop、搜索、飞书通过适配器接入。模型路由将逻辑别名映射到 DeepSeek 模型配置。PostgreSQL 保存业务数据和运行记录，Redis 用于任务队列和 OAuth 临时状态等。

实线表示主要调用或处理方向，虚线表示共享依赖、工具访问或重规划。工具网关的具体处理函数也会直接查询数据库，图中将这些访问归入数据服务与存储范围。

## 一次 AI 提问的例子

用户询问最近七天销售额为什么下降。网页提交问题，API 创建工作流。主管安排数据分析和按需的运营检查，角色通过工具网关查询数据。系统评估结果、汇总报告，并通过事件流展示进度。

## 代码位置

| 图中模块 | 主要目录 |
|---|---|
| Web、API | `web/src/`、`apps/api/` |
| 业务与数据服务 | `backend/services/` |
| 多 Agent、工具网关 | `backend/agents/`、`backend/orchestration/`、`backend/tools/` |
| 后台任务 | `backend/workers/` |
| 外部服务与模型 | `backend/integrations/`、`backend/services/model_router/` |
| 数据与配置 | `database/`、`config/`、`compose.yaml` |

## 当前边界

- TikTok Shop 默认使用模拟适配器。真实接入需要官方接口配置、凭据和联调。
- 租户目前通过临时请求头传递。正式上线需要完成身份认证及店铺授权验证。
- 仓库提供检查点模块，当前 API 创建工作流引擎时尚未注入检查点。取消与恢复需要进一步完善和验证。
- 本图描述代码结构，未验证真实外部服务的可用性。

## 图片维护

可编辑源文件为 `architecture-assets/selleros-architecture.svg`，PNG 适合直接插入文档或演示稿。更新图示后可在仓库根目录运行以下命令重新生成图片。

```powershell
python scripts/generate_architecture_diagram.py
node scripts/render_architecture.cjs
```

PNG 渲染需要先安装 `web/` 的前端依赖。
