import { NextResponse } from "next/server";
import { boundedProviderBody, providerIdentity, providerUpstream } from "@/lib/server/providerSession";
import { sameOrigin } from "@/lib/server/sameOrigin";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
const headers = { "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" };
const operations: Record<string, string[]> = { approval_renewal_state: ["run_id", "action_id"], prepare_approval_renewal: ["run_id", "action_id"], confirm_approval_renewal: ["run_id", "action_id", "proposal_id", "proposal_digest"], state: [], begin: ["ceiling"], select: ["model"], heartbeat: [], disconnect: [], enroll: ["run_id"], step: ["run_id", "action_id"], checkpoint: ["run_id", "action_id"], continue: ["run_id", "action_id", "checkpoint_digest"], access: ["run_id"], prepare_reauthorization: ["run_id", "action_id"], confirm_reauthorization: ["run_id", "action_id", "proposal_id", "proposal_digest"], prepare_connection_renewal: ["run_id", "action_id"], confirm_connection_renewal: ["run_id", "action_id", "proposal_id", "proposal_digest"], forget: ["connection_id", "token"] };

export async function POST(request: Request) {
  if (!sameOrigin(request, true)) return NextResponse.json({ detail: "Same-origin request required" }, { status: 403, headers });
  let body: Record<string, unknown>;
  try { body = await boundedProviderBody(request); }
  catch { return NextResponse.json({ detail: "Invalid provider request" }, { status: 400, headers }); }
  const operation = typeof body.operation === "string" ? body.operation : "";
  const fields = operations[operation];
  const optional = operation === "begin" && body.retention !== undefined ? ["retention"] : [];
  if (!fields || Object.keys(body).some((key) => !["operation", "client_id", ...fields, ...optional].includes(key)) || [...fields, ...optional].some((key) => typeof body[key] !== "string" || String(body[key]).length > 2048) || (optional.length && !["page_session", "until_expiry"].includes(String(body.retention)))) return NextResponse.json({ detail: "Invalid provider operation" }, { status: 400, headers });
  const identity = providerIdentity();
  if (!identity && operation !== "forget") return NextResponse.json({ detail: "Authentication required" }, { status: 401, headers });
  const tenant = typeof body.client_id === "string" ? body.client_id.trim() : "";
  if (!tenant && operation !== "forget") return NextResponse.json({ detail: "Select a tenant" }, { status: 400, headers });
  const payload = Object.fromEntries(["operation", ...fields, ...optional].map((key) => [key, String(body[key])]));
  try {
    const response = await providerUpstream(operation === "forget" ? null : identity, tenant, payload);
    const data = await response.json();
    // No upstream header, cookie, exception chain, or raw response body is forwarded.
    return NextResponse.json(data, { status: response.status, headers });
  } catch { return NextResponse.json({ detail: "Provider connection unavailable. Try again." }, { status: 503, headers }); }
}
