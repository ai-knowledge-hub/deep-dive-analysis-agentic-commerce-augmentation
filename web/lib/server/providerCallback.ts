import { NextResponse } from "next/server";
import { providerIdentity, providerUpstream } from "./providerSession";

function failureReason(status: number, detail: unknown) {
  if (status === 401 || status === 403) return "authentication_required";
  if (status === 503) return "service_unavailable";
  if (typeof detail !== "string") return "connection_rejected";
  if (detail === "OpenRouter key budget metadata could not be verified") return "budget_verification_failed";
  if (detail.startsWith("Provider budget evidence blocked: ")) return "budget_policy_rejected";
  if (detail === "OpenRouter connection could not be verified. Try connecting again.") return "provider_verification_failed";
  if (["The connection request expired or belongs to another sign-in session", "The connection request was canceled or replaced"].includes(detail)) return "connection_expired";
  if (["OpenRouter model catalog is unavailable", "No text models are available for this OpenRouter connection"].includes(detail)) return "models_unavailable";
  return "connection_rejected";
}

export async function completeProviderCallback(request: Request, pathTenant?: string) {
  const url = new URL(request.url), clean = new URL("/ai-providers/connected", url.origin);
  const state = url.searchParams.get("state"), code = url.searchParams.get("code");
  const queryTenant = url.searchParams.get("tenant"), tenant = pathTenant ?? queryTenant;
  let reason: string | null = "callback_incomplete";
  try {
    const identity = providerIdentity();
    if (!identity) reason = "authentication_required";
    else if (state && code && state.length <= 256 && code.length <= 2048 && tenant && tenant.length <= 256 && (!pathTenant || !queryTenant || pathTenant === queryTenant)) {
      const result = await providerUpstream(identity, tenant, { operation: "complete", state, code });
      // Whitelist a fixed category; never return upstream errors/codes/keys.
      const body = result.ok ? null : await result.json().catch(() => null);
      reason = result.ok ? null : failureReason(result.status, body?.detail);
    }
  } catch { reason = "service_unavailable"; }
  if (reason) { clean.searchParams.set("failed", "1"); clean.searchParams.set("reason", reason); }
  const response = NextResponse.redirect(clean, 303);
  response.headers.set("Cache-Control", "no-store");
  response.headers.set("Referrer-Policy", "no-referrer");
  return response;
}
