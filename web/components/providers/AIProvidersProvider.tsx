"use client";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { useAppUser } from "../../lib/auth";
import { useTenant } from "../tenant/TenantProvider";
import { Providers, providerRequest, type ProviderSession } from "./AIProvidersContext";
import { providerConnectionError } from "../../lib/providerConnectionErrors";

function forget(session: ProviderSession) {
  if (session.retention === "until_expiry") return;
  if (!session.connection_id || !session.disconnect_token) return;
  const body = JSON.stringify({ operation: "forget", connection_id: session.connection_id, token: session.disconnect_token });
  if (typeof navigator.sendBeacon === "function") navigator.sendBeacon("/api/ai-providers", new Blob([body], { type: "application/json" }));
  else void fetch("/api/ai-providers", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true }).catch(() => undefined);
}

export function AIProvidersProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAppUser(); const { clientId } = useTenant();
  const scope = JSON.stringify([user?.id, clientId]);
  const [session, setSession] = useState<ProviderSession>({ connected: false });
  const [sessionScope, setSessionScope] = useState(scope);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null);
  const [statusUnavailable, setStatusUnavailable] = useState(false);
  const epoch = useRef(0), version = useRef(0), busyRef = useRef(false);
  const current = useRef<ProviderSession>({ connected: false });
  const popup = useRef<Window | null>(null);
  const setCurrent = useCallback((value: ProviderSession) => { current.current = value; setSession(value); }, []);

  const perform = useCallback(async (payload: Record<string, string>, quiet = false) => {
    const generation = epoch.current, request = ++version.current;
    if (!quiet) { busyRef.current = true; setBusy(true); setError(null); }
    try {
      const value = await providerRequest(clientId, payload);
      if (epoch.current === generation && version.current === request) { setCurrent(value); setStatusUnavailable(false); setError(null); }
      return value;
    } catch (reason) {
      if (epoch.current === generation && version.current === request) {
        setError(reason instanceof Error ? reason.message : "Provider connection unavailable");
        // Failure to observe access is not an instruction to revoke it.
        setStatusUnavailable(true);
      }
      return null;
    } finally { if (epoch.current === generation && !quiet) { busyRef.current = false; setBusy(false); } }
  }, [clientId, setCurrent]);

  useEffect(() => {
    if (window.location.pathname.startsWith("/ai-providers/connected")) return;
    epoch.current += 1; setSessionScope(scope); setCurrent({ connected: false }); setError(null); setStatusUnavailable(false); busyRef.current = false; setBusy(false);
    if (user?.id && clientId) void perform({ operation: "state" }, true);
    const pagehide = () => forget(current.current);
    window.addEventListener("pagehide", pagehide);
    return () => { epoch.current += 1; forget(current.current); popup.current?.close(); window.removeEventListener("pagehide", pagehide); };
  }, [scope, user?.id, clientId, perform, setCurrent]);

  useEffect(() => {
    if (!user?.id || !clientId || window.location.pathname.startsWith("/ai-providers/connected")) return;
    const refresh = () => {
      if (!busyRef.current && document.visibilityState === "visible") void perform({ operation: current.current.retention === "until_expiry" || !current.current.connected ? "state" : "heartbeat" }, true);
    };
    const timer = window.setInterval(refresh, 30000);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("pageshow", refresh);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", refresh); window.removeEventListener("pageshow", refresh); };
  }, [user?.id, clientId, perform]);

  useEffect(() => {
    function received(event: MessageEvent) {
      if (event.origin !== window.location.origin || event.source !== popup.current || event.data?.type !== "openrouter-session-result") return;
      popup.current = null; busyRef.current = false; setBusy(false);
      if (event.data.failed) setError(providerConnectionError(event.data.reason));
      else void perform({ operation: "state" });
    }
    window.addEventListener("message", received);
    return () => window.removeEventListener("message", received);
  }, [perform]);

  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => {
      if (popup.current?.closed) { popup.current = null; busyRef.current = false; setBusy(false); void perform({ operation: "state" }); }
    }, 500);
    return () => window.clearInterval(timer);
  }, [busy, perform]);

  async function connect(ceiling: string) {
    if (busyRef.current || !user?.id || !clientId) return;
    popup.current = window.open("about:blank", "commerce-openrouter-session", "popup,width=620,height=760");
    if (!popup.current) { setError("Allow the connection window to open, then try again."); return; }
    busyRef.current = true; setBusy(true); setError(null);
    const generation = epoch.current;
    try {
      const result = await providerRequest(clientId, { operation: "begin", ceiling, retention: "until_expiry" });
      if (epoch.current !== generation) return;
      const target = new URL(result.authorization_url);
      if (target.origin !== "https://openrouter.ai" || target.pathname !== "/auth") throw new Error("Invalid provider authorization address");
      popup.current?.location.replace(target.href);
    } catch {
      if (epoch.current === generation) { popup.current?.close(); popup.current = null; busyRef.current = false; setBusy(false); setError("OpenRouter connection could not start. Try again."); }
    }
  }

  return <Providers.Provider value={{ session: sessionScope === scope ? { ...session, connected: session.connected && !statusUnavailable } : { connected: false }, busy, error, statusUnavailable, connect,
    refresh: async () => { if (!busyRef.current) await perform({ operation: "state" }); },
    select: async (model) => { if (!busyRef.current) await perform({ operation: "select", model }); },
    disconnect: async () => { if (!busyRef.current) await perform({ operation: "disconnect" }); } }}>{children}</Providers.Provider>;
}
