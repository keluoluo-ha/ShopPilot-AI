"use client";

import dynamic from "next/dynamic";
import type { EChartsOption } from "echarts";

// ECharts must render client-side only (it needs the DOM).
const ReactECharts = dynamic(() => import("echarts-for-react"), {
  ssr: false,
  loading: () => <div style={{ height: 320 }} />,
});

export function Chart({ option, height = 320 }: { option: EChartsOption; height?: number }) {
  return (
    <ReactECharts
      option={option}
      notMerge
      lazyUpdate
      style={{ height, width: "100%" }}
    />
  );
}
