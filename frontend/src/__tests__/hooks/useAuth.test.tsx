import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const apiMock = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../../api/client", () => ({ default: apiMock }));

import { useAuth, UNREACHABLE_ERROR } from "../../hooks/useAuth";

const USER = {
  id: "user-1",
  email: "ada@example.com",
  name: "Ada",
  preferences: {},
  must_change_password: false,
};

/** Build an axios-shaped rejection: `response` absent means no response arrived. */
function requestFailed(status?: number) {
  return { isAxiosError: true, response: status ? { status } : undefined };
}

async function settled() {
  const rendered = renderHook(() => useAuth());
  await waitFor(() => expect(rendered.result.current.loading).toBe(false));
  return rendered;
}

beforeEach(() => {
  apiMock.get.mockReset();
  apiMock.post.mockReset();
  localStorage.clear();
});

describe("useAuth", () => {
  it("boots a stored session from /auth/me and derives mustChangePassword", async () => {
    localStorage.setItem("jarvis_token", "stored-token");
    apiMock.get.mockResolvedValue({
      data: { ...USER, must_change_password: true },
    });

    const { result } = await settled();

    expect(apiMock.get).toHaveBeenCalledWith("/auth/me");
    expect(result.current.user).toEqual({
      ...USER,
      must_change_password: true,
    });
    expect(result.current.mustChangePassword).toBe(true);
  });

  it("has no session when there is no stored token", async () => {
    const { result } = await settled();

    expect(apiMock.get).not.toHaveBeenCalled();
    expect(result.current.user).toBeNull();
    expect(result.current.mustChangePassword).toBe(false);
  });

  it("stores the login token and derives mustChangePassword", async () => {
    apiMock.post.mockResolvedValue({
      data: {
        token: "change-scoped-token",
        user: { ...USER, must_change_password: true },
      },
    });
    const { result } = await settled();

    await act(async () => {
      await result.current.login("ada@example.com", "temp-password");
    });

    expect(apiMock.post).toHaveBeenCalledWith("/auth/login", {
      email: "ada@example.com",
      password: "temp-password",
    });
    expect(localStorage.getItem("jarvis_token")).toBe("change-scoped-token");
    expect(result.current.mustChangePassword).toBe(true);
  });

  it("returns the forgot-password detail string", async () => {
    apiMock.post.mockResolvedValue({
      data: { detail: "If registered, a temporary password was sent." },
    });
    const { result } = await settled();

    let detail = "";
    await act(async () => {
      detail = await result.current.requestPasswordReset("ada@example.com");
    });

    expect(apiMock.post).toHaveBeenCalledWith("/auth/forgot-password", {
      email: "ada@example.com",
    });
    expect(detail).toBe("If registered, a temporary password was sent.");
  });

  it("stores the full token and clears mustChangePassword after a change", async () => {
    apiMock.post
      .mockResolvedValueOnce({
        data: {
          token: "change-scoped-token",
          user: { ...USER, must_change_password: true },
        },
      })
      .mockResolvedValueOnce({
        data: { token: "full-token", user: USER },
      });
    const { result } = await settled();

    await act(async () => {
      await result.current.login("ada@example.com", "temp-password");
    });
    expect(result.current.mustChangePassword).toBe(true);

    await act(async () => {
      await result.current.changePassword("temp-password", "new-password");
    });

    expect(apiMock.post).toHaveBeenLastCalledWith("/auth/change-password", {
      current_password: "temp-password",
      new_password: "new-password",
    });
    expect(localStorage.getItem("jarvis_token")).toBe("full-token");
    expect(result.current.user).toEqual(USER);
    expect(result.current.mustChangePassword).toBe(false);
  });

  it("clears the session and the forced-change flag on logout", async () => {
    localStorage.setItem("jarvis_token", "stored-token");
    apiMock.get.mockResolvedValue({
      data: { ...USER, must_change_password: true },
    });
    const { result } = await settled();

    act(() => {
      result.current.logout();
    });

    expect(localStorage.getItem("jarvis_token")).toBeNull();
    expect(result.current.user).toBeNull();
    expect(result.current.mustChangePassword).toBe(false);
  });
});

describe("useAuth session-check failures", () => {
  it("keeps the token and offers a retry when the network is unreachable", async () => {
    localStorage.setItem("jarvis_token", "stored-token");
    apiMock.get.mockRejectedValue(requestFailed());

    const { result } = await settled();

    expect(apiMock.get).toHaveBeenCalledWith("/auth/me");
    expect(result.current.user).toBeNull();
    expect(result.current.error).toBe(UNREACHABLE_ERROR);
    // A transient outage must not sign the user out.
    expect(localStorage.getItem("jarvis_token")).toBe("stored-token");
  });

  it("treats a 5xx as retryable rather than signed-out", async () => {
    localStorage.setItem("jarvis_token", "stored-token");
    apiMock.get.mockRejectedValue(requestFailed(503));

    const { result } = await settled();

    expect(result.current.error).toBe(UNREACHABLE_ERROR);
    expect(localStorage.getItem("jarvis_token")).toBe("stored-token");
  });

  it("clears an invalid token on 401 without surfacing a retry error", async () => {
    localStorage.setItem("jarvis_token", "stale-token");
    apiMock.get.mockRejectedValue(requestFailed(401));

    const { result } = await settled();

    expect(result.current.user).toBeNull();
    expect(result.current.error).toBeNull();
    expect(localStorage.getItem("jarvis_token")).toBeNull();
  });

  it("recovers on retry after a transient failure", async () => {
    localStorage.setItem("jarvis_token", "stored-token");
    apiMock.get
      .mockRejectedValueOnce(requestFailed())
      .mockResolvedValueOnce({ data: USER });
    const { result } = await settled();
    expect(result.current.error).toBe(UNREACHABLE_ERROR);

    await act(async () => {
      result.current.retry();
    });
    await waitFor(() => expect(result.current.user).toEqual(USER));

    expect(apiMock.get).toHaveBeenCalledTimes(2);
    expect(result.current.error).toBeNull();
    expect(localStorage.getItem("jarvis_token")).toBe("stored-token");
  });

  it("clears a boot error after a successful login", async () => {
    localStorage.setItem("jarvis_token", "stored-token");
    apiMock.get.mockRejectedValue(requestFailed());
    const { result } = await settled();
    expect(result.current.error).toBe(UNREACHABLE_ERROR);

    apiMock.post.mockResolvedValue({
      data: { token: "new-token", user: USER },
    });
    await act(async () => {
      await result.current.login("ada@example.com", "password");
    });

    expect(result.current.user).toEqual(USER);
    expect(result.current.error).toBeNull();
  });
});
