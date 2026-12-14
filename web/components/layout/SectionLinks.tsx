import React from "react";

export function focusSection(id: string) {
  const section = document.getElementById(id);
  if (!section) return;
  if (section instanceof HTMLDetailsElement) section.open = true;
  section.focus({ preventScroll: true });
  section.scrollIntoView({ block: "start" });
}

type Props = {
  label: string;
  sections: [label: string, target: string | (() => void)][];
};

export function SectionLinks({ label, sections }: Props) {
  return (
    <nav aria-label={label} className="section-links">
      {sections.map(([name, target]) => (
        <button key={name} type="button"
          onClick={typeof target === "string" ? () => focusSection(target) : target}>
          {name}
        </button>
      ))}
    </nav>
  );
}
