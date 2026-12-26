# ADR-001: One governed platform for several domain products, instead of ad hoc per-domain deployments

Status: accepted for this chapter build. Synthetic data only.

## Context

A retail group wants three knowledge assistants (store operations, supply chain, HR) and a loyalty pilot. Each
product has different owners, sources, classifications, budgets and risk. Two obvious approaches exist:

- **Baseline (ad hoc):** each domain team builds its own index, its own evaluation, its own deployment and its own
  access rules, and ships when it is ready. Governance is a document review at the end.
- **Governed platform (chosen):** the platform team runs shared identity, policy, ingestion and evaluation
  services. Each domain owns its corpus, sources, evaluation set and cost centre. Every release, source,
  lifecycle change and retirement passes named gates and approvals recorded by the platform.

The PRD asks for the two to be compared on onboarding lead time, source accountability coverage, policy
compliance, release failure rate, SLO attainment, quality and total cost of ownership.

## Decision

Build the governed platform, with these specific choices:

1. **One shared PostgreSQL + pgvector store, one HNSW index, mandatory `domain_id` filter.** A new domain needs
   rows, not index DDL. The filter is the tenant boundary and is tested with cross-domain probes at each release.
2. **Signed policy decisions.** The control plane decides access per subject, domain and classification and
   signs the decision (HMAC-SHA256, key id). The data plane enforces the envelope: subject binding, domain binding,
   allow flag and embedding model equality. A failed check ends the LangGraph run in the audit step.
3. **Seven release gates and RACI approvals.** Source quality, access control, evaluation and drift, security,
   SLO, cost and operational readiness. Required approvers come from the RACI; the submitter cannot approve.
4. **Service tiers from risk and cohort.** High risk or a cohort of 5,000 or more gets `critical_production`.
5. **Retirement with evidence.** Export, write the export file, revoke grants, purge, verify counts, record the
   export hash. The order was fixed after a test showed that purging before export lost the data.
6. **Offline-first embeddings.** Local runs use a lexical hashing model at 1536 dimensions, with a lexical gate
   to keep weak matches out. Azure text-embedding-3-large at 1536 dimensions is behind a feature flag and is not
   exercised in this build.

## Consequences

Good:
- A cross-domain request is refused before any index is searched, and the denial is in the audit trail.
- Releases are reproducible: each one records the corpus version, index version, evaluation run and approvals.
- Cost is allocated to cost centres in whole cents, and the allocations reconcile to the shared pool.

Costs and trade-offs:
- One shared index and a single control plane are single points of failure. The data plane fails closed (503)
  when the control plane is unreachable, which protects data but reduces availability.
- The gates add process time. The bootstrap run takes seconds here, which is not a real onboarding lead time,
  because real approvals take days.
- Lexical retrieval with the offline model is weaker than semantic retrieval. The lexical gate trades recall for
  precision on a small corpus, and will need to be re-measured with the Azure model.
- The RACI and the FinOps approval are proposals from the PRD and this build. An organisation must confirm them.

## Baseline comparison

The ad hoc baseline was **not built or measured** in this chapter. The comparison is qualitative:

| Measure | Ad hoc per-domain | Governed platform (this build) |
| --- | --- | --- |
| Source accountability | Owner usually implicit | Named owner required, 100% coverage on the synthetic data |
| Policy compliance | Per-team rules, not tested together | Cross-domain probes at every release, 0 leaks |
| Release control | Team judgement | Seven gates plus RACI approvals, recorded |
| Retirement | Often incomplete | Export, revoke, purge, verify, evidence hash |
| Onboarding lead time | Weeks, not measured here | Seconds in bootstrap; not a real lead time |
| Total cost | Duplicated indexes and infrastructure | One shared pool, allocated to cost centres |

Numbers for the governed platform are in `docs/evaluation-report.md`.
