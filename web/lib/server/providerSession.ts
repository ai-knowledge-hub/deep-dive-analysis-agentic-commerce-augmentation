import { createHash, createHmac, randomUUID } from "node:crypto";
import { auth } from "@clerk/nextjs/server";
import { isMockAuthEnabled } from "../auth-mode";

export function providerIdentity() {
  if (isMockAuthEnabled()) return { userId: process.env.NEXT_PUBLIC_MOCK_USER_ID?.trim() || "mock-user-local", sessionId: "mock-provider-session" };
  const { userId, sessionId } = auth();
  return userId && sessionId ? { userId, sessionId } : null;
}

export function providerAssertion(userId: string, sessionId: string, tenant: string, operation: string, body: string) {
  const secret = process.env.OPERATOR_COMMAND_BFF_SIGNING_SECRET;
  if (!secret || secret.length < 32 || secret === process.env.OPERATOR_BFF_SIGNING_SECRET) throw new Error("Provider authentication unavailable");
  if ([userId, sessionId, tenant].some((value) => !value.trim() || value.length > 256)) throw new Error("Invalid provider identity");
  const now = Math.floor(Date.now() / 1000);
  const claims = { aud: "provider-session.v1", sub: userId, tenant, sid: sessionId, op: operation,
    body_hash: createHash("sha256").update(body).digest("hex"), iat: now, exp: now + 30, nonce: randomUUID() };
  const encoded = Buffer.from(JSON.stringify(claims)).toString("base64url");
  return `${encoded}.${createHmac("sha256", secret).update(encoded, "ascii").digest("hex")}`;
}

export async function providerUpstream(identity: { userId: string; sessionId: string } | null, tenant: string, payload: Record<string, string>, signal?: AbortSignal) {
  const base = process.env.OPERATOR_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  const url = new URL(base);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))) throw new Error("Secure provider service required");
  const body = JSON.stringify(payload);
  const assertion = identity ? providerAssertion(identity.userId, identity.sessionId, tenant, payload.operation, body) : "";
  return fetch(`${base.replace(/\/$/, "")}/provider-sessions`, { method: "POST", cache: "no-store", redirect: "error",
    headers: { "Content-Type": "application/json", "X-Provider-Session-Assertion": assertion }, body,
    signal: signal ?? AbortSignal.timeout(45000) });
}

export async function boundedProviderBody(request: Request): Promise<Record<string, unknown>> {
  const reader = request.body?.getReader();
  if (!reader) throw new Error("Body required");
  const chunks: Uint8Array[] = []; let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 8192) { await reader.cancel(); throw new Error("Body too large"); }
      chunks.push(value);
    }
    const body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    if (!body || typeof body !== "object" || Array.isArray(body)) throw new Error("Invalid body");
    return body;
  } finally { reader.releaseLock(); }
}
