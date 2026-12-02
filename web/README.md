# Agentic Commerce Web

```bash
cd web
cp .env.local.example .env.local
pnpm install --frozen-lockfile
pnpm dev
```

Home (`/`) is the conversation workspace. Runs (`/runs`) and Interventions
(`/interventions`) expose execution supervision and human decisions; Lab
(`/lab`) retains the advanced discovery workflow. See
[the operator guide](../docs/operator-experience.md) for supported behavior and
[the repository setup](../README.md#quick-start) for backend prerequisites.

Configure `.env.local` before using the workspace:

- `NEXT_PUBLIC_API_URL`: browser-facing FastAPI base URL (default
  `http://localhost:8000`). `OPERATOR_API_URL` supplies the server-side gateway
  base URL when it differs.
- `NEXT_PUBLIC_CLIENT_ID`: an existing tenant identifier. The signed-in human
  needs current membership in that tenant.
- `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and `CLERK_SECRET_KEY`: Clerk settings for
  signed-in operation.
- `OPERATOR_BFF_SIGNING_SECRET` and `OPERATOR_COMMAND_BFF_SIGNING_SECRET`:
  distinct server-only secrets, each matching its backend counterpart. The
  first authenticates workspace reads/proposals; the second authenticates
  explicit command confirmations. Never give these a `NEXT_PUBLIC_` prefix.
- `NEXT_PUBLIC_ADMIN_MODE=true`: optionally show manual scope pickers; this
  does not grant backend administrator authority.

Run the same frontend verification as CI:

```bash
pnpm verify
```

This includes lint, types, Vitest, UI language, complexity, and a production
build. Use `pnpm test` for the focused unit/component suite. `pnpm test:e2e`
separately checks route rendering with mock authentication; it does not exercise
the complete objective/approval journey. Real Clerk, live providers and human
usability require separate acceptance. Keep pilot-specific mock identity
overrides out of the normal test environment.
