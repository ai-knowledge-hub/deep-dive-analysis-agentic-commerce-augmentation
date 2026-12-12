import { expect, test } from "@playwright/test";

for (const width of [1280, 390]) for (const found of [true, false]) {
  test(`diagnostic handoff ${found ? "resolves outside the recent list" : "reports a missing saved experiment"} at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    let showTarget!: () => void, showRecent!: () => void, showDiagnostic!: () => void;
    const targetReady = new Promise<void>((resolve) => { showTarget = resolve; });
    const recentReady = new Promise<void>((resolve) => { showRecent = resolve; });
    const diagnosticReads: string[] = [];
    const diagnosticReady = new Promise<void>((resolve) => { showDiagnostic = resolve; });
    const unexpectedWrites: string[] = [];
    const tenant = "diagnostic-tv-demo";
    await page.route("**/*", async (route) => {
      const request = route.request(), url = new URL(request.url());
      if (request.headers()["rsc"] === "1" || url.searchParams.has("_rsc")) { await route.continue(); return; }
      if (!["fetch", "xhr"].includes(request.resourceType()) && request.method() !== "OPTIONS") { await route.continue(); return; }
      const headers = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "GET, POST, OPTIONS" };
      if (request.method() === "OPTIONS") { await route.fulfill({ status: 204, headers }); return; }
      const body = request.method() === "POST" ? request.postDataJSON() : null;
      if (body && !["list", "read", "state"].includes(body.operation)) unexpectedWrites.push(url.pathname + ":" + body.operation);
      let data: unknown = {};
      if (url.pathname === "/clients") data = { clients: [{ id: tenant, name: "Diagnostic demonstration" }] };
      else if (url.pathname === "/api/ai-providers") data = { connected: false };
      else if (url.pathname.includes("/commands")) data = { records: [], total_count: 0, page: { has_more: false } };
      else if (url.pathname === "/api/operator-workspace") data = body.operation === "list" ? { conversations: [], has_more: false } : {
        session_id: "saved", run_id: "run", run: { id: "run", client_id: tenant, status: "completed", objective: { goal: "Compare qualified TV information" } },
        actions: [], events: [], proposals: [], receipt: null, turns: [], turns_has_more: false,
        outcome: { contract: "workspace-outcome.v1", scope: { tenant_id: tenant, workflow_id: "run" }, state: "current", completion: { verified: true }, measurements: [], links: { run: "/runs?run_id=run", diagnostic: "/experiments?experiment_id=target#product-diagnostic" } },
      };
      else if (url.pathname === "/experiments") {
        await recentReady;
        data = { experiments: Array.from({ length: 50 }, (_, index) => ({ id: `recent-${index}`, name: `Other experiment ${index}`, client_id: tenant, product_id: "other-product" })) };
      } else if (url.pathname === "/experiments/target") {
        await targetReady;
        expect(url.searchParams.get("client_id")).toBe(tenant);
        if (!found) { await route.fulfill({ status: 404, json: { detail: "Experiment not found" }, headers }); return; }
        data = { experiment: { id: "target", name: "Selected saved experiment", client_id: tenant, product_id: "saved-product" } };
      } else if (url.pathname === "/api/diagnostics") {
        diagnosticReads.push(body.experiment_id);
        if (body.experiment_id === "target") await diagnosticReady;
        data = { versions: [], report: null, text: null, can_record: false, setup: { client_id: tenant, experiment_id: body.experiment_id, product_name: body.experiment_id === "target" ? "Target TV" : "Other TV", variants: [] } };
      }
      await route.fulfill({ json: data, headers });
    });
    await page.goto("/?conversation=saved");
    await page.getByRole("link", { name: "Review buyer scenarios and diagnostic report", exact: true }).click();
    await expect(page).toHaveURL((url) => url.pathname === "/experiments" && url.searchParams.get("experiment_id") === "target" && url.hash === "#product-diagnostic");
    await expect(page.locator("#product-diagnostic")).toHaveCount(0);
    await expect(page.getByText("Loading the saved experiment…", { exact: true })).toBeVisible();
    showTarget();
    if (!found) {
      const missing = page.getByRole("main").getByRole("alert");
      await expect(missing).toContainText("The saved experiment was not found in this tenant");
      await expect(missing).toContainText("No other experiment has been selected");
      await expect(page.locator("#product-diagnostic")).toHaveCount(0);
      expect(diagnosticReads).toEqual([]);
      expect(unexpectedWrites).toEqual([]);
      showRecent();
      return;
    }
    const panel = page.getByRole("region", { name: "Buyer scenario diagnostic", exact: true });
    await expect(panel.getByText("Loading diagnostic…", { exact: true })).toBeVisible();
    showDiagnostic();
    await expect(panel.getByText(/No diagnostic is frozen for Target TV/)).toBeVisible();
    // Visibility alone doesn't establish that the link brought the user here.
    const heading = panel.getByRole("heading", { name: "Buyer scenario diagnostic", exact: true });
    const landed = async () => {
      await expect(panel).toBeFocused();
      await expect.poll(async () => {
        const box = await heading.boundingBox();
        return Boolean(box && box.y >= 0 && box.y + box.height <= 844);
      }).toBe(true);
    };
    await landed();
    const recentResponse = page.waitForResponse((response) => new URL(response.url()).pathname === "/experiments");
    showRecent();
    await recentResponse;
    await landed();
    expect(diagnosticReads.every((id) => id === "target")).toBe(true);

    // Exercise the actual app router. A document reload would lose the draft.
    const returnToOutcome = async () => {
      await page.getByRole("button", { name: "Back to chat", exact: true }).click();
      await expect(page).toHaveURL(/\/\?conversation=saved#workspace-outcome$/);
      await expect(page.getByRole("region", { name: "Run outcome" })).toBeFocused();
    };
    await returnToOutcome();
    const question = page.getByLabel("Ask about the selected run");
    await question.fill("Which comparison was saved?");
    await page.getByRole("link", { name: "Review buyer scenarios and diagnostic report", exact: true }).click();
    await landed();
    await returnToOutcome();
    await expect(question).toHaveValue("Which comparison was saved?");
    await page.getByRole("link", { name: "Review buyer scenarios and diagnostic report", exact: true }).click();
    await landed();
    await page.reload();
    await landed();
    expect(unexpectedWrites).toEqual([]);
  });
}
