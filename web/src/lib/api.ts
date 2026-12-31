// Thin fetch wrapper around the SellerOS API.
// Tenant scoping uses the temporary X-Tenant-ID header (JWT comes later).

import type {
  ApiResponse,
  ContentJob,
  ContentJobEvent,
  FinalReport,
  FinancePreview,
  InsightReport,
  MetricsQueryResult,
  TraceEvent,
  WorkflowSnapshot,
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
      message = body?.error?.message ?? body?.message ?? body?.detail ?? message;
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

  financePreview: (shopId?: number, range?: [string, string], signal?: AbortSignal) => {
    const params = new URLSearchParams();
    if (shopId) params.set("shop_id", String(shopId));
    if (range) {
      params.set("start", range[0]);
      params.set("end", range[1]);
    }
    return request<FinancePreview>(`/metrics/finance?${params}`, { signal });
  },

  startWorkflow: (payload: {
    query: string;
    shop_id: number;
    market: string;
    currency: string;
    conversation_id?: string;
  }) =>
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

  contentProvider: () => request<{ provider: string; max_duration: number }>("/content/provider"),
  listContentJobs: () => request<ContentJob[]>("/content/jobs"),

  createContentJob: (payload: {
    expected_provider?: string;
    script: string;
    storyboard: Record<string, unknown>[];
    duration_seconds: number;
    product_id?: number | null;
    market: string;
    currency: string;
  }) =>
    request<ContentJob>("/content/jobs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getContentJob: (jobId: string) => request<ContentJob>(`/content/jobs/${jobId}`),

  streamContentEvents: async (
    jobId: string,
    onEvent: (event: ContentJobEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> => {
    const response = await fetch(`${API_BASE}/content/jobs/${jobId}/events`, {
      headers: { "X-Tenant-ID": String(DEMO_TENANT) },
      signal,
    });
    if (!response.ok || !response.body) {
      throw new ApiError(`content stream failed: ${response.status}`, response.status);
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
        if (chunk.includes("event: stream_end")) {
          await reader.cancel();
          return;
        }
        const dataLine = chunk.split("\n").find((line) => line.startsWith("data: "));
        if (dataLine) onEvent(JSON.parse(dataLine.slice(6)) as ContentJobEvent);
      }
    }
  },

  notifyReport: (reportId: number, messageType: "text" | "card") =>
    request<{ delivery_id: number; status: string; provider_mode: string }>(
      `/reports/${reportId}/notify?message_type=${messageType}`,
      { method: "POST" },
    ),

  getTrace: (workflowId: string) => request<WorkflowTrace>(`/workflows/${workflowId}/trace`),

  getConversation: (conversationId: string) =>
    request<{
      conversation_id: string;
      turns: {
        workflow_id: string;
        query: string;
        status: string;
        final_report: FinalReport | null;
        started_at: string;
      }[];
    }>(`/workflows/conversations/${encodeURIComponent(conversationId)}`),

  getSnapshot: (workflowId: string) =>
    request<WorkflowSnapshot>(`/workflows/${workflowId}/snapshot`),

  getWorkflow: (workflowId: string) =>
    request<Record<string, unknown>>(`/workflows/${workflowId}`),

  cancelWorkflow: (workflowId: string) =>
    request<{ workflow_id: string; status: string }>(`/workflows/${workflowId}/cancel`, {
      method: "POST",
    }),

  // SSE over fetch: EventSource cannot send headers, so we parse the stream.
  // Resolves when the server sends `stream_end` (the workflow reached a terminal state).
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
        const eventLine = chunk.split("\n").find((l) => l.startsWith("event: "));
        const dataLine = chunk.split("\n").find((l) => l.startsWith("data: "));
        if (!dataLine) continue;
        if (eventLine?.slice(7) === "stream_end") {
          await reader.cancel();
          return;
        }
        onEvent(JSON.parse(dataLine.slice(6)) as TraceEvent);
      }
    }
  },
};

export { API_BASE, DEMO_TENANT };
