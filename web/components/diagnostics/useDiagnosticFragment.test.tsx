import React, { useRef } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useDiagnosticFragment } from "./useDiagnosticFragment";

const scroll = vi.fn();
const originalScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
function Target({ experiment = "target", ready = true }) {
  const ref = useRef<HTMLElement>(null);
  useDiagnosticFragment(ref, experiment, ready);
  return <><button>Keep reading</button><section ref={ref} tabIndex={-1} id="product-diagnostic" aria-label="Diagnostic" /></>;
}
beforeEach(() => {
  scroll.mockClear();
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: scroll });
  window.history.replaceState(null, "", "/experiments?experiment_id=target#product-diagnostic");
});
afterEach(() => {
  if (originalScroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", originalScroll);
  else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
  window.history.replaceState(null, "", "/");
});

it("waits for the selected diagnostic read, then focuses and scrolls once", () => {
  const { rerender } = render(<Target ready={false} />);
  expect(scroll).not.toHaveBeenCalled();
  rerender(<Target />);
  expect(screen.getByRole("region", { name: "Diagnostic" })).toHaveFocus();
  expect(scroll).toHaveBeenCalledOnce();
  screen.getByRole("button").focus();
  rerender(<Target />);
  expect(screen.getByRole("button")).toHaveFocus();
  expect(scroll).toHaveBeenCalledOnce();
});
it.each(["wrong-experiment", "no-fragment"])("does not steal focus for %s", (mode) => {
  if (mode === "no-fragment") window.history.replaceState(null, "", "/experiments?experiment_id=target");
  render(<Target experiment={mode === "wrong-experiment" ? "fallback" : "target"} />);
  expect(scroll).not.toHaveBeenCalled();
});
it("handles a later fragment change and removes its listener on unmount", () => {
  window.history.replaceState(null, "", "/experiments?experiment_id=target");
  const { unmount } = render(<Target />);
  window.history.replaceState(null, "", "/experiments?experiment_id=target#product-diagnostic");
  fireEvent(window, new HashChangeEvent("hashchange"));
  expect(scroll).toHaveBeenCalledOnce();
  unmount();
  fireEvent(window, new HashChangeEvent("hashchange"));
  expect(scroll).toHaveBeenCalledOnce();
});
