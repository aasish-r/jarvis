import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import type { AxiosAdapter, InternalAxiosRequestConfig } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import api from "../../api/client";
import { ConditionEpisodes } from "../../components/health/ConditionEpisodes";
import { queryClient } from "../../lib/queryClient";
import { queryKeys } from "../../lib/queryKeys";

const { useHealthProfileMock } = vi.hoisted(() => ({
  useHealthProfileMock: vi.fn(),
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));

const episode = (id: string, start: string, over: object = {}) => ({
  id,
  issue_id: "back",
  start_date: start,
  end_date: null,
  time_of_day: null,
  duration_text: null,
  severity: null,
  body_area: null,
  impact: null,
  accompanying: null,
  user_context: null,
  things_tried: null,
  reported_response: null,
  note: null,
  source_type: "direct",
  source_journal_id: null,
  source_suggestion_id: null,
  source_excerpt: null,
  attachments: [],
  created_at: `${start}T08:00:00`,
  updated_at: "",
  ...over,
});

const issueDetail = () => ({
  id: "back",
  domain: "physical",
  display_name: "Lower-back pain",
  normalized_name: "lower-back pain",
  primary_category: "Pain",
  merged_into_id: null,
  created_at: "",
  updated_at: "",
  first_reported_date: "2026-11-20",
  latest_reported_date: "2026-12-02",
  reported_day_count: 3,
  observed_runs: [],
  period_overlap: null,
  occurrences: [
    episode("old", "2026-11-20", { severity: 3 }),
    episode("new", "2026-12-02", { severity: 7, note: "Flared after lifting" }),
    episode("mid", "2026-11-28"),
  ],
});

let calls: { method: string; url: string }[];
let pageFetches: number;

const adapter: AxiosAdapter = async (config: InternalAxiosRequestConfig) => {
  const method = (config.method ?? "get").toLowerCase();
  const url = config.url ?? "";
  calls.push({ method, url });
  const write = method !== "get";
  return {
    data: write
      ? {}
      : url.endsWith("/merge-candidates")
        ? [
            {
              ...issueDetail(),
              id: "knee",
              display_name: "Knee ache",
              recent_excerpts: [],
            },
          ]
        : issueDetail(),
    status: 200,
    statusText: "OK",
    headers: write ? { "x-data-effects": "health" } : {},
    config,
  };
};

/** Stands in for the Health page's own read of the page query. */
function PageObserver() {
  useQuery({
    queryKey: queryKeys.health.page("self"),
    queryFn: async () => {
      pageFetches += 1;
      return { fetch: pageFetches };
    },
  });
  return null;
}

function renderEpisodes() {
  return render(
    <QueryClientProvider client={queryClient}>
      <PageObserver />
      <ConditionEpisodes issueId="back" />
    </QueryClientProvider>,
  );
}

describe("ConditionEpisodes", () => {
  const original = api.defaults.adapter;
  beforeEach(() => {
    calls = [];
    pageFetches = 0;
    queryClient.clear();
    api.defaults.adapter = adapter;
    useHealthProfileMock.mockReturnValue({
      role: "owner",
      canManageRecords: true,
    });
  });
  afterEach(() => {
    api.defaults.adapter = original;
  });

  it("lists episodes newest first with day, severity and note", async () => {
    renderEpisodes();
    const items = await screen.findAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent("Wed, Dec 2 · severity 7 of 10");
    expect(items[0]).toHaveTextContent("Flared after lifting");
    expect(items[1]).toHaveTextContent("Sat, Nov 28 · severity not recorded");
    expect(items[2]).toHaveTextContent("Fri, Nov 20 · severity 3 of 10");
  });

  it("refreshes the page query after an edit", async () => {
    renderEpisodes();
    await screen.findAllByRole("listitem");
    await waitFor(() => expect(pageFetches).toBe(1));

    fireEvent.click(screen.getAllByText("Edit occurrence")[0]);
    fireEvent.change(screen.getByLabelText("Severity"), {
      target: { value: "5" },
    });
    fireEvent.click(screen.getByText("Save"));

    await waitFor(() => expect(pageFetches).toBe(2));
    expect(calls).toContainEqual({
      method: "patch",
      url: "/health/occurrences/new",
    });
  });

  it("refreshes the page query after a delete", async () => {
    renderEpisodes();
    await screen.findAllByRole("listitem");
    await waitFor(() => expect(pageFetches).toBe(1));

    fireEvent.click(screen.getAllByText("Edit occurrence")[0]);
    fireEvent.click(screen.getByText("Delete occurrence"));

    await waitFor(() => expect(pageFetches).toBe(2));
    expect(calls).toContainEqual({
      method: "delete",
      url: "/health/occurrences/new",
    });
  });

  it("merges the condition into another and refreshes the page query", async () => {
    renderEpisodes();
    await screen.findAllByRole("listitem");
    await waitFor(() => expect(pageFetches).toBe(1));
    fireEvent.click(
      screen.getByRole("button", { name: "Merge into another condition" }),
    );
    fireEvent.click(await screen.findByRole("radio"));
    fireEvent.click(screen.getByRole("button", { name: "Merge issues" }));
    await waitFor(() => expect(pageFetches).toBe(2));
    expect(calls).toContainEqual({
      method: "post",
      url: "/health/issues/back/merge",
    });
  });

  it("marks the condition resolved and refreshes the page query", async () => {
    renderEpisodes();
    await screen.findAllByRole("listitem");
    await waitFor(() => expect(pageFetches).toBe(1));
    fireEvent.click(screen.getByRole("button", { name: "Mark as resolved" }));
    await waitFor(() => expect(pageFetches).toBe(2));
    expect(calls).toContainEqual({
      method: "post",
      url: "/health/issues/back/resolve",
    });
  });

  it("offers no edit on an episode recorded under a merged-in condition", async () => {
    const detail = issueDetail();
    detail.occurrences[1] = episode("new", "2026-12-02", {
      issue_id: "head-pain",
      severity: 7,
    });
    const merged = detail;
    api.defaults.adapter = async (config) =>
      ({
        data: merged,
        status: 200,
        statusText: "OK",
        headers: {},
        config,
      }) as never;
    renderEpisodes();
    const items = await screen.findAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Recorded under a merged name");
    expect(screen.getAllByText("Edit occurrence")).toHaveLength(2);
  });

  it("says so when marking resolved fails", async () => {
    renderEpisodes();
    await screen.findAllByRole("listitem");
    api.defaults.adapter = async (config) => {
      if ((config.method ?? "get").toLowerCase() === "post")
        return Promise.reject(
          Object.assign(new Error("conflict"), {
            isAxiosError: true,
            response: { status: 409, data: { detail: "Issue was merged" } },
          }),
        );
      return adapter(config);
    };
    fireEvent.click(screen.getByRole("button", { name: "Mark as resolved" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("shows a view-only viewer the list without edit, delete or merge", async () => {
    useHealthProfileMock.mockReturnValue({
      role: "viewer",
      canManageRecords: false,
    });
    renderEpisodes();
    expect(await screen.findAllByRole("listitem")).toHaveLength(3);
    expect(screen.queryByText("Edit occurrence")).not.toBeInTheDocument();
    expect(screen.queryByText("Delete occurrence")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Merge into another condition" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Mark as resolved" }),
    ).not.toBeInTheDocument();
  });

  it("lets a manager edit", async () => {
    useHealthProfileMock.mockReturnValue({
      profile: { user_id: "owner-2", name: "Maya", role: "manager" },
      role: "manager",
      canManageRecords: true,
    });
    renderEpisodes();
    await screen.findAllByRole("listitem");
    expect(screen.getAllByText("Edit occurrence")).toHaveLength(3);
  });
});
