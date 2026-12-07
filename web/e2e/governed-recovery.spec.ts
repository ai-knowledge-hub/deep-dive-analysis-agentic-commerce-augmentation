import { expect, test } from "@playwright/test";

test("conversation leads to one visible recovery decision, then explicit execution", async ({ page }, testInfo) => {
  let authorized = false, executed = false;
  let release!: () => void;
  const confirmation = new Promise<void>((resolve) => { release = resolve; });
  const operations: string[] = [];
  const connection = { connection_id: "test-session", model: "openai/gpt-6.1-terra", ceiling: "4.99" };
  const history = () => ({ session_id: "recovery-chat", run_id: "recovery-run",
    run: { id: "recovery-run", client_id: "recovery-tenant", status: executed ? "running" : "paused", objective: { goal: "Compare truthful TV information", provider_connection: { ...connection, connection_id: "expired-session" } } },
    actions: [{ id: "first", sequence: 1, capability_name: "freeze_retrieval_protocol", status: executed ? "executed" : "executing" }, { id: "second", sequence: 2, capability_name: "run_control_baseline", status: "proposed" }],
    events: [], proposals: [], receipt: null, has_more: false, turns_has_more: false,
    turns: [{ id: 1, speaker: "user", content: "Compare this TV without inventing delivery facts.", metadata: {} }, { id: 2, speaker: "agent", content: "I saved the response. Review recovery before continuing.", metadata: {} }],
  });
  await page.route(/\/clients(?:\?.*)?$/, (route) => route.fulfill({ json: { clients: [{ id: "recovery-tenant", name: "Recovery demonstration" }] }, headers: { "access-control-allow-origin": "*" } }));
  await page.route(/\/clients\/recovery-tenant\/brands(?:\?.*)?$/, (route) => route.fulfill({ json: { brands: [] }, headers: { "access-control-allow-origin": "*" } }));
  await page.route("**/api/operator-workspace", (route) => route.fulfill({ json: route.request().postDataJSON().operation === "list" ? { conversations: [], has_more: false } : history() }));
  await page.route("**/api/operator-conversation/runs/recovery-run/commands?*", (route) => route.fulfill({ json: { run_id: "recovery-run", records: [], total_count: 0, page: { has_more: false, next_cursor: null } } }));
  await page.route("**/api/ai-providers", async (route) => {
    const body = route.request().postDataJSON(); operations.push(body.operation);
    let value: unknown = { connected: true, ...connection, models: [] };
    if (body.operation === "access") value = { binding: { ...connection, connection_id: authorized ? connection.connection_id : "expired-session" } };
    if (body.operation === "checkpoint") value = { available: !executed, saved_responses: 1, checkpoint_digest: "saved-prefix", authorization_required: !authorized, original_ceiling: "5", recorded_charge: "0.004972" };
    if (body.operation === "prepare_reauthorization") value = { proposal_digest: "exact-review", proposal: { proposal_id: "exact-id", expires_at: "2099-01-01T10:00:00Z", binding: connection, checkpoint: { saved_responses: 1 }, funding: { original_ceiling: "5", recorded_charge: "0.004972", remaining_credits: "4.995028" } } };
    if (body.operation === "confirm_reauthorization") { await confirmation; authorized = true; value = { reauthorized: true }; }
    if (body.operation === "continue") { executed = true; value = { status: "running" }; }
    await route.fulfill({ json: value });
  });
  await page.goto("/?conversation=recovery-chat");
  const review = page.getByRole("button", { name: "Review recovery authorization", exact: true });
  await expect(review).toBeVisible();
  await expect(page.getByRole("button", { name: "Confirm and continue saved action", exact: true })).toHaveCount(0);
  expect(await page.locator(".workspace-chat").evaluate((element) => {
    const messages = element.querySelector(".operator-chat__thread"), controls = element.querySelector(".workspace-next-step");
    return Boolean(messages && controls && messages.compareDocumentPosition(controls) & Node.DOCUMENT_POSITION_FOLLOWING);
  })).toBe(true);
  await review.click();
  const confirm = page.getByRole("button", { name: "Confirm recovery authorization", exact: true });
  for (const width of [500, 1280]) {
    await page.setViewportSize({ width, height: 850 });
    await expect(confirm).toBeVisible();
    expect(await confirm.evaluate((node) => Number.parseFloat(getComputedStyle(node).minHeight))).toBeGreaterThanOrEqual(42);
    expect(await confirm.evaluate((node) => getComputedStyle(node).backgroundColor)).not.toBe("rgba(0, 0, 0, 0)");
    await confirm.click({ trial: true });
  }
  await page.setViewportSize({ width: 500, height: 850 });
  await expect(page.getByRole("complementary", { name: "Work conversations", includeHidden: true })).toHaveAttribute("aria-hidden", "true");
  await confirm.click({ trial: true });
  await page.screenshot({ path: testInfo.outputPath("recovery-approval.png"), fullPage: true, animations: "disabled" });
  await page.getByRole("region", { name: "Next step", exact: true }).screenshot({ path: testInfo.outputPath("recovery-next-step.png"), animations: "disabled" });
  await confirm.click();
  const busy = page.getByRole("button", { name: "Confirming recovery…", exact: true });
  await expect(busy).toBeDisabled();
  expect(await busy.evaluate((node) => getComputedStyle(node).cursor)).toBe("default");
  expect(operations).not.toContain("continue");
  release();
  const continuation = page.getByRole("button", { name: "Confirm and continue saved action", exact: true });
  await expect(continuation).toBeFocused();
  await expect(confirm).toHaveCount(0);
  expect(operations).not.toContain("continue");
  await continuation.click();
  await expect(page.getByRole("button", { name: /Review action 2: Measure the baseline/ })).toBeVisible();
  expect(operations.filter((op) => op === "continue")).toHaveLength(1);
});
