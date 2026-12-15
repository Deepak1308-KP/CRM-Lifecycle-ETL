-- CRM Lifecycle ETL analytics (MySQL 8 compatible).
-- Snapshot date is fixed per assignment. If publishing later runs, update both
-- the date and version filters together to select the intended rule snapshot.

-- QUERY_1_BEGIN
-- 1. Leads by lifecycle stage, plus an explicit total row.
WITH stage_counts AS (
    SELECT lifecycle_stage, COUNT(DISTINCT lead_id) AS lead_count
    FROM lifecycle_routing
    WHERE business_as_of_date = '2026-11-16'
      AND rule_version = 'routing-v1'
    GROUP BY lifecycle_stage
), total_count AS (
    SELECT SUM(lead_count) AS total_leads FROM stage_counts
)
SELECT lifecycle_stage, lead_count, total_leads
FROM (
    SELECT sc.lifecycle_stage, sc.lead_count, tc.total_leads, 0 AS total_sort
    FROM stage_counts AS sc CROSS JOIN total_count AS tc
    UNION ALL
    SELECT 'TOTAL' AS lifecycle_stage, tc.total_leads AS lead_count,
           tc.total_leads, 1 AS total_sort
    FROM total_count AS tc
) AS stage_summary
ORDER BY total_sort, lifecycle_stage;
-- QUERY_1_END

-- QUERY_2_BEGIN
-- 2. Actionable workload excludes suppressed leads. Suppressed rows are shown
-- separately at their assigned team/priority for reconciliation.
SELECT assigned_team,
       priority,
       SUM(CASE WHEN suppressed = 0 THEN 1 ELSE 0 END) AS actionable_leads,
       SUM(CASE WHEN suppressed = 1 THEN 1 ELSE 0 END) AS suppressed_leads
FROM lifecycle_routing
WHERE business_as_of_date = '2026-11-16'
  AND rule_version = 'routing-v1'
GROUP BY assigned_team, priority
ORDER BY FIELD(priority, 'P0', 'P1', 'P2', 'P3'), assigned_team;
-- QUERY_2_END

-- QUERY_3_BEGIN
-- 3. CLV proxy = sum of all loaded order.amount values per canonical lead.
-- Renewal membership is based on at least one order ending in the inclusive
-- 0-90 day window. DISTINCT customer membership prevents multiple qualifying
-- orders from multiplying the customer's lifetime order value.
WITH customer_clv AS (
    SELECT lead_id, SUM(amount) AS lifetime_order_value
    FROM orders
    GROUP BY lead_id
), renewal_customers AS (
    SELECT DISTINCT lead_id
    FROM orders
    WHERE contract_end_date >= '2026-11-16'
      AND contract_end_date <= DATE_ADD('2026-11-16', INTERVAL 90 DAY)
)
SELECT COUNT(*) AS customers_in_renewal_window,
       COALESCE(SUM(cc.lifetime_order_value), 0) AS total_customer_lifetime_value
FROM renewal_customers AS rc
JOIN customer_clv AS cc ON cc.lead_id = rc.lead_id;
-- QUERY_3_END

-- QUERY_4_BEGIN
-- 4. "SQL-or-better" here means a non-disqualified canonical lead meets one of
-- the documented SQL signals: Qualified lead_status, an open opportunity, or
-- score >= 60. Routing stage is not used because higher-priority support,
-- renewal, or onboarding routes can mask an underlying sales qualification.
WITH canonical_leads AS (
    SELECT l.source_lead_id AS lead_id, l.source, LOWER(TRIM(l.lead_status)) AS lead_status
    FROM leads AS l
    JOIN lead_crosswalk AS cw
      ON cw.source_lead_id = l.source_lead_id
     AND cw.canonical_lead_id = l.source_lead_id
), open_opportunity AS (
    SELECT DISTINCT lead_id
    FROM opportunities
    WHERE LOWER(TRIM(stage)) IN ('qualification', 'proposal', 'negotiation')
), scored AS (
    SELECT lead_id, lead_score
    FROM lead_scores
    WHERE business_as_of_date = '2026-11-16'
      AND scoring_version = 'scoring-v1'
), source_results AS (
    SELECT cl.source,
           COUNT(DISTINCT cl.lead_id) AS total_leads,
           COUNT(DISTINCT CASE
               WHEN cl.lead_status <> 'disqualified'
                AND (cl.lead_status = 'qualified'
                     OR oo.lead_id IS NOT NULL
                     OR s.lead_score >= 60)
               THEN cl.lead_id
           END) AS converted_leads
    FROM canonical_leads AS cl
    LEFT JOIN open_opportunity AS oo ON oo.lead_id = cl.lead_id
    LEFT JOIN scored AS s ON s.lead_id = cl.lead_id
    GROUP BY cl.source
), source_shares AS (
    SELECT source, total_leads, converted_leads,
           CASE WHEN total_leads = 0 THEN 0
                ELSE ROUND(100.0 * converted_leads / total_leads, 2)
           END AS conversion_share_pct
    FROM source_results
)
SELECT source, total_leads, converted_leads, conversion_share_pct,
       RANK() OVER (ORDER BY conversion_share_pct DESC) AS source_rank
FROM source_shares
ORDER BY source_rank, source;
-- QUERY_4_END

-- QUERY_5_BEGIN
-- 5. Customer value is aggregated once per lead before tickets are joined.
-- Return one row per qualifying ticket; multiple tickets do not multiply CLV.
-- Pending and Escalated are treated as unresolved along with Open, per design.
WITH customer_value AS (
    SELECT lead_id, SUM(amount) AS customer_lifetime_value
    FROM orders
    GROUP BY lead_id
), high_severity_tickets AS (
    SELECT ticket_id, lead_id, severity, status
    FROM tickets
    WHERE LOWER(TRIM(severity)) = 'high'
      AND LOWER(TRIM(status)) IN ('open', 'pending', 'escalated')
)
SELECT DENSE_RANK() OVER (ORDER BY cv.customer_lifetime_value DESC) AS customer_value_rank,
       hst.ticket_id,
       hst.lead_id,
       hst.severity,
       hst.status,
       cv.customer_lifetime_value
FROM high_severity_tickets AS hst
JOIN customer_value AS cv ON cv.lead_id = hst.lead_id
ORDER BY customer_value_rank, hst.lead_id, hst.ticket_id;
-- QUERY_5_END
