"""Generate the current SellerOS architecture diagram as editable SVG."""

from pathlib import Path

from generate_prd_diagrams import INK, MUTED, Diagram

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "architecture-assets"
BLUE = "#2563eb"
TEAL = "#087f8c"
PURPLE = "#7255b8"
AMBER = "#a65f08"
PALE = "#ffffff"
BORDER = "#c9d8e8"


class Architecture(Diagram):
    def __init__(self):
        self.width, self.height = 1600, 1620
        self.parts = [
            '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1620" '
            'viewBox="0 0 1600 1620">',
            '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
            'markerWidth="7" markerHeight="7" orient="auto">'
            '<path d="M 0 0 L 10 5 L 0 10 z" fill="#7287a3"/></marker></defs>',
        ]
        self.rect(0, 0, 1600, 1620, "#f2f6fb", radius=0)
        self.rect(32, 27, 6, 65, BLUE, radius=3)
        self.text(52, 57, "SellerOS  |  TikTok Shop AI 经营分析系统", 35, INK, 700)
        self.text(53, 91, "项目架构 · 当前代码视角 · 多 Agent 分析、店铺数据与日报", 18, MUTED)
        self.text(1568, 58, "PHASE 4", 18, BLUE, 700, "end")
        self.text(1568, 88, "当前代码视角", 15, MUTED, anchor="end")

    def panel(self, x, y, w, h, number, title, tone=BLUE, subtitle=""):
        self.rect(x, y, w, h, PALE, BORDER, radius=14)
        self.rect(x + 16, y + 15, 35, 35, tone, radius=9)
        self.text(x + 33.5, y + 39, number, 17, "#ffffff", 700, "middle")
        self.text(x + 63, y + 40, title, 23, INK, 700)
        if subtitle:
            self.text(x + 18, y + 70, subtitle, 15, MUTED)

    def card(self, x, y, w, h, title, lines=(), tone=BLUE, fill="#f5f8fd"):
        self.rect(x, y, w, h, fill, BORDER, radius=9)
        self.rect(x + 9, y + 12, 4, h - 24, tone, radius=2)
        self.text(x + 21, y + 27, title, 18, INK, 700)
        for i, line in enumerate(lines):
            self.text(x + 21, y + 49 + i * 21, line, 15, MUTED)

    def save(self):
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "selleros-architecture.svg").write_text(
            "\n".join(self.parts) + "\n</svg>\n", encoding="utf-8"
        )


def build():
    d = Architecture()

    # User-facing application
    d.panel(
        32, 116, 1120, 166, "01", "Web 前端", BLUE, "Next.js · TypeScript · Ant Design · ECharts"
    )
    for x, title, detail in [
        (50, "经营概览", "Overview"),
        (268, "商品分析", "Product Analytics"),
        (486, "AI 经营问答", "Business Analyst"),
        (704, "任务工作台", "Agent Workspace"),
        (922, "财务分析", "Finance Dashboard"),
    ]:
        d.card(x, 196, 212, 69, title, (detail,))

    # API entry point
    d.path([(592, 282), (592, 306)])
    d.panel(
        32, 306, 1120, 142, "02", "API 接入层", BLUE, "FastAPI · /api/v1 · REST 请求与 SSE 事件流"
    )
    for x, title in [
        (50, "店铺 / 授权"),
        (324, "同步 / 指标查询"),
        (598, "工作流 / 事件流"),
        (872, "内容 / 视频 / 日报"),
    ]:
        d.card(x, 384, 260, 48, title)

    # Backend service layers
    d.path([(592, 448), (592, 466), (302, 466), (302, 486)])
    d.path([(592, 466), (872, 466), (872, 486)])
    d.panel(32, 486, 540, 435, "03", "业务与数据服务", TEAL, "同步、统计、查询与报告")
    d.card(
        50,
        566,
        504,
        75,
        "店铺数据同步",
        ("适配器读取商品、订单、库存、退货", "按标识更新 · 记录同步任务"),
        TEAL,
    )
    d.card(
        50,
        651,
        504,
        75,
        "每日指标聚合",
        ("计算 GMV、订单数、客单价", "写入店铺 / 商品日指标"),
        TEAL,
    )
    d.card(
        50,
        736,
        504,
        75,
        "语义层与只读查询",
        ("YAML 指标定义 → SQL 视图", "查询白名单、行数与超时限制"),
        TEAL,
    )
    d.card(
        50,
        821,
        504,
        81,
        "日报服务",
        ("组合指标、预警和可选 AI 分析", "保存报告与通知投递记录"),
        TEAL,
    )

    # Agent workflow
    d.panel(
        592,
        486,
        560,
        664,
        "04",
        "多 Agent 编排",
        PURPLE,
        "LangGraph · Workflow Engine · 共享任务状态",
    )
    d.card(612, 564, 504, 76, "理解问题与规划", ("主管解析意图，生成任务并校验依赖",), PURPLE)
    d.path([(864, 640), (864, 655)])
    d.rect(612, 655, 504, 130, "#f1edfb", "#d9cff2", radius=9)
    d.text(629, 682, "按需分配领域角色", 18, INK, 700)
    for index, label in enumerate([
        "Analytics · 数据", "Product · 商品", "Research · 市场",
        "Operations · 运营", "Content · 内容", "Influencer · 达人",
        "Ads · 广告", "Finance · 财务", "Supervisor · 总控",
    ]):
        x = 629 + (index % 3) * 162
        y = 696 + (index // 3) * 29
        d.rect(x, y, 151, 25, "#ffffff", "#d9cff2", radius=6)
        d.text(x + 75.5, y + 17, label, 11, PURPLE, 700, "middle")
    d.path([(864, 785), (864, 801)])
    d.card(
        612,
        801,
        504,
        81,
        "工具网关 Tool Gateway",
        ("检查角色权限、参数与风险，记录调用", "查询指标、商品、库存、订单、财务或搜索"),
        PURPLE,
    )
    d.path([(864, 882), (864, 898)])
    d.card(612, 898, 504, 76, "评估与重规划", ("规则检查 + 可选模型评审，有限次重规划",), PURPLE)
    d.path([(1116, 936), (1135, 936), (1135, 602), (1116, 602)], dashed=True)
    d.path([(864, 974), (864, 990)])
    d.card(612, 990, 504, 69, "汇总分析报告", ("摘要、依据、建议与未完成信息",), PURPLE)
    d.path([(864, 1059), (864, 1075)])
    d.card(612, 1075, 504, 59, "运行记录与 SSE", (), PURPLE)
    d.text(835, 1111, "事件、工具调用、评估、结果", 14, MUTED)
    d.path([(612, 841), (582, 841), (582, 690), (572, 690)], dashed=True)

    # Background processing
    d.panel(32, 943, 540, 207, "05", "后台任务", AMBER, "Celery Beat · Redis · Celery Worker")
    for x, title, line in [
        (50, "Beat", "定时触发"),
        (220, "Redis", "任务队列"),
        (390, "Worker", "执行任务"),
    ]:
        d.card(x, 1025, 150, 72, title, (line,), AMBER)
    d.path([(200, 1060), (220, 1060)])
    d.path([(370, 1060), (390, 1060)])
    d.text(51, 1127, "已配置日报调度；支持同步与指标聚合任务", 15, MUTED)

    # Adapters
    d.panel(
        32,
        1174,
        1120,
        178,
        "06",
        "外部服务适配",
        TEAL,
        "统一接口封装外部请求，按配置选择真实服务或模拟实现",
    )
    d.card(
        50,
        1250,
        350,
        84,
        "TikTok Shop",
        ("OAuth、签名请求、数据同步", "默认 Mock，真实接口按配置启用"),
        TEAL,
    )
    d.card(416, 1250, 350, 84, "Seedance 视频", ("创建、查询、下载视频任务", "默认 Mock，真实模式需密钥"), TEAL)
    d.card(
        782, 1250, 352, 84, "搜索与通知", ("Tavily / 博查 / 飞书 / Mock", "真实服务按配置启用"), TEAL
    )

    # Storage
    d.panel(
        32,
        1376,
        1120,
        194,
        "07",
        "数据与基础设施",
        BLUE,
        "Docker Compose · 数据库迁移由 Alembic 管理",
    )
    d.card(
        50,
        1452,
        708,
        99,
        "PostgreSQL + pgvector",
        ("店铺、商品、订单、库存、日指标、语义视图", "工作流、财务、内容任务、审计、日报与授权记录"),
        BLUE,
    )
    d.card(775, 1452, 359, 99, "Redis", ("Celery 消息与结果后端", "OAuth 临时状态"), BLUE)
    # Shared data dependencies routed through the left margin
    d.path([(32, 603), (12, 603), (12, 1290), (32, 1290)], dashed=True)
    d.path([(32, 774), (22, 774), (22, 1501), (32, 1501)], dashed=True)

    # Shared model gateway
    d.panel(1176, 116, 392, 304, "08", "模型路由", PURPLE, "Model Router · config/models.yaml")
    d.card(1194, 196, 356, 79, "逻辑别名", ("supervisor / reasoning / fast",), PURPLE)
    d.path([(1372, 275), (1372, 288)])
    d.card(1194, 288, 356, 76, "DeepSeek 适配器", ("主模型 / 备用模型 · 重试",), PURPLE)
    d.text(1196, 397, "模型调用与用量估算", 15, MUTED)
    d.path([(1116, 602), (1164, 602), (1164, 239), (1194, 239)], dashed=True)

    # Shared safeguards
    d.panel(1176, 440, 392, 337, "09", "公共治理能力", BLUE, "贯穿 API、服务和 AI 工具")
    d.card(1194, 520, 356, 72, "租户范围", ("X-Tenant-ID · 当前演示方式",), BLUE)
    d.card(1194, 602, 356, 72, "工具与查询约束", ("角色权限、参数、超时、白名单",), BLUE)
    d.card(1194, 684, 356, 72, "日志与追踪", ("请求 ID、工作流事件、工具记录",), BLUE)

    d.panel(1176, 797, 392, 280, "10", "运行配置", AMBER, "配置与密钥分离")
    d.card(1194, 877, 356, 73, "环境配置", (".env · 数据库与服务凭据",), AMBER)
    d.card(
        1194,
        960,
        356,
        96,
        "业务配置",
        ("models.yaml · 模型", "metrics / reports · 指标与日报"),
        AMBER,
    )

    d.panel(1176, 1097, 392, 473, "11", "实现边界", AMBER, "代码现状与上线前关注事项")
    d.card(
        1194,
        1177,
        356,
        94,
        "平台接入",
        ("真实 TikTok 接口需凭据与联调", "模拟数据可用于本地演示"),
        AMBER,
        "#fff8eb",
    )
    d.card(
        1194,
        1281,
        356,
        94,
        "认证与隔离",
        ("租户请求头为临时机制", "正式上线需用户认证与授权"),
        AMBER,
        "#fff8eb",
    )
    d.card(
        1194,
        1385,
        356,
        100,
        "任务恢复",
        ("Finance 仅做只读分析", "不执行改价、补货或发券", "正式认证与写操作仍待后续"),
        AMBER,
        "#fff8eb",
    )
    d.text(1197, 1530, "详见架构图说明文档", 15, MUTED)

    d.path([(36, 1595), (74, 1595)], arrow=True)
    d.text(86, 1601, "主要调用方向", 15, MUTED)
    d.path([(255, 1595), (293, 1595)], arrow=True, dashed=True)
    d.text(305, 1601, "共享依赖 / 重规划", 15, MUTED)
    d.text(1568, 1601, "SellerOS · 架构示意", 15, MUTED, anchor="end")
    d.save()


if __name__ == "__main__":
    build()
