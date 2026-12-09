# Incident 3-16 affected sites with INC-WO to Teams

## Eligibility and timing

Only active incidents (new/in_progress) in category site_down qualify.
The source query and sender both enforce this; a missing category never qualifies. Count distinct affected site codes on
the incident, not work orders: 3 through 16 inclusive, plus at least one nonblank
linked INC-WO. Work orders are related through object_324.parent_incident = object_322.id.
All linked work-order statuses are included; there is no new open-WO-only filter.
A later work-order link can qualify a previously unsent incident. Send once per incident;
additional work orders after that first request do not trigger another notification.
The dedicated worker checks every five minutes with offset 195. Existing restoration
alerts, dashboard counts and other notification behavior remain unchanged.

## Source queries and mapping

app/database/queries/incident_site_incwo.sql contains three batched read-only queries:

1. eligible_incidents counts normalized distinct affected site codes and requires a linked WO.
2. work_order_sites reads each WO's actual site FK (object_324.site -> object_160.id).
3. affected_site_details labels every affected site, including those without a WO.

No per-incident or per-site database loop is used. Each statement has a 30-second
statement timeout. The query follows the existing dashboard province-prefix normalization.
The repository adds source relationships; the service maps them for the report.
One site with two WOs produces two rows. A site without a WO remains visible with
a blank INC_WOID. Work orders without a site, with an unresolved site FK, or assigned
outside the affected-site list are kept separately, never attributed to every site.
Repeated identical assignments are deduplicated. Changed WO membership during the
batched read or conflicting site assignments fail closed before claiming a delivery.

## Excel workbook

Affected Sites columns, in the requested order: Nº, SITE_NAME, SITE_CODE,
INC_WOID, PROVINCE, DISTRICT, COMMUNE, SITE_GRADE, VIP, Longitute, Latitute.
Incident reference and mapping notes remain in the summary/other-order sheets.
Location names, grade, VIP/VVIP classification, longitude and latitude come from the
PostgreSQL site master (object_160 and its location joins). Missing text remains blank;
coordinates are numeric only when finite and valid. Invalid or conflicting coordinates
remain blank. The VIP field uses the source site's VIP/VVIP classification; other or
unknown classifications remain blank. Each actual site/WO pair has its own row. Missing site names
remain blank rather than being invented. Distinct affected-site count does not increase
when a site has multiple WOs.

Incident Summary records incident ID, distinct site count, linked-WO count and other-link
count. Other Linked INC-WOs lists unassigned, unresolved and outside-list WOs with reasons.
Leading-zero codes remain text; formula-like source values are written as text. Generated
filenames are sanitized. The payload carries excel_file_name and excel_base64, a real XLSX.
It also retains incident_id, affected_site_count, inc_wo_ids and site_codes for the existing
Power Automate conditions, plus site_work_orders and other_linked_inc_wos for inspection.

## Configuration and flow

VM private .env keys: INCIDENT_SITE_INCWO_ENABLED=true,
INCIDENT_SITE_INCWO_WEBHOOK_URL=<private signed URL>,
INCIDENT_SITE_INCWO_INTERVAL_SECONDS=300. The sending VM also needs the existing
NOTIFICATIONS_ENABLED=true. Keep local NOTIFICATIONS_ENABLED=false and do not copy local
.env over production configuration. Restart the dedicated worker after deployment.
The URL is a secret and must not be committed or included in a deployment archive.

The Power Automate trigger uses Anyone authentication and concurrency 1. The outer
condition requires count >=3, count <=16 and nonempty inc_wo_ids. Get items looks up
IncidentSiteTeamsLedger Title=incident_id, Top Count=1, with Title unique. For a new
incident: Create item Sent=No -> Create file -> Get file properties -> Post message in
a chat or channel (Post as Flow bot) -> Update item. The file is saved in
/Shared Documents/IncidentSiteReports. Get file properties uses Create file's ItemId.
The bot message includes the summary and file link. Update item updates Create item's
ID and records Sent=Yes, SentAt and the bot message ID only on post success.
There is no Microsoft Graph posting action in the current bot flow.

Channel recipients need access to the SharePoint file. Bot posting with a file link does
not guarantee a native spreadsheet thumbnail. Unknown/failed outcomes require review.
An existing SharePoint Sent=Yes entry is skipped. An existing Sent=No entry terminates
with PendingDeliveryReview instead of reposting blindly.

## Request ledger, recovery and verification

The persistent SQLite incident_site_incwo_delivery ledger atomically claims an incident
before HTTP delivery. Preserve the complete instance folder on upgrade. HTTP 2xx means
accepted, not confirmed Teams delivery. Requests are not automatically retried or
redirected. Non-2xx and network uncertainty require review. Crashes may leave a pending
claim; inspect the original flow run, SharePoint entry and Teams before manual recovery.
Do not blindly delete ledgers or resubmit. Exactly-once remote delivery is not guaranteed.
The SharePoint unique incident entry guards overlapping senders; keep one machine enabled.

First enablement processes all currently qualifying active incidents, including older
incidents. The existing v19.3.12 deployment ZIP predates this feature.

Read-only preview (no source writes, HTTP requests, or delivery claims):

    .venv\Scripts\python.exe scripts/preview_incident_site_incwo.py

On 1-Dec-2026 the updated live preview validated 39 workbooks, 232 correctly mapped
work orders and 24 affected sites without work orders. Source queries completed in
1.464 seconds in that check. Counts vary as incidents change. The mapping update has
not sent any messages; its end-to-end send awaits the user's next instruction.

The category was subsequently restricted to Site Down; earlier preview counts included
other categories and must not be treated as current eligibility counts. No messages were
sent while applying this restriction.

The payload includes inc_wo_count calculated from distinct linked IDs. The message
summary shows this count; inc_wo_ids and Excel retain the actual work-order IDs.
The workbook uses Huawei Sans, compact rows and no filter dropdowns. Normal sends
retain the source incident reference; test labels are only applied by explicit manual tests.

## Site Down-style message template (7 December 2026)

The payload now supplies escaped HTML in text, with the same heading/bullets/signature
style as the 24-hour Site Down message. Its purpose remains different: active Site Down
incidents with 3-16 distinct affected sites and linked INC-WOs, without a 24-hour age
condition. It includes source-aware incident start time, site/WO/hub/VIP counts,
services/areas/source, root cause and current status. Missing text is not invented.
Technology and MSSQL VIP context use existing local inventory caches; site profiles
and incident fields use the existing batched source reads. Actual WO IDs remain in Excel.

Power Automate must render triggerBody()?['text'] in its bot Message, then append the
Get_file_properties {Link} and excel_file_name. Older fixed concat templates ignore the
new HTML. A compatible full Message fx expression is:

    concat(if(empty(triggerBody()?['text']), concat('<b>Multiple-Site Incident Alert</b><br>Incident: ', string(triggerBody()?['incident_id']), '<br>Sites impacted: ', string(triggerBody()?['affected_site_count']), '<br>Linked INC-WOs: ', string(length(triggerBody()?['inc_wo_ids']))), triggerBody()?['text']), '<br><a href="', body('Get_file_properties')?['{Link}'], '">', triggerBody()?['excel_file_name'], '</a>')

A restored/closed incident is available only to an explicit manual TEST builder. The
scheduled sender still rejects it. Manual restoration tests require actual restoration
time, correct chronology, a non-future timestamp, actual root cause and resolution.
Source Alarms uses issue_occurred_at/cleared_alarm_received_at; other sources use
created_at/closed_at. Source timestamps convert once from UTC to Cambodia for display.
The test heading, key and filename are marked TEST; the message reference retains the
real incident ID. Normal delivery claims are not touched by the manual test.

Historical test selection is bounded to recent source records, with batched work orders,
not a recurring historical scan. A read-only preview on 7 December selected restored
INC-0000304175 (5 sites, 1 linked WO, 08:07 to 08:24 Cambodia time). That reference is
an audit example only, not a runtime constant. No restored test was submitted while the
Power Automate Message update remained unconfirmed.

The Note line is omitted from the message as requested. Current Status uses the
actual incident status, not the comment. Source comments remain unchanged.
