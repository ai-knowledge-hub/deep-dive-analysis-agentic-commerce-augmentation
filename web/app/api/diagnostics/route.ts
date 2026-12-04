import { createHash, createHmac } from "node:crypto";
import { auth } from "@clerk/nextjs/server";
import { NextResponse } from "next/server";
import { isMockAuthEnabled } from "@/lib/auth-mode";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  const origin = request.headers.get("origin");
  // Next may reconstruct request.url with its internal listener hostname. Host
  // retains the browser's destination; never trust a forwarded-host override.
  const listener = new URL(request.url);
  const destination = request.headers.get("host") ?? listener.host;
  let sameOrigin = !origin;
  try { if (origin) { const parsed = new URL(origin); sameOrigin = ["http:", "https:"].includes(parsed.protocol) && parsed.protocol === listener.protocol && parsed.host === destination; } } catch { sameOrigin = false; }
  if (!sameOrigin || request.headers.get("sec-fetch-site") === "cross-site") {
    return NextResponse.json({ detail: "Same-origin request required" }, { status: 403 });
  }
  const userId = isMockAuthEnabled() ? process.env.NEXT_PUBLIC_MOCK_USER_ID?.trim() || "mock-user-local" : auth().userId;
  if (!userId) return NextResponse.json({ detail: "Authentication required" }, { status: 401 });
  if (!request.headers.get("content-type")?.startsWith("application/json")) return NextResponse.json({ detail: "JSON required" }, { status: 415 });
  let body: string, payload: Record<string, unknown>;
  const reader = request.body?.getReader();
  if (!reader) return NextResponse.json({ detail: "Body required" }, { status: 400 });
  try {
    const chunks: Uint8Array[] = []; let size = 0;
    while (true) {
      const { done, value } = await reader.read(); if (done) break;
      size += value.byteLength;
      if (size > 131072) { await reader.cancel(); return NextResponse.json({ detail: "Capture exceeds 128 KiB" }, { status: 413 }); }
      chunks.push(value);
    }
    body = Buffer.concat(chunks).toString("utf8"); payload = JSON.parse(body);
    if (!payload || Array.isArray(payload) || typeof payload !== "object" || typeof payload.client_id !== "string" || !payload.client_id.trim() || !["read", "freeze", "observe"].includes(String(payload.operation))) throw new Error("payload");
  } catch { return NextResponse.json({ detail: "Invalid diagnostic request" }, { status: 400 }); }
  finally { reader.releaseLock(); }
  const write = payload.operation !== "read";
  const secret = write ? process.env.OPERATOR_COMMAND_BFF_SIGNING_SECRET : process.env.OPERATOR_BFF_SIGNING_SECRET;
  if (!secret || secret.length < 32 || (write && secret === process.env.OPERATOR_BFF_SIGNING_SECRET)) return NextResponse.json({ detail: "Diagnostic authentication unavailable" }, { status: 503 });
  const now = Math.floor(Date.now() / 1000);
  const encoded = Buffer.from(JSON.stringify({ aud: "merchant-diagnostic-api.v1", sub: userId,
    tenant: payload.client_id, op: payload.operation, body_hash: createHash("sha256").update(body).digest("hex"), iat: now, exp: now + 60 })).toString("base64url");
  const assertion = `${encoded}.${createHmac("sha256", secret).update(encoded, "ascii").digest("hex")}`;
  try {
    const base = new URL(process.env.OPERATOR_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000");
    if (base.protocol !== "https:" && !(base.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(base.hostname))) throw new Error("transport");
    const response = await fetch(`${base.toString().replace(/\/$/, "")}/diagnostics`, {
      method: "POST", cache: "no-store", redirect: "error", signal: request.signal,
      headers: { "Content-Type": "application/json", "X-Diagnostic-Assertion": assertion }, body,
    });
    return new Response(response.body, { status: response.status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
  } catch { return NextResponse.json({ detail: "Diagnostic service unavailable" }, { status: 502 }); }
}
