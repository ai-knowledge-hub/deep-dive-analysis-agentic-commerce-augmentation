import { expect, test } from "@playwright/test";

const routes = [
  { path: "/", heading: "What would you like to improve?" },
  { path: "/inbox", heading: "Inbox" },
  { path: "/runs", heading: "Runs" },
  { path: "/interventions", heading: "Interventions" },
  { path: "/learnings", heading: "Insights" },
  { path: "/validation", heading: "Validation" },
  { path: "/simulation", heading: "Simulation Sandbox" },
];

test.describe("mock-auth control plane", () => {
  test("in-app navigation preserves the provider context and returning history", async ({ page }) => {
    const operations: string[] = [];
    await page.route(/\/clients(?:\?.*)?$/, (route) => route.fulfill({ json: { clients: [{ id: "navigation-tenant", name: "Navigation tenant" }] }, headers: { "access-control-allow-origin": "*" } }));
    await page.route(/\/clients\/navigation-tenant\/brands(?:\?.*)?$/, (route) => route.fulfill({ json: { brands: [] }, headers: { "access-control-allow-origin": "*" } }));
    await page.route("**/api/ai-providers", async (route) => {
      operations.push(route.request().postDataJSON().operation);
      await route.fulfill({ json: { connected: true, connection_id: "test-connection", disconnect_token: "test-revoke-only", model: "provider/test", ceiling: "5", models: [] } });
    });
    await page.goto("/");
    await expect.poll(() => operations.filter((op) => op === "state").length).toBe(1);
    const documentStarted = await page.evaluate(() => performance.timeOrigin);
    await page.getByText("Advanced workspace", { exact: true }).click();
    await page.getByRole("link", { name: "Interventions", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Interventions", exact: true })).toBeVisible();
    await page.goBack();
    await expect(page.getByRole("heading", { name: "What would you like to improve?", exact: true })).toBeVisible();
    expect(await page.evaluate(() => performance.timeOrigin)).toBe(documentStarted);
    expect(operations.filter((op) => op === "state")).toHaveLength(1);
    expect(operations).not.toContain("forget");
  });
  for (const route of routes) {
    test(`${route.path} renders as an authenticated operator surface`, async ({ page }) => {
      await page.goto(route.path);

      await expect(page.getByRole("heading", { name: route.heading }).first()).toBeVisible();
      await expect(page.getByText("Mock auth active")).toBeVisible();
      await expect(page.getByText(/Sign in to/i)).toHaveCount(0);
    });
  }
});
