# 04 — Nexus-specific considerations

This doc is why the general harness pattern above has the particular
shape it does in the Nexus context.

## Multi-tenancy first, not multi-tenancy later

Every table has `tenant_id` in the PK. Every tool call carries
`tenant_id` in the `ToolContext`. Every prompt interpolates
tenant-specific data only via tools. **None of this is retrofittable.**
Adding tenancy to a single-tenant system is a rewrite; adding more
tenants to a tenant-aware system is a config change.

Three pieces of tenancy to enforce:

1. **Data-at-rest**: memory rows, audit rows, business tables all carry
   `tenant_id` and are queried with tenant filters. In Postgres this is
   RLS; in the demo it's explicit SQL filters.

2. **Data-in-flight**: `PermissionGuard.check` blocks cross-tenant tool
   calls before the handler ever runs. The model cannot synthesize a
   cross-tenant call even if it tried.

3. **Data-in-prompt**: the memory reader only pulls the current
   tenant's rows. An RM at EAM A never sees even a trace of EAM B.

## Compliance as a first-class data domain

Four data domains in Nexus:

1. Client data (KYC, AUM, holdings)
2. Product data (shelf, terms, fees)
3. Market data (prices, news)
4. **Compliance data** (suitability rules, restricted lists, jurisdictional constraints)

The fourth is easily forgotten when you're focused on tools 1-3. In
this codebase it shows up as:

- `kyc_status` on client profiles (gate recommendations)
- `risk_level` on products (gate against client risk_profile)
- A `suitability_check` tool you would add before any `draft_report_section` tool

In production you add a Skill Store where compliance rules are hot-loaded
and the harness's system-prompt composer pulls in the current active
rules for the current jurisdiction (HK vs SG vs CN have different rules).

## Memory as a company asset

The reason we insist on owning the memory pipeline rather than
off-loading to Anthropic's `memory_20250818` tool is strategic, not
technical:

- EAM client knowledge is what creates **switching cost**. If an RM
  leaves Bluepeak, their insights should stay at Bluepeak, captured by
  the Nexus memory system.
- Exportable formats matter. If an EAM wants to leave Nexus, we should
  be legally able to export their memory. But the memory should be
  valuable enough that they don't want to.
- Training data. Over years, anonymized memory patterns become an
  invaluable dataset for improving extraction, recommending products,
  and benchmarking RMs.

None of this works if memory lives in Anthropic's closed backend.

## Reports are the first killer use case

The 520 demo targets RM client-report generation. That use case exercises:

- Tool dispatch across 5+ tools
- Memory (client preferences from prior calls)
- Business data (portfolio, products, market)
- Write-path (draft_report_section)
- Compliance (suitability gates)

It's the smallest use case that touches every surface of the harness.
Getting it to work end-to-end means the rest of the use cases become
config-level work.

## The RM/AI boundary

The agent prompt (`prompts/system.py`) deliberately says: "You can
propose trades; a human RM signs off." This is not a limitation; it's
the product.

AI in wealth management has two dangerous failure modes:

1. **Overreach** — the AI replaces the RM's judgment. This breaks in
   production the first time a recommendation sours.
2. **Fabrication** — the AI recommends something it can't justify from
   the data (hallucinated product terms, invented yields).

The harness defends against (1) with prompt policy. It defends against
(2) by making the model work *exclusively* through tools — every fact
in the output should be traceable to a tool result earlier in the
transcript. In practice we enforce this with an eval pass, not a
runtime check, but the architecture supports it.

## Nexus is not single-channel

Today the demo is a simple request/response. In production the same
harness runs behind:

- Nexus PC web chat UI
- Nexus App (future)
- Scheduled reports (cron → harness.handle with a synthetic user_message)
- Event triggers ("client portfolio drifted 3% → draft a rebalance note")

All of these reduce to "call `harness.handle` with a `ConversationRequest`".
The channel / trigger layer is just glue that shapes the request. We
resisted encoding channel awareness into the harness itself — it stays
a pure conversation engine.
