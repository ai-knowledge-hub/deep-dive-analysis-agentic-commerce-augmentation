import { expect, test, type Page } from "@playwright/test";

async function mockWorkspace(page: Page, savedEvidence?: { synthetic_jobs_completed?: number }) {
  const writes: string[] = [];
  const client = "diagnostic-tv-demo";
  const experiment = { id: "target", client_id: client, product_id: "shoe", name: "Trail shoe comparison", battery_id: "trail" };
  const run = { id: "active", client_id: client, experiment_id: "target", objective: { goal: "Compare trail shoe descriptions" },
    status: "planned", state: "variants_ready", run_mode: "plan_only", requires_approval: true };
  const finished = { ...run, id: "finished", status: "completed", requires_approval: false,
    objective: { goal: "Check the size guide" }, state: "experiment_run_completed" };
  const action = { id: "evaluate", sequence: 1, status: "proposed", capability_name: "run_variant",
    rationale: "Compare the new description with the baseline using the same questions.", inputs: {}, outputs: {} };
  const responses: Record<string, unknown> = {
    "/clients": { clients: [{ id: client, name: "Studio" }] },
    "/api/ai-providers": { connected: false },
    "/agent-runs": { runs: [run, finished] },
    "/agent-runs/active": { run, actions: [action] },
    "/agent-runs/finished": { run: finished, actions: [] },
    "/agent-runs/registry": { capabilities: [], skills: [], agents: [], tools: [] },
    "/agent-runs/registry/releases": { releases: [] },
    "/agent-runs/registry/audit": { events: [] },
    "/experiments": { experiments: [experiment] },
    "/experiments/target": { experiment },
    "/experiments/target/variants": { variants: [
      { id: "test", type: "candidate", label: "Grip and support" },
      { id: "original", type: "baseline", label: "Original copy" },
    ] },
    "/batteries/trail/queries": { queries: [{ id: "q", query_text: "Which shoe is best for wet trails?", enabled: true }] },
    "/experiments/target/execution-state": { state: { phases: { battery_ready: { done: true }, variants_ready: { done: true } } } },
    "/api/diagnostics": { versions: [], report: null, can_record: false, setup: {
      client_id: client, experiment_id: "target", product_name: "Trail shoes", variants: [],
    } },
  };
  if (savedEvidence) {
    responses["/experiments/target/runs"] = { runs: [{ id: "saved", variant_id: "original", query_id: "q" }] };
    responses["/experiments/target/validation-summary"] = { summary: {
      ...savedEvidence, total_logged: 0, verified_runs: 0, correct_runs: 0,
      accuracy: 0, unlock_ready: false, progress: 0, accuracy_target: 0.75,
    } };
    responses["/experiments/target/execution-state"] = { state: { phases: {
      battery_ready: { done: true }, variants_ready: { done: true },
      retrieval_snapshots_ready: { done: true }, baseline_scored: { done: true },
      hypotheses_ready: { done: true }, experiment_run_completed: { done: true },
      validation_completed: { done: false },
    } } };
  }
  for (const { id } of [run, finished]) {
    responses[`/agent-runs/${id}/events`] = { events: [] };
    responses[`/agent-runs/${id}/completion`] = { completion: {
      workflow_id: id, tenant_id: client, completion_authority_required: true,
      projection: { state: "stale", freshness: "stale" }, repair: { eligible: false },
    } };
  }
  await page.route("**/*", async (route) => {
    const request = route.request(), url = new URL(request.url());
    if (url.pathname.startsWith("/_next/") || request.headers().rsc || url.searchParams.has("_rsc") ||
        (!["fetch", "xhr"].includes(request.resourceType()) && request.method() !== "OPTIONS")) return route.continue();
    const headers = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    if (request.method() !== "GET" && !["state", "list", "read"].includes(request.postDataJSON()?.operation)) {
      writes.push(url.pathname);
    }
    const json = responses[url.pathname] ?? { records: [], runs: [], sessions: [], batteries: [], metrics: [],
      hypotheses: [], recommendations: [], brands: [], page: { has_more: false } };
    return route.fulfill({ headers, json });
  });
  return writes;
}

for (const width of [1280, 390]) {
  test(`review shortcuts preserve the selected work without execution at ${width}px`, async ({ page }) => {
    const writes = await mockWorkspace(page);
    await page.setViewportSize({ width, height: 844 });
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    await page.goto("/runs?run_id=active");
    await expect(button("Review action detail")).toBeInViewport();
    const badge = page.locator('#run-list [aria-current="true"]').getByText("Approval", { exact: true });
    await expect(badge).toBeVisible();
    expect(await badge.evaluate(el => el.clientHeight < el.clientWidth)).toBe(true);
    await button("Review action detail").click();
    await expect(page.getByLabel("Selected action detail")).toBeFocused();
    await button("Run list").click();
    await page.getByRole("button", { name: /Check the size guide/ }).click();
    await expect(page.getByRole("region", { name: "Run guidance" })).toBeFocused();
    await expect(button("View outcome")).toBeInViewport();
    await expect(button("Approve next action")).toHaveCount(0);
    await button("View outcome").click();
    await expect(page.getByRole("region", { name: "Verified outcome" })).toBeFocused();
    await expect(page.getByText(/Treat any earlier completion as stale/)).toBeVisible();

    await page.goto("/experiments?experiment_id=target");
    await expect(button("Choose a variant")).toBeInViewport();
    await button("Choose a variant").click();
    await expect(page.getByRole("heading", { name: "Run settings and variants" })).toBeFocused();
    await expect(button("Run variant test")).toHaveCount(2);
    await button("Schedule").click();
    await expect(page.locator("#experiment-schedule")).toBeFocused();
    await page.getByRole("navigation", { name: "Experiment sections" }).getByRole("button", { name: "History" }).click();
    await expect(button("Collapse history")).toBeVisible();
    await expect(page).toHaveURL(/experiment_id=target$/);
    expect(writes).toEqual([]);
  });
}

for (const width of [1280, 390]) {
  for (const synthetic_jobs_completed of [undefined, 0, 1]) {
    test(`saved synthetic evidence ${synthetic_jobs_completed ?? "unknown"} remains separate from observations at ${width}px`, async ({ page }) => {
      const writes = await mockWorkspace(page, { synthetic_jobs_completed });
      await page.setViewportSize({ width, height: 844 });
      await page.goto("/experiments?experiment_id=target");
      const guide = page.getByRole("region", { name: "Experiment guidance" });
      const message = synthetic_jobs_completed === undefined ? "Synthetic job history is unavailable"
        : synthetic_jobs_completed === 0 ? "No completed synthetic validation results are recorded"
        : "1 completed synthetic validation job with saved results";
      await expect(guide.getByText(new RegExp(message))).toHaveCount(2);
      await expect(guide.getByText(/No observed validation is logged/)).toHaveCount(2);
      await expect(guide.getByText(/Independent confirmation remains unverified/)).toHaveCount(2);
      await expect(guide.getByText(/no recorded validation evidence|Complete synthetic and/)).toHaveCount(0);
      await guide.locator("summary").filter({ hasText: "Lab progress" }).click();
      const observed = guide.getByText("Observed validation logged").locator("..");
      await expect(observed).toContainText("Current");
      await expect(observed).not.toHaveClass(/is-done/);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      expect(writes).toEqual([]);
    });
  }
}
