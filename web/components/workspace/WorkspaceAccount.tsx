"use client";
import Link from "next/link";
import React, { useState } from "react";
import { SignedIn, SignedOut, SignInButton, SignUpButton, UserButton } from "@clerk/nextjs";
import { isMockAuthEnabled } from "../../lib/auth";
import { useTenant } from "../tenant/TenantProvider";
import { AIProvidersDialog } from "../providers/AIProvidersDialog";

export function WorkspaceAccount({ dark = false }: { dark?: boolean }) {
  const tenant = useTenant();
  const [providersOpen, setProvidersOpen] = useState(false);
  const client = tenant.clients.find((item) => item.id === tenant.clientId);
  const brands = client?.brands ?? [];
  const brand = brands.find((item) => item.id === tenant.brandId);
  // Clerk portals do not inherit the workspace's CSS custom properties.
  const appearance = {
    variables: {
      colorBackground: dark ? "#111111" : "#ffffff",
      colorText: dark ? "#f4f3ed" : "#111111",
      colorTextSecondary: dark ? "#b5b4b0" : "#62625f",
      colorNeutral: dark ? "#f4f3ed" : "#111111",
      colorInputBackground: dark ? "#000000" : "#ffffff",
      colorInputText: dark ? "#f4f3ed" : "#111111",
    },
    elements: { userButtonPopoverCard: `workspace-account-popover workspace-account-popover--${dark ? "dark" : "light"}` },
  };
  return <div className="workspace-account">
    <small>{tenant.clientName || tenant.clientId || "Select a tenant"}</small>
    {tenant.isAdminMode && <Link href="/admin">Admin</Link>}
    {tenant.isAdminMode && <details><summary>Workspace scope</summary>
      <label>Client<select value={tenant.clientId} onChange={(e) => tenant.setClientId(e.target.value)}>
        {tenant.clients.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
      <label>Brand<select value={tenant.brandId ?? ""} onChange={(e) => tenant.setBrandId(e.target.value || null)}>
        <option value="">None</option>{brands.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
      <label>Product<select value={tenant.productId ?? ""} disabled={!brand} onChange={(e) => tenant.setProductId(e.target.value || null)}>
        <option value="">None</option>{brand?.products.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
    </details>}
    {providersOpen && <AIProvidersDialog open onClose={() => setProvidersOpen(false)} />}
    {isMockAuthEnabled() ? <><button type="button" onClick={() => setProvidersOpen(true)}>AI providers</button><small>Mock auth active</small></> : <div className="workspace-auth">
      <SignedOut><SignInButton /><SignUpButton /></SignedOut><SignedIn><UserButton appearance={appearance}><UserButton.MenuItems><UserButton.Action label="AI providers" labelIcon={<span aria-hidden="true">◇</span>} onClick={() => setProvidersOpen(true)} /></UserButton.MenuItems></UserButton></SignedIn>
    </div>}
  </div>;
}
