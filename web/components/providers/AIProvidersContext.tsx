"use client";
import { createContext, useContext } from "react";

export type ProviderModel = { id: string; name: string; prompt_price: string | null; completion_price: string | null };
export type ProviderSession = { connected: boolean; connection_id?: string; disconnect_token?: string; model?: string | null; models?: ProviderModel[]; ceiling?: string; expires_at?: string; retention?: "page_session" | "until_expiry" };
type Context = { session: ProviderSession; busy: boolean; error: string | null; statusUnavailable?: boolean; refresh?: () => Promise<void>; connect: (ceiling: string) => Promise<void>; select: (model: string) => Promise<void>; disconnect: () => Promise<void> };
export const Providers = createContext<Context | null>(null);

export async function providerRequest(clientId: string, payload: Record<string, string>) {
  const response = await fetch("/api/ai-providers", { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ client_id: clientId, ...payload }) });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Provider connection unavailable");
  return result;
}


export function useAIProviders() { return useContext(Providers); }
