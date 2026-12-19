"""Generate the editable SellerOS PRD diagrams as SVG files."""

from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "prd-assets"
INK = "#172b4d"
MUTED = "#52647b"
BLUE = "#2563eb"
TEAL = "#087f8c"
AMBER = "#b76a08"
LINE = "#9aacc3"
WHITE = "#ffffff"


class Diagram:
    def __init__(self, width: int, height: int, title: str, subtitle: str):
        self.width, self.height = width, height
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}">',
            '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
            'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            '<path d="M 0 0 L 10 5 L 0 10 z" fill="#7287a3"/></marker></defs>',
        ]
        self.rect(0, 0, width, height, "#f4f7fb", radius=0)
        self.rect(32, 30, 5, 55, BLUE, radius=2)
        self.text(52, 53, title, 27, INK, weight=700)
        self.text(52, 83, subtitle, 15, MUTED)

    def rect(self, x, y, w, h, fill=WHITE, stroke="none", radius=12):
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
        )

    def text(self, x, y, value, size=17, color=INK, weight=400, anchor="start"):
        self.parts.append(
            f'<text x="{x}" y="{y}" font-family="Microsoft YaHei, PingFang SC, '
            f'Noto Sans CJK SC, sans-serif" font-size="{size}" font-weight="{weight}" '
            f'fill="{color}" text-anchor="{anchor}">{escape(str(value))}</text>'
        )

    def path(self, points, arrow=True, dashed=False):
        d = "M " + " L ".join(f"{x} {y}" for x, y in points)
        extra = ' marker-end="url(#arrow)"' if arrow else ""
        if dashed:
            extra += ' stroke-dasharray="6 5"'
        self.parts.append(
            f'<path d="{d}" fill="none" stroke="#7287a3" stroke-width="2" '
            f'stroke-linejoin="round"{extra}/>'
        )

    def box(self, x, y, w, h, title, detail="", tone=BLUE):
        self.rect(x, y, w, h, WHITE, "#d3dfed")
        self.rect(x, y + 12, 4, h - 24, tone, radius=2)
        self.text(x + 16, y + 29, title, 19, INK, 700)
        if detail:
            self.text(x + 16, y + 53, detail, 14, MUTED)

    def save(self, name):
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / name).write_text("\n".join(self.parts) + "\n</svg>\n", encoding="utf-8")


def product_structure():
    d = Diagram(1120, 650, "图 1 · 产品功能结构", "从用户入口看功能模块与底层能力")
    d.rect(365, 112, 390, 62, "#17375e")
    d.text(560, 151, "SellerOS 经营分析平台", 23, WHITE, 700, "middle")
    d.path([(560, 174), (560, 196), (205, 196), (205, 220)])
    d.path([(560, 196), (560, 220)])
    d.path([(560, 196), (915, 196), (915, 220)])
    cards = [
        (40, "经营看板", ["Overview · 经营概览", "Product Analytics · 商品分析"], BLUE),
        (395, "AI 经营分析", ["AI Business Analyst · 提问", "Agent Workspace · 运行记录"], TEAL),
        (750, "日报与通知", ["Daily Reports · 历史日报", "定时生成 · 飞书通知"], AMBER),
    ]
    for x, title, lines, tone in cards:
        d.rect(x, 220, 330, 132, WHITE, "#d3dfed")
        d.rect(x + 14, 237, 5, 25, tone, radius=2)
        d.text(x + 29, 257, title, 21, INK, 700)
        for i, line in enumerate(lines):
            d.text(x + 18, 291 + i * 25, line, 15, MUTED)
        d.path([(x + 165, 352), (x + 165, 383)], arrow=False)
    d.path([(205, 383), (915, 383)], arrow=False)
    d.path([(560, 383), (560, 407)])
    d.rect(40, 407, 1040, 85, "#e6eefb", "#cbdcf4")
    d.text(60, 439, "业务能力", 19, INK, 700)
    d.text(
        60,
        470,
        "数据同步      ·      指标计算与查询      ·      AI 任务调度与工具      ·      报告生成",
        18,
        INK,
    )
    d.path([(560, 492), (560, 517)])
    d.rect(40, 517, 1040, 91, "#e4f3f1", "#c4e3dd")
    d.text(60, 549, "数据与外部服务", 19, INK, 700)
    d.text(
        60,
        579,
        "PostgreSQL / Redis      ·      TikTok Shop      ·      大模型      ·      搜索与飞书",
        18,
        INK,
    )
    d.save("01-product-structure.svg")


def user_journey():
    d = Diagram(1120, 735, "图 2 · 用户分析流程", "以“销售额下降，检查库存”为例")
    rows = [
        ("选择店铺并提问", "用户在 AI Business Analyst 输入问题", BLUE),
        ("创建分析任务", "后台返回任务编号，网页开始接收进度", BLUE),
        ("规划与取数", "系统安排相关角色，通过工具查询店铺数据", TEAL),
        ("检查与汇总", "检查任务结果和依据，必要时重新规划", TEAL),
        ("查看分析报告", "展示结论、依据和建议，可进入工作台查看记录", AMBER),
    ]
    for i, (title, detail, tone) in enumerate(rows):
        y = 115 + i * 112
        d.rect(248, y, 624, 75, WHITE, "#d3dfed")
        d.rect(264, y + 15, 44, 44, tone, radius=22)
        d.text(286, y + 43, f"{i + 1:02}", 16, WHITE, 700, "middle")
        d.text(325, y + 30, title, 20, INK, 700)
        d.text(325, y + 55, detail, 15, MUTED)
        if i < len(rows) - 1:
            d.path([(560, y + 75), (560, y + 112)])
    d.text(560, 703, "数据不足时说明缺失情况；经营决策由用户确认。", 15, MUTED, anchor="middle")
    d.save("02-user-journey.svg")


def agent_flow():
    d = Diagram(
        1120, 910, "图 3 · 多 Agent 分析流程", "任务可并行，评估后最多进行有限次数的重新规划"
    )
    d.box(393, 112, 334, 69, "理解问题", "提取意图和时间范围")
    d.path([(560, 181), (560, 202)])
    d.box(393, 202, 334, 69, "生成并校验计划", "检查角色、依赖和循环")
    d.path([(560, 271), (560, 300), (245, 300), (245, 323)])
    d.path([(560, 300), (455, 300), (455, 323)])
    d.path([(560, 300), (665, 300), (665, 323)])
    d.path([(560, 300), (875, 300), (875, 323)])
    for x, title in [(150, "数据分析"), (360, "商品分析"), (570, "市场研究"), (780, "运营检查")]:
        d.rect(x, 323, 190, 62, "#e4f3f1", "#c4e3dd")
        d.text(x + 95, 360, title, 19, TEAL, 700, "middle")
        d.path([(x + 95, 385), (x + 95, 414)], arrow=False)
    d.path([(245, 414), (875, 414)], arrow=False)
    d.path([(560, 414), (560, 438)])
    d.box(393, 438, 334, 69, "收集结果", "合并各角色的分析结果", TEAL)
    d.path([(560, 507), (560, 534)])
    d.box(393, 534, 334, 69, "评估结果", "检查任务完成情况与证据", TEAL)
    d.path([(727, 569), (997, 569), (997, 237), (727, 237)], dashed=True)
    d.text(860, 551, "需重规划", 15, AMBER, 700, "middle")
    d.path([(560, 603), (560, 646)])
    d.text(578, 631, "通过或达到重规划上限", 14, MUTED)
    d.box(393, 646, 334, 69, "汇总报告", "保留结论、建议与失败信息", AMBER)
    d.path([(560, 715), (560, 748)])
    d.rect(393, 748, 334, 57, "#17375e")
    d.text(560, 784, "保存记录并展示结果", 19, WHITE, 700, "middle")
    d.text(560, 860, "角色按需选用。工具调用先检查权限与参数。", 15, MUTED, anchor="middle")
    d.save("03-agent-workflow.svg")


def dashboard_wireframe():
    d = Diagram(1120, 730, "图 4 · 经营概览页面原型", "低保真布局示意，数字仅为占位示例")
    d.rect(40, 110, 1040, 570, WHITE, "#c7d4e5")
    d.rect(40, 110, 215, 570, "#17375e", radius=10)
    d.text(62, 153, "SellerOS", 24, WHITE, 700)
    for i, label in enumerate(["经营概览", "商品分析", "AI 经营分析", "任务工作台", "每日日报"]):
        y = 185 + i * 51
        if i == 0:
            d.rect(52, y, 190, 41, BLUE, radius=7)
        d.text(70, y + 27, label, 17, WHITE if i == 0 else "#d7e4f5")
    d.text(282, 154, "经营概览", 25, INK, 700)
    d.text(282, 184, "店铺 · 统计范围 · 币种", 15, MUTED)
    for x, label, value in [
        (282, "累计 GMV", "10,000 THB"),
        (544, "有效订单", "50 单"),
        (806, "日均 GMV", "1,429 THB"),
    ]:
        d.rect(x, 206, 240, 84, "#f4f7fb", "#d3dfed")
        d.text(x + 14, 234, label, 15, MUTED)
        d.text(x + 14, 267, value, 22, INK, 700)
    d.rect(282, 310, 764, 333, WHITE, "#d3dfed")
    d.text(302, 344, "GMV 与订单趋势", 19, INK, 700)
    for y in [390, 440, 490, 540, 590]:
        d.path([(334, y), (1018, y)], arrow=False, dashed=True)
    d.path([(334, 590), (334, 377)], arrow=False)
    d.path([(334, 590), (1018, 590)], arrow=False)
    d.parts.append(
        '<path d="M 350 539 L 455 493 L 560 510 L 665 433 L 770 455 L 875 407 '
        'L 1000 387" fill="none" stroke="#2563eb" stroke-width="4" '
        'stroke-linejoin="round"/>'
    )
    for x, day in [
        (350, "周一"),
        (455, "周二"),
        (560, "周三"),
        (665, "周四"),
        (770, "周五"),
        (875, "周六"),
        (1000, "周日"),
    ]:
        d.text(x, 619, day, 13, MUTED, anchor="middle")
    d.save("04-dashboard-wireframe.svg")


if __name__ == "__main__":
    product_structure()
    user_journey()
    agent_flow()
    dashboard_wireframe()
