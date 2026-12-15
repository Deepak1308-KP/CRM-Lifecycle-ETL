# CRM lifecycle decisions and open business questions

These are proposed implementation assumptions, not confirmed Furnishka policies. The reproducible profile date is **2026-11-16**, as specified in `docs/ASSIGNMENT.md`. Rule values should be configurable/versioned so they can change without rewriting prior snapshots.

## 1. Business assumptions

- **Assumption made:** Use `leads.lead_id` as the source-record key; a lead is a customer if it has any linked row in `orders`, per the data dictionary. Separately derive whether that customer has a currently active contract from `orders.contract_end_date`.
- **Reason for choosing it:** The dictionary explicitly defines customer identity by existence of an order, while `contract_end_date` is the available basis for renewal/current contract state. These are distinct concepts.
- **Impact on the pipeline:** Expired customers remain recognized as customers for analysis but can route to Win-back if no active order remains. Active order state takes precedence over stale `leads.lead_status` or `opportunities.stage` values.
- **Question to confirm with Furnishka:** Does any historical order make someone a customer permanently, and are cancellations/pauses represented in another source?

## 2. SQL qualification threshold

- **Assumption made:** A lead is SQL if it has a current open opportunity (`opportunities.stage` is Qualification, Proposal, or Negotiation), normalized `leads.lead_status` is Qualified, or proposed activity score is at least 60.
- **Reason for choosing it:** These are observable signals in the supplied extracts; the assignment gives a threshold-change example but no authoritative SQL definition.
- **Impact on the pipeline:** Changes to the threshold or criteria alter Inside Sales workload and SQL-or-better analytics. Store the score and criteria/version used for each snapshot.
- **Question to confirm with Furnishka:** Is Qualified status independently sufficient, and what exact lead score threshold and qualification signals does Sales approve?

## 3. Enterprise customer identification

- **Assumption made:** Route to Enterprise Sales only when an open opportunity exists and `leads.company_size >= 500`. This is a proposed employee-count cutoff, not a confirmed enterprise policy.
- **Reason for choosing it:** `company_size` is the only supplied firm-size field; requiring an opportunity indicates an active sales motion and avoids routing every large company as a deal.
- **Impact on the pipeline:** Affects Enterprise Sales versus Inside Sales workload. Missing `company_size` cannot qualify as enterprise and should be flagged as unknown, not treated as zero.
- **Question to confirm with Furnishka:** What defines enterprise (employee count, revenue, territory, or an account flag), and should large leads route to Enterprise Sales before an opportunity exists?

## 4. Renewal window calculation

- **Assumption made:** For each `orders` row, Renewal Due applies when parsed `contract_end_date` is from the as-of date through 90 calendar days after it, inclusive. Use the earliest qualifying end date when multiple orders qualify. Rank renewal value using `orders.amount` only after its currency is parsed.
- **Reason for choosing it:** The dictionary identifies `contract_end_date` as the renewal basis but gives no window. A 90-day horizon allows advance outreach and is easy to explain.
- **Impact on the pipeline:** Establishes Renewals queue membership and renewal-window value analytics. Expired contracts are not Renewal Due under this rule; no grace period is inferred. `orders.amount` is order amount, not necessarily annual recurring revenue or lifetime value.
- **Question to confirm with Furnishka:** What is the renewal lead time and overdue grace period? Does `orders.amount` represent contract value, annual recurring revenue, or another measure for renewal reporting?

## 5. Dormancy period

- **Assumption made:** A non-customer, non-lost lead with no open opportunity and no valid activity in the 90 calendar days through the as-of date routes to Dormant Lead / Reactivation. Use `activities.activity_date` and exclude future-dated and exact duplicate activities.
- **Reason for choosing it:** The extracts provide dated activity but no explicit dormant flag or last-contact field. A trailing window gives a deterministic definition.
- **Impact on the pipeline:** Moves otherwise nurture-eligible leads to Reactivation. A record with no activity history qualifies as dormant only if it also has no other higher-priority condition.
- **Question to confirm with Furnishka:** How long without engagement makes a lead dormant, should the window vary by source or lifecycle, and which activity types count as meaningful engagement?

## 6. Duplicate lead resolution

- **Assumption made:** Keep every distinct `leads.lead_id` until an approved identity crosswalk is available. Treat the 10 Phase 1 pairs matching normalized email, first name, last name, and company as duplicate candidates, not confirmed merges. Match child records by their supplied `lead_id`.
- **Reason for choosing it:** The dictionary says `lead_id` is unique per record, not per person. Automatically merging risks attaching orders, tickets, activities, or opportunities to the wrong record.
- **Impact on the pipeline:** Potential duplicate people can appear as separate leads in counts and queues until reviewed. A later merge needs a source-to-survivor mapping and auditable child remapping.
- **Question to confirm with Furnishka:** What is the survivorship rule, which identifiers are authoritative, and who approves a merge or split?

## 7. Disqualified lead handling

- **Assumption made:** Normalize `leads.lead_status` case-insensitively. Route Disqualified records to Marketing Nurture with `suppressed=true`, so every clean lead has one stage and one team as required by the assignment, while the team queue excludes them from action by default. Model the disposition as Disqualified / Suppressed in addition to the required routing outcome if the schema supports separate disposition and stage fields.
- **Reason for choosing it:** Disqualified is a documented lead status, but no disqualification team is listed. The assignment requires exactly one team for every clean lead.
- **Impact on the pipeline:** Preserves one-team completeness without treating disqualified contacts as marketable. Suppression must be enforced in queue publication, not just mentioned in the reason.
- **Question to confirm with Furnishka:** Should disqualified contacts be excluded from all team queues, assigned to Marketing with a suppression marker, or routed elsewhere?

## 8. Invalid email and phone handling

- **Assumption made:** Trim whitespace and normalize email case for matching; validate nonblank `leads.email` with a conservative syntax check. Keep missing email distinct from invalid email. Keep `leads.phone` as text, normalize only for validation, and flag values with fewer than seven digits (the observed placeholder `12345` is invalid). Do not reject a lead solely for a bad optional contact field unless no usable contact path is required by the business.
- **Reason for choosing it:** The profile found 5 missing emails, 4 malformed nonblank emails, and 69 populated phones that are `12345`; phone formats are free-form and the extracts do not provide country dialing metadata.
- **Impact on the pipeline:** Invalid fields should be nulled/flagged in curated output with reasons while retaining the raw row. A contactability flag can inform routing; a record-level reject would reduce work-queue coverage.
- **Question to confirm with Furnishka:** What email validation standard and phone-country rules should apply, and should non-contactable records be quarantined or routed for data repair?

## 9. Future-dated activities

- **Assumption made:** Retain future `activities.activity_date` rows in raw/staging and flag them; exclude them from historical/current engagement scoring and last-activity calculations when their date is after the run's as-of date.
- **Reason for choosing it:** Phase 1 found four future activity dates relative to 2026-11-16. They may be scheduled touches or erroneous timestamps, and should not be presented as completed engagement.
- **Impact on the pipeline:** Prevents future events from inflating SQL score or preventing dormancy. The rows remain auditable and can be included in a separate scheduled-activity view if needed.
- **Question to confirm with Furnishka:** Do these rows represent scheduled future actions, and should planned activities affect routing or only completed ones?

## 10. Historical date inconsistencies

- **Assumption made:** Parse the documented mixed date formats and flag chronology warnings where `activities.activity_date`, `orders.order_date`, or `tickets.opened_date` predates linked `leads.created_date`; do not reject solely on this comparison.
- **Reason for choosing it:** Phase 1 found 64 activity rows, 36 orders, and 20 tickets predating the linked lead creation date. The dictionary does not define `created_date` as the start of a person's or customer's history.
- **Impact on the pipeline:** Retains potentially valid pre-import history and avoids silent loss. Downstream metrics should distinguish chronology warnings from parse failures.
- **Question to confirm with Furnishka:** Does `leads.created_date` mean CRM record creation, original acquisition, or another event? Are child dates expected to be on or after it?

## 11. Orphan child records

- **Assumption made:** Do not invent a parent or remap an orphan automatically. Quarantine child rows whose `lead_id` has no corresponding `leads.lead_id`, with source table, child key, missing `lead_id`, and reason; retain raw rows and report counts.
- **Reason for choosing it:** Phase 1 found six missing lead IDs L7771–L7776 referenced by activities, L7771 and L7772 by orders, and L7773 by a ticket; no opportunity orphans were found.
- **Impact on the pipeline:** Such children cannot safely contribute to lead routing or customer value until the parent is restored or mapped. Nothing is silently dropped, and remediation can replay the rows.
- **Question to confirm with Furnishka:** Can missing leads be re-extracted, and is there an authoritative crosswalk for deleted or merged lead IDs?

## 12. Activity deduplication

- **Assumption made:** Remove only exact duplicate activity rows with the same `activity_id` and identical values across `activity_id`, `lead_id`, `activity_type`, and `activity_date` from scoring/curated facts; retain a deduplication audit count. Conflicting rows sharing an ID should be quarantined for review rather than selecting one arbitrarily.
- **Reason for choosing it:** Phase 1 found six repeated activity IDs and six exact duplicate rows; the repeated rows are identical.
- **Impact on the pipeline:** Avoids double-counting engagement while preserving auditability. Distinct activity IDs on the same date/type remain separate unless a broader business rule is approved.
- **Question to confirm with Furnishka:** Is `activity_id` globally unique and should duplicate IDs always be considered extract duplication? Should repeated same-type events with different IDs count separately?

## 13. Lead scoring trade-offs

- **Assumption made:** Proposed activity weights over a trailing 90-day window are `web_visit` +1, `email_open` +2, `form_submit` +8, `call` +5, `meeting` +10, and `demo_request` +12. Activities from the latest 30 days receive multiplier 1.0 and older activities within the 90-day window receive multiplier 0.5; activity points cap at 75. Future activities and exact repeated activity rows do not count. Add the best current open opportunity's stage points (Qualification +5, Proposal +10, Negotiation +15) and amount band points (under $25k +1; $25k–<$50k +2; $50k–<$100k +4; >=$100k +6), company-size points (1–99 +3; 100–499 +6; >=500 +10), and +5 for a lead with any order. Cap final score at 100. Score bands are Low <=29, Medium 30–59, High >=60; the 60 SQL cutline is provisional.
- **Reason for choosing it:** The assignment requires an activity-derived score but supplies no weights or non-activity contributions. The lifecycle design proposes activity weights, SQL cutline, and enterprise threshold; the additional recency multipliers, opportunity, company-size, and customer contributions are explicit provisional defaults to use the requested available signals. Using only the highest-scoring open opportunity avoids multiplying score by the number of opportunity rows.
- **Impact on the pipeline:** Configurable weights, windows, and thresholds change score bands and SQL analytics. Score reasons should report contributing signal types and values, and snapshots should retain the config/rule version. Missing or malformed signals contribute zero rather than causing a high score. Customer points are an expansion-potential proxy, not a calibrated propensity model.
- **Question to confirm with Furnishka:** Which activities and recency decay predict conversion, should open opportunity amounts or company size affect lead score, should existing customers receive an expansion score, how should multiple opportunities combine, and what score threshold is calibrated against historical outcomes?

## 14. Routing precedence decisions

- **Assumption made:** First matching rule wins in this order: (1) High-severity ticket with status Open, Pending, or Escalated → Service; (2) contract ends in 0–90 days → Renewals; (3) order within 30 days → Customer Success (Onboarding); (4) open opportunity plus enterprise size → Enterprise Sales; (5) SQL → Inside Sales; (6) active contract → Account Management; (7) Lost status or Closed Lost opportunity with no active contract → Win-back; (8) dormant lead → Reactivation; (9) remaining eligible lead → Marketing Nurture. Disqualified leads follow section 7 suppression handling.
- **Reason for choosing it:** It protects urgent service needs, then handles time-bound renewal and onboarding work before general sales or account management. More specific enterprise opportunities outrank general SQL; active customers outrank stale lost signals.
- **Impact on the pipeline:** Exactly one route is emitted for each eligible lead, but secondary signals must remain available for context (for example, renewal details on a Service route). Any precedence change can move queue counts, so version it and snapshot outcomes.
- **Question to confirm with Furnishka:** Is this order correct, especially Service versus Renewal, onboarding versus enterprise expansion, and account management versus closed-lost opportunity?

## 15. Known limitations

- **Assumption made:** With only the supplied columns, treat `orders.contract_end_date >= as_of_date` as evidence of an active contract, `orders.amount` as the available order-value proxy, and the status/stage fields as current snapshots. These are proxies, not confirmed subscription or revenue semantics.
- **Reason for choosing it:** There is no subscription status/cancellation field, renewal outcome, customer-success onboarding state, enterprise flag, opportunity owner, activity completion state, or explicit lead score in the dictionary. The mixed country aliases and free-format phone values also limit standardization.
- **Impact on the pipeline:** Cancellations, pauses, true ARR/CLV, onboarding completion, expansion opportunities, future scheduled tasks, and historical status changes cannot be reliably inferred. A nightly snapshot cannot reconstruct past lifecycle state unless snapshots are retained.
- **Question to confirm with Furnishka:** Which additional CRM/finance fields or source systems are authoritative for subscription status, CLV/ARR, onboarding, account segmentation, and historical changes?

## 16. Future improvements

- **Assumption made:** After business validation, move thresholds, weights, status mappings, precedence, and windows into versioned configuration; build a reviewed duplicate crosswalk; retain daily classification snapshots and data-quality metrics.
- **Reason for choosing it:** This allows rule changes (such as SQL threshold changes) to be audited, compared, and applied prospectively without rewriting prior outcomes; it also reduces repeated manual cleanup.
- **Impact on the pipeline:** Adds configuration governance and snapshot storage, but improves explainability, reruns, trend analysis, and operational monitoring. Further improvements could include validated country/phone reference data, CRM identity APIs, recurring revenue fields, and explicit support/renewal states.
- **Question to confirm with Furnishka:** Who owns and approves lifecycle rule changes, how should effective dates be set, and which historical reports should be restated versus kept under the original rule version?
