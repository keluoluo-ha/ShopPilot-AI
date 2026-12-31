"use client";

// Workflow state store: survives page navigation.
// The SSE subscriptions run here (in the root provider), not inside page
// components, so switching pages never loses a running workflow's progress.

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import type { FinalReport, TraceEvent, WorkflowTrace } from "@/lib/types";

export interface TaskView {
  task_key: string;
  agent?: string;
  status: string;
  summary?: string;
}

export interface AnalystExchange {
  question: string;
  shopId?: number;
  workflowId?: string;
  status: string;
  replanCount: number;
  reasoning?: string;
  tasks: TaskView[];
  log: TraceEvent[];
  report?: FinalReport | null;
  error?: string;
  streaming: boolean;
}

export interface WorkspaceView {
  workflowId: string;
  live: TraceEvent[];
  trace: WorkflowTrace | null;
  error: string | null;
}

export type FinanceFilter = { shop?: number; range?: [string, string] };

interface WorkflowStore {
  financeFilter: FinanceFilter;
  setFinanceFilter: (filter: FinanceFilter) => void;
  exchanges: AnalystExchange[];
  conversationId: string | null;
  busy: boolean;
  startQuery: (
    question: string,
    shopId: number,
    currency: string,
    market?: string,
    conversationId?: string,
  ) => Promise<{ id?: string; error?: string }>;
  workspace: WorkspaceView | null;
  openWorkflow: (workflowId: string) => Promise<void>;
  refreshWorkspace: () => Promise<void>;
}

const WorkflowContext = createContext<WorkflowStore | null>(null);

export function useWorkflowStore(): WorkflowStore {
  const store = useContext(WorkflowContext);
  if (!store) throw new Error("useWorkflowStore must be used inside WorkflowProvider");
  return store;
}

const CONVERSATION_KEY = "selleros.conversation.v1";

export function WorkflowProvider({ children }: { children: React.ReactNode }) {
  const [financeFilter, setFinanceFilter] = useState<FinanceFilter>({});
  const [exchanges, setExchanges] = useState<AnalystExchange[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(() =>
    typeof window === "undefined" ? null : window.localStorage.getItem(CONVERSATION_KEY),
  );
  const [workspace, setWorkspace] = useState<WorkspaceView | null>(null);
  const streams = useRef(new Map<string, AbortController>());

  useEffect(() => {
    if (conversationId) window.localStorage.setItem(CONVERSATION_KEY, conversationId);
  }, [conversationId]);

  const patchExchange = useCallback(
    (workflowId: string, update: (exchange: AnalystExchange) => AnalystExchange) => {
      setExchanges((prev) =>
        prev.map((exchange) => (exchange.workflowId === workflowId ? update(exchange) : exchange)),
      );
    },
    [],
  );

  const onEvent = useCallback(
    (workflowId: string, event: TraceEvent) => {
      patchExchange(workflowId, (exchange) => {
        const tasks = [...exchange.tasks];
        const payload = event.payload as Record<string, unknown>;
        const key = payload.task_key as string | undefined;
        if (event.event === "task_started" && key) {
          const index = tasks.findIndex((t) => t.task_key === key);
          const task: TaskView = {
            task_key: key,
            agent: payload.agent as string,
            status: "running",
          };
          if (index === -1) tasks.push(task);
          else tasks[index] = { ...tasks[index], ...task };
        } else if (event.event === "task_finished" && key) {
          const index = tasks.findIndex((t) => t.task_key === key);
          const task: TaskView = {
            task_key: key,
            status: (payload.status as string) ?? "completed",
            summary: payload.summary as string | undefined,
          };
          if (index === -1) tasks.push(task);
          else tasks[index] = { ...tasks[index], ...task };
        }
        return {
          ...exchange,
          tasks,
          reasoning:
            event.event === "plan_created"
              ? (payload.reasoning as string) || exchange.reasoning
              : exchange.reasoning,
          replanCount:
            event.event === "evaluated" && payload.will_replan
              ? exchange.replanCount + 1
              : exchange.replanCount,
          log: [...exchange.log, event],
        };
      });
    },
    [patchExchange],
  );

  const track = useCallback(
    async (workflowId: string) => {
      streams.current.get(workflowId)?.abort();
      const controller = new AbortController();
      streams.current.set(workflowId, controller);
      try {
        await api.streamEvents(workflowId, (event) => onEvent(workflowId, event), controller.signal);
        const snapshot = await api.getSnapshot(workflowId);
        patchExchange(workflowId, (exchange) => ({
          ...exchange,
          status: snapshot.status,
          replanCount: snapshot.replan_count,
          tasks: snapshot.tasks.length > 0 ? snapshot.tasks : exchange.tasks,
          report: snapshot.final_report,
          streaming: false,
        }));
      } catch (e) {
        const aborted = controller.signal.aborted;
        patchExchange(workflowId, (exchange) => ({
          ...exchange,
          status: aborted ? "cancelled" : "failed",
          error: aborted ? undefined : e instanceof Error ? e.message : "事件流中断",
          streaming: false,
        }));
      } finally {
        streams.current.delete(workflowId);
      }
    },
    [onEvent, patchExchange],
  );

  const startQuery = useCallback(
    async (
      question: string,
      shopId: number,
      currency: string,
      market = "TH",
      conversationId?: string,
    ) => {
      try {
        const started = await api.startWorkflow({
          query: question,
          shop_id: shopId,
          market,
          currency,
          conversation_id: conversationId,
        });
        setExchanges((prev) => [
          {
            question,
            shopId,
            workflowId: started.workflow_id,
            status: "running",
            replanCount: 0,
            tasks: [],
            log: [],
            streaming: true,
          },
          ...prev,
        ]);
        void track(started.workflow_id);
        if (started.conversation_id) setConversationId(started.conversation_id);
        return { id: started.workflow_id };
      } catch (e) {
        setExchanges((prev) => [
          {
            question,
            shopId,
            status: "failed",
            replanCount: 0,
            tasks: [],
            log: [],
            error: e instanceof Error ? e.message : "请求失败",
            streaming: false,
          },
          ...prev,
        ]);
        return { error: e instanceof Error ? e.message : "请求失败" };
      }
    },
    [track],
  );

  const openWorkflow = useCallback(async (workflowId: string) => {
    const trimmed = workflowId.trim();
    if (!trimmed) return;
    streams.current.get(`ws:${trimmed}`)?.abort();
    setWorkspace({ workflowId: trimmed, live: [], trace: null, error: null });
    try {
      const trace = await api.getTrace(trimmed);
      setWorkspace((prev) => (prev && prev.workflowId === trimmed ? { ...prev, trace } : prev));
    } catch (e) {
      setWorkspace((prev) =>
        prev && prev.workflowId === trimmed
          ? { ...prev, error: e instanceof Error ? e.message : "无法加载 Trace" }
          : prev,
      );
      return;
    }
    const controller = new AbortController();
    streams.current.set(`ws:${trimmed}`, controller);
    try {
      await api.streamEvents(
        trimmed,
        (event) =>
          setWorkspace((prev) =>
            prev && prev.workflowId === trimmed ? { ...prev, live: [...prev.live, event] } : prev,
          ),
        controller.signal,
      );
      const updated = await api.getTrace(trimmed);
      setWorkspace((prev) => (prev && prev.workflowId === trimmed ? { ...prev, trace: updated } : prev));
    } catch (e) {
      if (!controller.signal.aborted) {
        setWorkspace((prev) =>
          prev && prev.workflowId === trimmed
            ? { ...prev, error: e instanceof Error ? e.message : "事件流中断" }
            : prev,
        );
      }
    } finally {
      streams.current.delete(`ws:${trimmed}`);
    }
  }, []);

  const refreshWorkspace = useCallback(async () => {
    const current = workspace?.workflowId;
    if (!current) return;
    try {
      const trace = await api.getTrace(current);
      setWorkspace((prev) => (prev && prev.workflowId === current ? { ...prev, trace } : prev));
    } catch (e) {
      setWorkspace((prev) =>
        prev && prev.workflowId === current
          ? { ...prev, error: e instanceof Error ? e.message : "无法加载 Trace" }
          : prev,
      );
    }
  }, [workspace?.workflowId]);

  const busy = exchanges.some((exchange) => exchange.streaming);

  return (
    <WorkflowContext.Provider
      value={{
        exchanges,
        conversationId,
        busy,
        startQuery,
        workspace,
        openWorkflow,
        refreshWorkspace,
        financeFilter,
        setFinanceFilter,
      }}
    >
      {children}
    </WorkflowContext.Provider>
  );
}
