# CRM lifecycle analytics results

Executed against the configured MySQL 8.0.46 warehouse using the successful snapshot with business date **2026-11-16**, rule version `routing-v1`, and scoring version `scoring-v1`.

## 1. Leads by lifecycle stage

**Business question:** How many canonical leads are assigned to each lifecycle stage?

**SQL query reference:** Query 1 in [`analytics.sql`](analytics.sql).

**Actual result:**

| Lifecycle stage | Leads | Snapshot total |
|---|---:|---:|
| Active Customer | 16 | 259 |
| Churned / Lost | 8 | 259 |
| Customer Onboarding | 15 | 259 |
| Dormant Lead | 44 | 259 |
| Enterprise Opportunity | 4 | 259 |
| New Lead / MQL | 111 | 259 |
| Renewal Due | 9 | 259 |
| SQL | 45 | 259 |
| Support Escalation | 7 | 259 |
| **TOTAL** | **259** | **259** |

**Interpretation:** All 259 canonical leads have exactly one routing-stage record for the selected snapshot.

**Provisional assumption:** None beyond the routing rules and the explicit snapshot/rule-version filter.

## 2. Workload by team and priority

**Business question:** How many actionable assigned leads are in each team/priority combination, and how many suppressed leads are present?

**SQL query reference:** Query 2 in [`analytics.sql`](analytics.sql).

**Actual result:**

| Team | Priority | Actionable leads | Suppressed leads |
|---|---|---:|---:|
| Service | P0 | 7 | 0 |
| Customer Success (Onboarding) | P1 | 15 | 0 |
| Enterprise Sales | P1 | 4 | 0 |
| Inside Sales | P1 | 45 | 0 |
| Renewals | P1 | 9 | 0 |
| Account Management | P2 | 16 | 0 |
| Win-back | P2 | 8 | 0 |
| Marketing Nurture | P3 | 99 | 12 |
| Reactivation | P3 | 44 | 0 |
| **TOTAL** |  | **247** | **12** |

**Interpretation:** The actionable workload is 247. Marketing Nurture has 99 actionable leads and 12 suppressed records, which are excluded from workload counts.

**Provisional assumption:** The selected routing snapshot has one row per lead; `suppressed = 1` is non-actionable regardless of assigned team.

## 3. Customer lifetime value in the renewal window

**Business question:** What customer lifetime value is associated with customers in the renewal window?

**SQL query reference:** Query 3 in [`analytics.sql`](analytics.sql).

**Actual result:**

| Customers in renewal window | Customer lifetime value |
|---:|---:|
| 12 | $423,000.00 |

**Interpretation:** Twelve distinct customers have at least one contract ending in the window; their combined lifetime order value is $423,000.

**Provisional assumptions:** CLV is a proxy calculated as the sum of every loaded `orders.amount` per lead, not validated ARR or finance-reported lifetime value. The renewal window is inclusive from 2026-11-16 through 90 days later (2027-02-14). A customer with multiple qualifying orders is counted once, while all of that customer's order amounts contribute to CLV.

## 4. Best-performing lead source

**Business question:** Which lead source has the highest share of leads that meet SQL-or-better qualification criteria?

**SQL query reference:** Query 4 in [`analytics.sql`](analytics.sql).

**Actual result:**

| Rank | Source | Total leads | Converted leads | Conversion share |
|---:|---|---:|---:|---:|
| 1 | Referral | 35 | 9 | 25.71% |
| 2 | Trade Show | 35 | 8 | 22.86% |
| 3 | Website | 48 | 10 | 20.83% |
| 4 | Paid Search | 35 | 7 | 20.00% |
| 5 | Webinar | 36 | 6 | 16.67% |
| 6 | Partner | 36 | 5 | 13.89% |
| 7 | Outbound | 34 | 4 | 11.76% |

**Interpretation:** Referral has the highest observed qualification share (25.71%, 9 of 35).

**Provisional assumption:** “SQL-or-better” is measured using the lifecycle design's SQL signals: normalized `leads.lead_status = 'Qualified'`, a current open opportunity, or `lead_score >= 60`. Disqualified leads are excluded. This signal-based definition is used instead of counting only the mutually exclusive routed stage: higher-priority support, renewal, or onboarding rules can take the assigned stage while leaving SQL signals present. The 60-point threshold and qualification definition are provisional.

## 5. High-severity unresolved tickets ranked by customer value

**Business question:** Which customers have high-severity unresolved tickets, ranked by customer lifetime value?

**SQL query reference:** Query 5 in [`analytics.sql`](analytics.sql).

**Actual result:**

| Customer value rank | Ticket ID | Lead ID | Severity | Status | Customer lifetime value |
|---:|---|---|---|---|---:|
| 1 | T00042 | L0118 | High | Open | $120,000.00 |
| 2 | T00053 | L0139 | High | Escalated | $60,000.00 |
| 2 | T00065 | L0175 | High | Open | $60,000.00 |
| 3 | T00079 | L0228 | High | Escalated | $24,000.00 |
| 4 | T00049 | L0133 | High | Escalated | $12,000.00 |
| 5 | T00017 | L0037 | High | Open | $5,000.00 |
| 5 | T00044 | L0123 | High | Open | $5,000.00 |

**Interpretation:** Seven high-severity unresolved customer tickets are present. Customers with equal order-value CLV share a dense rank. CLV is aggregated once by lead before ticket rows are joined, so multiple orders do not multiply customer value.

**Provisional assumption:** `Open`, `Pending`, and `Escalated` ticket statuses are considered unresolved, following the lifecycle design. Customer value is the sum of all `orders.amount` values and remains a proxy for CLV.

## Reconciliation

Query 1 returns 259 routed leads. Query 2 returns 247 actionable leads plus 12 suppressed leads. The nine generated team queues contain those same 247 actionable leads, and `suppressed_leads.csv` contains the 12 suppressed leads: **247 + 12 = 259**. No lead is omitted or counted in more than one actionable queue.
