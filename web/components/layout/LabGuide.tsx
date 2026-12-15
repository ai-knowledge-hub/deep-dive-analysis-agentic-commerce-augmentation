import React, { type ReactNode } from "react";
import { SectionLinks } from "./SectionLinks";

type Props = {
  name: string;
  context?: string;
  title: string;
  helper: string;
  label: string;
  onReview?: () => void;
  sections?: [string, string][];
  children?: ReactNode;
};

export function LabGuide({ name, context = "Next step", title, helper, label, onReview, sections, children }: Props) {
  return (
    <section className="next-step" aria-label={`${name} guidance`}>
      <div className="next-step__content">
        <div className="next-step__copy">
          <div className="next-step__context">{context}</div>
          <h3>{title}</h3>
          <p>{helper}</p>
          {children}
        </div>
        <div className="next-step__actions">
          <button type="button" className="button button--primary"
            onClick={onReview} disabled={!onReview}>
            {label}
          </button>
        </div>
      </div>
      {sections && <SectionLinks label={`${name} sections`} sections={sections} />}
    </section>
  );
}
