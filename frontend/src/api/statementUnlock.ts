import type {
  UnlockFactRequest,
  TriedRevealRequest,
  TriedRevealResponse,
  UnlockFactResponse,
  UnlockPasswordRequest,
  UnlockPasswordResponse,
} from "../types/finance";
import api from "./client";

/**
 * Answer a `statement_unlock` bell item (#543). Both bodies carry a secret: they
 * are never logged, and a failure is reported by status only.
 */
export async function saveUnlockFact(
  body: UnlockFactRequest,
): Promise<UnlockFactResponse> {
  const res = await api.post<UnlockFactResponse>("/finance/unlock/fact", body);
  return res.data;
}

export async function submitUnlockPassword(
  body: UnlockPasswordRequest,
): Promise<UnlockPasswordResponse> {
  const res = await api.post<UnlockPasswordResponse>(
    "/finance/unlock/password",
    body,
  );
  return res.data;
}

/**
 * The password one tried format builds now (#547). The answer carries a secret:
 * callers keep it in component memory while shown, never in the query cache.
 */
export async function revealTriedFormat(
  body: TriedRevealRequest,
): Promise<TriedRevealResponse> {
  const res = await api.post<TriedRevealResponse>(
    "/finance/unlock/reveal",
    body,
  );
  return res.data;
}
