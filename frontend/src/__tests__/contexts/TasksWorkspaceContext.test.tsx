import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import {
  TasksWorkspaceProvider,
  useTasksWorkspace,
} from "../../contexts/TasksWorkspaceContext";
import type { TaskResponse } from "../../types/tasks";

function makeTask(id: string): TaskResponse {
  return { id } as TaskResponse;
}

describe("TasksWorkspaceContext", () => {
  it("falls back to no-ops outside a provider", () => {
    const { result } = renderHook(() => useTasksWorkspace());

    expect(() => result.current.flashCompleting("t1")).not.toThrow();
    expect(() => result.current.removeSuggestion("t1")).not.toThrow();
    expect(() => result.current.openTaskDetail(makeTask("t1"))).not.toThrow();
    expect(() => result.current.register({})).not.toThrow();
  });

  it("routes registrations to the workspace and calls the supplied handler", () => {
    const flashCompleting = vi.fn();
    const removeSuggestion = vi.fn();
    const openTaskDetail = vi.fn();
    const wrapper = ({ children }: { children: ReactNode }) => (
      <TasksWorkspaceProvider openTaskDetail={openTaskDetail}>
        {children}
      </TasksWorkspaceProvider>
    );

    const { result } = renderHook(() => useTasksWorkspace(), { wrapper });

    act(() => {
      result.current.register({ flashCompleting, removeSuggestion });
    });
    act(() => {
      result.current.flashCompleting("t1");
      result.current.removeSuggestion("t2");
    });
    const task = makeTask("t3");
    act(() => {
      result.current.openTaskDetail(task);
    });

    expect(flashCompleting).toHaveBeenCalledWith("t1");
    expect(removeSuggestion).toHaveBeenCalledWith("t2");
    expect(openTaskDetail).toHaveBeenCalledWith(task);
  });

  it("replaces a registration when a component unmounts", () => {
    const flashCompleting = vi.fn();
    const wrapper = ({ children }: { children: ReactNode }) => (
      <TasksWorkspaceProvider openTaskDetail={vi.fn()}>
        {children}
      </TasksWorkspaceProvider>
    );
    const { result } = renderHook(() => useTasksWorkspace(), { wrapper });

    act(() => {
      result.current.register({ flashCompleting });
    });
    act(() => {
      result.current.register({ flashCompleting: () => {} });
    });
    act(() => {
      result.current.flashCompleting("t1");
    });

    expect(flashCompleting).not.toHaveBeenCalled();
  });
});
