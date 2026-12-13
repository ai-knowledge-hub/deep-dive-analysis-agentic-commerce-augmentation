import { expect, test } from "@playwright/test";

for (const width of [1280, 390]) {
  test(`appearance follows navigation and refresh at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const tenant = "diagnostic-tv-demo";
    const responses: Record<string, unknown> = {
      "/clients": { clients: [{ id: tenant, name: "Studio" }] },
      "/api/ai-providers": { connected: false },
      "/api/operator-workspace": { conversations: [], has_more: false },
      "/agent-runs": { runs: [] },
      "/agent-runs/registry": { capabilities: [], skills: [], agents: [], tools: [] },
      "/agent-runs/registry/releases": { releases: [] },
      "/agent-runs/registry/audit": { events: [] },
      "/experiments": { experiments: [] },
    };
    await page.route("**/*", async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.pathname.startsWith("/_next/") || request.headers().rsc || url.searchParams.has("_rsc") ||
          (!["fetch", "xhr"].includes(request.resourceType()) && request.method() !== "OPTIONS")) {
        return route.continue();
      }
      const headers = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "GET, POST, OPTIONS" };
      if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
      return route.fulfill({ headers, json: responses[url.pathname] ?? {} });
    });

    const mobile = width === 390;
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    const root = page.locator("html");
    await page.goto("/");
    if (mobile) await button("Open navigation").click();
    await button("Dark appearance").click();
    await expect(root).toHaveCSS("color-scheme", "dark");
    await page.getByText("Advanced workspace", { exact: true }).click();
    await page.getByRole("link", { name: "Inbox", exact: true }).click();
    await expect(page.getByText("Nothing needs your attention")).toBeVisible();
    await expect(root).toHaveCSS("color-scheme", "dark");
    await page.goBack();
    await expect(page.getByRole("main", { name: "Conversation workspace" })).toBeVisible();
    await page.goForward();
    await expect(page.getByText("Nothing needs your attention")).toBeVisible();
    await page.reload();
    await expect(page.getByText("Nothing needs your attention")).toBeVisible();
    await expect(root).toHaveCSS("color-scheme", "dark");
    if (mobile) {
      await button("Open menu").click();
      await expect(page.getByRole("dialog", { name: "Workspace navigation" })).toBeFocused();
      await page.keyboard.press("Escape");
      await expect(button("Open menu")).toBeFocused();
      await button("Open menu").click();
    }
    await button("Light appearance").click();
    await page.getByRole("link", { name: "Runs", exact: true }).click();
    await expect(page.getByText("No runs yet")).toBeVisible();
    await expect(page.getByText(/Select a run to inspect/)).toHaveCount(0);
    await expect(root).toHaveCSS("color-scheme", "light");
    await page.getByRole("link", { name: "Start a conversation" }).click();
    await expect(page.getByRole("main", { name: "Conversation workspace" })).toBeVisible();
    await expect(root).toHaveCSS("color-scheme", "light");
  });
}
