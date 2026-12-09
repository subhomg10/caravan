export const API_BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000/api/v1"
).replace(/\/$/, "");

export const AUTH_TOKEN_KEY = "caravan_access_token";

export type ApiErrorPayload = {
  detail?: string | { message?: string };
};

export async function getApiError(response: Response, fallback: string): Promise<string> {
  try {
    const payload = (await response.json()) as ApiErrorPayload;
    if (typeof payload.detail === "string") return payload.detail;
    if (payload.detail?.message) return payload.detail.message;
  } catch {
    // Keep the endpoint-specific fallback for non-JSON errors.
  }
  return `${fallback} (HTTP ${response.status}).`;
}
