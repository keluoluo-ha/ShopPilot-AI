// Thin fetch wrapper around the SellerOS API.
// Tenant scoping uses the temporary X-Tenant-ID header (JWT comes later).

import type {
  ApiResponse,
  InsightReport,
  MetricsQueryResult,
  TraceEvent,
  WorkflowStartResult,
  WorkflowTrace,
} from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000/api/v1";
const DEMO_TENANT = Number(process.env.NEXT_PUBLIC_DEMO_TENANT ?? 1);

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-Tenant-ID": String(DEMO_TENANT),
      ...(init.headers ?? {}),
    },
    cache: "no-store",
  });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      message = body?.error?.message ?? body?.detail ?? message;
    } catch {
      // non-JSON error body
    }
    throw new ApiError(message, response.status);
  }
  const body = (await response.json()) as ApiResponse<T>;
  return body.data;
}

export const api = {
  health: () => request<Record<string, unknown>>("/health"),

  querySql: (sql: string, limit = 500) =>
    request<MetricsQueryResult>("/metrics/query", {
      method: "POST",
      body: JSON.stringify({ sql, limit }),
    }),

  listMetrics: () => request<unknown[]>("/metrics"),

  startWorkflow: (payload: { query: string; shop_id: number; market: string; currency: string }) =>
    request<WorkflowStartResult>("/workflows", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listWorkflows: () =>
    request<
      {
        workflow_id: string;
        status: string;
        query: string;
        replan_count: number;
        started_at: string;
        finished_at: string | null;
        has_report: boolean;
      }[]
    >("/workflows"),

  listReports: () => request<InsightReport[]>("/reports"),

  notifyReport: (reportId: number, messageType: "text" | "card") =>
    request<{ delivery_id: number; status: string; provider_mode: string }>(
      `/reports/${reportId}/notify?message_type=${messageType}`,
      { method: "POST" },
    ),

  getTrace: (workflowId: string) => request<WorkflowTrace>(`/workflows/${workflowId}/trace`),

  getWorkflow: (workflowId: string) =>
    request<Record<string, unknown>>(`/workflows/${workflowId}`),

  cancelWorkflow: (workflowId: string) =>
    request<{ workflow_id: string; status: string }>(`/workflows/${workflowId}/cancel`, {
      method: "POST",
    }),

  // SSE over fetch: EventSource cannot send headers, so we parse the stream.
  streamEvents: async (
    workflowId: string,
    onEvent: (event: TraceEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> => {
    const response = await fetch(`${API_BASE}/workflows/${workflowId}/events`, {
      headers: { "X-Tenant-ID": String(DEMO_TENANT) },
      signal,
    });
    if (!response.ok || !response.body) {
      throw new ApiError(`stream failed: ${response.status}`, response.status);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() ?? "";
      for (const chunk of chunks) {
        const dataLine = chunk.split("\n").find((l) => l.startsWith("data: "));
        if (dataLine) onEvent(JSON.parse(dataLine.slice(6)) as TraceEvent);
      }
    }
  },
};

export { API_BASE, DEMO_TENANT };
