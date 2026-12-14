"use client";

import React from "react";
import { SectionLinks } from "../layout/SectionLinks";

export type InsightRecommendation = {
  title: string;
  summary: string;
  href: string;
  cta: string;
};

type Props = {
  recommendations: InsightRecommendation[];
  onOpen: (href: string) => void;
};

export function InsightsStartGuide({ recommendations, onOpen }: Props) {
  const [first, ...others] = recommendations;
  if (!first) return null;
  const sections: [string, string][] = [
    ["What changed", "changes"], ["Readiness", "readiness"], ["Run signals", "signals"],
  ];
  if (others.length) sections.push([`Other follow-ups (${others.length})`, "follow-ups"]);
  return (
    <section className="next-step" aria-label="Insight guidance">
      <div className="next-step__content">
        <div className="next-step__copy">
          <div className="next-step__context">Next step</div>
          <h3>{first.title}</h3>
          <p>{first.summary}</p>
        </div>
        <div className="next-step__actions">
          <button type="button" className="button button--primary" onClick={() => onOpen(first.href)}>
            {first.cta}
          </button>
        </div>
      </div>
      <SectionLinks label="Insight sections" sections={sections} />
    </section>
  );
}
