# Methodology and corrections policy

English | [日本語](methodology.md)

## About this document

This document explains what Delay Dashboard ("the Service") computes its figures from and by which rules. It also sets out how errors in the figures are reported and corrected, and how the method changes.

- **Readers**: people who read, cite or check the Service's figures. It is written mainly for researchers, students, journalists and others who compare feeds to study delays. An operator named in the figures can also report an error through the contact in [Reporting errors and takedown](#reporting-errors-and-takedown).
- **Version**: each CSV fetched with "Download CSV", each council report and each delay record carries the method version (for example `2026.11.4`; see [Definition stamp](#definition-stamp)). On the Delays by route table, Export → "CSV (.csv)" is the "Download CSV". The text describes the current version. What each version changed is in the [Changelog](#changelog) at the end.
- **Language**: the Japanese version is [methodology.md](methodology.md). Where the two differ, the Japanese version is authoritative.
- **Implementation detail**: the developer-facing explanation is [DELAY_ANALYSIS.md](../DELAY_ANALYSIS.md).

## Data

### Sources and licences

The Service uses only the GTFS (timetable) and GTFS-Realtime feeds the operators publish. It uses nothing from the operators' internal systems.

| Operator | Source | Licence | Poll interval |
|---|---|---|---|
| 青森市バス (Aomori City Bus) | 青森市企業局交通部, 「青森市営バス路線情報」 and 「【リアルタイム情報】青森市営バス路線情報」 (the realtime data fetched from the Public Transportation Open Data Center's public API) | CC BY 4.0 | 30 s |
| 広島電鉄, 広島バス, 広島交通, 芸陽バス, 備北交通, エイチ・ディー西広島, フォーブル, JRバス中国, ささき観光, 呉市生活バス, 廿日市市自主運行バス, おのみちバス, 朝日交通 | 公益社団法人広島県バス協会 (Hiroshima Bus Association), 「広島県バス協会GTFSオープンデータサイト」 | CC0 | 60 s |

The sources are credited in the app's data-sources section, in the preamble of each "Download CSV" file and at the end of each printed page.

### How the data is collected

- **Realtime data**: a collector server polls each operator's TripUpdates at the interval above and keeps every poll.
- **Timetables**: fetched once a day, each version kept.
- **Two paths for observations**:
  - **Archive**: every poll the collector made.
  - **Live**: only what the app received in real time, which is sparser than the archive.
  - The figures' stamp records, for each day, which path its figures came from ([Definition stamp](#definition-stamp)).
- **Dates and times**: all are Japan Standard Time (JST).

### Value basis and validation status

Every figure the Service produces is computed from **the delay the operator's feed last predicted for each stop**.

- It is not an observation of the bus passing the stop.
- The Service does not compute the delay. It is the feed's own value, which the Service collects and aggregates.
- The figures' stamp names the value basis as feed prediction (`feed_prediction`).

The gap between the predictions and actual service is checked by reconstructing stop passage times from vehicle positions (VehiclePositions). Each operator's status is as follows.

| Operator | Validation status |
|---|---|
| 広島電鉄, 広島バス, 広島交通 | Validated. The predictions differ from the observed passage times, and the gap between the on-time rate from predictions and the one from observations differs by operator. Position collection continues. |
| Every other operator | Not validated. No positions are collected. |

This gap differs by operator and cannot be seen in an operator's own data. The agency comparison screen therefore ranks no operator on prediction-based figures ([Comparability conditions](#comparability-conditions)). Read every operator's figures as predictions. The comparison procedure is in [docs/features/prediction-validation.md](features/prediction-validation.md).

### Feed quality

Each operator gets a monthly feed-quality scorecard, shown in its entry on the admin pages (from method `2026.11.5`). Each month gives these figures:

- **Trips reported**: the share of the timetable's planned trips for which the feed reported a plausible departure. The rule is the same as for coverage in the [Comparability conditions](#comparability-conditions).
- **Stop events reported**: the share of the stops the planned trips call at that the feed reported. Each stop counts on the day its departure counts on ([Service day and time](#service-day-and-time), from method `2026.11.13`). A report received long after the departure does not count ([Reports received after the departure](#reports-received-after-the-departure), from method `2026.11.14`).
- **Message age**: the median and 95th percentile of the time a poll was captured minus the feed header's timestamp. A poll imported from the archive is timed by the start time in its file name; a poll whose file name has no time is left out and counted (from method `2026.11.8`).
- **Polls over 65 s**: of the polls message age measures, the share whose message was more than 65 seconds old when captured. It also catches a frozen header too brief to move the 95th percentile (from method `2026.11.12`).
- **Implausible readings**: the share of reports dropped under [Excluding implausible values](#excluding-implausible-values).
- **Field coverage**: the share of reports carrying each of four fields, given separately and never combined:
  - the stop ID (`stop_id`)
  - the arrival delay (`arr_delay`)
  - the trip's status (the trip's `schedule_relationship`)
  - the stop's status (the stop's `schedule_relationship`)
- **Poll success**: of the polls the collector should have made during planned service, the share it recorded (from method `2026.11.17`).
- **Outage minutes**: the time in planned service in which nothing arrived from the feed. Outages of the feed and of the collector itself are counted apart (from method `2026.11.17`).

Poll success and outage minutes are counted as follows, and neither affects the grade.

- **Days**: from the operator's first observed day to the newest day any listed operator has observations for, each day whose service hours the timetable in force that day gives. Service hours run from the first planned departure to the last planned arrival, within the service day. Time on any calendar day (JST) that holds a poll from the live path is left out. Once the archive arrives it replaces that day's live polls entirely, and the live path receives only one poll in every few, so the gaps on a day that keeps live polls are there by design.
- **Polls**: a poll is timed as for message age, an archived poll by its file name and a live one by its stored capture time, and each distinct time counts once. A poll that returns nothing stores no row, so a feed with nothing to say also leaves gaps. Only gaps inside planned service count, because there an empty feed is itself a fault.
- **Interval**: the month's median gap between consecutive polls inside service hours.
- **Poll success**: the polls recorded inside service hours divided by the service time over the interval, capped at 100%.
- **Outage**: a gap inside service hours longer than 5 minutes and longer than 3 intervals, including the gap from the start of service to the first poll and from the last poll to the end of service. The longest outage is the longest single gap.
  - An outage counts from one interval after the last poll, when the next poll was due, or from the start of service if that is later.
  - A few missed polls in a row are a slow response or a retry, not an outage that needs action. The 3-interval rule keeps a slowly polled feed from being charged with an outage for one or two missed polls.
- **Ours or the feed's**: time in an outage during which no other listed operator was polled for more than 5 minutes is time the collector was down. It is counted separately as our outage, not as the operator's.
  - Late at night, when every other feed is empty too, a gap can read as ours.
  - In a month with an outage but no other operator polled, it is unknown whose outage it was, so both are left empty.

A figure the feed or the Service cannot supply is left empty with a reason, never shown as 0. Trips reported and the implausible share also appear in each figure's [definition stamp](#definition-stamp), for that figure's period. Full definitions of the figures other than poll success and outage minutes are in [DELAY_ANALYSIS.md's "Feed-quality scorecard"](../DELAY_ANALYSIS.md#feed-quality-scorecard).

Each month is graded A to F from these figures by four criteria. Each criterion passes or fails on its own, and a value exactly at a threshold passes. The exception is the arrival-delay band in field coverage, which excludes both ends, so 0% and 50% fail. The implausible share is judged rounded to one decimal place, as in the comparability conditions; every other figure is judged as shown.

| Criterion | Passes when | Basis |
|---|---|---|
| Trips reported | at least 95% | Cal-ITP's realtime completeness standard (at most 5% of planned trips missing). Over 100% passes. The 70% in the [Comparability conditions](#comparability-conditions) answers a different question: whether delays can be ranked |
| Polls over 65 s | at most 5% | Cal-ITP's freshness standard and warning W008 of the MobilityData GTFS-RT validator, with Cal-ITP's 5% as the tolerance |
| Implausible readings | at most 5% | The same condition as in the [Comparability conditions](#comparability-conditions) |
| Field coverage | the stop ID and both statuses on at least 99% of reports, and the arrival delay on some but fewer than half of them | The same rule that checks whether a feed sends the fields the Service's figures need. A feed that puts the arrival delay on every report is not sending the arrival estimates for some stops that the Service reads, so it does not pass |

- A month meeting all four criteria gets an A. Each missed criterion drops it one letter, to B, C and D, and a month missing all four gets an F.
- Each missed criterion is shown with the figure it was judged on; for field coverage, each field that fell short.
- A month lacking a figure a criterion needs is not graded by guesswork. It is shown as ungraded, with the reason.
- Stop events reported and the message-age median and 95th percentile are shown beside the grade but do not affect it.
- The thresholds start from those of Cal-ITP, the California programme that publishes each operator's GTFS quality monthly.
- The grade is computed from the stored figures under the current thresholds each time it is shown. Changing a threshold changes no aggregate, so the method version stays the same. A threshold change is announced by rewriting this section.
- **Shown to admins only.** It never appears on a reader's screen.

Each day, MobilityData's GTFS Realtime validator also checks one hour of each operator's archived trip updates (the polls from 09:00 to 10:00 JST) against the newest timetable stored by that day. For each operator and day it records how many times each rule fired and in how many polls. The validator has no numbered releases, so each record names the image digest that ran, its source revision and its jar checksum. The validator's counts do not affect the grade.

- The validator skips a poll identical to the one before it. A feed that stops changing is checked only on its first unchanged poll, when the header is usually still fresh, so W008 (header older than 65 seconds) undercounts frozen feeds. Freshness is judged by "Polls over 65 s" above.
- E022 (stop times not increasing from one stop to the next, which also fires when two stops share a time), E039 (`is_deleted` in a full dataset), W001 (no timestamp on a trip update) and W002 (no vehicle ID) come from how the feed vendor's platform writes the feed, not from the operator's service.
- W007 (header timestamps more than 35 seconds apart between polls) fires whenever the collector polls less often than every 35 seconds, whatever the feed does.

## Processing

Under each rule's heading is the method version that introduced it.

### Deduplication and withdrawal

(deciding by the last report: `2026.11.0`; withdrawal by a cancellation or skip: `2026.11.4`)

A feed sends its prediction for the same trip and stop many times. For each trip, stop and service day, the stop's departure is therefore decided by **the last report received** of these:

- A report of a delay in the plausible range: the stop departed with that delay.
- A report that the trip was cancelled (`CANCELED`) or the stop skipped (`SKIPPED`): the stop had no departure. Earlier predictions are withdrawn, and a prediction received afterwards restores the departure.

A report with neither a delay nor a cancelled or skipped status counts neither way, and the report before it stands.

**A trip not run** is a trip where either:

- its last status is `CANCELED`; or
- every stop with a reported delay or status was last reported `SKIPPED`.

A trip that skipped only some stops ran. A trip reported cancelled without listing any stop also counts as not run. Such a cancellation is handled as follows.

- It withdraws earlier predictions at the stops the timetable gives the trip whose scheduled departure had not yet come when the cancellation arrived. Stops whose scheduled departure had passed keep their departures (`2026.11.6`).
- The cancellation carries no delay, so the scheduled time decides. If a late-running trip is cancelled after a stop's scheduled departure but before its delayed departure, that stop's last prediction stands.
- The departure times are those of the service day the trip's first departure falls in. A cancellation received just before 04:00 for a trip leaving just after 04:00 cancels the next service day's trip. It withdraws only the stops whose reports fall under that service day; a later report, closer to their departure, withdraws the rest.
- A report for a stop with no time falls under the service day it was received on. A cancellation stored as the trip's own record, with no stop, carries the trip's last scheduled departure, so it falls under the trip's service day.

A trip whose last status is `CANCELED` counts as not run even if it was cancelled partway through, or reported cancelled after its last stop. This holds only when the cancellation was received within 130 minutes of the trip's last scheduled departure ([Reports received after the departure](#reports-received-after-the-departure), from method `2026.11.14`).

### Excluding implausible values

(`2026.11.0`)

A report with a delay over 120 minutes (7,200 seconds), early or late, is dropped before deduplication. Such values come from things like a stalled feed resending the same prediction, not from real delays. A dropped report counts in neither delay nor on-time figures, so the stop's departure is decided by earlier reports. The share of dropped reports is one of the comparability conditions.

### Reports received after the departure

(`2026.11.14`)

A report received more than 130 minutes after the stop's scheduled departure is not used. The stop's departure is decided by reports received before then.

- **Why 130 minutes**: the last report of a departure within the 120-minute range arrives within 120 minutes of the scheduled departure. Feeds drop a stop within minutes of its departure, so 10 minutes are added for that.
- **Why such reports are not used**: some feeds list a trip again hours after it finished, with a different delay. Left in, that value would replace the stop's last genuine report.
- A stop with only such late reports has no departure, and does not count as reported in stop events reported.
- **Cancellations that list no stop**: the same 130 minutes are measured from the trip's last scheduled departure that day. A cancellation received after the trip finished does not make it a trip not run. The cancellation of a trip none of whose stops was reported still counts.
- **Reports for stops whose scheduled departure is unknown** still count. These are reports for trips not matched to the timetable, and from feeds whose scheduled time is the trip's first departure rather than the stop's.
- The implausible share and message age count every report.

### Service day and time

(`2026.11.0`; after-midnight times: `2026.11.1`; the day a departure counts on: `2026.11.13`)

- **Service day**: changes at 04:00 JST. A trip running from 23:40 to 00:30 falls in one service day.
- **The day a departure counts on**: its trip's service day, that is, the day of its scheduled departure, not the day the report was received.
  - A feed may predict a post-04:00 departure before 04:00, and may report a late-night departure after 04:00. Each departure counts once, on its own day.
  - A report counts toward the service day before or after the one it was received on when that day's scheduled departure is within four hours of it. Only reports received between 00:00 and 08:00 can qualify.
  - A report with no scheduled time stays on the day it was received. The implausible share counts each report on the day it was received.
- **Hours**: a departure scheduled at 24:00 or later counts under its service day's hour 24, 25 and so on. Time bands such as morning and evening follow the clock time (24:30 is late night).

### Matching the timetable

(`2026.11.3`)

Each observation is linked to the timetable in force on its service day: the newest loaded timetable whose validity period covers that day. The validity period is `feed_info`'s dates, or else `calendar`'s.

- A timetable published before it takes effect is never applied to the previous day's observations.
- A day no known timetable covers keeps the timetable its observations were ingested against.
- Figures read from the aggregates and figures computed directly from the observations (such as time-band filters) follow the same rule.
- The stamp names each timetable version in force over the period and how many days it covered.
- **Content hash**: where the timetable archive knows a version's contents, a short content hash is added: the first eight characters of a fingerprint computed from the timetable's contents.
  - Versions with the same hash have the same contents, even under different names. A version fetched again under the same name with changed contents gets a different hash.
  - A version whose contents the archive does not know shows no hash.
  - For figures from the aggregates, the hash appears only when the aggregates were built from those contents. After a version is refetched with changed contents, no hash appears until the aggregates are rebuilt.

### Where the observations came from

(`2026.11.2`)

Each day's observations are counted by path, archive or live. The path with most of the day's observations is that day's source. This rule changes no delay or on-time figure.

### Rebuild record

When the method changes, every aggregate it affects is rebuilt over all past days whose raw observations are still kept. Figures exported under an earlier version may therefore differ from today's for the same period. Days past the retention period, whose raw observations are gone, are not rebuilt and keep the figures of the method they were built with. An export covering such days names that method.

When a rebuild rewrites the aggregates behind the operator-wide on-time rate and average delay, the following is recorded for each operator and shown in the run history on the admin pages:

- the operator-wide on-time rate and average delay over the rebuilt days, before and after the rebuild
- the on-time definition used

## Metrics

### On-time definition

| Name | On time when | Used |
|---|---|---|
| `standard_m1_p5` (industry standard) | no more than 1 minute early and no more than 5 minutes late | by default, on every screen and export |
| `legacy_60s` (legacy) | any early departure, and no more than 1 minute late | only when asked for |

- A request may also give its own early and late tolerances in seconds. A window equal to a named one is called by that name; any other is called `custom`.
- Choosing a definition changes no aggregate, so it is not a new method version. A figure is identified by its method version and its on-time definition together, and the stamp names both.

### Main metrics

An "observation" here is one departure: one trip, at one stop, on one day. It is not a count of trips.

| Metric | Computed as |
|---|---|
| On-time rate | departures within the on-time window ÷ observations |
| Average delay | sum of delays ÷ observations, with early departures counted as negative |
| Median, 90th percentile | from the distribution of observed delays |
| Early-departure rate | the share of observations that left earlier than the definition's early tolerance. Under a definition that counts every early departure as on time, the share more than 1 minute early |
| Share more than 5 minutes late | the share of observations more than 5 minutes late, whatever the on-time definition |
| Service delivered | (planned trips − trips not run) ÷ planned trips. Planned trips are the trips the timetable in force that day plans |
| On-time rate interval (used by the comparability conditions) | the 95% Wilson interval. Stops on the same trip run late together, so the sample size is the number of trips, not of observations |

Service delivered is shown only for operators whose feed is confirmed to be able to report cancellations and that reported at least one trip not run in the 90 days up to the period's last day (or within the period, if it is longer). Otherwise it is shown as "—" with the reason.

A route's service delivered is the same ratio over that route's trips. A trip not run counts under the route its latest report names, so the route figures add up to the operator's. Planned trips come from the per-route split saved each day, or from the timetable loaded now. A period that includes a day from before the per-route split was saved shows no route figure.

The performance standards judge only routes with at least 100 planned trips and 100 observations.

**Headway metrics**: a route is high-frequency on a day when, in the timetable in force that day, both of these conditions hold (from method `2026.12.1`). Both are judged on the scheduled gaps between consecutive departures at each of the route's stops. There are two conditions so that a route frequent only in a short morning burst, one rush hour or late at night is not classed with a route frequent all day.

- Gaps of 12 minutes or less make up at least half of the total scheduled gap time, with the gaps of all stops added together. A rider arriving at a random moment in the route's day then has at least an even chance of landing in a short gap.
- At the median stop, departures run at five or more an hour for at least three hours in a row. For each stop, the longest run of consecutive hours with five or more departures each is counted on the service day's clock (hours from 24:00 continue the same day). A stop with no such hour counts 0 hours. The median of these over the route's stops must be at least 3 hours.

Both conditions leave out each trip's last stop, as described below. Every other stop counts, however few trips call there: in the first condition with all its gap time, and in the second as one of the route's stops. Two trips leaving the same stop in the same second count as one departure.

- A route with no gap at all that day (for example, only one departure at each stop) is not high-frequency.
- The long-gap and bunching thresholds use the median scheduled headway.

**A trunk with branches (a known limit)**: a route is judged as a whole. A route with a frequent trunk but many infrequent branch stops is not high-frequency.

- The long gaps at branch stops count in the first condition's total gap time, and each branch stop counts as one stop in the second condition's median. A route that runs every few minutes on its trunk can therefore fail both conditions on some days.
- The actual excess waiting time and bunching are also computed over all of the route's stops together. Judging the trunk on its own would need actual figures per stop, which are not computed.

Period metrics pool the days on which a route is high-frequency:

- Actual headways: reconstructed from the departures of consecutive trips at the same stop.
- Excess Waiting Time (EWT): actual mean wait − scheduled mean wait. The scheduled side comes from each pooled day's own timetable.
- Coefficient of variation of headways.
- Long-gap rate: the share of gaps longer than 1.75 times the scheduled headway of that day's timetable.
- Bunching: the share of gaps shorter than a quarter of the scheduled headway of that day's timetable (from method `2026.11.20`). This is the definition used by the Bus Turnaround report cards. It describes a bus arriving so soon after the one ahead that it carries almost none of the waiting passengers.
  - Each day stores the number of bunched gaps and the number of gaps judged, and a period adds them up. A day whose timetable headway was not stored is not judged.
  - Days aggregated before `2026.11.20` and days past the retention period (which are not rebuilt) have no counts. For a period that includes such days, bunching is shown as "not measured", not as 0.

The median headway is computed the same way for scheduled and actual gaps. With an even number of gaps, it is the mean of the two middle gaps (from method `2026.11.9`).

Each day is judged by the timetable in force that day, not the one loaded now (from method `2026.11.10`).

- A day whose timetable headways were not stored is not judged by another timetable. It is left out, and the number of days left out is shown.
- Some days past the retention period, which are not rebuilt, were aggregated with a timetable stored before `2026.11.10` and have no total scheduled gap time. They are still classified and their gaps counted, but excess waiting time is not shown for a route whose period includes them, and the number of such days is shown.

The timetable headways for a day are computed stop by stop from every trip that the timetable's service calendar (`calendar` and `calendar_dates`) runs that day (from method `2026.12.0`). Versions before `2026.12.0` and `2026.12.1` defined high frequency, excess wait and long gaps differently. The differences are in [DELAY_ANALYSIS.md's "Method versions"](../DELAY_ANALYSIS.md#method-versions).

- Each trip's last stop is left out: no one boards there, and feeds do not report a departure there.
- Whether a stop is the last one is decided by its position in the trip. A stop that ends one trip but is mid-route for another still counts the other trip's departure.
- A day whose timetable service calendar was not stored is not judged either, and counts among the days left out.

**Dwell and running time**: a stop's actual arrival and departure are its scheduled times plus the reported delays. Dwell time is the actual departure minus the actual arrival at the same stop, counted only when the departure was reported after the arrival. Running time is the actual arrival minus the actual departure from the previous stop. Some feeds send the same value for arrival and departure delays, so how reliable this split is differs by operator.

**Running time per timetable segment**: a segment is a pair of stops that a trip calls at one after the other in the timetable in force that day. Trips on the same route through the same pair share one segment, whatever their variant. As in the split above, running time is the actual arrival at the segment's end minus the actual departure from its start.

- A trip whose departure from the segment's start the feed did not report gives no running time for that segment. This keeps a time spanning two segments, from the stop before, from counting as one segment.
- The time band is set by the scheduled departure from the segment's start.
- Median and 85th-percentile running time: from all running times observed in the period, with linear interpolation.
- Scheduled running time: the mean, over the same trips, of the scheduled arrival at the end minus the scheduled departure from the start.
- Padding: scheduled running time − median running time. Positive means slack, negative means too tight.
- Held-for-schedule rate: of the trips reaching the start on time or early, the share that dwelt more than 60 seconds longer than scheduled. Only trips whose departure was reported after the arrival, and whose next stop the feed reported, are counted.
- Terminus early-arrival rate: the share of arrivals at a trip's last stop 60 seconds or more ahead of the timetable.

When a period spans a timetable revision, only the days of the timetable in force on the period's last day are used, and that timetable is named. The values are estimates based on feed predictions ([Value basis and validation status](#value-basis-and-validation-status)), so while that remains true, no timetable revision proposals are made from them.

The "Timetable fit" tab on a route's page shows the segments for each time band. They are listed in the route's stop order, not ranked. Each run of consecutive segments, such as one direction or one branch, is shown separately.

**Slow segments** (**Why**, "Slow segments"): the running time per segment above, taken for each of the operator's stop pairs over all routes through it. It is computed per time band (by the scheduled departure from the start) and per day type (weekdays, or weekends and holidays, by the calendar).

- The period is the newest 8 complete weeks (Monday to Sunday). A week is complete once the following Monday has been aggregated, because a Sunday service day's trips after midnight are ingested with Monday's. Incomplete weeks are not used.
- For each week, the median of all running times observed on that week's matching days is taken, along with the mean scheduled running time of the same trips. If the timetable changes mid-week, only the days of the timetable in force on the last day read that week are used.
- Over the timetable: the week's median running time − the scheduled running time. It is the padding above with the sign reversed.
- **Slow week**: a week with 21 or more runs, a scheduled running time of at least 60 seconds and an excess of at least 60 seconds. Timetables are often written to the minute, and rounding alone can put nearly a minute of excess on one segment and remove it on the next, hence the one-minute floor. Segments scheduled at under a minute are mostly rounding and are not judged.
- **Segment that stayed slow**: one that was slow for at least 3 weeks in a row, counting back from the newest week. A week with no observations or too few runs breaks the streak, since it cannot show the segment stayed slow. When all 8 weeks were slow, the streak may have started earlier.
- Runs per day: the week's observed runs ÷ the days with observations. Trips the feed did not report are not counted, so this can be lower than the timetable's trip count.
- Minutes lost per day: the excess (0 if negative) × runs per day ÷ 60.
- Distance and speed: the distance is the straight line between the two stops in the timetable loaded now. It is shorter than the road, so the speed (distance ÷ median running time) reads low on winding roads. The slow-segment rule does not use the distance.
  - A road distance from the timetable's shapes would need one shape chosen per stop pair. On a loop route the stops' positions along the shape are ambiguous, so the straight line is used.

The list is ordered by how many weeks each segment has stayed slow. While the values are prediction-based estimates ([Value basis and validation status](#value-basis-and-validation-status)), they are not ranked by minutes lost per day and are not used to pick candidates for bus priority (bus lanes, transit signal priority).

Running time between neighbouring places on a corridor is also computed for each operator, with the same weeks, slow-week rule and streak ([Corridors](#corridors), "Running time between places").

### Route report card

Each route gets one grade, A to F, per calendar month (**Routes** → "Report cards", and the route's own page). It is shown to admins only. The grading rules and their sources are in [docs/features/route-report-card.md](features/route-report-card.md).

- **Issued**: a month an admin has issued is shown as issued. Its grades, definition and rules stay as they were on the issue date, even after a later re-analysis. The issue date and the number of the month's days that came from the live path are shown with it.
- **Months not issued**: computed from the metrics above over the month's days each time they are read, and marked as such.
- **Withdrawal**: withdrawing an issued card requires a reason, and the withdrawn card stays on record. The month can be issued again.
- **Class**: a route is high-frequency for the month if it was high-frequency (headway metrics above) on at least half the days the timetable in force judged. A route with no judged day takes the class from the timetable loaded now, and a route with no headway in the timetable is low-frequency.
- **High-frequency**: excess waiting time and bunching each get a grade, and the route takes the worse. An F on either is an F.
- **Low-frequency**: the on-time rate under the industry standard (`standard_m1_p5`) and the early-departure rate each get a grade, and the route takes the worse. Early departures also count in the on-time rate, but are graded twice on purpose: on an infrequent route, a passenger who arrives on time has to wait a whole headway.
- **Service delivered** caps the grade: under 95% the grade is at best D, and under 90% it is F.
- Each figure is judged rounded to one decimal place, as displayed, and a value on a boundary falls in the better grade.
- **No grade (N/A)**: checked in this order, with the reason shown.
  1. No observations in the month.
  2. The feed reports only zero delay for the route.
  3. Fewer than 100 observations (the same floor as the performance standards).
  4. The route fails the [comparability conditions](#comparability-conditions) judged on its own trips: coverage cannot be measured, under 70% of planned trips were observed, or the on-time rate's interval is wider than 3.0 points on either side. The implausible-readings condition uses the operator-wide figure, so it is not applied to routes.
- A route that passes all of these but lacks a figure its grade needs also gets no grade, and the missing figure is named. Examples: bunching not measured, a feed that has never reported a cancellation, or fewer than 100 planned trips, so service delivered is not judged. As in the performance standards, service delivered is judged only for routes with at least 100 planned trips and 100 observations. A missing figure is never treated as a pass.
- **Intervals**: shown for information only; they never change a grade.
  - Intervals are 95% Wilson intervals with the route's trips as the sample size, because stops on the same trip move together.
  - Excess waiting time and bunching use the pooled days as the unit instead. Gaps on the same day move together (one late bus bunches the next), so counting gaps would make the interval too narrow. They use a delete-one-day jackknife with the 95% Student t quantile. For bunching, the Wilson interval is taken at an effective sample size adjusted for the design effect.
  - These two intervals are not shown for a route with fewer than five pooled days.
- **What would raise it**: for each figure short of the next grade, the value needed to reach it.

Changing the grading rules changes no aggregate, so the method version stays the same. A change is announced by rewriting this section.

### A timetable's typical day

The timetable revision comparison and the planned departures at stops both read each timetable on a typical day for each day type. They use the timetables alone, not the observations.

- **Day type**: weekday, Saturday, and Sunday & holiday. Sundays and public holidays (including substitute holidays) are Sunday & holiday. Every operator is split the same way, by the date alone, so whatever is compared always lines up on the same day types. Day types on other screens follow each operator's calendar and may merge Saturday with Sunday & holiday into "weekends and holidays".
- **Typical day**: for each day type, days of that type on which the timetable is in force are picked: for weekdays, up to five each of Monday to Friday (up to 25 in all), and up to five each for Saturday and Sunday & holiday. Each section says where they are picked from. The typical day is the day that runs the same trips as the largest number of the picked days; on a tie, the one picked first. This keeps a weekday on a holiday timetable, the year-end break or a one-off service day from standing for the type.
- Days outside the timetable calendar's range (from the first to the last day the calendar names) are never picked. A day inside the range that runs no trips counts as a day with no departures. In a timetable that lists only its running days in `calendar_dates`, an unlisted day runs nothing.
- A day type with no typical day, and every day type of a timetable whose calendar was not stored, is "unknown", not 0. A day type has no typical day when no day of that type falls within the calendar's range while the timetable is in force.
- **Departure**: one scheduled departure from a stop by a trip running on the typical day. A trip's last stop is not a departure, and neither is a stop with no time.
- **Time**: the service-day time ([Service day and time](#service-day-and-time)). Departures written as 24:00 or later are read as written. Departures written literally as 0:00 to 3:59 are read as that night's 24:00 to 27:59: a 00:40 trip is the night's last, never the morning's first.

### Comparing timetable revisions

For each timetable revision, the timetables before and after are compared stop by stop (**Reports**, "Timetable revisions"). Only the timetables are used, not the observations.

- **Revision**: a day whose timetable in force ([Matching the timetable](#matching-the-timetable)) differs from the previous day's. A difference in either the contents (content hash) or the service calendar is a revision. Different names with the same contents and calendar are not.
  - Only versions whose contents and calendar the timetable archive has stored are compared. A newly loaded timetable is compared once the next aggregation run has stored it.
- **Typical day**: one day per day type from each timetable, as in [A timetable's typical day](#a-timetables-typical-day). For the timetable before the revision, days are picked counting back from the day before the revision; for the one after, counting forward from the revision day. A tie therefore goes to the day nearest the revision.
- **Hour**: the service-day hour of the scheduled departure. A departure written literally as 00:40 also falls in that night's 24:00 hour.
- **Departures lost and gained**: for each stop and hour, a drop from before to after counts as departures lost, and a rise as departures gained. A departure moved to another hour counts as one lost and one gained.
- **Last departure**: the stop's latest departure on that day type. Changes in it are given only for stops with departures both before and after.
- **Stops left with none**: stops with departures before the revision and none after. On Saturday or Sunday & holiday, these are the stops that lost their weekend service.
- Stops are compared by the timetable's stop ID. A stop whose ID changed in the revision looks as if it lost every departure under the old ID and gained them under the new one. Stop names come from the timetable loaded now, so a stop not in it is shown by its ID.

### New service gaps

Lists the stops where a timetable revision created a long gap in service within a band of hours (**Reports**, "Timetable revisions", "New service gaps"). The list can also be downloaded as CSV for monitoring gaps in local transport. Day types and typical days are as in [Comparing timetable revisions](#comparing-timetable-revisions).

- **Band and gap**: choose a band of hours (10:00 to 16:00 by default) and a gap (60 minutes by default). The band uses service-day time, and 24:00 is midnight. The gap must be shorter than the band.
- **New service gap**: a stop whose [longest gap](#planned-departures-at-stops) in the band was at most the chosen gap on the typical day before the revision and exceeds it on the typical day after. A gap exactly equal to the chosen one does not exceed it.
  - A stop with no departures in the band after the revision has the whole band as its gap.
  - A stop with no departures in the band before the revision already exceeded the gap, so it is not listed.
- **Order**: longest gap after the revision first; on a tie, the largest increase first.
- **CSV**: after lines giving the versions, typical days, band and gap, the stops for all three day types. Gaps are in minutes, and departure counts are those within the band. A day type with no typical day in either timetable is not compared.
- Stops are compared by the timetable's stop ID. A stop whose ID changed in the revision looks as if it lost every departure under the old ID, so it can be listed with the whole band as its gap.

### Routes before and after a revision

For each timetable revision, each route's timetable change is shown beside how its service ran before and after (**Reports**, "Timetable revisions", "Routes"). Day types and typical days are as in [Comparing timetable revisions](#comparing-timetable-revisions).

- **Route**: the timetable's `route_id` mapped to the route code used in the aggregates (for Aomori City Bus's "…(1021)" form, the number in brackets).
- **Trips and last trip**: the number of the route's trips running on the typical day, and the departure time of the latest one. A trip's departure time is the service-day time of its first departure ("Time" in [A timetable's typical day](#a-timetables-typical-day)).
- **Longest gap at the main stop**: the longest time between two consecutive departures at the main stop. Before and after are compared at the same stop, and a side with fewer than two departures there shows nothing. This is a different value from the median headway and the long-gap rate of the [headway metrics](#main-metrics).
  - The main stop is the stop with the most of the route's departures on the typical day before the revision. On a tie it is the lower stop ID, and for a route with no departures before the revision it is picked from the after side.
- **Change**: decided by the number of trips on the typical day of the day type shown. A route with no trips before is "New route", and one with no trips after is "No trips left". Otherwise, fewer trips is "Fewer trips", more is "More trips", and the same number is "Same trips".
  - Because this is decided per day type, a route cut only on Saturdays is "Same trips" on weekdays. Routes are not compared for a day type with no typical day.
- **Weeks compared**: equal runs of whole weeks, up to the last day of the timetable before the revision and from the revision day on. At most four weeks, and no more weeks than fit within both of these day counts. Nothing is shown until there is at least one week.
  - the days on which the timetable before the revision was in force and the operator has aggregates
  - the days with aggregates while the timetable after the revision is in force
- When the timetable's validity period or the start of the operator's aggregates keeps the comparison under four weeks, the number of weeks that can be compared and the reason are shown, with no suggestion that more weeks will come. When the comparable weeks have not been aggregated yet, the date they will be complete is shown.
- **On-time rate and average delay**: from that period's aggregates (observations per stop departure), the number of observations, on-time departures and the sum of delays are added up per route over the days of the day type compared. The on-time definition is always the industry standard (`standard_m1_p5`). The values are the feed's predicted delays, and each day is aggregated under the timetable in force that day, so a revision inside the compared weeks is handled day by day.
- A route's on-time rate and average delay show "—" when that side has fewer than 100 observations. A shown on-time rate whose 95% Wilson interval has a half-width over 5 points is marked "wide margin".
- **Per change**: for "Fewer trips", "More trips" and "Same trips" routes observed both before and after, the observations, on-time departures and sum of delays are added up. It is not an average of route rates. "New route" and "No trips left" are not compared.

### Planned departures at stops

How much service each stop is planned to get, computed from the timetables alone (from method `2026.11.19`). When a stop is opened, each hour of the band shows the planned departures beside the observed departures (from method `2026.11.21`) and riders' waits (from method `2026.11.22`).

- **Timetable**: each operator's timetable version in force on the chosen date (today's service day by default). It is read from the stored timetables, so a version replaced by a later load can still be read. An operator with no version in force that day is shown as such.
- **Typical day**: as in [A timetable's typical day](#a-timetables-typical-day), picked counting forward from the first day the version is in force, so a tie goes to the earliest day. A day type whose typical day runs nothing has 0 departures.
- **Departures in the band and per hour**: the number of departures within a band of hours (for example 10:00 to 16:00), and that number divided by the band's hours.
- **Longest gap**: the longest time in the band with no departure. It is the longest of the gaps between consecutive departures within the band, from the band's start to the first departure, and from the last departure to the band's end. With no departures, it is the whole band.
  - Departures outside the band do not extend a gap, so it never exceeds the band. A gap that crosses the band's edge counts only its part inside the band.
- **First and last departure**: the stop's first and last departures on the typical day. The last can be at 24:00 or later.
- **Stops of several operators**: the map shows each operator's stops separately and does not add up the departures of different operators' stops at the same place. An opened stop links to a screen showing every operator at that place ([Places across operators](#places-across-operators)).
- **Observed departures**: for each hour of the band (service-day time, including 24:00 and later), the number of the stop's departures for which the feed reported a delay. To line up with the planned departures, a departure counts in the hour of its scheduled time, matched against the timetable in force that day ([Matching the timetable](#matching-the-timetable)).
- **Days observed**: of the 30 days up to the newest day on or before the chosen date with the operator's aggregates, the days of the day type shown on which the same timetable version as on the chosen date was in force. The day type is decided by the date alone, as in [A timetable's typical day](#a-timetables-typical-day).
  - A day with no aggregates (the feed did not arrive) is not counted as a day, so it never becomes a day with 0 departures. Departures per day are the observed total divided by the number of days.
  - The definition shown alongside (timetables, data sources, completeness) covers the whole span from the first of those days to the last, including the other days in between.
- **On-time rate and average delay**: the share of observed departures that were on time, and their average delay. The on-time definition is always the industry standard (`standard_m1_p5`).
  - Planned departures that were not observed count as neither on time nor late ([What is not observed](#what-is-not-observed)), because a feed not reporting a departure says nothing about whether the trip ran. When fewer departures are observed than planned, the on-time rate covers only the observed ones.
  - The on-time rate is shown however few observations there are, and marked "wide margin" when its 95% Wilson interval has a half-width over 5 points. The observations at one stop in one hour are different trips or the same trip on different days, so the sample size is the number of observations. An hour with no observations shows "—".
- **Waits**: how long a rider who reaches the stop at a random moment in the hour waits for the next departure on any route, both as run and as timetabled.
  - As run, each departure leaves at its scheduled time plus the delay the feed last reported. As timetabled, the same departures leave at their scheduled times, so the two differ only in how the service ran.
  - Each day's riders arrive evenly through the hour, up to the earlier of that day's last departure as run and as timetabled. Both sides therefore count the same riders, and riders arriving after the last departure, with nothing to wait for, count on neither side.
  - The waits from all judged days are pooled, and their median and 90th percentile are computed exactly and rounded to 0.1 minute.
- **Days judged for each hour**: a day counts for an hour only if the feed observed at least the typical day's planned departures in each of three hours: that hour, the hour before (a late departure can carry that hour's riders), and the next hour with a planned departure. A departure the feed missed would merge two gaps into one and make the wait look longer than it was.
  - An hour with no judged days, or where on no judged day the last departure left after the hour began both as run and as timetabled, shows "—".
  - The check compares counts, so a day that missed one departure but observed an unplanned departure in the same hour is still judged.
  - Departures the operator cancelled are never observed. A day with a cancellation in those hours is therefore not judged, rather than counted as a day with long waits. The waits describe the departures that ran.
- **Random arrival**: the waits assume riders arrive without checking the timetable. That holds for frequent service, but on infrequent service riders time their arrival. There, the figures describe the size of the gaps between departures rather than how long riders actually wait.
  - The waits carry no grade. The excess-waiting-time grade bands are for frequent service (high-frequency as defined in the headway metrics), and a stop's waits pool every route serving it.
- A terminal stop shows 0 observed departures, because feeds report no departure from the last stop.

### Places across operators

Stops of different operators where riders board at the same spot are grouped into one **place**. Each place shows the planned departures across all operators beside each operator's own observed figures (the **Places** screen). Operators use their own stop IDs and their own spelling of stop names, so their feeds cannot tell whether two stops are the same.

- **How places are formed**: every positioned stop of every operator not deleted is compared with every other, and two stops are linked when either of the following holds. A group of linked stops is one place, and a stop linked to no other is a place on its own. Every positioned stop therefore belongs to exactly one place.
  - They have the same name and are within 300 m of each other: the spread of one interchange's boarding points around a junction or station square.
  - One name contains the other (the shorter at least half the length of the longer) and they are within 50 m: two names for one place, such as 郵便局前 and 高陽郵便局前.
- **How names are compared**: full-width and half-width characters are unified and spaces removed. ヶ is read as ケ, a kanji numeral before 丁目 as a digit, and a trailing platform number (2番のりば) and a trailing 前 are dropped. A name divided by ・ is also compared part by part.
  - Text in brackets (other than a platform number) is used only to check whether one stop's name contains the other's. It never counts as a shared name, and bracketed texts are never compared with each other. This keeps a generic word such as 南口 from linking separate stops.
  - Stops with unrelated names are never linked, however close they are (八丁堀 and 立町 stand side by side and are separate places).
  - A name of only spaces counts as no name. A stop with no name is linked to no other stop.
- **Place identifier**: made from the place's lowest stop, by operator ID and then stop ID. The same stops give the same identifier on every rebuild. Adding a boarding point does not change it unless the new one becomes the lowest. A place is named by the name most of its stops carry.
- **Rebuilding**: places are a derived table built only from the timetables' stops and operator deletions. After an aggregation run, they are rebuilt in full if the stops or the rules have changed.
- **Planned departures**: as in [Planned departures at stops](#planned-departures-at-stops), each operator's timetable version in force on the chosen date is read on the typical day of the day type. The departures of that operator's stops at the place are added up for each hour. These are timetable counts, so they are added across operators.
  - The **average interval** is 60 minutes divided by the hour's departures across all operators. It assumes evenly spaced departures, so when departures bunch together, riders actually wait longer.
  - The **longest gap** is the longest time between two consecutive departures within the hour, with all operators' timetabled departure times merged into one sequence. Like the count, it includes departures in any direction and on any route. It is not shown for an hour with only one departure.
  - If any operator whose timetable can be read has departure times that cannot be read, its departures could fall into any gap. The longest gap is then not shown for any hour, and that operator is named with the reason.
  - An operator whose timetable cannot be read for that date and day type is not added to the total as 0 departures; it is named with the reason.
- **Observed figures**: the on-time rate and average delay of the operator's departures at the place's stops over the period, by the same definitions as [Planned departures at stops](#planned-departures-at-stops) (the industry standard, `standard_m1_p5`). They are shown per operator, in order of operator name, and never ranked by value.
- **Why figures are not combined across operators**: each operator's figures are the delays its own feed predicted, and how far predictions differ from actual service varies by operator ([Value basis and validation status](#value-basis-and-validation-status)). A combined on-time rate or average delay would mix those differences in proportion to each operator's share of departures, so no figure for the place as a whole is shown.
- **When figures are shown**: an operator's figures are shown only when they meet all the [Comparability conditions](#comparability-conditions) about its own data (observations, coverage, interval, implausible readings). Otherwise, the first condition not met is shown and the figures are withheld. The predicted-value condition decides whether operators can be ranked; this screen ranks none, so that condition hides nothing. Instead, each operator's definition stamp shows the value basis and the prediction validation. At a place, the conditions are read as follows.
  - **Coverage**: the share of planned departures that were observed. It covers the period's days up to the newest day any operator at the place has aggregates for, counting only days for which the operator's timetable version and day type can be read. Each day's plan is the typical day of that day's day type in the version in force. If versions are in force but no day's plan in the period can be read, the plan is not taken as 0; the reason given is "the plan could not be read".
  - **Interval**: each departure at the place counts as a separate trip, because a trip calls at a place only once.
  - **Implausible readings**: the share for the operator's whole feed over the period, because a feed with many implausible reports makes its values at every stop doubtful.
- No feed supplies English stop names, so places keep their Japanese names on the English screens.

### Places to monitor

From the [Planned departures at stops](#planned-departures-at-stops) screen, places ([Places across operators](#places-across-operators)) whose planned service falls below a threshold can be downloaded as an Excel and CSV list. The national 交通空白 (transport gap) listing survey asks municipalities to pick districts by their own judgement, and no column format for such a list has been published. This list extracts the amount of service as input to that judgement, and its columns are the app's own.

- **A place's figures**: each operator's timetable version in force on the chosen date is read on the typical day of the day type, and the departures of every operator's stops at the place are combined. Departures in the band, departures per hour and the longest gap are defined as in [Planned departures at stops](#planned-departures-at-stops). The first and last departures are those of the whole day. Stops with no departures on any day type (where trips end) are not counted.
- **Thresholds**: a place is listed when either of the following holds. Both can be set, and the list shows which threshold each place met.
  - Its longest gap exceeds the gap threshold (60 minutes by default, as for the map highlight). The threshold must be at least 60 minutes.
  - It has fewer departures per hour than the departures threshold (2 by default). The default of 2 is the app's own. The [実質化 guidance](https://www.mlit.go.jp/sogoseisaku/transport/content/001740865.pdf) gives 3 to 4 an hour as an example of service riders can use without a timetable, and 2 is one step below that.
- **How the longest gap is found**: the aggregates hold, per stop and hour, the number of departures, the first and last departure and the longest gap. Gaps at the band's edges and across hours are therefore exact. When several stops each have more than two departures in an hour, a gap inside that hour is known only to be under an hour. The gap threshold is therefore at least 60 minutes, and a longest gap that cannot be pinned to the minute (always under an hour) is left blank.
- **Operators whose timetable cannot be read**: an operator whose timetable cannot be read for the date and day type is excluded rather than counted as having no departures, and is named with the reason under "Operators excluded" and on the timetables sheet.
  - An excluded operator's departures could only shorten gaps and add departures. A place that does not meet a threshold on the readable operators alone is therefore not listed, and a place that does is marked "cannot be judged".
  - A place whose operators are all excluded is left off the list, and the timetables sheet names the operators.
- **Comparison date**: with a comparison date set, each operator's timetable version in force on that date is read for the same day type and band. Each place shows its figures and the change: newly listed, no longer listed, still listed (gap widened, narrowed or unchanged), no departures left, no departures in the comparison date's timetable, or cannot be judged.
  - A place's stops come from the current timetables. If the comparison date's timetable has the same stop under another stop ID, the comparison date reads as having no departures in the timetable.
  - An operator whose timetable for the comparison date was not stored is excluded on that date as unreadable, and such places show "cannot be judged".
- **Municipality**: the app has no administrative boundary data, so there is no municipality column.
- A blank cell is an unknown value, not 0. Each sheet starts with the base date, comparison date, day type, band, both thresholds, method version and data sources.

### Corridors

A **corridor** is a sequence of places ([Places across operators](#places-across-operators)) that an admin defines, for example 広島駅 → 稲荷町 → 銀山町 → 八丁堀 → 紙屋町. It is read across every operator that runs along it (the **Corridors** screen).

- **Which trips run along it**: a trip runs along the corridor when it calls at two or more of its neighbouring places in a row, in either direction.
  - Only the trip's calls at the corridor's places are looked at, in calling order. Consecutive calls at stops of one place are one call.
  - A trip that passes one of the corridor's places without calling runs along only the part from that place on. On the corridor above, a trip calling at 広島駅, 八丁堀 and 紙屋町 runs along 八丁堀 to 紙屋町 only.
  - Two places is the smallest number that keeps routes running just one stretch while leaving out routes that cross the corridor at a single place. It is also the most a two-place corridor can ask for.
- **Counting trips**: each trip counts once on the corridor.
  - A loop trip that passes along the corridor twice is still one trip. It counts at the time it leaves the first place of its first run along the corridor, or, if that departure has no time, at the first timed departure in that run. A trip with no time anywhere in that run counts in the total but in no hour, and the number of such trips is shown.
  - Each operator's trips are read, as in [Planned departures at stops](#planned-departures-at-stops), from the timetable version in force on the chosen date on the typical day of the day type. These are timetable counts, so they are added across operators.
  - An operator whose timetable cannot be read for that date and day type is not added to the total as 0 trips; it is named with the reason.
- **Between neighbouring places**: for each pair of neighbouring places and each direction, departures from one place towards the other across all operators are merged into one sequence. Each pass counts, so a loop trip's second pass counts too.
  - The **average interval** is 60 minutes divided by the hour's departures, and the **longest gap** is the longest time between two consecutive departures within the hour.
  - The **planned running time** is the median scheduled time, over those departures, from leaving one place to arriving at the other.
  - Departures with no time count in the total but in no hour, and their number is shown.
  - Operators calling at both places whose timetable cannot be read are named. A stretch where only such operators call at both places shows departures as unknown, not 0.
- **Observed figures**: at each place, for each operator whose corridor trips call there, the figures of [Places across operators](#places-across-operators) are shown. They are the same figures as on that place's screen, computed from all the operator's departures at that place, including routes that do not run along the corridor. The conditions and definition stamp are also per operator.
  - Below them, figures for the corridor routes alone are shown. The routes are those of the corridor trips calling at that place, picked by route number from the timetable's typical day. The figures come from all departures of those routes at the place's stops, and the plan is those routes' timetabled departures.
  - These are route figures, not trip figures, so they include trips that turn back before the corridor or branch off it. The place figures count only departures with a scheduled time, so these figures can count more departures. Days with no stored per-route on-time counts are left out of both the observed figures and the plan, and the number of such days is shown.
  - For the same reasons as on the place screen, figures are not combined across operators or places, and operators are listed by name. An operator calling at a place whose timetable cannot be read is named at that place, since whether its trips run along the corridor is unknown.
- **On time per trip along it**: for each operator, a single figure for trips along the corridor is shown, separate from the per-place figures. For each trip on each day, the share of its departures along the corridor that were on time under the industry standard (`standard_m1_p5`) is computed, and those shares are averaged over the period.
  - A trip on one day counts once, however many corridor places it calls at. A trip late all the way and a trip late at only one place weigh the same, so this differs from an on-time share pooled over departures.
  - Only the trip's calls within its run along the corridor (as in [Which trips run along it](#corridors) above) are read, from the operator's timetable version in force that day. A departure counts only when its stop and its position in the trip's calling order match that version. A trip with no observed call on the corridor that day is not counted. As for the place figures, each departure is the latest reading per stop event, and implausible values are excluded.
  - The feed's trips must match the timetable's trips, so an operator whose trips cannot be matched to the timetable has no figure, and the screen says so. The same applies to an operator with no timetable in force over the period, or whose timetable or departures cannot be read.
  - The figure is shown only when it meets the [Comparability conditions](#comparability-conditions), with one trip on one day as one sample. Coverage is the share of observed trips among the corridor trips the timetable plans on each day of the period (that day's version read on the typical day of its day type), counted up to the newest day any operator calling at the corridor's places has aggregates for. The interval is the 95% Wilson interval over that count of trip-days, and the implausible share is that of the operator's whole feed. Nothing is combined across operators.
- **Running time between places**: for each pair of neighbouring places and each direction, a running time is computed for each operator with stops at both places. The period (the newest 8 complete weeks), time bands, day types and slow-week rule are those of slow segments in [Main metrics](#main-metrics). For each operator, the runs over the stop pairs in its timetable that go directly from a stop at one place to a stop at the other (each direction separately) are pooled. The newest week's median running time, the scheduled running time of the same trips, the excess over the timetable and the number of slow weeks in a row are shown.
  - A trip that calls at another stop between the two places has no stop pair directly linking them. That operator's stretch is not read and is shown as "Not read". The absence of a direct pair is checked against the operator's timetables in force over those weeks, and only that is stated: the trips may call at a stop in between, or may not run between the places at all.
  - The following stretches are shown as not observed, without claiming there is no pair: a stretch whose timetable has a direct pair but no observed runs, a stretch whose timetable cannot be read, and a stretch where the timetable's trips call at none of one place's stops (for example when stop IDs changed between versions).
  - The aggregates keep runs per stop pair without linking them to trips, so runs over two consecutive pairs cannot be joined back into one trip's run. The sum of two pairs' medians is a different value from the median of runs through both. The second pair's time band is also set by the departure time from the stop in between, and the slow-week rule is defined for a single pair.
  - An operator with fewer than 21 runs in the newest week shows no figure, only its run count. Weeks with no observations, and operators whose feed is not confirmed to send arrival times, are also marked as such rather than shown as 0 (the slow-segment map does show the median for weeks with too few runs).
  - Figures are listed per operator in order of operator name, and are neither combined nor ranked across operators. All are estimates based on feed predictions ([Value basis and validation status](#value-basis-and-validation-status)). No ranking by minutes lost per day and no list of bus-priority candidates is made until vehicle-position observations back them up.
  - The scheduled running time here is that of the observed runs' trips. It can differ from the planned running time above, which comes from every trip on a typical day (including trips that call at stops in between).
- **When places are rebuilt**: a corridor remembers the stops each place had when it was defined. Each time it is read, the place that now contains most of those stops is taken as that point's place, so a place whose identifier changed is still found. A point whose remembered stops are no longer in any place is shown as "A place that can no longer be found", and the corridor is broken there.
- **Council report**: the report lists, by name, the corridors its operator runs along. These are corridors where the operator has stops at two or more neighbouring places and its trips run along the corridor on the typical day of some day type, including corridors where its timetable cannot be read, so whether they do is unknown.
  - A broken corridor is also listed, marked as broken, when the operator had stops at two consecutive points when it was defined, the corridor is broken at one of them, and the operator still has a stop in some place.
  - Trip counts come from each operator's timetable in force on the last day of the report period, read on the weekday, Saturday and Sunday & holiday typical days. They are the typical day's counts, not totals over the period's days.
  - The report shows trips across all operators, this operator's trips and its share. If any operator with stops at two neighbouring places has a timetable that cannot be read, its trips are missing from the total, so no share is given.
  - Observed figures are shown for each place this operator's trips call at, with the same figures, conditions and stamps as above. The report's on-time window and filters are not applied.
  - Other operators running along the corridor are named only, without their figures, so that operators are not ranked against each other on predicted delays.

### Connections at transfer hubs

For each transfer an admin defines, this measures how many planned connections were actually made (**Compare**, "Transfers"). A transfer is getting off route A at a hub stop and boarding route B at a hub stop. The arriving and departing sides are each given by their own operator's stop IDs, and places are never matched across operators. Every figure comes from feed predictions, not observed passages ([Value basis and validation status](#value-basis-and-validation-status)). Nothing is stored in the aggregates; figures are computed each time they are shown.

- **Plan**: for each service day ([Service day and time](#service-day-and-time)) planned by both operators' loaded timetables, A's scheduled arrivals at its hub stops and B's scheduled departures from its hub stops.
  - The arrival time is used if given, otherwise the departure time. A trip's first stop is not counted as an arrival, since no one arrives there on that trip. A trip's last stop is not counted as a departure, since it does not depart from there.
  - A day not planned by one of the timetables is shown as a day not planned and left out of every figure. It is never counted as a day with 0 connections.
  - Day types are weekday, Saturday and Sunday & holiday, by the date alone (public holidays are Sunday & holiday), split the same way for both operators.
- **Planned connection**: for each A arrival, the first B departure on the same service day scheduled at or after the scheduled arrival plus the walking time. An arrival at 24:00 or later (such as 24:20) connects to departures at 24:00 or later on the same service day. An arrival with no later B departure that day is counted separately as having no planned connection.
- **Predicted times**: the stop's scheduled time plus the delay the feed last predicted for that stop. For B, the departure delay is used.
  - For A's arrival, the arrival delay is used. Without one, the departure delay plus the time the timetable holds the bus at that stop (the scheduled departure minus the scheduled arrival) is used. An arrival is never later than the departure, so this is the latest possible arrival, and it can only make A look later.
  - The arrival delay is an optional field in the realtime feed. It is used only for operators confirmed to send it (whatever the checks on other optional fields found); for other operators, arrivals use the departure delay. A route whose hub is its last stop then has no value there, so its connections are "not observed". The reason the arrival delay was not used is shown on screen and in the CSV.
  - Reports are matched to the plan by trip and stop sequence, not stop ID, because some feeds send no stop IDs.
- **Made**: B's predicted departure is at or after A's predicted arrival plus the walking time.
- **Missed**: B's predicted departure is earlier than that, or the feed cancelled the planned B departure (the latest report cancels the trip or skips the stop). A cancellation counts as missed whatever A did, and a cancelled trip is also skipped when looking for the trip the rider could catch.
- **Not observed**: a connection where either A's arrival or the planned B departure has no prediction. These are counted separately, as neither made nor missed. The share made is the number made divided by made plus missed.
- **Actual wait**: from A's predicted arrival to the predicted departure of the first B trip the rider could catch, including the walking time.
  - B's trips are checked in timetable order from the planned one. If a trip with no prediction comes before the catchable one, the rider might have caught it, so the wait is unknown. A trip scheduled earlier that was predicted to leave late enough to catch does count.
  - A missed connection with no catchable B trip left that day (neither a later trip nor an earlier one leaving late) has no wait. It counts as "no trip to transfer to".
- **Acceptable-wait bands**: of the connections with a known wait, the shares within 5, 10 and 20 minutes. These are waits riders have said they find acceptable.
- **Planned transfer time at which 95% connected**: each observed connection where B departed would have been made if the planned transfer time (B's scheduled departure minus A's scheduled arrival) were at least A's delay minus B's delay plus the walking time.
  - The figure shown is the shortest transfer time at which at least 95% of observed connections would have been made (the rank-based 95th percentile of that value), rounded up to the minute. It is never shorter than the walking time.
  - Each day's delays are used as they were, assuming B would have been just as late with a different transfer time.
- **Too few observations**: with fewer than 21 observed connections, the share made and the transfer-time guide are not shown. With fewer than 21 connections with a known wait, the wait figures are not shown.
  - Counts by time band and by day are shown, marked when they rest on fewer than 21 observed connections.
  - The days with the most missed connections are ordered by counts, not estimates.
- **Matching the timetable**: trips are matched to the loaded timetable by the trip ID and stop sequence the feed reports. Days whose trips are not in the current timetable read as "not observed".
  - Predictions keep the match made when they were received. Unlike the delay aggregates, they are not re-matched to the timetable in force each day ([Matching the timetable](#matching-the-timetable)). Re-matching changes only a report's scheduled time and route, not its delay. The plan that judges connections comes from the loaded timetable, so re-matching would judge one connection against two timetables.
  - As for other period figures, only closed days are read.

### Pilot evaluations

For each **pilot** an admin defines, each route is shown before, during and after the pilot (the "Pilot evaluations" screen). A pilot has a name, a pilot period, target and control routes and a number of days before, and optionally a number of days after and a hub place. Routes are given by each operator's route code, and target and control routes may belong to different operators.

- **Periods**: before is the set number of days before the start date; during runs from the start date to the end date (at most 365 days); after is the set number of days from the day after the end date.
  - Nothing past the last closed day is read. A period still running shows that it covers up to that day, and a period not yet started is not aggregated.
  - As in other aggregates, each day is read with the timetable version in force that day. If the timetable is revised mid-period, each day still counts under its own version.
- **Metrics**: on-time rate, average delay, service delivered and planned trips per day.
  - The on-time definition can be chosen on screen from the two in [On-time definition](#on-time-definition).
  - Planned trips per day is the total planned trips on the period's days with a plan, divided by the number of those days.
  - Service delivered is judged under the same conditions as in the [Route report card](#route-report-card), and the reason is shown when it cannot be judged.
- **Judgement**: for each route and period, the coverage and interval width of the [Comparability conditions](#comparability-conditions) are checked on the route's own trips. The implausible share is checked for the operator over the whole period. When a condition is not met, the on-time rate and average delay are withheld, and "Not comparable" is shown with the first condition not met. Routes whose feed reports only zero delay are not shown either. A period with no value is never shown as 0.
- **Intervals**: shares carry 95% Wilson intervals with the number of trips as the sample size. Average delay takes the service day as the sampling unit, with a 95% interval from the variance of a ratio estimator built from each day's observations and sum of delays; it is not shown with fewer than 7 service days. Planned trips are a count from the timetable, so they have no interval.
- **Difference of differences**: the target route's change from before, minus the control route's change, for each target–control pair. The interval combines the intervals of the four values (the MOVER method). It is not computed if any of the four values cannot be shown, or, for a figure with an interval such as average delay, if any of the four has no interval (fewer than 7 service days).
- **Across operators**: on-time rate, average delay and service delivered rest on each operator's predicted delays and cancellation reports, and how far these differ from actual service varies by feed ([Value basis and validation status](#value-basis-and-validation-status)). When the target and control routes belong to different operators, these differences are therefore not computed, and each route's values are shown side by side. Planned trips are counted from each operator's published timetable without using the feed, so their difference is computed across operators too.
- **Gap time**: for a pilot with a hub place, the departures of all operators at that place's stops are combined, and each day's total time within the set band (10:00 to 16:00 by default) in which departures stop for more than 60 minutes is computed. The figure shown is the period's daily average.
  - A break of more than 60 minutes always crosses an hour or touches the band's edge, so it is computed exactly from the same hourly aggregates as [Places to monitor](#places-to-monitor).
  - Each operator's timetable version in force each day is read on the typical day of that day's day type. The hub is read with the stops it had when the pilot was defined.
  - The following days are unknown, and a period containing an unknown day shows no value: days when any operator's timetable cannot be read, and days when an operator's timetable contains none of its stops at the hub. A stop that is in the timetable but where every trip ends counts as 0 departures, as in [Places to monitor](#places-to-monitor).
- **Not covered**: variants within a route (trips with the same route code but different routings) are not separated, because the aggregates are kept only per route code. Ridership is not covered either.

### What is not observed

- A stop with no delay report counts as neither on time nor late.
- A planned trip that never appeared in the realtime feed is not counted as a trip not run. Service delivered subtracts from the plan only the trips the feed reported as cancelled.

## What is never computed

The Service neither computes nor publishes the following. Any change to this policy is made in this document first.

- **Figures per vehicle or per driver**:
  - No figure is made per vehicle or per driver.
  - The feeds' vehicle descriptors are not ingested. No database has a column for a vehicle's identifier (`vehicle_id`), its licence plate (`license_plate`) or a driver's identifier (`driver_id`).
- **Passenger identity**:
  - No passenger identifier (`passenger_id`) or IC card number is held.
  - The only passenger weighting is a relative weight per route that an admin enters by hand.
- **Fares**: nothing about fares (`fare`) is computed.

A test ([tests/unit/test_never_computed.py](../tests/unit/test_never_computed.py)) checks that these columns are absent from the schemas and that no vehicle descriptor remains in an ingested row.

**Raw archives**: the raw data collected is kept exactly as the operator published it.

- The realtime archive may contain vehicle descriptors the operator included. The Service does not ingest them.
- Positions are collected only to check the predictions against observed passage times. They are not ingested into the app, and each day's archive is kept for 180 days, much shorter than the realtime archive's 1,825.
- If an archive is ever shared outside the Service, the vehicle descriptors are removed first.

### The original fourteen gaps

Early in development, the perspectives missing from cross-operator delay analysis were sorted into fourteen items. Their current status is below. The `vehicle_id` column proposed at the time is not created, as stated above.

| Perspective | Status | Missing or notes |
|---|---|---|
| The on-time definition and early departures | Done | Two definitions (industry standard and legacy) and custom tolerances. The early-departure rate is also given |
| High-frequency headways, EWT and long gaps | Done | Routes that meet both conditions of the headway metrics. Each route is judged as a whole, without separating trunk and branches |
| The denominator: cancellations, missed trips and skipped stops | Partial | Cancellations and skips are counted. Service delivered per route is used by the performance standards, the route report card and pilot evaluations, but is not in the route list. Planned trips that never appear in the realtime feed are not counted |
| Passenger weighting | Partial | Only hand-entered weights per route, used only for the weighted on-time rate on the agency comparison screen. Admins can import boarding and alighting counts per stop, but these are not used for weighting |
| Splitting running time from dwell time | Partial | The split exists. Whether a feed's arrival and departure delays are independent values has not been checked feed by feed |
| External factors and comparison design | Partial | Only rainy against dry days (one weather station per operator, daily, off by default). No road traffic, events or school calendars |
| Quality of the predictions | Partial | The stamp records the value basis. Operators whose positions are collected are validated with them, and no operator is ranked on prediction-based figures. The monthly feed-quality scorecard and its A–F grade are shown on the admin pages only |
| Stating the measurement point and definitions | Partial | "Download CSV" files, the council report, the delay record and the screens' "How this is calculated" panel carry the definition stamp. CSVs built on the spot on a screen and chart images do not |
| Transfers and total travel time | Partial | Connection reliability at admin-defined transfer hubs, from feed predictions. Total travel time and origin-destination journeys are not computed, because passengers are not the Service's main users |
| Policy KPIs and report formats | Done | The council report and the delay record. The council report can also be exported to Excel and PowerPoint. Places to monitor, pilot evaluations and timetable revisions can also be exported to Excel |
| Data coverage | Partial | The Hiroshima Bus Association's 13 operators and Aomori City Bus. 江田島バス, 中国バス, 鞆鉄道 and 井笠バスカンパニー, which are on the association's list, are not ingested |
| Timetable slack and holding | Partial | Padding, the held-for-schedule rate and the terminus early-arrival rate per segment are aggregated daily and shown in the route page's "Timetable fit" tab and on the Notebook screen. They are estimates based on feed predictions, and no timetable revision proposals are made from them |
| Supply: planned trips, vehicle-km, timetable changes | Partial | Planned trips and planned vehicle-km per timetable version, and revision dates. Revisions are compared by departures per stop and trips per route (**Reports**, "Timetable revisions"). Vehicle-km delivered is approximated from the trip ratio |
| Contracts and incentives | Partial | Per-route standards (on-time rate, EWT, service delivered, vehicle-km delivered) with an achievement and bonus/penalty simulation. The service-delivered and vehicle-km standards are judged on the route's own service delivered |

## Comparability conditions

The agency comparison screen ranks only operators with enough data for a comparison. Other operators are listed unranked, with the first condition they failed as the reason. The conditions are checked in this order, so an operator always gets the same reason.

| Order | Reason | Condition |
|---|---|---|
| 1 | No data | no observations in the period |
| 2 | Coverage unknown | planned and observed trips cannot be matched. Only operators ingested in a way where the timetable's trip IDs match the feed's (`static_join`) can be compared |
| 3 | Coverage low | under 70% of planned trips observed |
| 4 | Interval wide | the half-width of the on-time rate's 95% Wilson interval is more than 3.0 points |
| 5 | Implausible readings high | over 5% of reports dropped as implausible |
| 6 | Predicted values | the figures are the feed's predicted delays, not observed passage times. Today every operator's figures are ([Value basis and validation status](#value-basis-and-validation-status)) |

- A value exactly at a threshold passes.
- The predicted-values condition is checked last. An operator given this reason meets every condition about its own data.
- Each check uses the value rounded as displayed, so readers can verify the verdict from the values in the table.
- The on-time rate is counted under the default definition (`standard_m1_p5`).
- The council report states whether the operator is comparable under these conditions, with the values behind the verdict.
- The authoritative thresholds are in [pipeline/reports/comparability.py](../pipeline/reports/comparability.py). Changing a threshold changes no aggregate, so the method version stays the same. A change is announced by rewriting this section.

## Definition stamp

Figures in the places listed under "Where the stamp appears" below carry the following information.

- The on-time definition's name, and its early and late tolerances
- The early threshold the early-departure rate counts
- The measurement scope: all stops, all observations
- The deduplication rule, and the threshold for excluding implausible values
- The value basis: feed prediction
- The prediction check: for an operator with a recorded check, the service date and on-time definition of the newest check, and how many points the on-time rate from predictions was above or below the one from observed passage times ([Value basis and validation status](#value-basis-and-validation-status)). Nothing is given for an operator with no record
- The method version and the date the aggregates were built. Figures computed directly from the observations say "live scan" instead of the date
- The timetable versions in force over the period, with their day counts and content hashes
- Where the observations came from: days from the archive and days from the live path
- Feed quality: the operator-wide observation coverage over the period (coverage as in the [Comparability conditions](#comparability-conditions)) and the share of implausible values dropped. A value that fails a comparability condition says so in the same words as the agency comparison screen. A value that cannot be given is not shown as 0 but with its reason (no aggregated observations, trips cannot be matched, no plan, plan could not be read)

Where the stamp appears is listed below. CSV preambles and footnotes also give this document's URL.

- The first-row preamble of each CSV fetched with "Download CSV"
- The council report's footnotes, and its print
- The delay record's footnotes
- The screens' "How this is calculated" panel
- Snapshot pages

CSVs built on the spot from a screen's export menu or "CSV" button, and chart images, carry neither the stamp nor the source credit. These include the route page's per-stop CSV, the Reports screen's period summary, Live and the Notebook. To quote figures, use a stamped export or a snapshot.

The preamble of each CSV fetched with "Download CSV" also lists, by date, the annotations that overlap its period. Annotations are public holidays, heavy rain, timetable revisions, days with missing data, live-sampled days, admins' notes and operator service alerts, the same ones shown on the charts. The figures do not leave out or adjust for these days.

- In a report's CSV, per-route notes and service alerts are included when one route is selected.
- The slow-segment list covers all routes, so it lists only the operator-wide annotations that overlap the eight weeks it reads.
- A transfer CSV lists the annotations overlapping its period for each operator, including the notes and service alerts of the transfer's routes.
- The slow-segment list and the transfer CSV both pick annotations by date, regardless of day type (and, for the slow-segment list, of time band).
- The CSVs of the council report, route report cards and pilot evaluations, and the timetable-revision CSVs that compare two timetables, carry no annotations.

## Snapshots

A snapshot freezes the figures a screen showed, together with their stamp. Even after a later rebuild, its link shows the same figures. Keep any figure you quote as a snapshot.

- **Who can create them**: admins only. Printing the council report as an admin creates one automatically and prints its link at the end. When monthly delivery is enabled, a council-report snapshot is created automatically for each operator each month.
- **Who can view them**: anyone with the link, without signing in. The link's identifier is an unguessable random value, and only admins can see the list.
- **Comparison with today's figures**: snapshots of the council report and of the "Delays by route" table can be compared with today's figures, showing both sides' method versions and on-time definitions. Route page snapshots cannot be compared.
- **Retention**: no expiry. Snapshots are kept until an admin deletes them, so cited links keep working. Creation and deletion are recorded in the admin audit log.

The screens' behaviour is described in [docs/features/snapshots.md](features/snapshots.md).

## Corrections and method changes

### Reporting errors and takedown

- **Contact**: the Service's own address, [devyolouis@gmail.com](mailto:devyolouis@gmail.com). Bug reports are also accepted on [GitHub Issues](https://github.com/TripAndCode/transit-app/issues). Issues are public, so please do not include personal information.
- **Takedown**: a figure confirmed to be wrong is taken down or corrected **within 5 working days**.
- **Correction log**: corrections are recorded in this document's [Correction log](#correction-log). Each entry records:
  - the date
  - the operator, figures and period affected
  - what was wrong
  - what was done
  - the method version

### Method changes

A method change does three things:

- It gets a new version number.
- What changed is written down.
- Every aggregate it changes is rebuilt over all past days whose raw observations are still kept.

The changelog is at the end of this document, and each version is described in [DELAY_ANALYSIS.md's "Method versions"](../DELAY_ANALYSIS.md#method-versions). How a rebuild moved each operator's on-time rate and average delay is recorded as in [Rebuild record](#rebuild-record).

## Governance

- **Maintainer**: the Service is a personal project. Its operator, TripAndCode (an individual), decides the method and corrections.
- **How to cite**: give the stamp's method version, build date and on-time definition, and the data source. For example: "Delay Dashboard, method `2026.11.4`, aggregates built 2026-11-09, on-time definition `standard_m1_p5`". Add a snapshot link if there is one, so the figures can be checked later.
- **Reporting a problem**: through the contact in [Reporting errors and takedown](#reporting-errors-and-takedown).

### Personal data

- The Service's figures are about operators' services, and it handles no passengers' personal data.
- Readers use it without signing in; only admins sign in.
- What personal data the Service handles, and how, is set out in the [privacy policy](../frontend/public/legal/privacy.en.md).

## Where this document is linked

This document is linked from:

- the app's footer (the welcome page and the account page)
- the welcome page's "How the figures are made" section
- snapshot pages
- the preambles of each "Download CSV" file and of the slow-segment list's CSV
- the council report's and delay record's footnotes, and their prints
- the council report's Excel workbook

## Correction log

No entries yet.

| Date | Affected | Error | Action | Method version |
|---|---|---|---|---|

## Changelog

What each version changed is described in [DELAY_ANALYSIS.md's "Method versions"](../DELAY_ANALYSIS.md#method-versions).

<!-- method-changelog:start -->
<!-- Written by poetry run python scripts/render_method_changelog.py from METHOD_VERSIONS. Do not edit by hand. -->

The current method is `2026.12.3`. Newest first, each version with the inputs it set.

| Version | Inputs set |
|---|---|
| `2026.12.3` | `trip_departures` = 1 |
| `2026.12.2` | `agg_route_stop_daily` 6 → 7 |
| `2026.12.1` | `agg_route_headway` 4 → 5, `agg_route_headway_daily` 8 → 9 |
| `2026.12.0` | `agg_route_headway` 3 → 4, `agg_route_headway_daily` 7 → 8 |
| `2026.11.22` | `agg_stop_departures_daily` = 1 |
| `2026.11.21` | `agg_stop_hour_daily` = 1 |
| `2026.11.20` | `agg_route_headway_daily` 6 → 7 |
| `2026.11.19` | `agg_stop_supply_days` = 1, `agg_stop_supply_hourly` = 1 |
| `2026.11.18` | `agg_route_daily_dwell_run` 5 → 6, `agg_route_segment_runtime` = 1 |
| `2026.11.17` | `feed_quality_monthly` 8 → 9 |
| `2026.11.16` | `feed_quality_monthly` 7 → 8 |
| `2026.11.15` | `agg_route_band_daily` = 1 |
| `2026.11.14` | `agg_daily_trend` 4 → 5, `agg_hour_daily` 5 → 6, `agg_route_daily` 4 → 5, `agg_route_daily_dist` 4 → 5, `agg_route_daily_dwell_run` 4 → 5, `agg_route_headway_daily` 5 → 6, `agg_route_hour` 5 → 6, `agg_route_hour_dow` 5 → 6, `agg_route_stats` 4 → 5, `agg_route_stop_daily` 5 → 6, `agg_service_delivered_daily` 4 → 5, `agg_stop_daily` 5 → 6, `feed_quality_monthly` 6 → 7, `route_delay_counts` 5 → 6 |
| `2026.11.13` | `agg_daily_trend` 3 → 4, `agg_hour_daily` 4 → 5, `agg_route_daily` 3 → 4, `agg_route_daily_dist` 3 → 4, `agg_route_daily_dwell_run` 3 → 4, `agg_route_headway_daily` 4 → 5, `agg_route_hour` 4 → 5, `agg_route_hour_dow` 4 → 5, `agg_route_stats` 3 → 4, `agg_route_stop_daily` 4 → 5, `agg_schedule_revision_daily` 2 → 3, `agg_service_delivered_daily` 3 → 4, `agg_stop_daily` 4 → 5, `agg_stop_routes` 2 → 3, `feed_quality_monthly` 5 → 6, `route_delay_counts` 4 → 5, `stop_route_days` 2 → 3 |
| `2026.11.12` | `feed_quality_monthly` 4 → 5 |
| `2026.11.11` | `feed_quality_monthly` 3 → 4 |
| `2026.11.10` | `agg_route_headway` 2 → 3, `agg_route_headway_daily` 3 → 4 |
| `2026.11.9` | `agg_route_headway` 1 → 2 |
| `2026.11.8` | `feed_quality_monthly` 2 → 3 |
| `2026.11.7` | `agg_service_delivered_daily` 2 → 3 |
| `2026.11.6` | `feed_quality_monthly` 1 → 2 |
| `2026.11.5` | `feed_quality_monthly` = 1 |
| `2026.11.4` | `agg_daily_trend` 2 → 3, `agg_hour_daily` 3 → 4, `agg_route_daily` 2 → 3, `agg_route_daily_dist` 2 → 3, `agg_route_daily_dwell_run` 2 → 3, `agg_route_headway_daily` 2 → 3, `agg_route_hour` 3 → 4, `agg_route_hour_dow` 3 → 4, `agg_route_stats` 2 → 3, `agg_route_stop_daily` 3 → 4, `agg_service_delivered_daily` 1 → 2, `agg_stop_daily` 3 → 4, `route_delay_counts` 3 → 4 |
| `2026.11.3` | `agg_daily_trend` 1 → 2, `agg_hour_daily` 2 → 3, `agg_route_daily` 1 → 2, `agg_route_daily_dist` 1 → 2, `agg_route_daily_dwell_run` 1 → 2, `agg_route_headway_daily` 1 → 2, `agg_route_hour` 2 → 3, `agg_route_hour_dow` 2 → 3, `agg_route_stats` 1 → 2, `agg_route_stop_daily` 2 → 3, `agg_schedule_revision_daily` 1 → 2, `agg_stop_daily` 2 → 3, `agg_stop_routes` 1 → 2, `route_delay_counts` 2 → 3, `stop_route_days` 1 → 2 |
| `2026.11.2` | `agg_feed_health` 1 → 2 |
| `2026.11.1` | `agg_hour_daily` 1 → 2, `agg_route_hour` 1 → 2, `agg_route_hour_dow` 1 → 2, `agg_route_stop_daily` 1 → 2, `agg_stop_daily` 1 → 2, `route_delay_counts` 1 → 2 |
| `2026.11.0` | `MAX_PLAUSIBLE_DELAY_SEC` = 7200, `agg_daily_trend` = 1, `agg_feed_health` = 1, `agg_hour_daily` = 1, `agg_route_daily` = 1, `agg_route_daily_dist` = 1, `agg_route_daily_dwell_run` = 1, `agg_route_headway` = 1, `agg_route_headway_daily` = 1, `agg_route_hour` = 1, `agg_route_hour_dow` = 1, `agg_route_stats` = 1, `agg_route_stop_daily` = 1, `agg_schedule_revision_daily` = 1, `agg_service_delivered_daily` = 1, `agg_stop_daily` = 1, `agg_stop_routes` = 1, `route_delay_counts` = 1, `stop_route_days` = 1 |

<!-- method-changelog:end -->
