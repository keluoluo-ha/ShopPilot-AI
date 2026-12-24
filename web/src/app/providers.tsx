"use client";

import { BarChartOutlined, DashboardOutlined, FileTextOutlined, FundOutlined, MessageOutlined, PlayCircleOutlined, RobotOutlined } from "@ant-design/icons";
import { AntdRegistry } from "@ant-design/nextjs-registry";
import { App as AntdApp, ConfigProvider, Layout, Menu, theme } from "antd";
import type { MenuProps } from "antd";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

const items: MenuProps["items"] = [
  { key: "/", icon: <DashboardOutlined />, label: <Link href="/">Overview</Link> },
  { key: "/products", icon: <BarChartOutlined />, label: <Link href="/products">Product Analytics</Link> },
  { key: "/finance", icon: <FundOutlined />, label: <Link href="/finance">Finance</Link> },
  { key: "/analyst", icon: <MessageOutlined />, label: <Link href="/analyst">AI Business Analyst</Link> },
  { key: "/workspace", icon: <RobotOutlined />, label: <Link href="/workspace">Agent Workspace</Link> },
  { key: "/content", icon: <PlayCircleOutlined />, label: <Link href="/content">Growth Studio</Link> },
  { key: "/reports", icon: <FileTextOutlined />, label: <Link href="/reports">Daily Reports</Link> },
];

import { GrowthStudioProvider } from "@/lib/growth-store";
import { WorkflowProvider } from "@/lib/workflow-store";

export function Providers({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const selected = items?.map((i) => String(i?.key)).filter((k) => k !== "/" && pathname.startsWith(k));
  const selectedKeys = selected && selected.length > 0 ? selected : ["/"];

  return (
    <AntdRegistry>
      <ConfigProvider theme={{ algorithm: theme.defaultAlgorithm, token: { borderRadius: 8 } }}>
        <AntdApp>
          <WorkflowProvider>
            <GrowthStudioProvider>
              <Layout style={{ minHeight: "100vh" }}>
                <Layout.Sider collapsible breakpoint="lg" collapsed={collapsed} onCollapse={setCollapsed} width={220}>
                  <div style={{ color: "#fff", fontWeight: 700, fontSize: 18, padding: "18px 16px" }}>
                    {collapsed ? "S" : "SellerOS"}
                  </div>
                  <Menu theme="dark" mode="inline" selectedKeys={selectedKeys} items={items} />
                </Layout.Sider>
                <Layout>
                  <Layout.Content style={{ padding: 24, maxWidth: 1400, width: "100%", margin: "0 auto" }}>
                    {children}
                  </Layout.Content>
                </Layout>
              </Layout>
            </GrowthStudioProvider>
          </WorkflowProvider>
        </AntdApp>
      </ConfigProvider>
    </AntdRegistry>
  );
}
