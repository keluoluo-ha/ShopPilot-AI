import type { WorkflowSection, WorkflowTrace } from "@/lib/types";

export function parseWorkflowField(value: unknown): unknown {
  if (typeof value !== "string") return value;
  try {
    return JSON.parse(value) as unknown;
  } catch {
    return null;
  }
}

export function summaryValue(sections: WorkflowSection[], agent: string): string {
  return sections.find((section) => section.agent === agent)?.summary ?? "";
}

export function findToolPayload(trace: WorkflowTrace | null, tool: string): Record<string, unknown> | null {
  const call = trace?.tool_calls.find((item) => item.tool === tool);
  if (!call) return null;
  const parsed = parseWorkflowField(call.arguments);
  return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
}

export function extractBeats(sections: WorkflowSection[], trace: WorkflowTrace | null): string[] {
  const summary = summaryValue(sections, "content");
  const viral = summaryValue(sections, "research");
  const match = (summary || viral).match(/beats\[([\s\S]*?)\]/);
  if (match) return match[1].split(",").map((v) => v.trim().replace(/^['"]|['"]$/g, ""));
  const payload = findToolPayload(trace, "analyze_viral_pattern");
  return Array.isArray(payload?.beats) ? payload.beats.map(String) : [];
}

export function extractScript(sections: WorkflowSection[], trace: WorkflowTrace | null): string {
  const summary = summaryValue(sections, "content");
  const match = summary.match(/script:\s*([\s\S]*?)(?:;|$)/i);
  if (match) return match[1].trim();
  const payload = findToolPayload(trace, "generate_script");
  return typeof payload?.script === "string" ? payload.script : "";
}

export function extractStoryboard(trace: WorkflowTrace | null): Record<string, unknown>[] {
  const payload = findToolPayload(trace, "generate_storyboard");
  const scenes = payload?.scenes ?? payload?.storyboard;
  return Array.isArray(scenes) ? (scenes as Record<string, unknown>[]) : [];
}

export function extractAngles(sections: WorkflowSection[], agent: string): string[] {
  const summary = summaryValue(sections, agent);
  return [...summary.matchAll(/angle:\s*([^;]+)/gi)].map((m) => m[1].trim());
}
