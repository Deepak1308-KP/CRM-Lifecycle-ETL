# CRM lifecycle classification and routing design

## Purpose and classification contract

This document defines one reproducible routing outcome per canonical source `lead_id`, using the five supplied extracts and the assignment's as-of date, **2026-11-16**. The output should include `lifecycle_stage`, `assigned_team`, `priority`, `reason`, and supporting source IDs/dates. A lead may meet several conditions; routing precedence below selects one current work item. Preserve all underlying signals in warehouse facts so that routing to one team does not hide other customer context.

The source `lead_id` identifies a CRM record, not necessarily a person. Phase 1 found 10 likely duplicate pairs (same normalized email, first name, last name, and company). Until a business-approved crosswalk exists, retain each source ID and classify it independently; never merge children based only on a guessed match.

## Stage definitions

Priority is relative: P0 is urgent, then P1, P2, and P3. All date tests use the fixed as-of date for reproducibility, not the machine clock. “Current open opportunity” means an opportunity in Qualification, Proposal, or Negotiation. “Open support ticket” for routing means status Open, Pending, or Escalated; Closed tickets do not qualify.

| Stage and team | Business meaning and entry condition | Required data | Exit condition | Priority and example routing reason |
|---|---|---|---|---|
| **Support Escalation — Service** | A customer has at least one High-severity ticket whose status is Open, Pending, or Escalated. A non-customer with the same ticket signal also routes here so urgent support is not hidden. | `tickets.lead_id`, `severity`, `status`; `orders.lead_id` to identify customer context | No qualifying high-severity ticket remains. Reclassify from the remaining signals on the next run. | **P0**. “High-severity ticket T… is [status]; Service response required.” |
| **Renewal Due — Renewals** | Customer has an order contract ending from the as-of date through 90 days after it (inclusive). Evaluate each order; if several qualify, surface the earliest end date. | `orders.lead_id`, `order_id`, `contract_end_date`, `amount` | Renewal is completed/extended, or no contract remains in the 90-day window. Since no renewal outcome field exists, a new order alone does not prove a specific prior contract renewed. | **P1**. “Contract for order O… ends YYYY-MM-DD (N days); contact customer about renewal.” |
| **Customer Onboarding — Customer Success (Onboarding)** | Customer has an order placed within the prior 30 days, inclusive, and has no higher-precedence support or renewal condition. For multiple orders, use the latest order date to assess onboarding recency. | `orders.lead_id`, `order_id`, `order_date`, `amount` | The latest qualifying order is more than 30 days old, unless a higher-precedence route applies. | **P1**. “Recent order O… dated YYYY-MM-DD; onboarding follow-up is due.” |
| **Enterprise Opportunity — Enterprise Sales** | Has a current open opportunity and `company_size` is at least 500 employees (proposed cutoff, pending business confirmation). Route this before general SQL because opportunity ownership and deal motion are more specific. | `opportunities.lead_id`, `opp_id`, `stage`, `amount`, `close_date`; `leads.lead_id`, `company_size` | No current open opportunity, or the company no longer meets the confirmed enterprise threshold. | **P1**. “Open [stage] opportunity P… valued at … for an enterprise-size account.” |
| **SQL — Inside Sales** | Not matched above; lead has a current open opportunity, or normalized `lead_status` is Qualified, or the activity score is at least 60. The status and score conditions are provisional assumptions; use score only from valid, non-future activities after exact duplicate removal. | `leads.lead_status`, `company_size`; `opportunities.stage`; `activities.activity_type`, `activity_date` | Lead is converted/customer, marked Lost/Disqualified, no longer has an open opportunity, and score/status no longer qualify. | **P1**. “Lead meets SQL criteria ([qualified status/open opportunity/score]); Inside Sales follow-up.” |
| **Active Customer — Account Management** | Has an order whose contract end date is on or after the as-of date, with no higher-precedence support, renewal, onboarding, or sales-opportunity condition. The dictionary defines any lead with an order as a customer; this route specifically means a customer with an apparently active contract. | `orders.lead_id`, `order_id`, `contract_end_date`, `amount` | All contracts have ended (or been explicitly cancelled, which is not represented in these extracts), or a higher-precedence route applies. The lead remains a customer by historical order presence. | **P2**. “Active contract on order O… runs through YYYY-MM-DD; Account Management owns the relationship.” |
| **Churned / Lost — Win-back** | No active contract; normalized lead status is Lost, or the latest relevant opportunity is Closed Lost. If an active order exists, customer status takes precedence over the lead's stale Lost label. | `leads.lead_status`; `opportunities.stage`, `close_date`; `orders.contract_end_date` | A new qualifying order makes the record a customer; a new open opportunity or status change may move it to a higher-priority sales route. | **P2**. “Lead/account is marked Lost (or latest opportunity P… closed lost); consider win-back.” |
| **Dormant Lead — Reactivation** | Not a customer, has no open opportunity, and has no valid activity in the preceding 90 days inclusive of the as-of date. Must not be Lost or Disqualified. | `orders.lead_id`; `opportunities.stage`; `activities.lead_id`, `activity_date`; `leads.lead_status` | A new valid activity, open opportunity, customer order, or terminal Lost/Disqualified status changes the route. | **P3**. “No qualifying activity since YYYY-MM-DD; Reactivation review recommended.” |
| **New Lead / MQL — Marketing Nurture** | Catch-all for remaining non-customer leads: new/unworked leads and leads with engagement below the SQL threshold. This includes records without activity as long as they do not meet Dormant criteria. | `leads.lead_status`, `created_date`; `activities.activity_type`, `activity_date`; absence of qualifying order/opportunity | Meets SQL criteria, becomes a customer, becomes Lost/Disqualified, or becomes Dormant. | **P3**. “No higher-priority sales or customer condition; nurture based on [status/engagement].” |

“Disqualified” has no dedicated required team. To satisfy the assignment's requirement that every clean lead receive one team, assign it the Marketing Nurture team with `suppressed=true` and a `Disqualified / Suppressed` disposition. Exclude it from actionable nurture queue output by default. Confirm whether Furnishka instead wants a separate suppression queue or a different owner.

## Routing precedence

Evaluate the following in order and stop at the first match:

1. **High-severity open support ticket → Service.** This protects a customer (or lead) waiting on a serious issue from receiving a sales or renewal task. A ticket in Escalated status qualifies even if status is treated as an operational escalation state rather than “open.”
2. **Contract ending in 0–90 days → Renewals.** Renewal action is time-bound and takes precedence over onboarding and account management. A high-severity ticket still wins.
3. **Order within the last 30 days → Customer Success (Onboarding).** A fresh purchase gets onboarding focus unless an urgent ticket or imminent renewal applies.
4. **Open opportunity + enterprise-size account → Enterprise Sales.** The enterprise deal motion takes precedence over general qualification.
5. **SQL condition → Inside Sales.** Includes a non-enterprise open opportunity, Qualified status, or score threshold.
6. **Any active order → Account Management.** Applies only after support, renewal, onboarding, and sales-opportunity conditions have been checked.
7. **Lost status or Closed Lost opportunity, without an active contract → Win-back.** A lead with a historical order remains a customer for reporting, but if all contract end dates are before the as-of date it has no apparently active contract and may route here. Active contracts win over stale lead/opportunity loss status.
8. **Non-customer, non-lost, no open opportunity, no valid activity for 90 days → Reactivation.**
9. **All remaining leads → Marketing Nurture.**

### Overlap examples

- Active customer + High ticket + renewal within 90 days → **Service**, with renewal details retained as secondary context.
- Active customer + renewal due + recent order → **Renewals** (renewal window wins over onboarding).
- Recent order + open enterprise opportunity → **Customer Success (Onboarding)**, unless the enterprise opportunity is explicitly for a separate expansion. The extract cannot distinguish expansion from the original sale.
- Active order + Closed Lost opportunity → **Account Management**; do not win back a current customer based on an opportunity record alone.
- High-severity ticket on a non-customer lead → **Service** under the proposed safety-first rule; confirm whether Service accepts non-customer cases.

## Scoring and handling imperfect records

The assignment asks for a lead score but does not prescribe weights. The proposed configurable defaults are: web visit +1, email open +2, form submit +8, call +5, meeting +10, demo request +12; use full weight for activity in the latest 30 days, half weight for activity 31–90 days old, and cap activity contribution at 75. Add the best open opportunity's stage and amount-band points, a company-size band, and a small existing-customer signal; cap the final score at 100. These non-activity points, recency multipliers, and bands are provisional assumptions recorded in `docs/decisions.md`, not confirmed policies. Exclude future-dated activity, exact duplicate activity rows, and orphan children. Retain score components and the rule version so assumptions can be changed transparently.

Phase 1 found 4 malformed nonblank emails, 5 missing emails, 69 short placeholder phone values (`12345`), 5 missing countries, country aliases/case variants, 6 exact duplicate activity rows, and child rows for missing lead IDs L7771–L7776. Normalize country and status values through explicit maps. Invalid contact fields should be flagged and quarantined at field/record level according to the cleaning contract, without silently losing source rows. Quarantine orphan children with a reason; do not attach them to a guessed duplicate lead. Future activity is retained in raw facts but excluded from the as-of score.

The 64 activities, 36 orders, and 20 tickets that predate the linked lead's `created_date` are chronology warnings, not automatically invalid. The dictionary does not say that `created_date` is the start of all customer history. Confirm its semantics before using it as a rejection criterion.

## Assumptions to confirm with Furnishka

| Proposed assumption | Why it is needed | Question for the business |
|---|---|---|
| Renewal window is 90 days; contract end date is inclusive. | No renewal-window field or rule is supplied. | How many days before contract end should Renewals receive an account, and should overdue contracts remain in that queue during a grace period? |
| Onboarding lasts 30 days from the latest order. | Orders have dates but no onboarding state or completion marker. | What event starts/ends onboarding, and how long should Customer Success own a new customer? |
| Enterprise is `company_size >= 500`, with current open opportunity. | No enterprise flag or threshold exists in the data. | What employee/revenue threshold defines enterprise, and should an enterprise lead route before an opportunity exists? |
| SQL qualifies via Qualified status, open opportunity, or score >= 60. | No formal SQL criteria or threshold is provided. | Which fields are authoritative for SQL, and what score/qualification threshold has Sales approved? |
| Activity weights favor meetings, demos, and calls; 90-day window; cap 100. | The assignment requires a score but provides no weights or recency policy. | Which activities indicate intent, should repeated activity decay, and what score maps to SQL? |
| Any order with contract end date >= today is active; no cancellation signal is available. | Orders have contract dates but no subscription status. | Are cancellations, pauses, or renewals represented elsewhere, and how should date-equal-today contracts be treated? |
| Lost status/opportunity routes to Win-back only when no active contract exists. | A lead status may be stale after purchase. | Can an active customer retain Lost status, and what recovery program should own them? |
| High-severity Open, Pending, or Escalated ticket routes to Service, including non-customers. | Ticket statuses and severities exist, but customer eligibility and status semantics are unspecified. | Should support tickets for prospects route to Service, and which statuses count as unresolved? |
| Disqualified leads are suppressed, not nurtured. | The required teams do not include a disqualification queue. | Should disqualified records be excluded from work queues or assigned to a team with a suppression marker? |
| Duplicate candidate pairs remain distinct until approved identity resolution. | Ten pairs match on normalized contact/name/company fields, but no merge policy is supplied. | Which identifier is the surviving CRM key, and how should activities, orders, opportunities, and tickets be remapped? |

## Operational output contract

Produce one current route per clean source lead, with one human-readable reason, priority, run date, and rule version. Keep reason-supporting IDs and dates (ticket, order, opportunity, and last activity) in structured columns as well as the rendered reason. Retain secondary qualifying signals for audit. Assign Disqualified records to Marketing Nurture with an explicit non-actionable suppression flag, and exclude them from actionable queue output by default. Recompute deterministically for a given input snapshot, as-of date, and rule version.
