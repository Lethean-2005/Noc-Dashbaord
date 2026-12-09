-- REVIEW ONLY. Never executed by this suite.
-- PostgreSQL physical STAGING tables only. These statements fail on foreign tables.
-- First check pg_indexes, actual plans, table sizes and upstream table mappings.
-- Run each CONCURRENTLY statement outside a transaction after DBA approval.
-- A candidate is not a confirmed missing index or a guaranteed improvement.

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_noc_open_alarm_partition
ON public.object_138 (site, event_name, location, occurred_at DESC)
WHERE status = 'Opened' AND occurred_at IS NOT NULL;

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_noc_incident_status_time
ON public.object_322 (status, issue_occurred_at DESC);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_noc_work_order_parent
ON public.object_324 (parent_incident);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_noc_site_standard_code
ON public.object_160 (standard_code);

-- TBL_PPD / TBL_ISPDEV / TBL_POP in this application are MSSQL tables.
-- Do not run PostgreSQL CREATE INDEX CONCURRENTLY against them.
-- Ask the SQL Server DBA to inspect actual plans and existing indexes on:
-- TBL_PPD(AlarmName, Status, RestoredTime), TBL_ISPDEV(IP),
-- TBL_ISPDEV(CODE, IP), TBL_POP(NCODE). ONLINE index options depend on edition.
