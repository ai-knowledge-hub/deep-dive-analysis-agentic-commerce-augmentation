import React from "react";
import Link from "next/link";
import { WorkspaceIcon } from "../workspace-ui/WorkspaceIcons";

type Props = {
  title: string;
  detail?: string;
  href?: string;
  action?: string;
  retry?: () => void;
  clear?: boolean;
};

export function WorkspaceState({ title, detail, href, action, retry, clear }: Props) {
  return <section className="workspace-state">
    {clear && <WorkspaceIcon name="check" />}
    <div role={retry ? "alert" : "status"}>
      <h3>{title}</h3>
      {detail && <p>{detail}</p>}
    </div>
    {retry && <button className="button button--ghost" type="button" onClick={retry}>Try again</button>}
    {href && action && <Link className="button button--primary" href={href}>{action}</Link>}
  </section>;
}
