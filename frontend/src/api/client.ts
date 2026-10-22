import axios from "axios";
import type { AxiosResponse } from "axios";
import {
  applyEffects,
  parseEffects,
  type EffectDeclaration,
} from "../lib/effects";
import { queryClient } from "../lib/queryClient";

/**
 * A response carrying the promise that settles its cache reconciliation.
 * Present on every response — already resolved when it declared no effects.
 */
export type ReconcilableResponse<T> = AxiosResponse<T> & {
  effectsSettled?: Promise<void>;
};

const api = axios.create({
  baseURL: "/api",
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("jarvis_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => {
    // A write declares which resources it made stale; reconcile the cache here
    // so no call site has to remember to invalidate. Keep the promise on the
    // response so a caller that needs fresh data can await settled state.
    const tokens = parseEffects(response.headers["x-data-effects"]);
    (response as ReconcilableResponse<unknown>).effectsSettled = tokens.length
      ? applyEffects(queryClient, tokens)
      : Promise.resolve();
    return response;
  },
  (error) => {
    const url = error.config?.url ?? "";
    const isAuthEndpoint =
      url.includes("/auth/login") || url.includes("/auth/register");
    if (error.response?.status === 401 && !isAuthEndpoint) {
      localStorage.removeItem("jarvis_token");
      if (
        typeof window !== "undefined" &&
        window.location.pathname !== "/login"
      ) {
        window.location.href = "/login";
      }
    }
    return Promise.reject(error);
  },
);

/**
 * Resolve a response's data once its server-declared effects have settled.
 *
 * Writes use this instead of firing invalidation into the void, so `await`ing a
 * write means its caches are fresh. `clientEffects` covers a target the server
 * does not declare yet (e.g. the Conversation cache, which is client-owned);
 * they run through the same typed resource map as server tokens.
 */
export async function awaitReconciled<T>(
  response: AxiosResponse<T>,
  clientEffects: readonly EffectDeclaration[] = [],
): Promise<T> {
  await (response as ReconcilableResponse<T>).effectsSettled;
  if (clientEffects.length) {
    await applyEffects(queryClient, clientEffects);
  }
  return response.data;
}

export default api;
