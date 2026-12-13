import "./appearance.css";
import "./globals.css";
import "./workspace-pages.css";
import { WorkspaceDrafts } from "../components/workspace/WorkspaceDrafts";
import type { ReactNode } from "react";
import { ClerkProvider } from "@clerk/nextjs";
import { TenantProvider } from "../components/tenant/TenantProvider";
import { isMockAuthEnabled } from "../lib/auth-mode";
import { AIProvidersProvider } from "../components/providers/AIProvidersProvider";

export default function RootLayout({ children }: { children: ReactNode }) {
  const document = (
    <html lang="en" suppressHydrationWarning>
      <head>
        <title>Intentionality Commerce</title>
        <meta name="description" content="Intentionality optimization for AI commerce discovery" />
        {/* Apply the saved theme before the first paint, including on direct links. */}
        <script dangerouslySetInnerHTML={{ __html:
          'try{if(localStorage.getItem("workspace-appearance")==="dark")document.documentElement.dataset.appearance="dark"}catch{}'
        }} />
      </head>
      <body>
        <TenantProvider><AIProvidersProvider><WorkspaceDrafts>{children}</WorkspaceDrafts></AIProvidersProvider></TenantProvider>
      </body>
    </html>
  );
  if (isMockAuthEnabled()) return document;
  return (
    <ClerkProvider
      appearance={{
        variables: {
          colorPrimary: "var(--accent)",
          colorBackground: "var(--bg-secondary)",
          colorText: "var(--text-primary)",
          colorTextSecondary: "var(--text-muted)",
          colorInputBackground: "var(--bg-tertiary)",
          colorInputText: "var(--text-primary)",
          colorDanger: "var(--danger)",
          borderRadius: "4px",
          fontFamily: "var(--font-sans)",
        },
        elements: {
          card: "clerk-card",
          headerTitle: "clerk-title",
          headerSubtitle: "clerk-subtitle",
          formButtonPrimary: "clerk-button-primary",
          formFieldInput: "clerk-input",
          formFieldLabel: "clerk-label",
          socialButtonsBlockButton: "clerk-social",
          dividerText: "clerk-divider-text",
          userButtonPopoverCard: "clerk-popover",
          userButtonPopoverMain: "clerk-popover-main",
          userButtonPopoverFooter: "clerk-popover-footer",
          userButtonPopoverActionButton: "clerk-action",
          userButtonPopoverActionButtonText: "clerk-action-text",
          userButtonPopoverActionButtonIcon: "clerk-action-icon",
        },
      }}
    >
      {document}
    </ClerkProvider>
  );
}
