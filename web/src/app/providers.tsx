"use client";
import { AntdRegistry } from "@ant-design/nextjs-registry";
import { ConfigProvider, App, Drawer, Popover } from "antd";
import zhCN from "antd/locale/zh_CN";
import {
  AppstoreOutlined,
  FileTextOutlined,
  MessageOutlined,
  PlusOutlined,
  ShopOutlined,
  WalletOutlined,
  MenuOutlined,
  TeamOutlined,
  DownOutlined,
  ProductOutlined,
} from "@ant-design/icons";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { createContext, Suspense, useContext, useEffect, useState } from "react";
import { WorkflowProvider, useWorkflowStore } from "@/lib/workflow-store";
import { GrowthStudioProvider } from "@/lib/growth-store";
import { api } from "@/lib/api";
import type { FinancePreview } from "@/lib/types";
import { Spark, team, titleOf } from "@/components/desk/team";

type Shop = FinancePreview["shops"][number];
const ShopContext = createContext<{
  shop?: Shop;
  shops: Shop[];
  choose: (id: number) => void;
  error: string;
  reload: () => void;
}>({ shops: [], choose: () => {}, error: "", reload: () => {} });
export const useDeskShop = () => useContext(ShopContext);
const links = [
  { url: "/overview", icon: AppstoreOutlined, title: "经营概览" },
  { url: "/products", icon: ProductOutlined, title: "商品与店铺" },
  { url: "/finance", icon: WalletOutlined, title: "财务看板" },
  { url: "/reports", icon: FileTextOutlined, title: "日报与预警" },
];
function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname(),
    params = useSearchParams();
  const run = params.get("run"),
    isDesk = path === "/",
    example = isDesk && !run && !params.has("new");
  const { exchanges } = useWorkflowStore();
  const [mobile, setMobile] = useState(false);
  const [history, setHistory] = useState<Awaited<ReturnType<typeof api.listWorkflows>>>([]);
  const [shops, setShops] = useState<Shop[]>([]);
  const [selected, choose] = useState<number>();
  const [error, setError] = useState("");
  const [version, retry] = useState(0);
  const [offline, setOffline] = useState(false);
  const reload = () => retry((v) => v + 1);
  useEffect(() => {
    const ctrl = new AbortController();
    api
      .financePreview(undefined, undefined, ctrl.signal)
      .then((data) => {
        if (ctrl.signal.aborted) return;
        setShops(data.shops);
        setError(data.shops.length ? "" : "暂无可用店铺");
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setError("店铺连接失败");
      });
    return () => ctrl.abort();
  }, [version]);
  useEffect(() => {
    let active = true;
    api
      .listWorkflows()
      .then((list) => {
        if (active) {
          setHistory(list);
          setOffline(false);
        }
      })
      .catch(() => {
        if (active) setOffline(true);
      });
    return () => {
      active = false;
    };
  }, [version, exchanges.length]);
  const shop = shops.find((s) => s.id === selected) ?? shops[0];
  const recent = new Map<string, string>();
  for (const item of exchanges) if (item.workflowId) recent.set(item.workflowId, item.question);
  for (const item of history) recent.set(item.workflow_id, item.query);
  const sidebar = (
    <div
      className="rail"
      onClick={(e) => {
        if ((e.target as HTMLElement).closest("a")) setMobile(false);
      }}
    >
      <Link href="/" className="brand">
        <svg width="36" height="36" viewBox="0 0 36 36" aria-hidden>
          <path fill="currentColor" d="M0 10L18 1l18 9-18 9z" />
          <path fill="#589afe" d="M0 18l5-2.5L18 22l13-6.5 5 2.5-18 9z" />
          <path fill="#9ccaff" d="M0 26l5-2.5L18 30l13-6.5 5 2.5-18 9z" />
        </svg>
        SellerOS
      </Link>
      <Link className="create" href="/?new=1">
        <PlusOutlined />
        新建任务
      </Link>
      <Link
        href={run && isDesk ? "?run=" + encodeURIComponent(run) : "/"}
        className={"home " + (isDesk || path === "/content" ? "selected" : "")}
      >
        <Spark />
        AI 工作台
      </Link>
      <h4>经营中心</h4>
      {links.map(({ url, icon: Icon, title }) => (
        <Link key={url} href={url} className={path === url ? "selected" : ""}>
          <Icon />
          {title}
        </Link>
      ))}
      <h4 className="rule">最近任务</h4>
      <div className="recent">
        {[...recent].map(([id, q]) => (
          <Link
            title={titleOf(q)}
            key={id}
            href={"/?run=" + encodeURIComponent(id)}
            className={isDesk && id === run ? "selected" : ""}
          >
            <MessageOutlined />
            <span>{titleOf(q)}</span>
          </Link>
        ))}
        <Link href="/" className={example ? "selected" : ""}>
          <MessageOutlined />
          <span>积木套装退款分析 · 示例</span>
        </Link>
        {offline && <button onClick={reload}>历史任务离线 · 重试</button>}
      </div>
      <div className="shopLine">
        <ShopOutlined />
        <div>
          {example ? (
            <>
              <strong>VN01 · 越南店</strong>
              <small>演示店铺</small>
            </>
          ) : (
            <>
              <strong>{shop?.name ?? (error || "正在连接店铺")}</strong>
              <small>{shop ? shop.market + " · " + shop.currency : "SellerOS"}</small>
            </>
          )}
        </div>
      </div>
    </div>
  );
  return (
    <ShopContext.Provider value={{ shop, shops, choose, error, reload }}>
      <div className="shell">
        <aside>{sidebar}</aside>
        <Drawer
          placement="left"
          open={mobile}
          onClose={() => setMobile(false)}
          styles={{ body: { padding: 0 }, wrapper: { width: 254 } }}
          title="导航"
        >
          {sidebar}
        </Drawer>
        <div className="stage">
          <header className="deskHead">
            <button className="hamburger" aria-label="打开导航" onClick={() => setMobile(true)}>
              <MenuOutlined />
            </button>
            {isDesk && <strong>AI 工作台</strong>}
            {example && <span className="sample">示例数据</span>}
            {!isDesk && <Link href="/">返回 AI 工作台</Link>}
            <Popover
              trigger="click"
              placement="bottomRight"
              content={
                <div className="members">
                  {Object.entries(team).map(([id, { icon: Icon, name, role }]) => (
                    <div key={id}>
                      <Icon />
                      <b>{name}</b>
                      <span>{role}</span>
                    </div>
                  ))}
                </div>
              }
            >
              <button className="outline">
                <TeamOutlined />
                团队成员 · {Object.keys(team).length}
                <DownOutlined style={{ fontSize: 11 }} />
              </button>
            </Popover>
          </header>
          <div className={isDesk ? "canvas" : "business"}>{children}</div>
        </div>
      </div>
    </ShopContext.Provider>
  );
}
export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <AntdRegistry>
      <ConfigProvider
        locale={zhCN}
        theme={{
          token: {
            colorPrimary: "#2467df",
            colorText: "#183154",
            borderRadius: 10,
            colorBorderSecondary: "#d8e6fa",
            fontFamily: '"Segoe UI","Microsoft YaHei",sans-serif',
            fontSize: 13,
            fontSizeHeading3: 18,
            fontSizeHeading4: 15,
            fontSizeHeading5: 14,
            controlHeight: 30,
          },
        }}
      >
        <App>
          <WorkflowProvider>
            <GrowthStudioProvider>
              <Suspense fallback={<p>正在打开 SellerOS…</p>}>
                <Shell>{children}</Shell>
              </Suspense>
            </GrowthStudioProvider>
          </WorkflowProvider>
        </App>
      </ConfigProvider>
    </AntdRegistry>
  );
}
