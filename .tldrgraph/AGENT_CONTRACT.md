# TLDRGraph Agent Contract (`architecture.yaml`)

TLDRGraph separates **fast deterministic code indexing** from **human-readable architectural storytelling**.

## `.tldrgraph/architecture.yaml` Schema

```yaml
schema_version: 2
subsystems:
  - id: server
    name: Backend API & Runtime
    description: Hono HTTP gateway, auth, LLM proxy, and K8s controller
    paths: [krut-ai/apps/server, krut-ai/packages/shared]

layers:
  - id: entry
    name: UI & Client Entry
    order: 1
    description: React pages, CLI commands, and browser extension views
  - id: api
    name: API Routes & Gateways
    order: 2
    description: HTTP routers, middleware, and messaging webhooks
  - id: service
    name: Core Domain & Orchestration
    order: 3
    description: Runtime reconciliation, sync workers, and domain services
  - id: data
    name: Data, Memory & State
    order: 4
    description: Postgres Drizzle schema, Hindsight memory banks, and SQLite stores
  - id: infra
    name: Infra, Sandbox & Shared
    order: 5
    description: Containers, egress firewall, Helm charts, and shared schemas

modules:
  krut-ai/apps/server/src/app.ts: "Mounts /api/me, /api/admin, CSP, CSRF origin checks, and cookie guards."
  krut-ai/apps/server/src/routes/llm.ts: "OpenAI-compatible LLM gateway enforcing allowlists, group budgets, and token usage metering."

flows:
  - id: llm_gateway_request
    title: Metered LLM Completion Flow
    subsystem_id: server
    category: AI Runtime
    summary: How a user assistant pod calls an LLM through Krut without ever holding provider API keys.
    steps:
      - id: s1
        title: Validate Runtime Key
        file: krut-ai/apps/server/src/routes/llm.ts
        symbol: llmRoutes
        summary: Verifies Bearer krut_ key hash against active user runtime in Postgres.
      - id: s2
        title: Check Group Budget & Catalog
        file: krut-ai/apps/server/src/lib/budget.ts
        symbol: budgetFor
        summary: Checks monthly USD spend against group quota and resolves allowed model fallback chain.
      - id: s3
        title: Stream & Meter Usage
        file: krut-ai/apps/server/src/routes/llm.ts
        symbol: tapUsage
        summary: Streams SSE chunks back to Hermes while recording prompt/completion tokens and cost in llmUsage.
    edges:
      - from: s1
        to: s2
        label: active user
      - from: s2
        to: s3
        label: within budget
```

## Rules for High-Clarity Graphs
1. **Read real code first**: Every `file` in `flows` and `modules` must exist in the repository.
2. **One flow = one clear story**: Keep each flow between **3 and 8 steps**. Split distinct features into separate flows instead of merging everything into one giant diagram.
3. **Incremental updates**: Run `tldrgraph status` to see `added_files`, `modified_files`, and `removed_files` since the last build, and update only affected modules/flows.
