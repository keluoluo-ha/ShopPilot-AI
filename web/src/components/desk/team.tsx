import {
  ApartmentOutlined,
  BarChartOutlined,
  TagsOutlined,
  GlobalOutlined,
  InboxOutlined,
  PlaySquareOutlined,
  UsergroupAddOutlined,
  NotificationOutlined,
  WalletOutlined,
} from "@ant-design/icons";

export function Spark() {
  return (
    <svg
      width="22"
      height="22"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M10 4l2.4 7 7 2.4-7 2.4-2.4 7-2.4-7-7-2.4 7-2.4zM19 1v7m-3.5-3.5h7M20 17v5m-2.5-2.5h5" />
    </svg>
  );
}
export const team: Record<string, { name: string; icon: typeof ApartmentOutlined; role: string }> = {
  supervisor: { name: "总控", icon: ApartmentOutlined, role: "拆解任务、调度、评估与汇总" },
  analytics: { name: "数据分析", icon: BarChartOutlined, role: "指标趋势与异常归因" },
  operations: { name: "运营", icon: InboxOutlined, role: "订单、退货与履约风险" },
  product: { name: "商品", icon: TagsOutlined, role: "商品、SKU 与库存诊断" },
  finance: { name: "财务", icon: WalletOutlined, role: "结算、费用与现金流分析" },
  content: { name: "内容", icon: PlaySquareOutlined, role: "短视频脚本与分镜" },
  research: { name: "市场研究", icon: GlobalOutlined, role: "类目调研与外部检索" },
  influencer: { name: "达人", icon: UsergroupAddOutlined, role: "达人类型与合作角度" },
  ads: { name: "广告", icon: NotificationOutlined, role: "广告创意与素材风险" },
};
export const contextMark = "\n\n【上轮任务背景】";
export function titleOf(query: string) {
  return query.split(contextMark)[0];
}
export const exampleTitle = "为什么最近退款变多了？算算影响，再帮我改一下视频开头。";
