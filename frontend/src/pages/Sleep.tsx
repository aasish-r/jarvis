import { useQuery } from "@tanstack/react-query";
import { getSleepLogs } from "../api/sleep";
import { ViewComponentHost, WorkspaceView } from "../viewComponents";

export function Sleep() {
  const query = useQuery({ queryKey: ["sleep", "logs"], queryFn: getSleepLogs });

  return (
    <div className="px-6 py-8 max-w-3xl">
      <header className="mb-6 border-b border-border-subtle pb-3">
        <h1 className="font-serif text-2xl text-text-primary">Sleep</h1>
      </header>
      <WorkspaceView onAction={() => void query.refetch()}>
        <ViewComponentHost
          componentId="sleep.summary"
          payload={{ logs: query.data ?? [] }}
        />
      </WorkspaceView>
    </div>
  );
}
