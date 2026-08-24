import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { dismiss, listInbox, markRead, type InAppNotification } from "../api/notifications";

export function useNotificationInbox() {
  const queryClient = useQueryClient();
  const { data: notifications = [] } = useQuery({
    queryKey: ["notificationInbox"],
    queryFn: listInbox,
  });
  const readMutation = useMutation({
    mutationFn: markRead,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["notificationInbox"] }),
  });
  const dismissMutation = useMutation({
    mutationFn: dismiss,
    onMutate: async (id) => {
      await queryClient.cancelQueries({ queryKey: ["notificationInbox"] });
      const previous = queryClient.getQueryData<InAppNotification[]>(["notificationInbox"]);
      queryClient.setQueryData<InAppNotification[]>(["notificationInbox"], (items) =>
        items?.filter((notification) => notification.id !== id),
      );
      return { previous };
    },
    onError: (_error, _id, context) => {
      queryClient.setQueryData(["notificationInbox"], context?.previous);
    },
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ["notificationInbox"] }),
  });

  return {
    notifications,
    unreadCount: notifications.filter((notification) => !notification.read_at)
      .length,
    markRead: readMutation.mutateAsync,
    dismiss: dismissMutation.mutateAsync,
  };
}
