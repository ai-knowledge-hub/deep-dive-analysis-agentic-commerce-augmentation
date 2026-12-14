import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";
import { describe, expect, it, vi } from "vitest";

import { ValidationFlowHeader } from "./ValidationFlowHeader";

describe("ValidationFlowHeader", () => {
  const defaults = {
    item: "Trial", manualEntry: false, hasResult: false, providerError: false,
    providerHandoff: false, onOpenSettings: vi.fn(),
  };

  it("opens a collapsed section and moves focus into it", () => {
    Element.prototype.scrollIntoView = vi.fn();
    render(<>
      <ValidationFlowHeader {...defaults} />
      <details id="validation-comparison" tabIndex={-1}><summary>Results</summary></details>
    </>);
    fireEvent.click(screen.getByRole("button", { name: "Compare variants" }));
    const comparison = screen.getByText("Results").closest("details");
    expect(comparison).toHaveAttribute("open");
    expect(comparison).toHaveFocus();
  });

  it("opens manual entry without submitting, then prioritizes the returned result", () => {
    Element.prototype.scrollIntoView = vi.fn();
    const submit = vi.fn();
    const view = (hasResult: boolean) => (
      <form onSubmit={submit}>
        <ValidationFlowHeader {...defaults} manualEntry hasResult={hasResult} />
        <textarea id="provider-result" />
        <section id="validation-result" tabIndex={-1}>Returned score</section>
      </form>
    );
    const { rerender } = render(view(false));
    fireEvent.click(screen.getByRole("button", { name: "Open result form" }));
    expect(screen.getByRole("textbox")).toHaveFocus();
    rerender(view(true));
    fireEvent.click(screen.getByRole("button", { name: "View result" }));
    expect(screen.getByText("Returned score")).toHaveFocus();
    expect(submit).not.toHaveBeenCalled();
  });
});
