# Methodology and corrections policy

English | [日本語](methodology.md)

This document sets out what Delay Dashboard ("the Service") computes its figures from and by which rules, and how errors are corrected and the method changes. It is written for people who read, cite or check the figures: mainly researchers, students, journalists and others who compare feeds to study delays. The Overview gives the main points; the sections after it are the definitions of each figure that the screens and exports link to. The text describes the current method. The Japanese version is [methodology.md](methodology.md), and where the two differ, the Japanese version is authoritative. The developer-facing explanation is in [DELAY_ANALYSIS.md](../DELAY_ANALYSIS.md).

## Overview

### Value basis and validation status

Every figure the Service produces is computed from **the delay the operator's feed last predicted for each stop**.

- It is not an observation of the bus passing the stop. The Service does not compute the delay; it is the feed's own value.
- The figures' stamp names the value basis as feed prediction (`feed_prediction`).
- The gap between the predictions and actual service is checked by reconstructing stop passage times from vehicle positions (VehiclePositions). 広島電鉄, 広島バス and 広島交通 are validated: their predictions differ from the observed passage times, and the gap between the on-time rate from predictions and the one from observations differs by operator. Position collection continues for these three. No other operator is validated, and no positions are collected for them.

This gap cannot be seen in an operator's own data, so read every operator's figures as predictions. The comparison procedure is in [docs/features/prediction-validation.md](features/prediction-validation.md).

### Observations and main figures

- An **observation** is one departure: one trip, at one stop, on one day. It is not a count of trips. A feed sends its prediction for the same departure many times, so the last report received decides it ([Deduplication and withdrawal](#deduplication-and-withdrawal)).
- The **service day** changes at 04:00 JST, and a departure counts on the day of its trip's scheduled departure ([Service day and time](#service-day-and-time)).
- **On time** by default is from 1 minute early to 5 minutes late (`standard_m1_p5`, [On-time definition](#on-time-definition)).
- The **main figures** are the on-time rate, average delay, early-departure rate, share more than 5 minutes late and service delivered, plus excess waiting time (EWT) and bunching for high-frequency routes ([Main metrics](#main-metrics)).
- Each CSV fetched with "Download CSV", each council report, each delay record and similar outputs are stamped with the method version (for example `2026.11.4`) and the on-time definition ([Definition stamp](#definition-stamp)). What each version changed is in the [Changelog](#changelog) at the end.

### Main caveats

- A report with a delay over 120 minutes is dropped as not a real delay ([Excluding implausible values](#excluding-implausible-values)).
- A stop with no delay report is not counted, and a planned trip that never appeared in the realtime feed is not counted as a trip not run ([What is not observed](#what-is-not-observed)).
- When the method changes, past aggregates are rebuilt too, so figures exported earlier can differ from today's ([Rebuild record](#rebuild-record)).
- CSVs built on the spot on a screen, and chart images, carry no stamp. To quote figures, use a stamped export or a [snapshot](#snapshots).
- No figure is computed per vehicle, driver or passenger, and nothing about fares ([What is never computed](#what-is-never-computed)).

### How comparisons are made

- The agency comparison screen checks the six [Comparability conditions](#comparability-conditions) in order and ranks only operators that meet them all. The last condition is "predicted values", which every operator falls under today, so no operator is ranked on prediction-based figures.
- How far predictions differ from actual service varies by operator, so feed-based on-time rates and average delays are never combined across operators (places, corridors), and no differences are taken across operators (pilot evaluations). They are listed per operator. Departures and trips counted from the timetables are added up, and differenced, across operators.

### Corrections and method changes

- **Contact**: the Service's own address, [devyolouis@gmail.com](mailto:devyolouis@gmail.com). Bug reports are also accepted on [GitHub Issues](https://github.com/TripAndCode/transit-app/issues). Issues are public, so please do not include personal information. An operator named in the figures can also report an error here.
- A figure confirmed to be wrong is taken down or corrected **within 5 working days**. Corrections are recorded in the [Correction log](#correction-log) with the date, what was affected (operator, figures, period), what was wrong, what was done and the method version.
- A method change gets a new version number, what changed is written down, and every aggregate it changes is rebuilt over past days ([Rebuild record](#rebuild-record)). Each version is described in [DELAY_ANALYSIS.md's "Method versions"](../DELAY_ANALYSIS.md#method-versions).
- The Service is a personal project. Its operator, TripAndCode (an individual), decides the method and corrections.

## Data

### Sources and licences

The Service uses only the GTFS (timetable) and GTFS-Realtime feeds the operators publish. It uses nothing from the operators' internal systems.

| Operator | Source | Licence | Poll interval |
|---|---|---|---|
| 青森市バス (Aomori City Bus) | 青森市企業局交通部, 「青森市営バス路線情報」 and 「【リアルタイム情報】青森市営バス路線情報」 (the realtime data fetched from the Public Transportation Open Data Center's public API) | CC BY 4.0 | 30 s |
| 広島電鉄, 広島バス, 広島交通, 芸陽バス, 備北交通, エイチ・ディー西広島, フォーブル, JRバス中国, ささき観光, 呉市生活バス, 廿日市市自主運行バス, おのみちバス, 朝日交通 | 公益社団法人広島県バス協会 (Hiroshima Bus Association), 「広島県バス協会GTFSオープンデータサイト」 | CC0 | 60 s |

The sources are credited in the app's data-sources section, in the preamble of each "Download CSV" file and at the end of each printed page.

### How the data is collected

- A collector server polls each operator's TripUpdates at the interval above and keeps every poll. Timetables are fetched once a day, each version kept.
- Observations come by two paths. The **archive** is every poll the collector made; **live** is only what the app received in real time, which is sparser than the archive.
- All dates and times are Japan Standard Time (JST).

### Feed quality

Each operator gets a monthly feed-quality scorecard, shown on the admin pages only. Each month gives the figures below. Full definitions of the figures other than poll success and outage minutes are in [DELAY_ANALYSIS.md's "Feed-quality scorecard"](../DELAY_ANALYSIS.md#feed-quality-scorecard).

- **Trips reported**: the share of the timetable's planned trips for which the feed reported a plausible departure. The rule is the same as for coverage in the [Comparability conditions](#comparability-conditions).
- **Stop events reported**: the share of the stops the planned trips call at that the feed reported.
- **Message age**: the median and 95th percentile of the time a poll was captured minus the feed header's timestamp.
- **Polls over 65 s**: the share of polls whose message was more than 65 seconds old when captured.
- **Implausible readings**: the share of reports dropped under [Excluding implausible values](#excluding-implausible-values).
- **Field coverage**: the share of reports carrying each of the stop ID (`stop_id`), the arrival delay (`arr_delay`), the trip's status and the stop's status (`schedule_relationship`), each given separately.
- **Poll success** and **outage minutes**: of the polls due during planned service, the share recorded, and the time in which nothing arrived from the feed. They are counted as follows and do not affect the grade.

Poll success and outage minutes are counted from the operator's first observed day to the newest day any operator has observations for, on each day whose service hours (from the first planned departure to the last planned arrival) the timetable in force gives. Days holding polls from the live path are left out, because their gaps are there by design. A poll is timed by its file name if archived and by its stored capture time if live, and each distinct time counts once. A poll that returns nothing leaves no record, so only gaps inside service hours count.

- **Interval**: the month's median gap between consecutive polls inside service hours.
- **Poll success**: the polls recorded inside service hours divided by the service time over the interval, capped at 100%.
- **Outage**: a gap inside service hours longer than 5 minutes and longer than 3 intervals. It includes the gaps at the start and end of service, and counts from when the next poll was due. The longest outage is the longest single gap.
- **Our outage**: time in which no other listed operator was polled for more than 5 minutes either is counted separately as the collector's outage, not the operator's. In a month with an outage but no other operator polled, both are left empty.

A figure that cannot be supplied is left empty with a reason, never shown as 0.

Each month is graded A to F by four criteria. Each criterion is judged on its own, and a value exactly at a threshold passes; the arrival-delay band, however, excludes both ends. The implausible share is judged rounded to one decimal place, and every other figure as shown.

| Criterion | Passes when | Basis |
|---|---|---|
| Trips reported | at least 95% | Cal-ITP's realtime completeness standard |
| Polls over 65 s | at most 5% | Cal-ITP's freshness standard and warning W008 of the MobilityData GTFS-RT validator |
| Implausible readings | at most 5% | The same condition as in the [Comparability conditions](#comparability-conditions) |
| Field coverage | the stop ID and both statuses on at least 99% of reports, and the arrival delay on some but fewer than half of them | The way of sending arrival estimates for some stops that the Service reads |

- A month meeting all four criteria gets an A. Each missed criterion drops it one letter, to B, C and D, and a month missing all four gets an F. Each missed criterion is shown with the figure it was judged on.
- A month lacking a figure a criterion needs is not graded by guesswork. It is shown as ungraded, with the reason.
- The grade is computed from the stored figures under the current thresholds, so changing a threshold does not change the method version. A threshold change is announced by rewriting this section.

Each day, MobilityData's GTFS Realtime validator also checks one hour of each operator's archive (the polls from 09:00 to 10:00 JST) and records how many times each rule fired. These counts do not affect the grade. The validator skips a poll identical to the one before it, so a feed that stops changing is checked only on its first unchanged poll, and W008 (header older than 65 seconds) undercounts frozen feeds. Freshness is judged by “Polls over 65 s” above.

## Processing

These are the rules that turn the feed's reports into observations. The version that introduced each rule is in [DELAY_ANALYSIS.md's "Method versions"](../DELAY_ANALYSIS.md#method-versions).

### Deduplication and withdrawal

A feed sends its prediction for the same trip and stop many times. For each trip, stop and service day, the stop's departure is therefore decided by **the last report received** of these:

- A report of a delay in the plausible range: the stop departed with that delay.
- A report that the trip was cancelled (`CANCELED`) or the stop skipped (`SKIPPED`): the stop had no departure. Earlier predictions are withdrawn, and a prediction received afterwards restores the departure.
- A report with neither a delay nor a cancelled or skipped status counts neither way, and the report before it stands.

**A trip not run** is a trip whose last status is `CANCELED`, or where every reported stop was last reported `SKIPPED`. A trip that skipped only some stops ran.

- A cancellation that lists no stop withdraws predictions only at the stops whose scheduled departure had not yet come when it arrived.
- A cancellation counts only if it was received within 130 minutes of the trip's last scheduled departure ([Reports received after the departure](#reports-received-after-the-departure)).

### Excluding implausible values

A report with a delay over 120 minutes (7,200 seconds), early or late, is dropped before deduplication. Such values come from things like a stalled feed resending the same prediction, not from real delays. A dropped report is not counted, so the stop's departure is decided by earlier reports. The agency comparison shows the share dropped as “Implausible readings”.

### Reports received after the departure

A report received more than 130 minutes after the stop's scheduled departure is not used. Some feeds list a trip again hours after it finished, with a different delay, which would replace the stop's last genuine report. The 130 minutes are the 120-minute delay limit plus 10 minutes for a feed to drop a stop it has departed.

- A stop with only such late reports has no departure, and does not count as reported in stop events reported.
- Reports for stops whose scheduled departure is unknown (such as reports for trips not matched to the timetable), and the cancellation of a trip none of whose stops was reported, still count.
- The implausible share and message age count every report.

### Service day and time

- **Service day**: changes at 04:00 JST. A trip running from 23:40 to 00:30 falls in one service day.
- **The day a departure counts on**: the day of its trip's scheduled departure, not the day the report was received. Even when predictions and reports arrive on both sides of 04:00, the departure counts once, on that day. A report with no scheduled time stays on the day it was received. A cancellation that lists no stop carries the trip's last scheduled departure, so it counts on the trip's service day.
- **Hours**: a departure scheduled at 24:00 or later counts under its service day's hour 24, 25 and so on. Time bands such as morning and evening follow the clock time (24:30 is late night).

### Matching the timetable

Each observation is linked to the timetable in force on its service day: the newest loaded timetable whose validity period (`feed_info`'s dates, or else `calendar`'s) covers that day.

- A timetable published before it takes effect is never applied to the previous day's observations. A day no known timetable covers keeps the timetable its observations were ingested against.
- Figures read from the aggregates and figures computed directly from the observations follow the same rule.
- The stamp names each timetable version in force over the period and how many days it covered. Where the timetable archive knows a version's contents, it also gives the first eight characters of a fingerprint computed from them (the content hash). Versions with the same hash have the same contents, even under different names.

### Where the observations came from

Each day's observations are counted by path, archive or live, and the path with most of them is that day's source. This rule changes no delay or on-time figure.

### Rebuild record

When the method changes, every aggregate it affects is rebuilt over all past days whose raw observations are still kept. Days past the retention period are not rebuilt and keep the figures of the method they were built with, and an export covering such days names that method. When a rebuild rewrites the aggregates behind the operator-wide on-time rate and average delay, each operator's values over the rebuilt days before and after the rebuild, and the on-time definition used, are recorded and shown in the run history on the admin pages.

## Metrics

### On-time definition

| Name | On time when | Used |
|---|---|---|
| `standard_m1_p5` (industry standard) | no more than 1 minute early and no more than 5 minutes late | by default, on every screen and export |
| `legacy_60s` (legacy) | any early departure, and no more than 1 minute late | only when asked for |

- A request may also give its own early and late tolerances in seconds. A window equal to neither named one is called `custom`.
- Choosing a definition changes no aggregate, so it is not a new method version. A figure is identified by its method version and its on-time definition together, and the stamp names both.

### Main metrics

| Metric | Computed as |
|---|---|
| On-time rate | departures within the on-time window ÷ observations |
| Average delay | sum of delays ÷ observations, with early departures counted as negative |
| Median, 90th percentile | from the distribution of observed delays |
| Early-departure rate | the share of observations that left earlier than the definition's early tolerance. Under a definition that counts every early departure as on time, the share more than 1 minute early |
| Share more than 5 minutes late | the share of observations more than 5 minutes late, whatever the on-time definition |
| Service delivered | (planned trips − trips not run) ÷ planned trips. Planned trips are the trips the timetable in force that day plans |
| On-time rate interval (used by the comparability conditions) | the 95% Wilson interval. Stops on the same trip run late together, so the sample size is the number of trips, not of observations |

- Service delivered is shown only for operators whose feed is confirmed to be able to report cancellations and that reported at least one trip not run in the 90 days up to the period's last day (or within the period, if it is longer). Otherwise it is shown as "—" with the reason. A route's service delivered is the same ratio over that route's trips.
- The performance standards judge only routes with at least 100 planned trips and 100 observations.

**Headway metrics**: a route is high-frequency on a day when, in the timetable in force that day, both of these conditions hold. Both are judged on the scheduled gaps between consecutive departures at each of the route's stops, leaving out each trip's last stop.

- Gaps of 12 minutes or less make up at least half of the total scheduled gap time over all stops.
- For each stop, the longest run of consecutive hours with five or more departures each is counted, and the median over the route's stops is at least 3 hours.

Period metrics pool the days on which a route is high-frequency. Actual headways are reconstructed from the departures of consecutive trips at the same stop.

- Excess Waiting Time (EWT): actual mean wait − scheduled mean wait.
- Coefficient of variation of headways.
- Long-gap rate: the share of gaps longer than 1.75 times the median scheduled headway of that day's timetable.
- Bunching: the share of gaps shorter than a quarter of the median scheduled headway of that day's timetable, the definition used by the Bus Turnaround report cards. For a period that includes days with no counts, it is shown as "not measured", not as 0.
- A route is judged as a whole, so a route with a frequent trunk but many infrequent branch stops may not be high-frequency.
- Each day is judged by the timetable in force that day. A day whose timetable headways were not stored is left out, and the number of days left out is shown.

**Dwell and running time**: a stop's actual arrival and departure are its scheduled times plus the reported delays. Dwell time is the actual departure minus the actual arrival at the same stop, counted only when the departure was reported after the arrival. Running time is the actual arrival minus the actual departure from the previous stop. Some feeds send the same value for arrival and departure delays, so how reliable this split is differs by operator.

**Running time per timetable segment**: a segment is a pair of stops that a trip calls at one after the other in the timetable in force that day, and trips on the same route through the same pair share one segment. Running time is the actual arrival at the segment's end minus the actual departure from its start; a trip whose departure from the start the feed did not report is not counted. The time band is set by the scheduled departure from the segment's start.

- The median and 85th-percentile running time, the scheduled running time (the mean over the same trips) and the padding (scheduled running time − median running time) are computed.
- Held-for-schedule rate: of the trips reaching the start on time or early, the share that dwelt more than 60 seconds longer than scheduled.
- Terminus early-arrival rate: the share of arrivals at a trip's last stop 60 seconds or more ahead of the timetable.
- When a period spans a timetable revision, only the days of the timetable in force on the period's last day are used. The values are estimates based on feed predictions, so no timetable revision proposals are made from them.

**Slow segments**: the running time per segment, taken for each stop pair over all routes through it, by time band and day type (weekdays, or weekends and holidays).

- The period is the newest 8 complete weeks (Monday to Sunday). For each week, the median running time and the scheduled running time are taken, and the difference is the excess over the timetable.
- **Slow week**: a week with 21 or more runs, a scheduled running time of at least 60 seconds and an excess of at least 60 seconds. Timetables are often written to the minute, and rounding alone can put nearly a minute of excess on a segment.
- **Segment that stayed slow**: one that was slow for at least 3 weeks in a row, counting back from the newest week. A week with no observations or too few runs breaks the streak.
- Minutes lost per day: the excess (0 if negative) × runs per day ÷ 60.
- The distance is the straight line between the two stops, and the slow-segment rule does not use it.
- The list is ordered by how many weeks each segment has stayed slow. While the values are prediction-based estimates, they are not ranked by minutes lost and are not used to pick candidates for bus priority.

### Route report card

Each route gets one grade, A to F, per calendar month (**Routes** → "Report cards", and the route's own page). It is shown to admins only. The grading rules and their sources are in [docs/features/route-report-card.md](features/route-report-card.md).

- **Issued**: a month an admin has issued keeps the grades, definition and rules of its issue date, even after a re-analysis. A month not issued is computed each time it is read. Withdrawing a card requires a reason and stays on record.
- **Class**: a route is high-frequency for the month if it was high-frequency ([headway metrics](#main-metrics)) on at least half the days judged.
- **High-frequency** routes get a grade for excess waiting time and for bunching, **low-frequency** routes for the industry-standard on-time rate and the early-departure rate, and the route takes the worse of its two.
- **Service delivered** under 95% caps the grade at D, and under 90% makes it F.
- Each figure is judged rounded to one decimal place, and a value on a boundary falls in the better grade.
- **No grade (N/A)**: no observations, the feed reports only zero delay, fewer than 100 observations, the route fails the coverage or interval condition of the [Comparability conditions](#comparability-conditions) on its own trips, or a figure the grade needs is missing. A missing figure is never treated as a pass.
- **Intervals** are shown for information only and never change a grade. Shares use 95% Wilson intervals with the route's trips as the sample size. Excess waiting time and bunching use the pooled days as the unit (a jackknife), and their intervals are not shown for fewer than five pooled days.
- Changing the grading rules changes no aggregate, so the method version stays the same. A change is announced by rewriting this section.

### A timetable's typical day

The timetable revision comparison and the planned departures at stops read each timetable on a typical day for each day type. They do not use the observations.

- **Day type**: weekday, Saturday, and Sunday & holiday, decided by the date alone (public holidays and substitute holidays are Sunday & holiday).
- **Typical day**: for each day type, days on which the timetable is in force are picked, up to five of each weekday (up to 25 in all) and up to five each for Saturday and Sunday & holiday. The typical day is the day that runs the same trips as the largest number of the picked days, so a holiday timetable or a one-off service day does not stand for the type.
- A day type with no typical day, and every day type of a timetable whose calendar was not stored, is "unknown", not 0.
- **Departure**: one scheduled departure from a stop by a trip running on the typical day. A trip's last stop and a stop with no time are not counted. Departures written as 0:00 to 3:59 are read as that night's 24:00 to 27:59.

### Comparing timetable revisions

For each timetable revision, the timetables before and after are compared stop by stop (**Reports**, "Timetable revisions").

- **Revision**: a day whose timetable in force ([Matching the timetable](#matching-the-timetable)) differs from the previous day's in its contents (content hash) or its service calendar.
- **Typical day**: for the timetable before the revision, picked counting back from the day before the revision; for the one after, counting forward from the revision day.
- **Departures lost and gained**: the difference in departures per stop and hour. A departure moved to another hour counts as one lost and one gained.
- The **last departure** is the stop's latest departure on that day type, and **stops left with none** are stops with departures before the revision and none after.
- Stops are compared by stop ID, so a stop whose ID changed looks as if it lost every departure under the old ID and gained them under the new one.

### New service gaps

Lists the stops where a timetable revision created a long gap in service within a band of hours ("Timetable revisions", "New service gaps"; also downloadable as CSV).

- Choose a band of hours (10:00 to 16:00 by default) and a gap (60 minutes by default).
- A stop is listed when its [longest gap](#planned-departures-at-stops) in the band was at most the chosen gap before the revision and exceeds it after. A stop with no departures in the band after the revision has the whole band as its gap.
- The list is ordered by the longest gap after the revision.

### Routes before and after a revision

For each timetable revision, each route's timetable change is shown beside how its service ran before and after ("Timetable revisions", "Routes"). Day types and typical days are as in [Comparing timetable revisions](#comparing-timetable-revisions).

- The typical day's **trips**, **last trip** and **longest gap at the main stop** are compared before and after. The main stop is the stop with the most of the route's departures before the revision.
- **Change**: by the typical day's trips, "New route", "No trips left", "Fewer trips", "More trips" or "Same trips".
- **Weeks compared**: equal runs of whole weeks up to the last day of the timetable before the revision and from the revision day on (at most four weeks). Nothing is shown until there is a full week.
- **On-time rate and average delay**: from that period's aggregates under the industry standard (`standard_m1_p5`). Fewer than 100 observations shows "—", and an on-time rate whose 95% Wilson interval has a half-width over 5 points is marked "wide margin".
- **Per change**: the observations of the routes observed both before and after are added up. It is not an average of route rates.

### Planned departures at stops

How much service each stop is planned to get, computed from the timetables alone. When a stop is opened, each hour shows the planned departures beside the observed departures and riders' waits.

- **Timetable**: each operator's version in force on the chosen date (today's service day by default), read on [a timetable's typical day](#a-timetables-typical-day). The typical day is picked counting forward from the first day the version is in force.
- **Longest gap**: the longest time in the band with no departure, including the time from the band's start to the first departure and from the last departure to the band's end. With no departures, it is the whole band.
- The map shows each operator's stops separately and does not add up the departures of different operators at the same place ([Places across operators](#places-across-operators)).
- **Observed departures**: for each hour, the number of the stop's departures for which the feed reported a delay, counted in the hour of the scheduled time. It reads the days, among the 30 up to the newest day with aggregates on or before the chosen date, of the day type shown on which the same timetable version as on the chosen date was in force. A day with no aggregates is not counted as a day.
- **On-time rate and average delay**: of the observed departures, under the industry standard. Planned departures that were not observed are not counted. An on-time rate whose 95% Wilson interval has a half-width over 5 points is marked "wide margin".
- **Waits**: the median and 90th percentile of how long a rider reaching the stop at a random moment in the hour waits for the next departure on any route, both as run (the scheduled time plus the delay the feed last reported) and as timetabled.
  - A day is judged for an hour only if the feed observed at least the typical day's planned departures in that hour, the hour before and the next hour with a planned departure. A day with a cancellation in those hours is not judged either.
  - On infrequent service, the figures describe the size of the gaps between departures rather than how long riders actually wait. The waits carry no grade.

### Places across operators

Stops of different operators where riders board at the same spot are grouped into one **place** (the **Places** screen). Operators use their own stop IDs and their own spelling of stop names, so their feeds cannot tell whether two stops are the same.

- **How places are formed**: every positioned stop of every operator is compared with every other, and two stops are linked when they have the same name and are within 300 m, or one name contains the other (the shorter at least half the length of the longer) and they are within 50 m. A group of linked stops is one place. Stops with unrelated names are never linked, however close they are.
- **How names are compared**: full-width and half-width characters are unified, and spaces, a trailing platform number and a trailing 前 are dropped, among other steps. Text in brackets is used only to check whether one name contains the other.
- The **place identifier** is made from the place's lowest stop, by operator ID and then stop ID, so the same stops give the same identifier on every rebuild.
- **Planned departures**: read on the typical day as in [Planned departures at stops](#planned-departures-at-stops), and added up across operators for each hour. The average interval (60 minutes ÷ departures) and the longest gap, with all operators' departure times merged into one sequence, are also shown. An operator whose timetable cannot be read is not counted as 0 departures; it is named with the reason.
- **Observed figures**: each operator's on-time rate and average delay (industry standard), in order of operator name. How far predictions differ from actual service varies by operator ([Value basis and validation status](#value-basis-and-validation-status)), so the figures are not combined for the place and not ranked.
- **When figures are shown**: an operator's figures are shown only when they meet the [Comparability conditions](#comparability-conditions) about its own data (observations, coverage, interval, implausible readings). This screen ranks no one, so the predicted-values condition hides nothing. Coverage is the share of planned departures that were observed, the interval counts each departure at the place as a separate trip, and the implausible share is that of the operator's whole feed.
- No feed supplies English stop names, so places keep their Japanese names on the English screens.

### Places to monitor

From the [Planned departures at stops](#planned-departures-at-stops) screen, places whose planned service falls below a threshold can be downloaded as an Excel and CSV list. The national 交通空白 (transport gap) listing survey has published no column format for such a list, so its columns are the app's own.

- **Thresholds**: a place is listed when its longest gap exceeds the gap threshold (60 minutes by default; at least 60 minutes when set) or it has fewer departures per hour than the departures threshold (2 by default). The default of 2 is the app's own: the [実質化 guidance](https://www.mlit.go.jp/sogoseisaku/transport/content/001740865.pdf) gives 3 to 4 an hour as an example of service riders can use without a timetable, and 2 is one step below that.
- The aggregates hold departures and the longest gap per hour, so a longest gap that cannot be pinned to the minute (always under an hour) is left blank.
- Operators whose timetable cannot be read are excluded and named. A place that meets a threshold on the readable operators alone is marked "cannot be judged".
- With a **comparison date** set, the timetables in force on that date are read under the same settings, and each place shows its change, such as newly listed or no longer listed.
- The app has no administrative boundary data, so there is no municipality column. A blank cell is an unknown value, not 0.

### Corridors

A **corridor** is a sequence of places that an admin defines, for example 広島駅 → 稲荷町 → 銀山町 → 八丁堀 → 紙屋町. It is read across every operator that runs along it (the **Corridors** screen).

- **Which trips run along it**: a trip that calls at two or more of its neighbouring places in a row, in either direction. Each trip counts once, and a loop trip is one trip.
- **Trips** are read on the typical day as in [Planned departures at stops](#planned-departures-at-stops) and added up across operators. An operator whose timetable cannot be read is not counted as 0 trips; it is named with the reason.
- **Between neighbouring places**: for each pair and direction, the average interval and longest gap of all operators' departures merged, and the median scheduled running time.
- **Observed figures**: at each place, each operator's figures from [Places across operators](#places-across-operators), and figures for the corridor routes alone. Nothing is combined across operators or places.
- **On time per trip along it**: for each operator, the share of each trip's departures along the corridor on each day that were on time under the industry standard, averaged over the period. A departure counts only when its stop and its position in the trip's calling order match the timetable version in force that day. It is shown only when it meets the [Comparability conditions](#comparability-conditions) with one trip on one day as one sample, and an operator whose trips cannot be matched to the timetable has no figure.
- **Running time between places**: for each pair and direction, for each operator with stops at both places, computed with the period and rules of slow segments in [Main metrics](#main-metrics). Trips that call at a stop in between have no stop pair linking the places directly, so that stretch is shown as "Not read". An operator with fewer than 21 runs in the newest week shows no figure.
- Figures are neither combined nor ranked across operators. No ranking by minutes lost and no list of bus-priority candidates is made until vehicle-position observations back them up.
- **When places are rebuilt**: a corridor remembers the stops each place had when it was defined, and reads the place that now contains most of them. Where the remembered stops are in no place, the corridor is broken.
- **Council report**: lists the corridors its operator runs along, with the typical day's trips and this operator's observed figures. Other operators are named only, so that operators are not ranked against each other on predicted delays.

### Connections at transfer hubs

For each transfer an admin defines, this measures how many planned connections were actually made (**Compare**, "Transfers"). A transfer is getting off route A at a hub stop and boarding route B at a hub stop, each given by its own operator's stop IDs. Figures are computed from feed predictions each time they are shown.

- **Planned connection**: for each service day both operators' timetables plan, the first B departure on the same service day scheduled at or after A's scheduled arrival plus the walking time. A day one of the timetables does not plan is left out of every figure.
- **Predicted times**: the scheduled time plus the delay the feed last predicted for that stop. A's arrival uses the arrival delay, or without one the departure delay plus the scheduled dwell at that stop (which can only make A look later). For operators not confirmed to send the arrival delay, the departure delay is used.
- **Made**: B's predicted departure is at or after A's predicted arrival plus the walking time. A planned B departure the feed cancelled counts as missed. A connection where either side has no prediction is "not observed" and is left out of the share made (made ÷ (made + missed)).
- **Actual wait**: from A's predicted arrival to the predicted departure of the first B trip the rider could catch, including the walking time. If a trip with no prediction comes before the catchable one, the wait is unknown. The shares within 5, 10 and 20 minutes are shown.
- **Planned transfer time at which 95% connected**: the shortest planned transfer time at which at least 95% of observed connections would have been made, rounded up to the minute.
- With fewer than 21 observed connections, the share made and the transfer-time guide are not shown. With fewer than 21 connections with a known wait, the wait figures are not shown.
- Trips are matched to the loaded timetable by the reported trip ID and stop sequence, and are not re-matched to the timetable in force each day as the delay aggregates are.

### Pilot evaluations

For each **pilot** an admin defines, each route is shown before, during and after the pilot (the "Pilot evaluations" screen). Target and control routes may belong to different operators.

- **Periods**: before is the set number of days before the start date; during runs from the start date to the end date (at most 365 days); after is the set number of days from the day after the end date. Nothing past the last closed day is read.
- **Metrics**: on-time rate, average delay, service delivered and planned trips per day. Service delivered is judged under the same conditions as in the [Route report card](#route-report-card).
- **Judgement**: for each route and period, the coverage and interval width of the [Comparability conditions](#comparability-conditions) are checked on the route's own trips, and the implausible share for the operator over the whole period. When a condition is not met, the on-time rate and average delay are withheld. Routes whose feed reports only zero delay are not shown either.
- **Intervals**: shares carry 95% Wilson intervals with the number of trips as the sample size, and average delay a 95% interval with the service day as the unit, not shown with fewer than 7 service days.
- **Difference of differences**: the target route's change from before, minus the control route's change. The interval combines those of the four values (the MOVER method), and is not computed if any of the four cannot be shown.
- **Across operators**: when the target and control routes belong to different operators, differences in feed-based on-time rate, average delay and service delivered are not computed, and each route's values are shown side by side. The difference in planned trips, counted from the timetables, is computed.
- **Gap time**: for a pilot with a hub place, the daily average time within the set band (10:00 to 16:00 by default) in which all operators' departures stop for more than 60 minutes. A period containing an unknown day (such as a day when some operator's timetable cannot be read) shows no value.
- Variants within a route are not separated, and ridership is not covered.

### What is not observed

- A stop with no delay report counts as neither on time nor late.
- A planned trip that never appeared in the realtime feed is not counted as a trip not run. Service delivered subtracts from the plan only the trips the feed reported as cancelled.
- Total travel time from origin to destination is not computed. Connections are measured only at the transfer hubs an admin defines ([Connections at transfer hubs](#connections-at-transfer-hubs)). The only outside factor compared is rainy against dry days; road traffic, events and school calendars are not.

## What is never computed

The Service neither computes nor publishes the following. Any change to this policy is made in this document first.

- **Figures per vehicle or per driver**: no figure is made per vehicle or per driver. The feeds' vehicle descriptors are not ingested, and no database has a column for a vehicle's identifier (`vehicle_id`), its licence plate (`license_plate`) or a driver's identifier (`driver_id`).
- **Passenger identity**: no passenger identifier (`passenger_id`) or IC card number is held. The only passenger weighting is a relative weight per route that an admin enters by hand, used only for “On-time % (ridership-weighted)” on the agency comparison screen. Readers use the Service without signing in; only admins sign in. The personal data the Service handles is set out in the [privacy policy](../frontend/public/legal/privacy.en.md).
- **Fares**: nothing about fares (`fare`) is computed.

A test ([tests/unit/test_never_computed.py](../tests/unit/test_never_computed.py)) checks that these columns are absent from the schemas and that no vehicle descriptor remains in an ingested row.

**Raw archives**: the raw data collected is kept exactly as the operator published it.

- Vehicle descriptors the operator included in the realtime archive are not ingested, and are removed first if an archive is ever shared outside the Service.
- Positions are collected only to check the predictions against observed passage times. They are not ingested into the app, and each day's archive is kept for 180 days, much shorter than the realtime archive's 1,825.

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

- A value exactly at a threshold passes. Each check uses the value rounded as displayed, so readers can verify the verdict from the values in the table.
- The predicted-values condition is checked last. An operator given this reason meets every condition about its own data.
- The on-time rate is counted under the default definition (`standard_m1_p5`). The council report states whether the operator is comparable under these conditions, with the values behind the verdict.
- The authoritative thresholds are in [pipeline/reports/comparability.py](../pipeline/reports/comparability.py). Changing a threshold changes no aggregate, so the method version stays the same. A change is announced by rewriting this section.

## Definition stamp

Figures in the following places carry their definition with them.

- The first-row preamble of each CSV fetched with "Download CSV" (on the Delays by route table, Export → "CSV (.csv)")
- The council report's footnotes, and its print
- The delay record's footnotes
- The screens' "How this is calculated" panel
- Snapshot pages

The stamp gives the following. CSV preambles and footnotes also give this document's URL.

- The on-time definition's name, its early and late tolerances, and the early threshold the early-departure rate counts
- The measurement scope (all stops, all observations), the deduplication rule and the threshold for excluding implausible values
- The value basis (feed prediction). For an operator with a recorded prediction check, the service date and on-time definition of the newest check, and how many points the on-time rate from predictions was above or below the one from observed passage times
- The method version and the date the aggregates were built. Figures computed directly from the observations say "live scan" instead of the date
- The timetable versions in force over the period, with their day counts and content hashes
- Where the observations came from: days from the archive and days from the live path
- Feed quality: the operator-wide coverage over the period and the share of implausible values dropped. A value that cannot be given is not shown as 0 but with its reason

CSVs built on the spot from a screen's export menu or "CSV" button, and chart images, carry neither the stamp nor the source credit.

The preamble of each CSV fetched with "Download CSV" also lists, by date, the annotations that overlap its period (public holidays, heavy rain, timetable revisions, days with missing data, live-sampled days, admins' notes and operator service alerts). The figures do not leave out or adjust for these days.

**How to cite**: give the stamp's method version, build date and on-time definition, and the data source. For example: "Delay Dashboard, method `2026.11.4`, aggregates built 2026-11-09, on-time definition `standard_m1_p5`". Add a snapshot link if there is one.

## Snapshots

A snapshot freezes the figures a screen showed, together with their stamp. Even after a later rebuild, its link shows the same figures.

- Only admins can create them. Printing the council report creates one automatically and prints its link at the end.
- Anyone with the link can view it without signing in. The link's identifier is an unguessable random value.
- Snapshots have no expiry and are kept until an admin deletes them.
- Snapshots of the council report and of the "Delays by route" table can be compared with today's figures, showing both sides' method versions and on-time definitions.

The screens' behaviour is described in [docs/features/snapshots.md](features/snapshots.md).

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
