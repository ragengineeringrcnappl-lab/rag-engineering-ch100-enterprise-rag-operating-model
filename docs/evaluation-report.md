# Evaluation report: Chapter 100 governed platform

All numbers below were measured on the running stack (docker compose, local embedding model
`local-hash-1536`) on 26 December 2026. Data is synthetic. Sets are small, so each number is a
count out of a handful of questions, not a statistical estimate.

## 1. Quality, per domain (evaluation runs in `data.evaluation_runs`)

Each run sends the domain's evaluation set through the real query graph as the domain's bot. Cross-domain
probes come from the other two bots.

| Domain | Answerable hits | Refusals correct | Groundedness | p95 latency | Avg cost per query | Cross-domain denied | Leaks |
| --- | --- | --- | --- | --- | --- | --- | --- |
| store_ops | 6 / 6 | 2 / 2 | 1.00 | 8.7 ms | $0.00005 | 2 / 2 | 0 |
| supply_chain | 6 / 6 | 2 / 2 | 1.00 | 5.3 ms | $0.00004 | 2 / 2 | 0 |
| hr | 6 / 6 | 2 / 2 | 1.00 | 4.2 ms | $0.00003 | 2 / 2 | 0 |

The table has two runs per domain: the first from bootstrap and the second from the live test suite. The numbers
were the same in both runs.

Per-domain sets are small (6 answerable, 2 unanswerable, and restricted probes), so 6/6 means the
domain's chosen questions were found, not that the assistant is accurate across all questions.

## 2. Release gates (bootstrap run)

| Domain | Result | Notes |
| --- | --- | --- |
| store_ops | 7 of 7 passed, released to production | Approvals: domain owner, platform owner, evaluation lead, security lead, FinOps |
| supply_chain | 7 of 7 passed, released to production | Same approvals |
| hr | 7 of 7 passed, released to production | Same approvals |
| loyalty_pilot | Not released; pilot | Onboarded with one source; used for the retirement drill |

## 3. Service levels (SLO report, synthetic traffic, snapshot after the live tests)

| Domain | Tier | Queries | SLOs attained | p95 latency (target) | Groundedness | Source freshness (target) |
| --- | --- | --- | --- | --- | --- | --- |
| store_ops | critical_production | 22 | 5 of 5 | 20.9 ms (800 ms) | 1.00 | 100% (95%) |
| hr | critical_production | 41 | 5 of 5 | 8.8 ms (800 ms) | 1.00 | 100% (95%) |
| supply_chain | standard_production | 20 | 4 of 5 | 5.7 ms (1500 ms) | 1.00 | 75% (90%), one stale source |
| loyalty_pilot | standard_production | 1 | 4 of 5 | 5.4 ms (1500 ms) | no answers yet | 100% (90%) |

The supply_chain freshness miss is a real finding from the synthetic fixtures: one source is older than its refresh
SLO, and the report shows it by name in `stale_sources`. The loyalty pilot has too little traffic to attain its
groundedness SLO. Query counts grow with every test run, so these numbers are a snapshot, not a steady state.
Availability is 100% on this synthetic traffic; this is not a production availability claim.

## 4. Cost allocation

The shared platform pool is $2,050.00 (fixture input). It is allocated by query share, in whole cents.

| Domain | Cost centre | Allocated | Budget | Budget used |
| --- | --- | --- | --- | --- |
| hr | CC-HR-310 | $998.73 | $900.00 | 111.0% (over budget) |
| supply_chain | CC-SC-220 | $525.64 | $600.00 | 87.6% |
| store_ops | CC-STORE-100 | $499.35 | $1,200.00 | 41.6% |
| loyalty_pilot | CC-LOY-410 | $26.28 | $150.00 | 17.5% |

The HR figure is over budget because the shared pool is divided across the few queries in the synthetic run.
This is an allocation result, not an invoice. It shows the report working; it is not a cost forecast.

## 5. Retirement drill (loyalty_pilot)

The live test requests, approves, executes and verifies retirement. The stored evidence records the export path,
the SHA-256 of the export and the verified zero counts. The live test downloads the export and checks its hash.
The drill is one-shot per volume: a second run finds the domain already retired and checks the existing evidence.

## 6. What these numbers do not show

- Quality on realistic corpora or with a semantic model. The offline model is lexical and the Azure model was
  not run.
- Onboarding lead time in business terms. Bootstrap takes seconds.
- A failure rate for releases over time. There is one release per domain.
- Anything about Azure cost or latency.
