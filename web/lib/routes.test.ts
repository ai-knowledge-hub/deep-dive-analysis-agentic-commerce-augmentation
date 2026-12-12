import { expect, it } from "vitest";
import { conversationReturn, fromConversation } from "./routes";

it("keeps the selected diagnostic and restores a fixed Home destination", () => {
  const id = "saved & draft#1";
  const href = fromConversation("/experiments?experiment_id=TV%26audio#product-diagnostic", id, true);
  const url = new URL(href, "https://example.test");
  expect(url.pathname).toBe("/experiments");
  expect(url.searchParams.get("experiment_id")).toBe("TV&audio");
  expect(url.hash).toBe("#product-diagnostic");
  expect(conversationReturn(url.searchParams)).toBe("/?conversation=saved%20%26%20draft%231#workspace-outcome");
});

it("keeps independent visits separate and only adds a return to supported workspace links", () => {
  expect(conversationReturn(new URLSearchParams("run_id=alone"))).toBeNull();
  const href = fromConversation("/runs?run_id=run", "chat");
  expect(conversationReturn(new URL(href, "https://example.test").searchParams)).toBe("/?conversation=chat");
  expect(fromConversation("/runs?run_id=run")).toBe("/runs?run_id=run");
  expect(fromConversation("https://example.test/report", "chat")).toBe("https://example.test/report");
});
