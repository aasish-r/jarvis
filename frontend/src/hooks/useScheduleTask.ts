import { useMutation, useQueryClient } from "@tanstack/react-query";
import { scheduleTask, unscheduleTask } from "../api/tasks";
import type { TaskResponse } from "../types/tasks";

interface ScheduleVars {
  task: TaskResponse;
  date: string;
  time?: string;
}

interface UnscheduleVars {
  task: TaskResponse;
}

export function useScheduleTask(weekStart: string) {
  const queryClient = useQueryClient();

  const schedule = useMutation({
    mutationFn: ({ task, date, time }: ScheduleVars) =>
      scheduleTask(task.id, date, time),

    onMutate: async ({ task, date }) => {
      await queryClient.cancelQueries({ queryKey: ["backlog"] });
      await queryClient.cancelQueries({ queryKey: ["weekTasks", weekStart] });

      const prevBacklog = queryClient.getQueryData<TaskResponse[]>(["backlog"]);
      const prevWeek = queryClient.getQueryData<TaskResponse[]>([
        "weekTasks",
        weekStart,
      ]);

      queryClient.setQueryData<TaskResponse[]>(["backlog"], (old = []) =>
        old.filter((t) => t.id !== task.id),
      );
      queryClient.setQueryData<TaskResponse[]>(["weekTasks", weekStart], (old = []) => [
        ...old.filter((t) => t.id !== task.id),
        { ...task, scheduled_date: date, status: "scheduled" },
      ]);

      return { prevBacklog, prevWeek };
    },

    onError: (_err, _vars, context) => {
      if (context?.prevBacklog) {
        queryClient.setQueryData(["backlog"], context.prevBacklog);
      }
      if (context?.prevWeek) {
        queryClient.setQueryData(["weekTasks", weekStart], context.prevWeek);
      }
    },
  });

  const unschedule = useMutation({
    mutationFn: ({ task }: UnscheduleVars) => unscheduleTask(task.id),

    onMutate: async ({ task }) => {
      await queryClient.cancelQueries({ queryKey: ["backlog"] });
      await queryClient.cancelQueries({ queryKey: ["weekTasks", weekStart] });

      const prevBacklog = queryClient.getQueryData<TaskResponse[]>(["backlog"]);
      const prevWeek = queryClient.getQueryData<TaskResponse[]>([
        "weekTasks",
        weekStart,
      ]);

      queryClient.setQueryData<TaskResponse[]>(["weekTasks", weekStart], (old = []) =>
        old.filter((t) => t.id !== task.id),
      );
      queryClient.setQueryData<TaskResponse[]>(["backlog"], (old = []) => [
        ...old,
        {
          ...task,
          scheduled_date: null,
          scheduled_time: null,
          status: "confirmed",
        },
      ]);

      return { prevBacklog, prevWeek };
    },

    onError: (_err, _vars, context) => {
      if (context?.prevBacklog) {
        queryClient.setQueryData(["backlog"], context.prevBacklog);
      }
      if (context?.prevWeek) {
        queryClient.setQueryData(["weekTasks", weekStart], context.prevWeek);
      }
    },
  });

  const reschedule = useMutation({
    mutationFn: ({ task, date, time }: ScheduleVars) =>
      scheduleTask(task.id, date, time),

    onMutate: async ({ task, date }) => {
      await queryClient.cancelQueries({ queryKey: ["weekTasks", weekStart] });

      const prevWeek = queryClient.getQueryData<TaskResponse[]>([
        "weekTasks",
        weekStart,
      ]);

      queryClient.setQueryData<TaskResponse[]>(["weekTasks", weekStart], (old = []) =>
        old.map((t) => (t.id === task.id ? { ...t, scheduled_date: date } : t)),
      );

      return { prevWeek };
    },

    onError: (_err, _vars, context) => {
      if (context?.prevWeek) {
        queryClient.setQueryData(["weekTasks", weekStart], context.prevWeek);
      }
    },
  });

  return {
    schedule: schedule.mutate,
    scheduleAsync: schedule.mutateAsync,
    unschedule: unschedule.mutate,
    reschedule: reschedule.mutate,
    isScheduling:
      schedule.isPending || unschedule.isPending || reschedule.isPending,
  };
}
