import { expect, test } from "@playwright/test";

test("time-bounded access survives a review pause, reload and status outage without repeating paid work", async ({ page }, testInfo) => {
  await page.clock.install();
  let outage = false, connected = true;
  const operations: string[] = [];
  const binding = { connection_id: "retained-session", model: "openai/gpt-6.1-terra", ceiling: "4.99" };
  await page.route(/\/clients(?:\?.*)?$/, (route) => route.fulfill({ json: { clients: [{ id: "demo-tenant", name: "Continuity demonstration" }] }, headers: { "access-control-allow-origin": "*" } }));
  await page.route(/\/clients\/demo-tenant\/brands(?:\?.*)?$/, (route) => route.fulfill({ json: { brands: [] }, headers: { "access-control-allow-origin": "*" } }));
  await page.route("**/api/operator-workspace", (route) => route.fulfill({ json: route.request().postDataJSON().operation === "list" ? { conversations: [], has_more: false } : {
    session_id: "saved-chat", run_id: "saved-run", run: { id: "saved-run", client_id: "demo-tenant", status: "paused", objective: { goal: "Keep saved evidence through review pauses", provider_connection: binding } },
    actions: [{ id: "first", sequence: 1, capability_name: "freeze_retrieval_protocol", status: "executing" }], events: [], proposals: [], receipt: null,
    turns: [{ id: 1, speaker: "user", content: "Research this TV with unknown delivery facts preserved.", metadata: {} }, { id: 2, speaker: "agent", content: "One paid response is saved. Continue after reviewing the checkpoint.", metadata: {} }],
  } }));
  await page.route("**/api/operator-conversation/runs/saved-run/commands?*", (route) => route.fulfill({ json: { run_id: "saved-run", records: [], total_count: 0, page: { has_more: false, next_cursor: null } } }));
  await page.route("**/api/ai-providers", async (route) => {
    const { operation } = route.request().postDataJSON(); operations.push(operation);
    if (operation === "state" && outage) { await route.fulfill({ status: 503, json: { detail: "Temporary status outage" } }); return; }
    if (operation === "disconnect") connected = false;
    let value: unknown = connected ? { connected, ...binding, retention: "until_expiry", expires_at: "2099-01-01T00:00:00Z", models: [{ id: binding.model, name: "GPT Terra" }] } : { connected: false };
    if (operation === "access") value = { binding };
    if (operation === "checkpoint") value = { available: true, saved_responses: 1, checkpoint_digest: "same-paid-prefix", authorization_required: false, original_ceiling: "4.99", recorded_charge: "0.001791" };
    await route.fulfill({ json: value });
  });
  await page.goto("/?conversation=saved-chat");
  const continuation = page.getByRole("button", { name: "Confirm and continue saved action", exact: true });
  await expect(continuation).toBeEnabled();
  await page.clock.runFor(121_000);
  await expect(continuation).toBeEnabled();
  await page.reload();
  await expect(continuation).toBeEnabled();
  await expect(page.getByText("1 paid response(s) saved. Continue from this checkpoint without repeating them.", { exact: true })).toBeVisible();
  outage = true;
  await page.clock.runFor(30_000);
  await expect(page.getByRole("button", { name: "Retry connection status", exact: true })).toBeVisible();
  await expect(continuation).toHaveCount(0);
  await expect(page.getByText(/Check provider connection status before continuing/)).toBeVisible();
  outage = false;
  await page.getByRole("button", { name: "Retry connection status", exact: true }).click();
  await expect(continuation).toBeEnabled();
  expect(operations).not.toContain("heartbeat");
  expect(operations).not.toContain("forget");
  expect(operations).not.toContain("begin");
  expect(operations).not.toContain("continue");
  expect(operations).not.toContain("step");
  await page.getByRole("button", { name: "AI providers", exact: true }).click();
  await expect(page.getByText(/The connection survives review pauses and page reloads/)).toBeVisible();
  await page.getByRole("button", { name: "Disconnect OpenRouter", exact: true }).click();
  await expect(page.getByRole("button", { name: "Connect OpenRouter", exact: true })).toBeVisible();
  await expect(page.getByText(/By connecting, you allow our API server/)).toBeVisible();
  await page.getByRole("dialog", { name: "AI providers", exact: true }).screenshot({ path: testInfo.outputPath("time-bounded-consent.png"), animations: "disabled" });
  expect(operations.filter((op) => op === "disconnect")).toHaveLength(1);
});
