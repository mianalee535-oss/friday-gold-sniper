# F.R.I.D.A.Y. 2.0 Economic-News Source Attestation

**Audit date:** 2026-12-31  
**Branch:** `friday-2.0-dev`  
**Decision:** `NEWS_COVERAGE_NOT_ATTESTED`  
**Trading use:** Read-only diagnostics only. This register does not approve live entries.

## 1. Existing ShowMyTrades feed

Source: https://showmytrades.com/docs/api/economic-calendar

Provider documentation supports the following narrow claims:

- Public endpoint: `GET https://showmytrades.com/api/public/calendar/v1`; no API key is required.
- The endpoint supports currency, impact, days and JSON/CSV filters; its documented currencies are USD, EUR, GBP, JPY, AUD, NZD, CAD, CHF and CNY.
- Event timestamps (`ts`) and `server_time` are Unix UTC values.
- Calendar response caching is 15 minutes; the window begins six hours in the past and can extend up to 30 days ahead.
- The provider documents `confidence` values (`official`, `sources_agree`, `single_source`, `sources_disagree`) and event states (`scheduled`, `moved`, `tentative`).
- The provider explicitly states that the calendar is assembled from public sources and served as-is, with **no guarantee of completeness or timing**.
- The provider states that it does not provide historical calendar data; users must build their own archive by polling.

**Attestation result:** Endpoint contract is documented. Data completeness, release-timing guarantees, independent accuracy of impact classifications, and sufficiency for XAUUSD are **NOT ATTESTED**. The API's USD/high-impact subset is not a complete inventory of all events capable of moving gold. A clean response or empty event list is not proof that no market-moving event exists.

## 2. Official primary-source cross-checks

The following primary sources publish schedules for their own releases. They provide authoritative schedules within their respective scopes, but they are separate calendars and do not collectively prove complete coverage of every USD or gold-moving event.

| Source | Verified scope | Evidence |
|---|---|---|
| U.S. Bureau of Labor Statistics (BLS) | Its own scheduled statistical releases; its dissemination page identifies seven PFEI series and says the public schedule is published in advance. | https://www.bls.gov/about-bls/dissemination.htm |
| BLS Employment Situation | Official employment report schedule, including dates/times for 2027. | https://www.bls.gov/schedule/news_release/empsit.htm |
| BLS CPI | Official CPI release schedule, including dates/times for 2027. | https://www.bls.gov/schedule/news_release/cpi.htm |
| U.S. Bureau of Economic Analysis (BEA) | BEA's own release schedule, including 2027 GDP, personal income/outlays and trade releases. | https://www.bea.gov/news/schedule/next-year |
| U.S. Census Bureau | Census economic-indicator release schedule. | https://www.census.gov/economic-indicators/calendar-listview.html |
| OMB / Office of Information and Regulatory Affairs | Principal Federal Economic Indicators schedule for 2027; directs users to issuing agencies for further information. | https://www.whitehouse.gov/wp-content/uploads/2026/10/FY2027-PFEI.pdf |

These schedules do not by themselves cover every Federal Reserve communication, Treasury announcement, unscheduled policy statement, geopolitical event, non-US event, or other catalyst relevant to gold. Some agency pages are human-readable schedules, not a unified machine-readable feed with a common schema and guaranteed update latency. A raw-source snapshot collector is implemented and has archived one successful four-source snapshot; event extraction, multi-agency reconciliation and an independent completeness monitor remain unimplemented.

## 3. Official-source raw snapshot pipeline (implemented; not a trading feed)

A read-only archiver now fetches and retains the raw BLS, BEA, Census and OMB 2027 schedule documents. It validates HTTPS host allowlists, same-host redirects, response status, content type, basic HTML/PDF signatures, non-empty bodies and an 8 MB per-source cap. Each source receives a UTC fetch timestamp, declared scope, byte count, Last-Modified metadata when supplied, and SHA-256 digest. The manifest explicitly records `NO_COMPLETENESS_CLAIM`, `EVENT_EXTRACTION=NOT_IMPLEMENTED`, and `trading_clearance=NEVER_GRANTED_BY_THIS_ARCHIVE`.

The first GitHub Actions execution on 2026-12-31 completed successfully:
- Workflow run: `52949439712`.
- All four sources archived; manifest status `COMPLETE_SNAPSHOT`.
- Artifact: `friday2-official-news-source-archive-52949439712` (237,589 bytes; retained until 2027-03-31).
- Source hashes were recorded in the run log and manifest.
- The workflow is configured for manual, push and weekday schedule triggers. GitHub scheduled workflows run from the default branch; because this development PR remains unmerged, recurring scheduled execution is not yet active. Do not claim continuous monitoring until the workflow is present on the default branch and a scheduled run is verified.

This pipeline is raw-source evidence preservation only. It does not parse release events, reconcile event families, validate impact levels, detect unscheduled announcements, or authorize entries. One successful snapshot is not proof of sustained availability or complete coverage.

## 4. Existing code policy and identified risk

The current adapter in `friday2_news.py` requests USD/high-impact events and applies 30-minute pre/post windows. Those filters and buffers are code defaults, not independently validated XAUUSD risk policy. Provider confidence classifications are not independently audited. The adapter's `CLEAR` means only that no matching event was found in the returned provider payload and configured window; it must not be interpreted as comprehensive news clearance.

The prior global risk gate accepted a fresh `CLEAR` status without a separate coverage-attestation signal. That created a path where a single incomplete provider could be treated as sufficient if a caller supplied `session_status="OPEN"`.

**Code hardening applied:** `assess_global_risk()` now defaults `news_coverage_attested=False` and refuses to authorize new entries unless the caller explicitly supplies a boolean attestation. Current preview and replay call sites do not supply that attestation, so they remain blocked. This is intentional. The parameter is a guardrail, not evidence: it must not be set to true until the source coverage is independently established and documented.

## 5. Required evidence before news coverage can be attested

1. Define the event universe relevant to XAUUSD, including USD macro releases, Federal Reserve decisions/speeches, Treasury announcements and other explicitly justified catalysts.
2. Establish authoritative source ownership for each event family and document update latency, timezone, revisions, cancellations and unscheduled-event handling.
3. Build a source reconciliation process that fails closed on missing, stale, contradictory or malformed source data.
4. Retain timestamped snapshots and source provenance to measure actual coverage and latency over a representative observation period.
5. Independently compare the aggregator against primary-source schedules and post-release records; quantify omissions, timing errors and classification disagreements.
6. Validate event selection and pre/post buffers against documented risk requirements and out-of-sample research. Do not assume 30/30 minutes is optimal.
7. Add deterministic tests for stale sources, missing source families, moved/cancelled/tentative events, duplicate events, UTC/DST boundaries, source disagreement and empty-but-incomplete feeds.
8. Record reviewer, evidence artifacts, approval scope and next review date before changing the default attestation guard.

## 6. Current decision

- ShowMyTrades endpoint contract: **CONTRACT VERIFIED**.
- ShowMyTrades completeness/timing guarantee: **NOT ATTESTED** (provider explicitly disclaims it).
- Official BLS/BEA/Census schedule pages: **CONTRACT VERIFIED within each agency's own published scope**.
- Comprehensive multi-agency XAUUSD news coverage: **UNAVAILABLE / NOT ATTESTED**.
- USD-only/high-impact selection and 30/30-minute buffers: **NOT ATTESTED**.
- Historical news archive for replay: **UNAVAILABLE**.
- New-entry authorization from news status: **BLOCKED until independent coverage attestation**.

No paid provider or paid subscription has been introduced. No API keys or secrets are required by the existing free feed. Do not weaken the fail-closed gate merely to obtain a non-blocked scanner result.
