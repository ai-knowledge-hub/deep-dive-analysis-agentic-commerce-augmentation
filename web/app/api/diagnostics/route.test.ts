import { createHash, createHmac } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
const authMock = vi.hoisted(() => vi.fn());
vi.mock("@clerk/nextjs/server", () => ({ auth: authMock }));
import { POST } from "./route";

const READ = "diagnostic-read-test-secret-0123456789";
const WRITE = "diagnostic-write-test-secret-0123456789";
function request(operation: string, headers: Record<string, string> = {}) {
  return new Request("http://localhost/api/diagnostics", { method: "POST", headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify({ client_id: "tenant", experiment_id: "experiment", operation, definition: operation === "freeze" ? { note: "data" } : undefined }) });
}
beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_AUTH_MODE", "clerk");
  vi.stubEnv("OPERATOR_API_URL", "http://127.0.0.1:8000");
  vi.stubEnv("OPERATOR_BFF_SIGNING_SECRET", READ);
  vi.stubEnv("OPERATOR_COMMAND_BFF_SIGNING_SECRET", WRITE);
  authMock.mockReturnValue({ userId: "authenticated-human" });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}")));
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

describe("diagnostic browser authority", () => {
  it.each(["read", "freeze", "observe"])("binds %s to exact bytes and authenticated human", async (operation) => {
    expect((await POST(request(operation))).status).toBe(200);
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(url).toBe("http://127.0.0.1:8000/diagnostics");
    const [encoded, signature] = new Headers(init?.headers).get("x-diagnostic-assertion")!.split(".");
    const claims = JSON.parse(Buffer.from(encoded, "base64url").toString());
    expect(claims).toMatchObject({ aud: "merchant-diagnostic-api.v1", sub: "authenticated-human", tenant: "tenant", op: operation,
      body_hash: createHash("sha256").update(String(init?.body)).digest("hex") });
    expect(signature).toBe(createHmac("sha256", operation === "read" ? READ : WRITE).update(encoded, "ascii").digest("hex"));
    expect(init?.redirect).toBe("error");
    expect(init?.cache).toBe("no-store");
  });

  it("rejects anonymous and cross-origin calls before reaching the API", async () => {
    authMock.mockReturnValue({ userId: null });
    expect((await POST(request("read"))).status).toBe(401);
    authMock.mockReturnValue({ userId: "human" });
    expect((await POST(request("freeze", { Origin: "https://elsewhere.example" }))).status).toBe(403);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("requires a separate write secret and bounded JSON capture", async () => {
    vi.stubEnv("OPERATOR_COMMAND_BFF_SIGNING_SECRET", READ);
    expect((await POST(request("observe"))).status).toBe(503);
    const huge = new Request("http://localhost/api/diagnostics", { method: "POST", headers: { "Content-Type": "application/json" }, body: "x".repeat(131073) });
    expect((await POST(huge)).status).toBe(413);
    expect((await POST(request("unknown"))).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("uses the browser destination behind Next's internal listener without trusting forwarded hosts", async () => {
    expect((await POST(request("read", { Host: "127.0.0.1:18742", Origin: "http://127.0.0.1:18742" }))).status).toBe(200);
    vi.mocked(fetch).mockClear();
    expect((await POST(request("read", { Host: "merchant.example", Origin: "https://attacker.example", "X-Forwarded-Host": "attacker.example" }))).status).toBe(403);
    expect((await POST(request("read", { Host: "merchant.example", Origin: "null" }))).status).toBe(403);
    expect((await POST(request("read", { Host: "merchant.example", Origin: "https://merchant.example" }))).status).toBe(403);
    expect((await POST(request("read", { Host: "merchant.example", Origin: "https://merchant.example", "Sec-Fetch-Site": "cross-site" }))).status).toBe(403);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("rejects insecure nonlocal upstream transport", async () => {
    vi.stubEnv("OPERATOR_API_URL", "http://api.example");
    expect((await POST(request("read"))).status).toBe(502);
    expect(fetch).not.toHaveBeenCalled();
  });
});
