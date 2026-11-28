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
    title: Metered LLM Completion & Failover Workflow
    subsystem_id: server
    category: AI Governance
    summary: Authenticates pod runtime keys, enforces monthly USD group budgets, and streams completions with provider failover.
    steps:
      - id: s1
        kind: trigger
        title: Receive Completion Request
        file: krut-ai/apps/server/src/routes/llm.ts
        symbol: llmRoutes
        summary: Pod sends POST /llm/v1/chat/completions with Bearer krut_ key.
      - id: s2
        kind: decision
        title: Within Monthly Group Quota?
        file: krut-ai/apps/server/src/lib/budget.ts
        symbol: budgetFor
        summary: Checks cached monthly USD spend against group monthlyBudgetUsd cap.
      - id: s3
        kind: guard
        title: Return Budget Limit Notice
        file: krut-ai/apps/server/src/routes/llm.ts
        pattern: if (budget.exceeded)
        summary: Records 402 usage row and returns polite assistant notice so Hermes stops cleanly.
      - id: s4
        kind: outcome
        title: Stream SSE & Meter Cost
        file: krut-ai/apps/server/src/routes/llm.ts
        symbol: tapUsage
        summary: Streams SSE tokens and records prompt/completion cost in llmUsage.
    edges:
      - { from: s1, to: s2, label: "active user", kind: "yes" }
      - { from: s2, to: s3, label: "exceeded", kind: "guard" }
      - { from: s2, to: s4, label: "within quota", kind: "yes" }
    scenarios:
      - { id: happy, title: "Happy Path (Stream & Meter)", kind: "happy", steps: [s1, s2, s4] }
      - { id: over_budget, title: "Over Monthly Budget", kind: "guard", steps: [s1, s2, s3] }
```

## Rules for High-Clarity Graphs
1. **Read real code first**: Every `file` in `flows` and `modules` must exist in the repository; use `symbol` or `pattern` to anchor exact lines.
2. **Model real branches, never fake straight lines**: Include real `decision` splits, `guard` rejections, `parallel` fan-out/merge legs, and `retry` fallbacks while keeping each workflow focused (4–10 nodes).
3. **Incremental updates**: Run `tldrgraph status` to see `added_files`, `modified_files`, and `removed_files` since the last build, and update only affected modules/flows.
