import { createHash, createHmac } from "node:crypto";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
const authMock = vi.hoisted(() => vi.fn());
vi.mock("@clerk/nextjs/server", () => ({ auth: authMock }));
import { POST } from "./route";
import { GET } from "./callback/route";
import { GET as pathCallback } from "./callback/[tenant]/route";
import { providerConnectionError, providerConnectionReason } from "@/lib/providerConnectionErrors";
const secret = "provider-session-command-secret-with-32-characters";
function request(body: object, origin = "http://localhost") {
  return new Request("http://localhost/api/ai-providers", { method: "POST", headers: { origin }, body: JSON.stringify(body) });
}
beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_AUTH_MODE", "clerk");
  vi.stubEnv("OPERATOR_API_URL", "http://127.0.0.1:8091");
  vi.stubEnv("OPERATOR_BFF_SIGNING_SECRET", "different-read-secret");
  vi.stubEnv("OPERATOR_COMMAND_BFF_SIGNING_SECRET", secret);
  authMock.mockReturnValue({ userId: "human", sessionId: "clerk-sid" });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"connected":false}')));
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

it.each(["state", "heartbeat", "disconnect"])("binds %s to Clerk login, tenant and exact body", async (operation) => {
  expect((await POST(request({ operation, client_id: "tenant" }))).status).toBe(200);
  const [url, init] = vi.mocked(fetch).mock.calls[0];
  expect(url).toBe("http://127.0.0.1:8091/provider-sessions");
  const [encoded, signature] = new Headers(init?.headers).get("x-provider-session-assertion")!.split(".");
  const claims = JSON.parse(Buffer.from(encoded, "base64url").toString());
  expect(claims).toMatchObject({ sub: "human", sid: "clerk-sid", tenant: "tenant", op: operation, aud: "provider-session.v1", body_hash: createHash("sha256").update(String(init?.body)).digest("hex") });
  expect(signature).toBe(createHmac("sha256", secret).update(encoded, "ascii").digest("hex"));
  expect(init).toMatchObject({ cache: "no-store", redirect: "error" });
});
it("binds the explicit retention choice while accepting legacy begin requests", async () => {
  vi.mocked(fetch).mockImplementation(async () => new Response('{"connected":false}'));
  for (const extra of [{}, { retention: "until_expiry" }]) {
    expect((await POST(request({ operation: "begin", client_id: "tenant", ceiling: "5", ...extra }))).status).toBe(200);
    const init = vi.mocked(fetch).mock.calls.at(-1)![1];
    expect(JSON.parse(String(init?.body))).toEqual({ operation: "begin", ceiling: "5", ...extra });
    const [encoded] = new Headers(init?.headers).get("x-provider-session-assertion")!.split(".");
    expect(JSON.parse(Buffer.from(encoded, "base64url").toString()).body_hash).toBe(createHash("sha256").update(String(init?.body)).digest("hex"));
  }
  vi.mocked(fetch).mockClear();
  for (const body of [{ operation: "begin", ceiling: "5", retention: "forever" }, { operation: "state", retention: "until_expiry" }]) {
    expect((await POST(request({ client_id: "tenant", ...body }))).status).toBe(400);
  }
  expect(fetch).not.toHaveBeenCalled();
});
it.each(["confirm_reauthorization", "confirm_connection_renewal", "confirm_approval_renewal"])("binds %s to its exact proposal and rejects added authority", async (operation) => {
  const body = { operation, client_id: "tenant", run_id: "saved-run", action_id: "action", proposal_id: "proposal", proposal_digest: "digest" };
  expect((await POST(request(body))).status).toBe(200);
  const init = vi.mocked(fetch).mock.calls[0][1];
  expect(JSON.parse(String(init?.body))).toEqual({ operation: body.operation, run_id: body.run_id, action_id: body.action_id, proposal_id: body.proposal_id, proposal_digest: body.proposal_digest });
  const [encoded] = new Headers(init?.headers).get("x-provider-session-assertion")!.split(".");
  expect(JSON.parse(Buffer.from(encoded, "base64url").toString()).body_hash).toBe(createHash("sha256").update(String(init?.body)).digest("hex"));
  vi.mocked(fetch).mockClear();
  expect((await POST(request({ ...body, approval_authorized: true }))).status).toBe(400);
  expect(fetch).not.toHaveBeenCalled();
});
it("rejects cross-origin requests, injected credentials and missing session identity before upstream", async () => {
  expect((await POST(request({ operation: "state", client_id: "tenant" }, "https://evil.example"))).status).toBe(403);
  expect((await POST(request({ operation: "select", client_id: "tenant", model: "model", api_key: "private-key" }))).status).toBe(400);
  authMock.mockReturnValue({ userId: "human", sessionId: null });
  expect((await POST(request({ operation: "state", client_id: "tenant" }))).status).toBe(401);
  expect(fetch).not.toHaveBeenCalled();
});
it("allows only exact revocation capability after logout", async () => {
  authMock.mockReturnValue({ userId: null, sessionId: null });
  expect((await POST(request({ operation: "forget", connection_id: "opaque-id", token: "revoke-only" }))).status).toBe(200);
  const [, init] = vi.mocked(fetch).mock.calls[0];
  expect(new Headers(init?.headers).get("x-provider-session-assertion")).toBe("");
  expect(JSON.parse(String(init?.body))).toEqual({ operation: "forget", connection_id: "opaque-id", token: "revoke-only" });
});
it("sanitizes exceptions and requires a secure upstream", async () => {
  vi.stubEnv("OPERATOR_API_URL", "http://remote.example");
  const response = await POST(request({ operation: "state", client_id: "tenant" }));
  expect(response.status).toBe(503);
  expect(fetch).not.toHaveBeenCalled();
  expect(await response.text()).not.toContain("remote.example");
});
it("exchanges only callback code/state through signed server request and redirects to a clean URL", async () => {
  const response = await GET(new Request("http://localhost/api/ai-providers/callback?tenant=tenant&state=one-state&code=private-code"));
  expect(response.status).toBe(303);
  expect(response.headers.get("location")).toBe("http://localhost/ai-providers/connected");
  expect(response.headers.get("referrer-policy")).toBe("no-referrer");
  expect(response.headers.get("cache-control")).toBe("no-store");
  expect(JSON.parse(String(vi.mocked(fetch).mock.calls[0][1]?.body))).toEqual({ operation: "complete", state: "one-state", code: "private-code" });
});
it("does not exchange a callback without current Clerk session", async () => {
  authMock.mockReturnValue({ userId: null });
  const response = await GET(new Request("http://localhost/api/ai-providers/callback?tenant=tenant&state=state&code=private-code"));
  expect(response.headers.get("location")).toBe("http://localhost/ai-providers/connected?failed=1&reason=authentication_required");
  expect(fetch).not.toHaveBeenCalled();
});

it("completes a path-scoped callback when the provider drops callback query parameters", async () => {
  const response = await pathCallback(new Request("http://localhost/api/ai-providers/callback/client-acme?state=state&code=private-code"), { params: { tenant: "client-acme" } });
  expect(response.headers.get("location")).toBe("http://localhost/ai-providers/connected");
  const [encoded] = new Headers(vi.mocked(fetch).mock.calls[0][1]?.headers).get("x-provider-session-assertion")!.split(".");
  expect(JSON.parse(Buffer.from(encoded, "base64url").toString())).toMatchObject({ tenant: "client-acme", sub: "human", sid: "clerk-sid", op: "complete" });
});

it.each(["?code=private-code", "?state=state", "?state=state&code=private-code&tenant=other"])("rejects incomplete or contradictory callback scope %s", async (query) => {
  const response = await pathCallback(new Request("http://localhost/api/ai-providers/callback/client-acme" + query), { params: { tenant: "client-acme" } });
  expect(response.headers.get("location")).toBe("http://localhost/ai-providers/connected?failed=1&reason=callback_incomplete");
  expect(fetch).not.toHaveBeenCalled();
});

it.each([
  ["The connection request expired or belongs to another sign-in session", "connection_expired"],
  ["OpenRouter key budget metadata could not be verified", "budget_verification_failed"],
  ["sk-or-v1-private-untrusted-upstream", "connection_rejected"],
])("returns only a fixed safe failure category for %s", async (detail, reason) => {
  vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ detail }), { status: 409 }));
  const response = await pathCallback(new Request("http://localhost/api/ai-providers/callback/client-acme?state=private-state&code=private-code"), { params: { tenant: "client-acme" } });
  const location = response.headers.get("location")!;
  expect(location).toBe(`http://localhost/ai-providers/connected?failed=1&reason=${reason}`);
  expect(location).not.toContain(detail); expect(location).not.toContain("private-code");
  expect(response.headers.get("cache-control")).toBe("no-store");
});

it("does not render an arbitrary callback reason as error text", () => {
  expect(providerConnectionReason("private-code")).toBe("connection_rejected");
  expect(providerConnectionError("private-code")).not.toContain("private-code");
});

it("accepts the real loopback host while rejecting cross-site and forwarded-host substitution", async () => {
  const call = (headers: Record<string, string>) => POST(new Request("http://localhost:18752/api/ai-providers", {
    method: "POST", headers, body: JSON.stringify({ operation: "state", client_id: "tenant" }),
  }));
  expect((await call({ Host: "127.0.0.1:18752", Origin: "http://127.0.0.1:18752" })).status).toBe(200);
  vi.mocked(fetch).mockClear();
  expect((await call({ Host: "merchant.example", Origin: "https://attacker.example", "X-Forwarded-Host": "attacker.example" })).status).toBe(403);
  expect((await call({ Host: "merchant.example", Origin: "https://merchant.example" })).status).toBe(403);
  expect((await call({ Host: "127.0.0.1:18752" })).status).toBe(403);
  expect((await call({ Host: "127.0.0.1:18752", Origin: "http://127.0.0.1:18752", "Sec-Fetch-Site": "cross-site" })).status).toBe(403);
  expect(fetch).not.toHaveBeenCalled();
});
