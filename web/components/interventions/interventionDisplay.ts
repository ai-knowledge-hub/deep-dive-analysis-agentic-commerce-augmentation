import { formatOperatorActionName } from "../../lib/operatorDisplayLanguage";
import type { ApprovalItem, InterventionItem } from "./interventionTypes";

export function formatActionLabel(value?: string | null): string {
  return formatOperatorActionName(value);
}

export function approvalTitle(item: ApprovalItem): string {
  const actionName = formatActionLabel(item.action.capability_name);
  return actionName.charAt(0).toUpperCase() + actionName.slice(1);
}

export function interventionTarget(item: InterventionItem): string {
  const id = item.kind === "approval" ? item.action.id
    : item.kind === "command" ? item.event.id : item.run.id;
  return `review-${item.kind}-${encodeURIComponent(item.run.id)}/${encodeURIComponent(id)}`;
}
