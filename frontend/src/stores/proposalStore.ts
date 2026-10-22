import { useSyncExternalStore } from "react";
import type { QueryKey } from "@tanstack/react-query";
import { queryClient } from "../lib/queryClient";
import { queryKeys } from "../lib/queryKeys";
import type { ProposedDayPlan } from "../types/planner";

// ---- State shape ----

export interface ProposalState {
  proposal: ProposedDayPlan | null;
  blockStatuses: Record<number, "pending" | "accepted" | "rejected">;
  generatedAt: string | null;
}

const EMPTY_STATE: ProposalState = {
  proposal: null,
  blockStatuses: {},
  generatedAt: null,
};

// The proposal is client-owned state, so it lives in the query cache under its
// own resource rather than in bespoke module state. It has no fetcher; the
// query is a cache entry the store and its consumers read and write.
queryClient.setQueryDefaults(queryKeys.aiPlanProposal(), {
  gcTime: Infinity,
  staleTime: Infinity,
});

let identity: { userId: string; date: string } | null = null;

function keyOf(userId: string, date: string): QueryKey {
  return queryKeys.aiPlanProposal(userId, date);
}

function currentKey(): QueryKey | null {
  return identity ? keyOf(identity.userId, identity.date) : null;
}

function storageKey(userId: string, date: string): string {
  return `jarvis_plan_proposal_${userId}_${date}`;
}

function read(key: QueryKey): ProposalState {
  return queryClient.getQueryData<ProposalState>(key) ?? EMPTY_STATE;
}

function write(key: QueryKey, next: ProposalState) {
  queryClient.setQueryData(key, next);
  if (!identity) return;
  try {
    localStorage.setItem(
      storageKey(identity.userId, identity.date),
      JSON.stringify(next),
    );
  } catch {
    // localStorage full or unavailable — silently skip
  }
}

function update(mutate: (state: ProposalState) => ProposalState) {
  const key = currentKey();
  if (!key) return;
  write(key, mutate(read(key)));
}

// ---- Public store API ----

export const proposalStore = {
  setProposal(proposal: ProposedDayPlan) {
    const blockStatuses: Record<number, "pending" | "accepted" | "rejected"> =
      {};
    for (let i = 0; i < proposal.blocks.length; i++) {
      blockStatuses[i] = "pending";
    }
    update(() => ({
      proposal,
      blockStatuses,
      generatedAt: new Date().toISOString(),
    }));
  },

  acceptBlock(index: number) {
    update((state) => {
      if (!state.proposal || !(index in state.blockStatuses)) return state;
      return {
        ...state,
        blockStatuses: { ...state.blockStatuses, [index]: "accepted" },
      };
    });
  },

  rejectBlock(index: number) {
    update((state) => {
      if (!state.proposal || !(index in state.blockStatuses)) return state;
      return {
        ...state,
        blockStatuses: { ...state.blockStatuses, [index]: "rejected" },
      };
    });
  },

  approveAll() {
    update((state) => {
      if (!state.proposal) return state;
      const updated: Record<number, "pending" | "accepted" | "rejected"> = {
        ...state.blockStatuses,
      };
      for (const key of Object.keys(updated)) {
        if (updated[Number(key)] === "pending")
          updated[Number(key)] = "accepted";
      }
      return { ...state, blockStatuses: updated };
    });
  },

  rejectAll() {
    update((state) => {
      if (!state.proposal) return state;
      const updated: Record<number, "pending" | "accepted" | "rejected"> = {
        ...state.blockStatuses,
      };
      for (const key of Object.keys(updated)) {
        if (updated[Number(key)] === "pending")
          updated[Number(key)] = "rejected";
      }
      return { ...state, blockStatuses: updated };
    });
  },

  clear() {
    for (const query of queryClient
      .getQueryCache()
      .findAll({ queryKey: queryKeys.aiPlanProposal() })) {
      queryClient.removeQueries({ queryKey: query.queryKey });
    }
    if (identity) {
      try {
        localStorage.removeItem(storageKey(identity.userId, identity.date));
      } catch {
        // ignore
      }
    }
    identity = null;
  },

  hydrate(userId: string, date: string) {
    identity = { userId, date };
    const key = keyOf(userId, date);
    try {
      const raw = localStorage.getItem(storageKey(userId, date));
      if (raw) {
        const parsed = JSON.parse(raw) as ProposalState;
        if (parsed.proposal && parsed.blockStatuses) {
          queryClient.setQueryData(key, parsed);
          return;
        }
      }
    } catch {
      // corrupted data — start fresh
    }
    queryClient.setQueryData(key, EMPTY_STATE);
  },

  setKey(userId: string, date: string) {
    identity = { userId, date };
  },

  getSnapshot: (): ProposalState => {
    const key = currentKey();
    return key ? read(key) : EMPTY_STATE;
  },

  subscribe: (listener: () => void) => {
    return queryClient.getQueryCache().subscribe(() => listener());
  },
};

// ---- React hook ----

export function useProposalStore(): ProposalState {
  return useSyncExternalStore(
    proposalStore.subscribe,
    proposalStore.getSnapshot,
  );
}

// ---- Selector helpers ----

export function getPendingBlocks(
  s: ProposalState,
): { block: ProposedDayPlan["blocks"][number]; index: number }[] {
  if (!s.proposal) return [];
  return s.proposal.blocks
    .map((block, index) => ({ block, index }))
    .filter(({ index }) => s.blockStatuses[index] === "pending");
}

export function getResolvedCount(s: ProposalState): number {
  return Object.values(s.blockStatuses).filter((v) => v !== "pending").length;
}
