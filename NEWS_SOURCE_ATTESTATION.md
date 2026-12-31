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
| U.S. Census Bureau | 2027 economic-indicator list-view schedule; it provides event dates and clock times but does not state a general timezone. | https://www.census.gov/economic-indicators/calendar-listview.html |
| Census Foreign Trade schedules | Exact Eastern-time rules for FT900 trade releases (8:30am), Advance Economic Indicators releases (8:30am), and FT900a preliminary steel imports (10:00am). | https://www.census.gov/foreign-trade/schedule.html |
| OMB / Office of Information and Regulatory Affairs | Principal Federal Economic Indicators schedule for 2027; directs users to issuing agencies for further information. | https://www.whitehouse.gov/wp-content/uploads/2026/10/FY2027-PFEI.pdf |
| IETF RFC 5545 | iCalendar recurrence and VTIMEZONE component semantics; used to distinguish timezone transition RRULEs from event recurrence properties. | https://www.rfc-editor.org/rfc/rfc5545.html |

These schedules do not by themselves cover every Federal Reserve communication, Treasury announcement, unscheduled policy statement, geopolitical event, non-US event, or other catalyst relevant to gold. They remain separate agency schedules, not a unified calendar with guaranteed completeness or update latency. The snapshot pipeline extracts limited source facts from the official BLS iCalendar, BEA schedule table, Census list-view calendar and OMB PFEI PDF, while retaining raw source documents and hashes.

## 3. Official-source raw snapshot pipeline (implemented; not a trading feed)

A read-only archiver now fetches and retains five raw sources: the BLS 2027 HTML schedule, BLS official iCalendar feed, BEA 2027 schedule, Census economic-indicator calendar and OMB 2027 PFEI PDF. It validates HTTPS host allowlists, same-host redirects, response status, content type, basic HTML/PDF/iCalendar signatures, non-empty bodies and an 8 MB per-source cap. Each source receives a UTC fetch timestamp, declared scope, byte count, Last-Modified metadata when supplied, and SHA-256 digest. The manifest explicitly records `NO_COMPLETENESS_CLAIM` and `trading_clearance=NEVER_GRANTED_BY_THIS_ARCHIVE`.

The first GitHub Actions execution on 2026-12-31 completed successfully:
- Workflow run: `52949439712`.
- All four sources archived; manifest status `COMPLETE_SNAPSHOT`.
- Artifact: `friday2-official-news-source-archive-52949439712` (237,589 bytes; retained until 2027-03-31).
- Source hashes were recorded in the run log and manifest.
- The workflow is configured for manual, push and weekday schedule triggers. GitHub scheduled workflows run from the default branch; because this development PR remains unmerged, recurring scheduled execution is not yet active. Do not claim continuous monitoring until the workflow is present on the default branch and a scheduled run is verified.

### Limited extraction and reconciliation (implemented; still not a trading feed)

The BLS iCalendar parser extracted 309 events from the verified archive run. Inspection of the archived raw `.ics` found 309 `VEVENT` components, all with explicit `DTSTART`; there were zero event-level `RRULE`, `RDATE` or `EXDATE` properties. The two `RRULE` properties in the file belong to the `VTIMEZONE` component's STANDARD/DAYLIGHT daylight-saving transitions, not recurring economic releases. The parser now validates the exact `US-Eastern` transition definition (second Sunday in March / first Sunday in November with the published offsets) before mapping it to `America/New_York`; local timestamps are round-trip checked and ambiguous/nonexistent wall times fail closed. Any future event-level recurrence or exception property causes extraction to return `UNAVAILABLE` until recurrence expansion is implemented. The feed's own scope remains only most BLS national-office releases.

The BEA parser extracted 50 rows, including three rows marked “To Be Announced”; those retain an unavailable date/time rather than receiving an invented timestamp. The current BEA 2027 schedule lists release clock times but does not identify a timezone, so all 50 BEA rows remain source-local with no UTC conversion. Historical BEA schedule documents mention Eastern time, but they are not treated as proof that the current 2027 schedule inherits that timezone contract.

The Census parser extracted 164 rows using the page's date/time sort key. It assigns America/New_York timestamps only to three exact release families whose official Census schedules explicitly say Eastern: U.S. International Trade in Goods and Services (8:30am), Advance Economic Indicators (8:30am), and preliminary U.S. steel imports (10:00am). The verified snapshot contains 36 timezone-attested Census rows and 128 rows that remain source-local with no UTC timestamp. The timezone mapping is bound to the exact official 2027 Census list-view source URL; other URLs or mismatched release times do not receive an attestation.

A provenance-preserving reconciliation artifact from the initial parser snapshot contained 523 records across BLS, BEA and Census. The OMB parser was subsequently added and independently exercised against the live official PDF. It uses pinned `pdfplumber==0.11.11`, requires at least four pages, six month-header tables and 100 extracted dated rows, preserves PDF page/table provenance, validates month/day values, and reads the PDF's release-time footnotes. Footnote 1 is retained as 12:00 and footnote 2 as 15:00; the EIA holiday-adjustment footnote 6 is preserved without inventing a fixed release time. OMB times remain source-local with timezone and UTC timestamp unset.

The earlier OMB-only parsed snapshot reconciled 912 records across BLS 309, BEA 50, Census 164 and OMB 389. The subsequent FOMC parser adds a fifth event family; do not conflate the earlier 912-record total with the newer five-family result.

Latest combined archive workflow: `52960235066` (2026-12-31, development commit `a1a947144c5f81f73045626858faeb926970d785`); all eight raw official sources archived, and the archive job plus artifact upload completed successfully. Five event families were extracted: BLS 309, BEA 50, Census 164, OMB 389 and FOMC 15, for 927 records across five parsed sources. The 15 FOMC events include 14 timezone-attested regular-meeting release entries and one strategy-only meeting whose time remains unattested. Reconciliation status was `RECONCILED_AVAILABLE_SOURCES`; no possible cross-source match groups were detected. This verifies one live extraction snapshot, not sustained availability or complete coverage.

BEA timezone evidence was rechecked against the current 2027 schedule at https://www.bea.gov/news/schedule/next-year. It lists a July 7, 2027 10:00 AM data release (U.S. Trade in Services, Expanded Detail, 2026; Services Supplied Through Affiliates, 2025), while the ordinary news releases are listed at 8:30 AM. The schedule itself does not state a timezone. A separate BEA GDP release PDF identifies its next release as 8:30 a.m. EST (https://www.bea.gov/sites/default/files/2026-12/gdp3q26-3rd.pdf#page=6), but that is event-specific evidence and does not establish a general timezone for all 50 schedule rows. Therefore all 50 BEA rows remain source-local and no UTC conversion is authorized. The 10:00 AM exception also confirms that a blanket BEA 8:30 rule would be incorrect.

Census cross-check: the official 2027 list view includes both 8:30 AM and 10:00 AM releases (https://www.census.gov/economic-indicators/calendar-listview.html). The separate Quarterly Services schedule states that its releases occur at 10 AM (https://www.census.gov/services/release_schedule.html), but it does not state a timezone; this evidence does not widen the existing 36/164 Census Eastern-time attestation. Existing Census mapping remains limited to its three exact, separately documented release families.

The OMB PDF SHA-256 recorded in the earlier archive remains `20482c7a2c35871c387c0d86d77d2f63a9e1dcc53ec301b32d331845414bde20`. This verifies one live extraction snapshot, not sustained availability or complete coverage.

This pipeline is evidence preservation and limited schedule extraction only. It does not classify market impact, expand recurring rules, detect unscheduled announcements, establish complete XAUUSD event coverage, or authorize entries. One successful snapshot is not proof of sustained availability or complete coverage.

## 4. Existing code policy and identified risk

The current adapter in `friday2_news.py` requests USD/high-impact events and applies 30-minute pre/post windows. Those filters and buffers are code defaults, not independently validated XAUUSD risk policy. Provider confidence classifications are not independently audited. The adapter's `CLEAR` means only that no matching event was found in the returned provider payload and configured window; it must not be interpreted as comprehensive news clearance.

The prior global risk gate accepted a fresh `CLEAR` status without a separate coverage-attestation signal. That created a path where a single incomplete provider could be treated as sufficient if a caller supplied `session_status="OPEN"`.

**Code hardening applied:** `assess_global_risk()` now defaults `news_coverage_attested=False` and refuses to authorize new entries unless the caller explicitly supplies a boolean attestation. Current preview and replay call sites do not supply that attestation, so they remain blocked. This is intentional. The parameter is a guardrail, not evidence: it must not be set to true until the source coverage is independently established and documented.

## 5. Required evidence before news coverage can be attested

1. Define the event universe relevant to XAUUSD, including USD macro releases, Federal Reserve decisions/speeches, Treasury announcements and other explicitly justified catalysts.
2. Establish authoritative source ownership for each event family and document update latency, timezone, revisions, cancellations and unscheduled-event handling.
3. Build a source reconciliation process that fails closed on missing, stale, contradictory or malformed source data.
4. Continue timestamped snapshots and source provenance over a representative observation period; one successful run is not enough to establish availability or latency.
5. Independently compare the aggregator against primary-source schedules and post-release records; quantify omissions, timing errors and classification disagreements. The current 523-record reconciliation is a first snapshot only.
6. Validate event selection and pre/post buffers against documented risk requirements and out-of-sample research. Do not assume 30/30 minutes is optimal.
7. Add deterministic tests for stale sources, missing source families, moved/cancelled/tentative events, duplicate events, UTC/DST boundaries, source disagreement and empty-but-incomplete feeds.
8. Record reviewer, evidence artifacts, approval scope and next review date before changing the default attestation guard.

## 6. Current decision

- ShowMyTrades endpoint contract: **CONTRACT VERIFIED**.
- ShowMyTrades completeness/timing guarantee: **NOT ATTESTED** (provider explicitly disclaims it).
- Official BLS/BEA/Census schedule pages: **CONTRACT VERIFIED within each agency's own published scope**.
- Comprehensive multi-agency XAUUSD news coverage: **UNAVAILABLE / NOT ATTESTED**.
- USD-only/high-impact selection and 30/30-minute buffers: **NOT ATTESTED**.
- One timestamped official-source snapshot and limited BLS/BEA/Census extraction: **VERIFIED FOR THAT RUN ONLY**.
- Census timezone: **PARTIALLY ATTESTED** for 36/164 rows across three exact release families; remaining 128 are source-local.
- BEA timezone: **NOT ATTESTED** for the current 2027 schedule; all 50 rows remain source-local.
- OMB PFEI event extraction: **IMPLEMENTED AND VERIFIED FOR ONE LIVE SNAPSHOT (389 rows)**; timezone/UTC conversion and impact classification remain unavailable.
- BLS event recurrence: **NO RECURRING VEVENTS IN VERIFIED SNAPSHOT**; timezone transition RRULEs are validated. Future event-level recurrence properties fail closed pending expansion support.
- Historical news archive suitable for replay / coverage-latency study: **UNAVAILABLE**.
- New-entry authorization from news status: **BLOCKED until independent coverage attestation**.

No paid provider or paid subscription has been introduced. No API keys or secrets are required by the existing free feed. Do not weaken the fail-closed gate merely to obtain a non-blocked scanner result.


## 7. Additional primary-source coverage review — Federal Reserve and U.S. Treasury (2026-12-31)

This review adds source ownership evidence and explicitly does **not** expand the parser, event filters, or trading clearance.

### Federal Reserve / FOMC

- Current official FOMC calendar: https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
- Latest revised 2027 schedule announcement located: https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm (published 2026-11-12).
- The revised announcement lists 2027 meetings on Jan 26-27, Mar 16-17, Apr 27-28, Jun 8-9, Jul 27-28, Sep 14-15, Oct 26-27 (strategy discussion only), and Nov 16-17. It states that the policy decision is announced as usual on the second day except for the October strategy-only meeting.
- The current calendar says meeting dates are tentative until confirmed at the immediately preceding meeting. Therefore the schedule is mutable and must be re-fetched/reconciled before each event; a static annual snapshot is not sufficient.
- The existing five-source parser snapshot already extracted 15 FOMC records: 14 regular-meeting release entries with timezone attestation and one strategy-only meeting whose time remains unattested. This review does not independently re-validate the parser's 15-record contents or authorize additional timestamp assumptions.
- Scope limitation: FOMC calendar does not cover all Federal Reserve speeches, testimony, unscheduled statements, emergency meetings, or every Federal Reserve Bank communication. These remain outside current extraction coverage.

### U.S. Treasury

- Official Treasury securities announcements/results hub: https://treasuryauctions.gov/auctions/announcements-data-results/
- Official Treasury securities page: https://www.ustreas.gov/policy-issues/financing-the-government/treasury-marketable-and-non-marketable-securities/
- Treasury auction announcement records include the security, offering amount, auction date, issue date, maturity and bidding terms. The tentative auction schedule is published with the quarterly refunding process and may be revised; the auction hub also identifies upcoming announcements and results.
- Treasury Fiscal Data upcoming-auctions dataset: https://fiscaldata.treasury.gov/datasets/upcoming-auctions/treasury-securities-upcoming-auctions . The dataset description says it provides announcement date, auction date and issue date for upcoming weekly Treasury marketable securities; it is updated as needed. This is a useful structured discovery source, but does not by itself establish complete coverage of Treasury policy announcements, refunding communications, debt-management statements, or exact market-impact windows.
- Treasury Fiscal Data release calendar: https://fiscaldata.treasury.gov/release-calendar/ . It displays estimated release dates/times and its page notes local-time display behavior; event-level timezone and source ownership must be preserved rather than inferred from the viewer display.
- **Implementation status:** these Treasury sources are reviewed as candidate primary-source families only. No Treasury parser, normalized events, timezone conversion, market-impact classification, completeness guarantee, or trading gate has been implemented or attested. They must remain UNAVAILABLE to the news clearance decision until source snapshots, schema validation, reconciliation, revision/cancellation handling, and tests exist.

### Decision from this review

- FOMC: primary schedule source verified within the FOMC meeting/statement scope; dates are explicitly tentative and require refresh. Existing parser snapshot remains a one-run extraction only.
- Treasury auctions: official discovery/announcement sources identified; structured coverage and exact event-time semantics are not yet attested for F.R.I.D.A.Y.
- Overall XAUUSD news coverage remains **UNAVAILABLE / NOT ATTESTED**. Do not set `news_coverage_attested=True`, alter USD/high-impact filters, or change the 30/30-minute defaults based on this review.


## 8. U.S. Treasury Fiscal Data API migration and coverage review (2026-12-31)

**Official evidence reviewed:**
- Upcoming Auctions dataset: https://fiscaldata.treasury.gov/datasets/upcoming-auctions/treasury-securities-upcoming-auctions/
- Updated Upcoming Auctions table: https://fiscaldata.treasury.gov/datasets/upcoming-auctions/treasury-securities-upcoming-auctions-updated/
- Treasury Auctions dataset: https://fiscaldata.treasury.gov/datasets/treasury-securities-auctions-data/
- Treasury API documentation: https://fiscaldata.treasury.gov/api-documentation/
- Treasury schema/migration notice: https://fiscaldata.treasury.gov/featured-content/treasury-auctions-data-updates-enhancements/

**Verified source contract and limitations:**
- Upcoming Auctions describes marketable-security announcement, auction and issue dates. Its metadata says the dataset is released **as needed**, not on a fixed daily cadence.
- The dataset exposes both the legacy `/v1/accounting/od/upcoming_auctions` endpoint and updated `/v1/accounting/od/upcoming_auctions_v2` endpoint. The updated table has its own field dictionary; do not assume the legacy and updated field names or row coverage are interchangeable.
- Treasury's migration notice says the new APIs cover data beginning October 1, 2026, historical data was to be added later, and old APIs were expected to remain available until spring 2027. This creates a documented historical-coverage and migration risk; the live endpoint's current backfill status must be rechecked before any historical use.
- Fiscal Data API documentation says responses use GET, require no API token, and return field values as strings, including null values represented as the string `"null"`. Consumers must validate and parse types explicitly; truthiness or native-null assumptions are unsafe.
- Treasury Securities Auctions Data is a separate, broader announced/auctioned-securities dataset with a different schema and endpoint family. It must not be conflated with the Upcoming Auctions feed.
- The release calendar provides estimated release dates/times, not a guarantee that a particular record is already published. Its displayed time behavior is local to the viewer's operating-system configuration; that does not attest the timezone of individual auction event dates.

**F.R.I.D.A.Y. decision:** Treasury sources are now identified and their API migration/schema risks documented, but no Treasury parser, normalized event contract, timestamp/timezone conversion, change/cancellation reconciliation, historical completeness, market-impact classification, or source-freshness SLA has been implemented or attested. Auction dates are not equivalent to macroeconomic release timestamps and must not be assigned an invented clock time. Treasury news coverage remains **UNAVAILABLE / NOT ATTESTED** for trading decisions. Do not change USD/high-impact filters, blackout buffers, or entry authorization based on this review.

## 9. Independent source re-check — 2026-12-31

A fresh read of the provider's current official API documentation was performed on 2026-12-31:
- https://showmytrades.com/docs/api/economic-calendar
- https://showmytrades.com/legal/terms-of-service

The current API documentation adds useful provenance fields and operational behavior: confidence values (official, sources_agree, single_source, sources_disagree), event states (scheduled, moved, tentative), stable event IDs, and a changes endpoint for newly seen, moved and cancelled events. It also states the calendar is assembled from public sources, cached, and supplied as-is. The same documentation explicitly says there is no guarantee of completeness or timing; its terms additionally disclaim accuracy, completeness, timeliness, synchronization and uninterrupted availability.

This is an improvement in observable provenance and change tracking, but it does not close the coverage gap. The current F.R.I.D.A.Y. adapter requests only USD + high impact and consumes the calendar response; it does not yet reconcile all event families against each publisher's primary schedule, persist and replay the provider changes feed, or independently validate the provider's impact/confidence classifications. The provider's confidence=official label is provider metadata, not a substitute for our independent source reconciliation.

Primary-source schedule pages remain scoped to their own agencies and release families. Examples include:
- BEA release schedule: https://www.bea.gov/news/schedule/full
- Federal Reserve calendars: https://www.federalreserve.gov/newsevents/calendar.htm
- BLS release calendar: https://www.bls.gov/schedule/news_release/

No single primary source covers the full universe of USD events and unscheduled gold-moving catalysts. The exact event universe, source-family coverage, revision/cancellation reconciliation, unscheduled-event handling, and strategy-specific protection windows remain unverified.

**Decision remains unchanged:** provider contract CONTRACT VERIFIED; source completeness and timing NOT ATTESTED; comprehensive XAUUSD news gate UNAVAILABLE / BLOCKED. A provider CLEAR result is only a statement about its returned payload and configured filter. It must not authorize entries. No attestation flag may be enabled from this documentation review alone.