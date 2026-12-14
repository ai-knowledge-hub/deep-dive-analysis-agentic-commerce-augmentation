import React, { type ReactNode } from "react";
import { CompensatingProposalControl } from "../agent/CompensatingProposalControl";
import { compensatingProposalKey } from "../agent/compensatingProposal";
import {
  formatOperatorIdentifier,
  softenOperatorText,
} from "../../lib/operatorDisplayLanguage";
import type { AgentCompensatingAction, AgentRunCommandPreflight } from "../../lib/types";
import { approvalTitle, interventionTarget } from "./interventionDisplay";
import { formatEventTime, formatRunLabel } from "./interventionLogic";
import type {
  ApprovalItem,
  CommandItem,
  EscalationItem,
  HarnessAwareIntervention,
  InterventionItem,
  PauseItem,
  Priority,
  RetryItem,
  RiskLevel,
} from "./interventionTypes";

type EscalationsProps = {
  items: EscalationItem[];
  onOpenRun: (runId: string) => void;
};

type CommandsProps = {
  items: CommandItem[];
  busyKey: string | null;
  pendingCompensatingKey: string | null;
  compensatingPreflights: Record<string, AgentRunCommandPreflight>;
  onCreateCompensatingAction: (
    item: CommandItem,
    recommendation: AgentCompensatingAction,
  ) => void | Promise<void>;
  onOpenRun: (runId: string) => void;
};

type ApprovalsProps = {
  items: ApprovalItem[];
  busyKey: string | null;
  onDecision: (actionId: string, decision: "approve" | "reject") => void | Promise<void>;
  onOpenRun: (runId: string) => void;
};

type RetriesProps = {
  items: RetryItem[];
  busyKey: string | null;
  onRunControl: (runId: string, action: "start" | "step") => void | Promise<void>;
  onOpenRun: (runId: string) => void;
};

type PausesProps = {
  items: PauseItem[];
  busyKey: string | null;
  onRunControl: (runId: string, action: "pause" | "cancel") => void | Promise<void>;
  onOpenRun: (runId: string) => void;
};

function badgeClassForPriority(priority: Priority): string {
  if (priority === "critical" || priority === "high") {
    return "control-chip control-chip--attention";
  }
  return "control-chip";
}

function describePriority(priority: Priority): string {
  if (priority === "critical") return "Critical";
  if (priority === "high") return "High urgency";
  if (priority === "medium") return "Medium urgency";
  return "Low urgency";
}

function describeRisk(risk: RiskLevel): string {
  if (risk === "high") return "High risk";
  if (risk === "medium") return "Medium risk";
  return "Low risk";
}

function formatHarnessValue(value?: string | null): string {
  return softenOperatorText(String(value || "not set").replaceAll("_", " "));
}

function fallbackOrder(item: HarnessAwareIntervention): string {
  return (
    item.harness?.fallback_order?.map(formatHarnessValue).join(" -> ") ||
    "recovery workflow or operator review"
  );
}

function HarnessPosture({
  item,
  focus,
}: {
  item: InterventionItem;
  focus: "approval" | "retry" | "fallback" | "stop";
}) {
  const harnessName = softenOperatorText(
    item.harness?.name ?? item.run.harness_id ?? "operator supervised",
  );
  const focusEntry =
    focus === "approval"
      ? { label: "Approval", value: formatHarnessValue(item.harness?.approval_strategy) }
      : focus === "retry"
        ? { label: "Retry", value: formatHarnessValue(item.harness?.retry_strategy) }
        : focus === "stop"
          ? {
              label: "Stops",
              value:
                item.harness?.stopping_conditions?.map(formatHarnessValue).join(" · ") ||
                "operator review",
            }
          : { label: "Fallback", value: fallbackOrder(item) };

  return (
    <details className="workspace-disclosure">
      <summary>Execution details</summary>
      <div className="panel__meta-strip panel__meta-strip--flat">
        <div>
          <strong>Run ID</strong> · {item.run.id}
        </div>
        {item.kind === "approval" && <div><strong>Action ID</strong> · {item.action.id}</div>}
        <div>
          <strong>Execution posture</strong>: {harnessName}
        </div>
        <div>
          <strong>{focusEntry.label}</strong>: {focusEntry.value}
        </div>
        <div>
          <strong>Mode</strong>: {formatHarnessValue(item.run.run_mode)}
        </div>
        <div>
          <strong>Safety rules</strong>: {formatHarnessValue(item.run.policy_profile_id)}
        </div>
      </div>
    </details>
  );
}

function ReviewItem({ item, title, children }: {
  item: InterventionItem;
  title: string;
  children: ReactNode;
}) {
  const id = interventionTarget(item);
  const { priority, risk, run } = item;
  return (
    <article id={id} tabIndex={-1} className="intervention-item" aria-labelledby={`title-${id}`}>
      <h4 className="list__title" id={`title-${id}`}>{title}</h4>
      <div className="intervention-meta">
        <span className={badgeClassForPriority(priority)}>{describePriority(priority)}</span>
        <span className="control-chip">{describeRisk(risk)}</span>
        <span>{run.status ?? "unknown"}</span> ·{" "}
        <span>{formatOperatorIdentifier(run.state)}</span>
      </div>
      {children}
    </article>
  );
}

function ApprovalOutcomeSummary() {
  return (
    <div className="panel__notice panel__notice--info">
      <div>
        <strong>Approve</strong> to allow this action. Execution is a separate step.
      </div>
      <div>
        <strong>Reject</strong> to decline this proposal. The run will need a different next action.
      </div>
    </div>
  );
}

function ResumeOutcomeSummary({ item }: { item: RetryItem }) {
  const primaryLabel = item.control === "start" ? "Resume" : "Step";
  const primaryText =
    item.control === "start"
      ? "the run continues with the approved work."
      : "the run moves forward by one supervised step.";
  return (
    <div className="panel__notice panel__notice--info">
      <div>
        <strong>{primaryLabel}:</strong> {primaryText}
      </div>
      <div>
        <strong>Inspect:</strong> review the run before moving it forward.
      </div>
    </div>
  );
}

function PauseOutcomeSummary() {
  return (
    <div className="panel__notice panel__notice--info">
      <div>
        <strong>Pause</strong> to hold the next step. You can resume later.
      </div>
      <div>
        <strong>Cancel</strong> to end the run. Work already in progress may continue in either case.
      </div>
    </div>
  );
}

export function EscalationsSection({ items, onOpenRun }: EscalationsProps) {
  return (
    <div className="intervention-list">
      {items.map((item) => (
        <ReviewItem key={interventionTarget(item)} item={item} title={item.title}>
          <div className="panel__muted">{softenOperatorText(item.summary)}</div>
          <HarnessPosture item={item} focus="fallback" />
          {item.latestEvent?.timestamp ? (
            <div className="list__meta">
              Latest signal: {formatEventTime(item.latestEvent.timestamp)}
            </div>
          ) : null}
          <div className="detail__actions">
            <button
              type="button"
              className="button button--ghost button--sm"
              onClick={() => onOpenRun(item.run.id)}
            >
              Open run
            </button>
          </div>
        </ReviewItem>
      ))}
    </div>
  );
}

export function CommandWorkSection({
  items,
  busyKey,
  pendingCompensatingKey,
  compensatingPreflights,
  onCreateCompensatingAction,
  onOpenRun,
}: CommandsProps) {
  return (
    <div className="intervention-list">
      {items.map((item) => {
        const compensating = item.compensatingActions?.[0] ?? null;
        const compensatingKey = compensatingProposalKey(item.event.id, compensating);
        const preflight = compensatingKey ? compensatingPreflights[compensatingKey] : null;
        const needsConfirm =
          compensatingKey && pendingCompensatingKey === compensatingKey;
        return (
          <ReviewItem key={interventionTarget(item)} item={item} title={item.title}>
            <div className="panel__muted">{softenOperatorText(item.summary)}</div>
            <HarnessPosture item={item} focus="fallback" />
            {item.rollbackGuidance ? (
              <div className="list__meta">
                Recovery path: {softenOperatorText(item.rollbackGuidance)}
              </div>
            ) : null}
            {item.operatorCommandRecord ? (
              <div className="panel__meta-strip panel__meta-strip--flat">
                <div>
                  <strong>Proposal</strong>: {item.operatorCommandRecord.proposal.proposal_id}
                </div>
                <div>
                  <strong>Proposal digest</strong>:{" "}
                  {item.operatorCommandRecord.proposal.proposal_digest}
                </div>
                <div>
                  <strong>Receipt</strong>:{" "}
                  {item.operatorCommandRecord.receipt?.receipt_id ?? "awaiting confirmation"}
                </div>
                <div>
                  <strong>Acknowledgement</strong>:{" "}
                  {item.operatorCommandRecord.receipt
                    ? formatOperatorIdentifier(
                        item.operatorCommandRecord.receipt.acknowledgement,
                      )
                    : "not issued"}
                </div>
              </div>
            ) : null}
            <CompensatingProposalControl
              recommendation={compensating}
              event={item.event}
              risk={item.risk}
              preflight={preflight}
              needsConfirmation={Boolean(needsConfirm)}
              busy={Boolean(compensatingKey && busyKey === compensatingKey)}
              onCreate={() => {
                if (compensating) {
                  void onCreateCompensatingAction(item, compensating);
                }
              }}
              onInspectRun={() => onOpenRun(item.run.id)}
            />
          </ReviewItem>
        );
      })}
    </div>
  );
}

export function ApprovalsSection({ items, busyKey, onDecision, onOpenRun }: ApprovalsProps) {
  return (
    <div className="intervention-list">
      {items.map((item) => {
        const approveKey = `decision:${item.action.id}:approve`;
        const rejectKey = `decision:${item.action.id}:reject`;
        return (
          <ReviewItem key={interventionTarget(item)} item={item} title={`${formatRunLabel(item.run)} · ${approvalTitle(item)}`}>
            {item.action.rationale && <div className="panel__muted">{item.action.rationale}</div>}
            <div className="list__meta">{item.reason}</div>
            <HarnessPosture item={item} focus="approval" />
            <ApprovalOutcomeSummary />
            <div className="detail__actions">
              <button
                type="button"
                className="button button--primary button--sm"
                onClick={() => void onDecision(item.action.id, "approve")}
                disabled={busyKey === approveKey || busyKey === rejectKey}
              >
                {busyKey === approveKey ? "Approving..." : "Approve"}
              </button>
              <button
                type="button"
                className="button button--ghost button--sm"
                onClick={() => void onDecision(item.action.id, "reject")}
                disabled={busyKey === approveKey || busyKey === rejectKey}
              >
                {busyKey === rejectKey ? "Rejecting..." : "Reject"}
              </button>
              <button
                type="button"
                className="button button--ghost button--sm"
                onClick={() => onOpenRun(item.run.id)}
              >
                Inspect run
              </button>
            </div>
          </ReviewItem>
        );
      })}
    </div>
  );
}

export function RetriesSection({ items, busyKey, onRunControl, onOpenRun }: RetriesProps) {
  return (
    <div className="intervention-list">
      {items.map((item) => {
        const controlKey = `control:${item.run.id}:${item.control}`;
        return (
          <ReviewItem key={interventionTarget(item)} item={item} title={item.title}>
            <div className="panel__muted">{softenOperatorText(item.summary)}</div>
            <HarnessPosture item={item} focus="retry" />
            <ResumeOutcomeSummary item={item} />
            <div className="detail__actions">
              <button
                type="button"
                className="button button--primary button--sm"
                onClick={() => void onRunControl(item.run.id, item.control)}
                disabled={busyKey === controlKey}
              >
                {busyKey === controlKey
                  ? item.control === "start"
                    ? "Resuming..."
                    : "Stepping..."
                  : item.control === "start"
                    ? "Resume run"
                    : "Step run"}
              </button>
              <button
                type="button"
                className="button button--ghost button--sm"
                onClick={() => onOpenRun(item.run.id)}
              >
                Inspect run
              </button>
            </div>
          </ReviewItem>
        );
      })}
    </div>
  );
}

export function PausesSection({ items, busyKey, onRunControl, onOpenRun }: PausesProps) {
  return (
    <div className="intervention-list">
      {items.map((item) => {
        const pauseKey = `control:${item.run.id}:pause`;
        const cancelKey = `control:${item.run.id}:cancel`;
        return (
          <ReviewItem key={interventionTarget(item)} item={item} title={`${formatRunLabel(item.run)} is executing`}>
            <div className="panel__muted">{softenOperatorText(item.summary)}</div>
            <HarnessPosture item={item} focus="stop" />
            <PauseOutcomeSummary />
            <div className="detail__actions">
              <button
                type="button"
                className="button button--ghost button--sm"
                onClick={() => void onRunControl(item.run.id, "pause")}
                disabled={busyKey === pauseKey || busyKey === cancelKey}
              >
                {busyKey === pauseKey ? "Pausing..." : "Pause run"}
              </button>
              <button
                type="button"
                className="button button--ghost button--sm intervention-cancel"
                onClick={() => void onRunControl(item.run.id, "cancel")}
                disabled={busyKey === pauseKey || busyKey === cancelKey}
              >
                {busyKey === cancelKey ? "Canceling..." : "Cancel run"}
              </button>
              <button
                type="button"
                className="button button--ghost button--sm"
                onClick={() => onOpenRun(item.run.id)}
              >
                Inspect run
              </button>
            </div>
          </ReviewItem>
        );
      })}
    </div>
  );
}
