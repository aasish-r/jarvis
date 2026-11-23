import type {
  UnlockFactRequest,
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
