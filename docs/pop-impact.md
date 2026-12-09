# POP and device reference totals

The drilldowns and CSV use Subscribers and Enterprise from noc.TBL_ISPDEV.
No source records are modified. Values refresh through the existing alarm worker.

## POP/PON DOWN and POP/PON POWER

The source query first groups non-removed inventory rows by POP CODE and device IP.
Identical repeated IP records count once. It then sums those recorded IP values for
each POP. The alarming IP identifies the POP; the total also includes that POP's other
active inventory IPs, even if they have no alarm. For SAMRONG-MBT (I0130), the source
verification on 3 December 2026 returned 8 Subscribers and 5 Enterprise while the
alarming IP was 10.22.62.95. This example is documentation, not a runtime constant.

Missing IP values are excluded from recorded totals; all-missing totals stay unknown.
Conflicting repeated-IP values or negative counts make that metric unknown rather
than choosing an arbitrary maximum. SQL uses bigint sums to avoid smallint overflow.
One missing entry does not mean zero or prove the total is complete; the page explains
that missing entries are excluded. Subscriber and enterprise totals are independent.

Within one source alarm/device IP, multiple mapped POPs are added once per distinct
POP code. Repeated join rows cannot multiply a POP total. Separate alarm events remain
separate; there is no grand total across all displayed alarms. An alarm or power alarm
does not itself establish that an entire POP or all its customers are disconnected.

## Ezecom and Telcotech/Cellcard device/NODE alarms

EZE_NODE and TCT_NODE rows use the alarming IP's source values. Within that source
alarm/IP, distinct mapped POPs are summed once. Separate IPs are not inferred to be one
device solely because their names match. Different events remain separate. Missing or
conflicting POP values make a combined NODE metric unknown, avoiding partial outage totals.

PORT, CRC, congestion and other IP alarm types retain their existing rows and matched
device reference values. No port-to-customer dependency is inferred, so these are not
confirmed interface-specific customer impacts. Zero remains zero and unknown values
show an em dash (blank CSV cells).

## Compatibility and limits

Dashboard badges retain their existing distinct-POP count definitions. NODE detail rows
may combine several POP mappings into one source alarm row. Existing alarm actions,
blacklist rules, history aggregation, persistent data and refresh timing are preserved.
Startup migration adds nullable columns without clearing existing rows. Restart the
worker after query/code updates and wait for a successful alarm refresh.

Distinct IP/POP deduplication cannot deduplicate individual customers shared between
devices/POPs without customer identities and topology. Recorded reference totals do not
confirm actual affected customers or whether backup paths are working.
