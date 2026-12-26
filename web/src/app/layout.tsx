import type { Metadata } from "next";
import { Suspense } from "react";
import "./globals.css";

import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "SellerOS - TikTok Shop Seller Intelligence",
  description: "Multi-agent business intelligence for TikTok Shop sellers in Southeast Asia",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="zh-CN">
      <body>
        <Providers>
          <Suspense fallback={null}>{children}</Suspense>
        </Providers>
      </body>
    </html>
  );
}
