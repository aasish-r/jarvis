import { useMutation, useQueryClient } from "@tanstack/react-query";
import { completeSlot, createSlot, deleteSlot, updateSlot } from "../api/planner";
import { deriveTaskSlotTitle } from "../lib/plannerSlots";
import type {
  DayPlan,
  RecurrenceScope,
  SlotCreateRequest,
  SlotUpdateRequest,
  TimeBlockOut,
} from "../types/planner";

export function usePlannerSlots(date: string) {
  const queryClient = useQueryClient();
  const queryKey = ["dayPlan", date];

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

    onSettled: () => {
      queryClient.invalidateQueries({ queryKey });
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

    onSettled: () => {
      queryClient.invalidateQueries({ queryKey });
    },
  });

  const complete = useMutation({
    mutationFn: (id: string) => completeSlot(id),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey });
    },
  });

  const remove = useMutation({
    mutationFn: ({ id, scope }: { id: string; scope?: RecurrenceScope }) =>
      deleteSlot(id, scope),

    onMutate: async ({ id }) => {
      await queryClient.cancelQueries({ queryKey });
      const prev = queryClient.getQueryData<DayPlan>(queryKey);

      queryClient.setQueryData<DayPlan>(queryKey, (old) => {
        if (!old) return old;
        const removedBlock = old.scheduled_blocks.find((b) => b.id === id);
        const tasksToRestore = removedBlock?.tasks ?? [];
        return {
          ...old,
          scheduled_blocks: old.scheduled_blocks.filter((b) => b.id !== id),
          unscheduled_tasks: [...old.unscheduled_tasks, ...tasksToRestore],
        };
      });

      return { prev };
    },

    onError: (_err, _vars, context) => {
      if (context?.prev) {
        queryClient.setQueryData(queryKey, context.prev);
      }
    },

    onSettled: () => {
      queryClient.invalidateQueries({ queryKey });
    },
  });

  return {
    createSlot: create.mutate,
    updateSlot: update.mutate,
    updateSlotAsync: update.mutateAsync,
    deleteSlot: (id: string, scope?: RecurrenceScope) =>
      remove.mutate({ id, scope }),
    completeSlot: complete.mutate,
    completeSlotAsync: complete.mutateAsync,
    isCreating: create.isPending,
    isUpdating: update.isPending,
    isDeleting: remove.isPending,
    isCompleting: complete.isPending,
  };
}
