import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const viewReference = {
  component_id: "tasks.list",
  title: "Task list",
  params: {
    tasks: [{ id: "1", title: "Ship ticket 24", status: "confirmed" }],
  },
};

vi.mock("../../api/conversation", () => ({
  getConversation: vi.fn(async () => ({
    id: "c1",
    status: "active",
    messages: [
      {
        id: "m1",
        role: "assistant",
        content: "Here are your tasks.",
        created_at: "2026-09-11T10:00:00Z",
        view_references: [viewReference],
      },
    ],
  })),
  clearConversation: vi.fn(),
  streamTurn: vi.fn(),
}));

import "../../viewComponents";
import { AssistantConversation } from "../../components/AssistantConversation";

function renderConversation() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AssistantConversation />
    </QueryClientProvider>,
  );
}

describe("AssistantConversation View References", () => {
  it("leaves a View Reference in the transcript and opens it in the side panel", async () => {
    renderConversation();

    const reference = await screen.findByTestId("view-reference");
    expect(reference).toHaveTextContent("Task list");
    expect(screen.queryByTestId("view-panel")).not.toBeInTheDocument();

    fireEvent.click(reference);

    expect(screen.getByTestId("view-panel")).toBeInTheDocument();
    expect(screen.getByText("Ship ticket 24")).toBeInTheDocument();
  });
});
