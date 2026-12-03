import { render, screen } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BrandBeliefs } from "./BrandBeliefs";
import { BeliefCard } from "./BeliefCard";
import { BeliefTrendChart } from "./BeliefTrendChart";

const belief = {
  id: "belief-1", brand_id: "brand-1", hypothesis: {}, evidence: {},
  recommendation: "Clarify the listing", confidence: 0.8, metadata: {},
  created_at: "2026-12-01T12:00:00Z",
};

describe("belief score meaning", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each([null, undefined])("renders unknown confidence (%s) explicitly", (confidence) => {
    render(<BeliefCard belief={{ ...belief, confidence }} />);
    expect(screen.getByText("Unknown heuristic support")).toBeInTheDocument();
    expect(screen.queryByText("Low heuristic support")).not.toBeInTheDocument();
    expect(screen.queryByText("0.00")).not.toBeInTheDocument();
  });

  it("excludes unknown chart scores while keeping a real zero", () => {
    const { container } = render(<BeliefTrendChart beliefs={[
      { ...belief, id: "unknown", confidence: null, metadata: { variant_type: "unscored" } },
      { ...belief, id: "zero", confidence: 0 },
      { ...belief, id: "known", created_at: "2026-12-02T12:00:00Z" },
    ]} />);
    expect(screen.getByText("Scored beliefs").parentElement).toHaveTextContent("2");
    expect(screen.getByText("Mean heuristic score").parentElement).toHaveTextContent("0.40");
    expect(container.querySelectorAll(".chart-point")).toHaveLength(2);
    expect(screen.queryByText("unscored")).not.toBeInTheDocument();
    expect(container.innerHTML).not.toMatch(/NaN|Infinity/);
  });

  it("shows an empty chart when every confidence is unknown", () => {
    const { container } = render(<BeliefTrendChart beliefs={[{ ...belief, confidence: null }]} />);
    expect(screen.getByText(/No confidence scores available/i)).toBeInTheDocument();
    expect(container.querySelector("svg")).not.toBeInTheDocument();
  });

  it("renders one remaining scored point without inventing a trend", () => {
    const { container } = render(<BeliefTrendChart beliefs={[
      { ...belief, id: "unknown", confidence: undefined }, belief,
    ]} />);
    expect(screen.getByText("Insufficient data")).toBeInTheDocument();
    expect(container.querySelectorAll(".chart-point")).toHaveLength(1);
    expect(container.querySelector("polyline")).toHaveAttribute("points", "50,20");
    expect(container.innerHTML).not.toMatch(/NaN|Infinity/);
  });

  it.each([
    [0.8, "0.80"], [0, "0.00"], [null, "Unknown"],
  ])("excludes unknown scores from the history mean (%s)", async (confidence, expected) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true, json: async () => ({ beliefs: [
        { ...belief, id: "unknown", confidence: null }, { ...belief, confidence },
      ] }),
    }));
    render(<BrandBeliefs brandId="brand-1" clientId="a" />);
    const label = await screen.findByText("Mean heuristic score");
    expect(label.parentElement).toHaveTextContent(expected);
  });

  it("labels the history aggregate as a score on the same scale", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true, json: async () => ({ beliefs: [belief] }),
    }));
    const { container } = render(<BrandBeliefs brandId="brand-1" clientId="a" />);
    expect(await screen.findByText("Mean heuristic score")).toBeInTheDocument();
    expect(container.querySelector(".beliefs__stats")).toHaveTextContent("0.80");
    expect(container.querySelector(".beliefs__stats")).not.toHaveTextContent("%");
  });
  it("shows heuristic support without a probability percentage", () => {
    render(<BeliefCard belief={belief} />);
    expect(screen.getByText("0.80")).toBeInTheDocument();
    expect(screen.getByText("High heuristic support")).toBeInTheDocument();
    expect(screen.getByText(/not a calibrated probability/i)).toBeInTheDocument();
    expect(screen.queryByText("80%")).not.toBeInTheDocument();
  });

  it("describes score movement without claiming real-world improvement", () => {
    render(<BeliefTrendChart beliefs={[belief, {
      ...belief, id: "belief-2", confidence: 0.9, created_at: "2026-12-02T12:00:00Z",
    }]} />);
    expect(screen.getByText("Mean heuristic score")).toBeInTheDocument();
    expect(screen.getByText(/Higher score/)).toBeInTheDocument();
    expect(screen.getByText(/not calibrated probabilities or evidence of real-world improvement/i)).toBeInTheDocument();
    expect(screen.queryByText(/Improving/)).not.toBeInTheDocument();
  });
});
