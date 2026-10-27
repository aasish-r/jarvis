import { beforeEach, describe, expect, it, vi } from "vitest";

const { getMock, postMock, patchMock, putMock, deleteMock } = vi.hoisted(
  () => ({
    getMock: vi.fn(),
    postMock: vi.fn(),
    patchMock: vi.fn(),
    putMock: vi.fn(),
    deleteMock: vi.fn(),
  }),
);

vi.mock("./client", () => ({
  default: {
    get: getMock,
    post: postMock,
    patch: patchMock,
    put: putMock,
    delete: deleteMock,
  },
}));

import { defineResource } from "./resource";

interface Goal {
  id: string;
  name: string;
}

interface GoalCreate {
  name: string;
}

interface GoalUpdate {
  name?: string;
}

const goals = defineResource<Goal, GoalCreate, GoalUpdate>("/goals");

beforeEach(() => {
  vi.clearAllMocks();
});

describe("defineResource", () => {
  it("lists the collection and unwraps its payload", async () => {
    const rows: Goal[] = [{ id: "g-1", name: "Run" }];
    getMock.mockResolvedValue({ data: rows });

    await expect(goals.list()).resolves.toBe(rows);
    expect(getMock).toHaveBeenCalledWith("/goals", undefined);
  });

  it("forwards list params", async () => {
    getMock.mockResolvedValue({ data: [] });

    await goals.list({ params: { status: "archived", limit: 10 } });

    expect(getMock).toHaveBeenCalledWith("/goals", {
      params: { status: "archived", limit: 10 },
    });
  });

  it("reads one member by id", async () => {
    const goal: Goal = { id: "g-1", name: "Run" };
    getMock.mockResolvedValue({ data: goal });

    await expect(goals.get("g-1")).resolves.toBe(goal);
    expect(getMock).toHaveBeenCalledWith("/goals/g-1");
  });

  it("creates on the collection path", async () => {
    const goal: Goal = { id: "g-1", name: "Run" };
    postMock.mockResolvedValue({ data: goal });

    await expect(goals.create({ name: "Run" })).resolves.toBe(goal);
    expect(postMock).toHaveBeenCalledWith("/goals", { name: "Run" });
  });

  it("patches one member by id", async () => {
    const goal: Goal = { id: "g-1", name: "Run" };
    patchMock.mockResolvedValue({ data: goal });

    await expect(goals.update("g-1", { name: "Run" })).resolves.toBe(goal);
    expect(patchMock).toHaveBeenCalledWith("/goals/g-1", { name: "Run" });
  });

  it("uses PUT when the route replaces the record", async () => {
    const goal: Goal = { id: "g-1", name: "Run" };
    putMock.mockResolvedValue({ data: goal });
    const replaced = defineResource<Goal, GoalCreate, GoalUpdate>("/goals", {
      updateMethod: "put",
    });

    await expect(replaced.update("g-1", { name: "Run" })).resolves.toBe(goal);
    expect(putMock).toHaveBeenCalledWith("/goals/g-1", { name: "Run" });
    expect(patchMock).not.toHaveBeenCalled();
  });

  it("deletes one member by id and discards the body", async () => {
    deleteMock.mockResolvedValue({ data: { ignored: true } });

    await expect(goals.remove("g-1")).resolves.toBeUndefined();
    expect(deleteMock).toHaveBeenCalledWith("/goals/g-1");
  });

  it("addresses a singleton at its collection path", async () => {
    const settings = defineResource<
      { push_level: number },
      never,
      { push_level?: number }
    >("/settings", { singleton: true });
    getMock.mockResolvedValue({ data: { push_level: 2 } });
    patchMock.mockResolvedValue({ data: { push_level: 3 } });

    await expect(settings.get()).resolves.toEqual({ push_level: 2 });
    expect(getMock).toHaveBeenCalledWith("/settings");

    await expect(settings.update({ push_level: 3 })).resolves.toEqual({
      push_level: 3,
    });
    expect(patchMock).toHaveBeenCalledWith("/settings", { push_level: 3 });
    expect(deleteMock).not.toHaveBeenCalled();
  });
});
