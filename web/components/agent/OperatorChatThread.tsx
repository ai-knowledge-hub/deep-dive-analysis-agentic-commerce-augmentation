import React, { useEffect, useRef } from "react";
import { ScoutMark } from "../workspace-ui/WorkspaceIcons";
import type { ChatMessage } from "./operatorChatTypes";

type Props = {
  messages: ChatMessage[];
  workspace?: boolean;
  status?: string | null;
};

function PendingReply({ phase }: { phase: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.scrollIntoView?.({ block: "nearest" });
  }, []);
  return <div className="workspace-pending" ref={ref} role="status" aria-atomic="true">
    <ScoutMark small pending />
    {phase === "building_verified_snapshot" ? "Checking saved evidence…" : "Preparing a reply…"}
  </div>;
}

export function OperatorChatThread({ messages, workspace = false, status }: Props) {
  return (
    <div className="operator-chat__thread">
      {messages.length === 0 ? (
        <div className="panel__muted">
          Ask a free-form question or use a prompt. Answers are grounded in the selected run’s
          server-verified run context.
        </div>
      ) : (
        messages.map((message) => (
          <div
            key={message.id}
            className={`operator-chat__message operator-chat__message--${message.role}`}
          >
            <div className="operator-chat__role">
              {message.role === "assistant" ? (workspace ? "Scout" : "Execution agent") : (workspace ? "You" : "Operator")}
            </div>
            {workspace && status && message === messages.at(-1) && message.role === "assistant" && !message.content
              ? <PendingReply phase={status} />
              : <div>{message.content}</div>}
          </div>
        ))
      )}
    </div>
  );
}
