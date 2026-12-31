// Shared API types mirroring the FastAPI responses.

export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
  request_id?: string;
}

export interface WorkflowSection {
  task_key: string;
  agent: string;
  summary: string;
  findings: { claim: string; evidence_refs: string[]; source_type: string }[];
  metrics: Record<string, string>;
  recommendations: { action: string; rationale: string; priority: string }[];
  confidence: string;
  read_only?: boolean;
  currency?: string;
  time_range?: { start: string | null; end: string | null };
  unavailable?: Record<string, string>;
  anomalies?: { signal: string; reason: string; evidence_refs: string[] }[];
  evidence_refs?: string[];
  products?: {
    product_id: number;
    title?: string | null;
    units: number;
    revenue_before_refunds: string;
    allocated_refund: string;
  }[];
}

export interface FinalReport {
  workflow_id: string;
  query: string;
  generated_at: string;
  status: "completed" | "partial";
  sections: WorkflowSection[];
  evaluation: Record<string, unknown> | null;
  failed_tasks: string[];
  errors: { stage?: string; task?: string; message?: string }[];
}

export interface FinancePreview {
  shops: {
    id: number;
    name: string;
    market: string;
    currency: string;
    data_source: string;
    first: string | null;
    last: string | null;
  }[];
  shop_id: number | null;
  section: (Pick<WorkflowSection, "metrics" | "unavailable" | "products" | "anomalies" | "currency" | "evidence_refs"> & {
    time_range: { start: string; end: string };
  }) | null;
  series: { date: string; gmv: string; net_revenue: string; refund_amount: string; paid_orders: string }[];
}

export interface WorkflowStartResult {
  workflow_id: string;
  conversation_id?: string;
  status: string;
  final_report?: FinalReport | null;
  replan_count?: number;
}

export interface WorkflowSnapshot {
  workflow_id: string;
  status: string;
  replan_count: number;
  tasks: {
    task_key: string;
    status: string;
    agent?: string;
    summary?: string;
  }[];
  final_report: FinalReport | null;
  last_sequence: number;
}

export interface ContentJob {
  provider_task_id?: string;
  job_id: string;
  tenant_id: number;
  status: string;
  provider: string;
  script: string;
  storyboard: Array<Record<string, unknown>>;
  duration_seconds: number;
  product_id: number | null;
  market: string;
  currency: string;
  created_at: string;
  updated_at: string;
  artifact_url: string | null;
  detail: string;
  timeline: Array<{ status: string; at: string; message: string }>;
}

export interface ContentJobEvent {
  sequence: number;
  event_type: string;
  message: string;
  status: string;
  at: string;
}

export interface TraceEvent {
  sequence: number;
  event: string;
  payload: Record<string, unknown>;
}

export interface WorkflowTrace {
  conversation_id?: string | null;
  workflow_id: string;
  status: string;
  user_query: string;
  intent: Record<string, unknown>;
  execution_plan: Record<string, unknown>;
  replan_count: number;
  final_report: FinalReport | null;
  usage: { input_tokens: number; output_tokens: number };
  timeline: TraceEvent[];
  agent_runs: {
    task_key: string;
    agent: string;
    status: string;
    model: string;
    input_tokens: number;
    output_tokens: number;
    latency_ms: number;
    confidence: string;
    summary: string;
    error: string | null;
  }[];
  tool_calls: {
    task_key: string;
    agent: string;
    tool: string;
    evidence_refs?: string[];
    status: string;
    arguments: Record<string, unknown>;
    result_preview?: Record<string, unknown>;
    latency_ms: number;
    error: string | null;
  }[];
  evaluations: {
    attempt: number;
    task_completed: boolean;
    data_accuracy: number;
    evidence_score: number;
    should_replan: boolean;
    issues: string[];
    feedback: string;
  }[];
}

export interface MetricRow {
  date: string;
  gmv: string;
  net_revenue: string;
  refund: string;
  paid_orders: number;
  cancelled_orders: number;
  units: number;
}

export interface MetricsQueryResult {
  columns: string[];
  rows: (Record<string, string | number | null> | (string | number | null)[])[];
  row_count: number;
  truncated: boolean;
}

export interface MetricDefinition {
  name: string;
  description: string;
  grain: string;
  view: string;
  expression: string;
}

export interface ReportSection {
  key: string;
  title: string;
  data_source?: string;
  rows?: { label: string; value: unknown }[];
  alerts?: { type: string; message: string; severity: string }[];
  summary?: string;
  findings?: { claim: string; evidence_refs: string[] }[];
  recommendations?: { action: string; rationale: string }[];
}

export interface InsightReport {
  id: number;
  report_type: string;
  report_date: string;
  shop_id: number;
  market: string;
  currency: string;
  status: string;
  title: string;
  summary: string;
  sections: ReportSection[];
  metrics: Record<string, unknown>;
  evaluation: Record<string, unknown> | null;
  workflow_id: string | null;
  data_source: string;
  generated_at: string | null;
}
