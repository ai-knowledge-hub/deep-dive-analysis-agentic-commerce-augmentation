import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useWorkspaceFocus } from "./useWorkspaceFocus";

it("leaves Escape and Tab default behavior to a nested native modal", () => {
  const close = vi.fn();
  function Fixture() {
    useWorkspaceFocus(true, "#focus-test-surface", close);
    return <aside id="focus-test-surface" tabIndex={-1} data-testid="surface"><dialog open><button>Modal control</button></dialog></aside>;
  }
  render(<Fixture />);
  const modal = screen.getByRole("button", { name: "Modal control" });
  expect(fireEvent.keyDown(modal, { key: "Escape" })).toBe(true);
  expect(fireEvent.keyDown(modal, { key: "Tab" })).toBe(true);
  expect(close).not.toHaveBeenCalled();
  fireEvent.keyDown(screen.getByTestId("surface"), { key: "Escape" });
  expect(close).toHaveBeenCalledOnce();
});
