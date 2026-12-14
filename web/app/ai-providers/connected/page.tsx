"use client";
import React, { useEffect } from "react";
import { providerConnectionReason } from "@/lib/providerConnectionErrors";

export default function ConnectedProvider() {
  useEffect(() => {
    if (window.opener) {
      const query = new URLSearchParams(window.location.search);
      window.opener.postMessage({ type: "openrouter-session-result", failed: query.has("failed"), reason: providerConnectionReason(query.get("reason")) }, window.location.origin);
      window.close();
    }
  }, []);
  return <main className="workspace-main"><h1>OpenRouter connection</h1><p>Return to the commerce workspace to check your connection.</p><a href="/">Return to workspace</a></main>;
}
