import { useSyncExternalStore } from "react";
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

// ---- Internal state + listeners ----

let state: ProposalState = { ...EMPTY_STATE };
const listeners = new Set<() => void>();

// Track current localStorage key for persistence
let currentKey: string | null = null;

function emit() {
  listeners.forEach((l) => l());
}

function persist() {
  if (currentKey) {
    try {
      localStorage.setItem(currentKey, JSON.stringify(state));
    } catch {
      // localStorage full or unavailable — silently skip
    }
  }
}

function storageKey(userId: string, date: string): string {
  return `jarvis_plan_proposal_${userId}_${date}`;
}

// ---- Public store API ----

export const proposalStore = {
  setProposal(proposal: ProposedDayPlan) {
    const blockStatuses: Record<number, "pending" | "accepted" | "rejected"> =
      {};
    for (let i = 0; i < proposal.blocks.length; i++) {
      blockStatuses[i] = "pending";
    }
    state = {
      proposal,
      blockStatuses,
      generatedAt: new Date().toISOString(),
    };
    persist();
    emit();
  },

  acceptBlock(index: number) {
    if (state.proposal && index in state.blockStatuses) {
      state = {
        ...state,
        blockStatuses: { ...state.blockStatuses, [index]: "accepted" },
      };
      persist();
      emit();
    }
  },

  rejectBlock(index: number) {
    if (state.proposal && index in state.blockStatuses) {
      state = {
        ...state,
        blockStatuses: { ...state.blockStatuses, [index]: "rejected" },
      };
      persist();
      emit();
    }
  },

  approveAll() {
    if (state.proposal) {
      const updated: Record<number, "pending" | "accepted" | "rejected"> = {
        ...state.blockStatuses,
      };
      for (const key of Object.keys(updated)) {
        if (updated[Number(key)] === "pending") {
          updated[Number(key)] = "accepted";
        }
      }
      state = { ...state, blockStatuses: updated };
      persist();
      emit();
    }
  },

  rejectAll() {
    if (state.proposal) {
      const updated: Record<number, "pending" | "accepted" | "rejected"> = {
        ...state.blockStatuses,
      };
      for (const key of Object.keys(updated)) {
        if (updated[Number(key)] === "pending") {
          updated[Number(key)] = "rejected";
        }
      }
      state = { ...state, blockStatuses: updated };
      persist();
      emit();
    }
  },

  clear() {
    state = { ...EMPTY_STATE };
    if (currentKey) {
      try {
        localStorage.removeItem(currentKey);
      } catch {
        // ignore
      }
    }
    emit();
  },

  hydrate(userId: string, date: string) {
    currentKey = storageKey(userId, date);
    try {
      const raw = localStorage.getItem(currentKey);
      if (raw) {
        const parsed = JSON.parse(raw) as ProposalState;
        if (parsed.proposal && parsed.blockStatuses) {
          state = parsed;
          emit();
          return;
        }
      }
    } catch {
      // corrupted data — start fresh
    }
    state = { ...EMPTY_STATE };
    emit();
  },

  setKey(userId: string, date: string) {
    currentKey = storageKey(userId, date);
  },

  getSnapshot: () => state,

  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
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
