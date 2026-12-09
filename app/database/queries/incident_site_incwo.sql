-- name: eligible_incidents
-- Count affected sites on the incident, not the number of work orders.
SET LOCAL statement_timeout = '30s';
WITH active AS (
    SELECT id, incident_id, status, incident_category, site_text, site_code, issue_occurred_at, created_at, source,
           actual_root_cause, l1_noc_investigation_result, resolution, last_comments,
           cleared_alarm_received_at, closed_at
    FROM object_322
    WHERE status IN ('new', 'in_progress')
      AND incident_category = 'site_down'
      AND COALESCE(cleared_alarm_received, FALSE) = FALSE
      AND CASE WHEN LOWER(TRIM(source)) = 'alarms'
               THEN cleared_alarm_received_at IS NULL ELSE closed_at IS NULL END
      AND NULLIF(BTRIM(incident_id), '') IS NOT NULL
), counted AS (
    SELECT inc.*, site_list.codes AS site_codes
    FROM active inc
    CROSS JOIN LATERAL (
        SELECT ARRAY_AGG(DISTINCT code ORDER BY code) AS codes
        FROM (
            SELECT NULLIF(BTRIM(REGEXP_REPLACE(BTRIM(part), '^[A-Za-z]{2}', '')), '') AS code
            FROM UNNEST(STRING_TO_ARRAY(COALESCE(NULLIF(BTRIM(inc.site_text), ''), inc.site_code), ',')) part
        ) normalized WHERE code IS NOT NULL
    ) site_list
    WHERE CARDINALITY(site_list.codes) BETWEEN 3 AND 16
)
SELECT inc.id AS incident_numeric_id, inc.incident_id, inc.status AS incident_status,
       inc.incident_category,
       CASE WHEN LOWER(TRIM(MAX(inc.source))) = 'alarms'
            THEN inc.issue_occurred_at ELSE MAX(inc.created_at) END AS occurred_at,
       MAX(inc.source) AS source,
       MAX(inc.actual_root_cause) AS actual_root_cause,
       MAX(inc.l1_noc_investigation_result) AS l1_noc_investigation_result,
       MAX(inc.resolution) AS resolution, MAX(inc.last_comments) AS last_comments,
       CASE WHEN LOWER(TRIM(MAX(inc.source))) = 'alarms'
            THEN MAX(inc.cleared_alarm_received_at) ELSE MAX(inc.closed_at) END AS restored_at,
       inc.site_codes,
       CARDINALITY(inc.site_codes) AS affected_site_count,
       ARRAY_AGG(DISTINCT BTRIM(wo.wo_id) ORDER BY BTRIM(wo.wo_id)) AS inc_wo_ids
FROM counted inc
JOIN object_324 wo ON wo.parent_incident = inc.id
WHERE NULLIF(BTRIM(wo.wo_id), '') IS NOT NULL
GROUP BY inc.id, inc.incident_id, inc.status, inc.incident_category, inc.issue_occurred_at, inc.site_codes
ORDER BY inc.issue_occurred_at DESC NULLS LAST;


-- name: work_order_sites
-- Fetch real FK assignments in one batch; never infer a site from incident membership.
SET LOCAL statement_timeout = '30s';
SELECT wo.parent_incident AS incident_numeric_id,
       BTRIM(wo.wo_id) AS wo_id, wo.site AS site_numeric_id,
       NULLIF(BTRIM(sites.standard_code), '') AS site_code,
       ploc.name AS site_name, wo.status AS wo_status
FROM object_324 wo
LEFT JOIN object_160 sites ON sites.id = wo.site
LEFT JOIN object_308 ploc ON ploc.id = sites.physical_location
WHERE wo.parent_incident = ANY(:incident_ids)
  AND NULLIF(BTRIM(wo.wo_id), '') IS NOT NULL
ORDER BY wo.parent_incident, wo.wo_id;

-- name: affected_site_details
-- Also label affected sites that have no work order.
SET LOCAL statement_timeout = '30s';
SELECT NULLIF(BTRIM(sites.standard_code), '') AS site_code,
       ploc.name AS site_name,
       province.name AS province, district.name AS district, commune.name AS commune,
       INITCAP(sites.site_grade) AS site_grade, sites.hub_site AS hub_site,
       CASE WHEN LOWER(sites.site_strategic_type) IN ('vip', 'vvip')
            THEN UPPER(sites.site_strategic_type) ELSE NULL END AS vip,
       sites.p_lon AS longitude, sites.p_lat AS latitude
FROM object_160 sites
LEFT JOIN object_308 ploc ON ploc.id = sites.physical_location
LEFT JOIN object_162 province ON province.id = sites.province
LEFT JOIN object_164 district ON district.id = sites.district
LEFT JOIN object_166 commune ON commune.id = sites.commune
WHERE BTRIM(sites.standard_code) = ANY(:site_codes);

-- Manual read-only restoration TEST selection only; never scheduled.
-- name: restored_test_candidate
-- Bounded manual test lookup. Work orders are fetched separately with bound IDs.
SET LOCAL statement_timeout = '30s';
WITH recent AS (
    SELECT id, incident_id, status, incident_category, site_text, site_code,
           issue_occurred_at, created_at, source, actual_root_cause,
           l1_noc_investigation_result, resolution, last_comments,
           cleared_alarm_received_at, closed_at
    FROM object_322
    WHERE status IN ('resolved', 'closed')
      AND incident_category = 'site_down'
      AND NULLIF(TRIM(incident_id), '') IS NOT NULL
      AND NULLIF(TRIM(source), '') IS NOT NULL
      AND NULLIF(TRIM(actual_root_cause), '') IS NOT NULL
      AND NULLIF(TRIM(resolution), '') IS NOT NULL
      AND COALESCE(cleared_alarm_received_at, closed_at) >= NOW() - INTERVAL '30 days'
      AND CASE WHEN LOWER(TRIM(source)) = 'alarms'
               THEN cleared_alarm_received_at >= issue_occurred_at AND cleared_alarm_received_at <= NOW()
               ELSE closed_at >= created_at AND closed_at <= NOW() END
    ORDER BY COALESCE(cleared_alarm_received_at, closed_at) DESC
    LIMIT 50
), counted AS (
    SELECT inc.*, site_list.codes AS site_codes
    FROM recent inc
    CROSS JOIN LATERAL (
        SELECT ARRAY_AGG(DISTINCT code ORDER BY code) AS codes
        FROM (
            SELECT NULLIF(BTRIM(REGEXP_REPLACE(BTRIM(part), '^[A-Za-z]{2}', '')), '') AS code
            FROM UNNEST(STRING_TO_ARRAY(COALESCE(NULLIF(BTRIM(inc.site_text), ''), inc.site_code), ',')) part
        ) normalized WHERE code IS NOT NULL
    ) site_list
    WHERE CARDINALITY(site_list.codes) BETWEEN 3 AND 16
)
SELECT inc.id AS incident_numeric_id, inc.incident_id, inc.status AS incident_status,
       inc.incident_category, inc.site_codes,
       CARDINALITY(inc.site_codes) AS affected_site_count,
       CASE WHEN LOWER(TRIM(inc.source)) = 'alarms' THEN inc.issue_occurred_at ELSE inc.created_at END AS occurred_at,
       CASE WHEN LOWER(TRIM(inc.source)) = 'alarms' THEN inc.cleared_alarm_received_at ELSE inc.closed_at END AS restored_at,
       inc.source, inc.actual_root_cause, inc.l1_noc_investigation_result,
       inc.resolution, inc.last_comments
FROM counted inc
ORDER BY restored_at DESC LIMIT 10;
