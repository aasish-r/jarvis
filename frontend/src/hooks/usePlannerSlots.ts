import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  cancelSlot,
  completeSlot,
  createSlot,
  deleteSlot,
  restoreSlot,
  updateSlot,
} from "../api/planner";
import { useCallback } from "react";
import { useToast } from "../ui";
import { queryKeys } from "../lib/queryKeys";
import { deriveTaskSlotTitle } from "../lib/plannerSlots";
import type {
  DayPlan,
  RecurrenceScope,
  SlotCancelRequest,
  SlotCreateRequest,
  SlotUpdateRequest,
  TimeBlockOut,
} from "../types/planner";

export function usePlannerSlots(date: string) {
  const queryClient = useQueryClient();
  const queryKey = queryKeys.dayPlan(date);

  const create = useMutation({
    mutationFn: (data: SlotCreateRequest) => createSlot(data),

    onMutate: async (data) => {
      await queryClient.cancelQueries({ queryKey });
      const prev = queryClient.getQueryData<DayPlan>(queryKey);

      queryClient.setQueryData<DayPlan>(queryKey, (old) => {
        if (!old) return old;
        // Remove tasks that were assigned to this slot from unscheduled
        const assignedIds = new Set(data.task_ids ?? []);
        const assignedTasks = old.unscheduled_tasks.filter((t) =>
          assignedIds.has(t.id),
        );
        const optimisticTitle =
          data.title ??
          (assignedTasks.length === 1
            ? deriveTaskSlotTitle(assignedTasks[0])
            : "Task Block");
        const optimisticBlock: TimeBlockOut = {
          id: `temp-${Date.now()}`,
          title: optimisticTitle,
          starts_at: data.starts_at,
          ends_at: data.ends_at,
          block_type: data.block_type,
          source: data.source ?? "manual",
          status: "planned",
          life_area: data.life_area ?? "personal",
          effort_category: data.effort_category ?? null,
          notes: data.notes ?? null,
          tasks: assignedTasks,
          goal: null, // Will be populated after server response
        };
        return {
          ...old,
          scheduled_blocks: [...old.scheduled_blocks, optimisticBlock],
          unscheduled_tasks: old.unscheduled_tasks.filter(
            (t) => !assignedIds.has(t.id),
          ),
        };
      });

      return { prev };
    },

    onError: (_err, _vars, context) => {
      if (context?.prev) {
        queryClient.setQueryData(queryKey, context.prev);
      }
    },
  });

  const update = useMutation({
    mutationFn: ({ id, data }: { id: string; data: SlotUpdateRequest }) =>
      updateSlot(id, data),

    onMutate: async ({ id, data }) => {
      await queryClient.cancelQueries({ queryKey });
      const prev = queryClient.getQueryData<DayPlan>(queryKey);

      queryClient.setQueryData<DayPlan>(queryKey, (old) => {
        if (!old) return old;
        return {
          ...old,
          scheduled_blocks: old.scheduled_blocks.map((block) =>
            block.id === id
              ? ({
                  ...block,
                  ...(data.starts_at != null && {
                    starts_at: data.starts_at,
                  }),
                  ...(data.title != null && { title: data.title }),
                  ...(data.ends_at != null && { ends_at: data.ends_at }),
                  ...(data.block_type != null && {
                    block_type: data.block_type,
                  }),
                  ...(data.life_area != null && { life_area: data.life_area }),
                  ...(data.effort_category !== undefined && {
                    effort_category: data.effort_category,
                  }),
                  ...(data.notes !== undefined && { notes: data.notes }),
                  ...(data.goal_id !== undefined && {
                    goal: data.goal_id
                      ? {
                          id: data.goal_id,
                          name: "", // Will be resolved on server response
                          life_area: "personal",
                          status: "active",
                        }
                      : null,
                  }),
                } as TimeBlockOut)
              : block,
          ),
        };
      });

      return { prev };
    },

    onError: (_err, _vars, context) => {
      if (context?.prev) {
        queryClient.setQueryData(queryKey, context.prev);
      }
    },
  });

  const complete = useMutation({
    mutationFn: (id: string) => completeSlot(id),
  });

  return {
    createSlot: create.mutate,
    updateSlot: update.mutate,
    updateSlotAsync: update.mutateAsync,
    completeSlot: complete.mutate,
    completeSlotAsync: complete.mutateAsync,
    isCreating: create.isPending,
    isUpdating: update.isPending,
    isCompleting: complete.isPending,
  };
}

/**
 * The block's cancel write (the X gesture / the Pane and editor popovers). The
 * server declares the affected `dayPlan:<date>` effect, so awaiting the
 * mutation means the day's caches are already reconciled.
 */
export function useCancelSlot() {
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: SlotCancelRequest }) =>
      cancelSlot(id, data),
  });
}

/**
 * Delete a slot outright, whatever its status (done focus sessions included —
 * the way to remove a mislogged one). A single occurrence is deleted at once
 * and the toast offers Undo; a following/all delete has no undo. Awaiting the
 * returned function means the day's caches are already reconciled.
 */
export function useDeleteSlot() {
  const toast = useToast();
  const remove = useMutation({
    mutationFn: ({ id, scope }: { id: string; scope: RecurrenceScope }) =>
      deleteSlot(id, scope),
  });
  const restore = useMutation({ mutationFn: (id: string) => restoreSlot(id) });
  const { mutateAsync: removeAsync } = remove;
  const { mutateAsync: restoreAsync } = restore;

  const deleteWithUndo = useCallback(
    async (
      block: Pick<TimeBlockOut, "id" | "title">,
      scope: RecurrenceScope,
    ) => {
      await removeAsync({ id: block.id, scope });
      if (scope === "this") {
        toast({
          message: `Deleted "${block.title}".`,
          actionLabel: "Undo",
          onAction: () => {
            restoreAsync(block.id).catch(() =>
              toast({ message: "Undo didn't go through.", tone: "danger" }),
            );
          },
        });
      } else {
        toast({ message: "Deleted." });
      }
    },
    [removeAsync, restoreAsync, toast],
  );

  return { deleteSlot: deleteWithUndo, isDeleting: remove.isPending };
}
