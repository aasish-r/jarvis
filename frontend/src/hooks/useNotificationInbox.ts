import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { dismiss, listInbox, markRead } from "../api/notifications";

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
    onSuccess: () =>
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
