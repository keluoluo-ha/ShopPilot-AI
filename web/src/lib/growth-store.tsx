"use client";

// Growth Studio state: keeps the selected workflow, draft inputs and video job
// across page navigation. Workflow execution itself is owned by WorkflowProvider.

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import type { FinalReport, WorkflowTrace } from "@/lib/types";
import { useWorkflowStore } from "@/lib/workflow-store";

const STORAGE_KEY = "selleros.growth-studio.v1";

export function saveGrowthState(patch: Partial<PersistedState>): void {
  if (typeof window === "undefined") return;
  try {
    const current = loadState();
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...current, ...patch }));
  } catch {
    // storage unavailable
  }
}

export interface GrowthDraft {
  productId: number;
  shopId: number;
  duration: number;
  market: string;
  currency: string;
  goal: string;
}

interface PersistedState {
  draft: GrowthDraft;
  workflowId: string | null;
  jobId: string | null;
}

export interface GrowthStudioView extends PersistedState {
  trace: WorkflowTrace | null;
  report: FinalReport | null;
  streaming: boolean;
  setDraft: (patch: Partial<GrowthDraft>) => void;
  selectWorkflow: (workflowId: string) => Promise<void>;
  clearWorkflow: () => void;
  setJobId: (jobId: string | null) => void;
  refresh: () => Promise<void>;
}

const DEFAULT_STATE: PersistedState = {
  draft: {
    productId: 1,
    shopId: 1,
    duration: 30,
    market: "TH",
    currency: "THB",
    goal: "突出高性价比和夏季使用场景",
  },
  workflowId: null,
  jobId: null,
};

function loadState(): PersistedState {
  if (typeof window === "undefined") return DEFAULT_STATE;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_STATE;
    const parsed = JSON.parse(raw) as Partial<PersistedState>;
    return {
      draft: { ...DEFAULT_STATE.draft, ...(parsed.draft ?? {}) },
      workflowId: parsed.workflowId ?? null,
      jobId: parsed.jobId ?? null,
    };
  } catch {
    return DEFAULT_STATE;
  }
}

const GrowthStudioContext = createContext<GrowthStudioView | null>(null);

export function useGrowthStudio(): GrowthStudioView {
  const store = useContext(GrowthStudioContext);
  if (!store) throw new Error("useGrowthStudio must be used inside GrowthStudioProvider");
  return store;
}

export function GrowthStudioProvider({ children }: { children: React.ReactNode }) {
  const { exchanges, workspace, openWorkflow, refreshWorkspace } = useWorkflowStore();
  const [state, setState] = useState<PersistedState>(loadState);

  useEffect(() => {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  }, [state]);

  const setDraft = useCallback((patch: Partial<GrowthDraft>) => {
    setState((prev) => {
      const next = { ...prev, draft: { ...prev.draft, ...patch } };
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  const setJobId = useCallback((jobId: string | null) => {
    setState((prev) => {
      const next = { ...prev, jobId };
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  const clearWorkflow = useCallback(() => {
    setState((prev) => {
      const next = { ...prev, workflowId: null, jobId: null };
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  const selectWorkflow = useCallback(
    async (workflowId: string) => {
      const trimmed = workflowId.trim();
      if (!trimmed) return;
      setState((prev) => {
        const next = { ...prev, workflowId: trimmed, jobId: null };
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
        return next;
      });
      await openWorkflow(trimmed);
    },
    [openWorkflow],
  );

  const refresh = useCallback(async () => {
    await refreshWorkspace();
  }, [refreshWorkspace]);

  const exchange = useMemo(
    () => exchanges.find((item) => item.workflowId === state.workflowId) ?? null,
    [exchanges, state.workflowId],
  );

  const trace = useMemo(() => {
    if (workspace?.workflowId === state.workflowId) return workspace.trace;
    if (exchange?.report) return { final_report: exchange.report } as WorkflowTrace;
    return null;
  }, [workspace, state.workflowId, exchange]);

  const streaming = exchange?.streaming ?? false;
  const report = trace?.final_report ?? exchange?.report ?? null;

  const value = useMemo<GrowthStudioView>(
    () => ({
      ...state,
      trace,
      report,
      streaming,
      setDraft,
      selectWorkflow,
      clearWorkflow,
      setJobId,
      refresh,
    }),
    [state, trace, report, streaming, setDraft, selectWorkflow, clearWorkflow, setJobId, refresh],
  );

  return <GrowthStudioContext.Provider value={value}>{children}</GrowthStudioContext.Provider>;
}
