import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  dismiss,
  listInbox,
  markRead,
  type InAppNotification,
} from "../api/notifications";
import { queryKeys } from "../lib/queryKeys";

export function useNotificationInbox() {
  const queryClient = useQueryClient();
  const { data: notifications = [] } = useQuery({
    queryKey: queryKeys.notifications.inbox(),
    queryFn: listInbox,
  });
  const readMutation = useMutation({
    mutationFn: markRead,
  });
  const dismissMutation = useMutation({
    mutationFn: dismiss,
    onMutate: async (id) => {
      await queryClient.cancelQueries({
        queryKey: queryKeys.notifications.inbox(),
      });
      const previous = queryClient.getQueryData<InAppNotification[]>(
        queryKeys.notifications.inbox(),
      );
      queryClient.setQueryData<InAppNotification[]>(
        queryKeys.notifications.inbox(),
        (items) => items?.filter((notification) => notification.id !== id),
      );
      return { previous };
    },
    onError: (_error, _id, context) => {
      queryClient.setQueryData(
        queryKeys.notifications.inbox(),
        context?.previous,
      );
    },
  });

  return {
    notifications,
    unreadCount: notifications.filter((notification) => !notification.read_at)
      .length,
    markRead: readMutation.mutateAsync,
    dismiss: dismissMutation.mutateAsync,
  };
}
