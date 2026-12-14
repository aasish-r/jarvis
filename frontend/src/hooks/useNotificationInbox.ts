import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  dismiss,
  listInbox,
  markRead,
  type InAppNotification,
} from "../api/notifications";
import { apiErrorOf } from "../api/errors";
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
    onError: (error, _id, context) => {
      // 404: the server no longer holds it (an older "Plan tomorrow" is
      // deleted when a new one arrives), so keep it removed. Either way the
      // list may be stale, so resync rather than trust the rollback copy.
      if (apiErrorOf(error).status !== 404) {
        queryClient.setQueryData(
          queryKeys.notifications.inbox(),
          context?.previous,
        );
      }
      void queryClient.invalidateQueries({
        queryKey: queryKeys.notifications.inbox(),
      });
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
