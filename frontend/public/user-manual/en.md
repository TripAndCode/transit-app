# Delay Dashboard — User Manual

This manual walks through the Delay Dashboard screen by screen, for anyone using it for the first time.

The screenshots were taken with real data from Aomori City Bus (青森市バス). Their dates and figures are from when they were taken, so the screens you open will show others. Every agency’s screens work the same way; where a report needs data that an agency’s feed does not send, the screen says so.

---

## Table of contents

1. [Choosing an agency](#1-choosing-an-agency)
2. [Finding your way around](#2-finding-your-way-around)
3. [The scope bar: what a screen shows](#3-the-scope-bar-what-a-screen-shows)
4. [Pulse — the period at a glance](#4-pulse--the-period-at-a-glance)
5. [Routes — which routes run late](#5-routes--which-routes-run-late)
6. [Time — when delay happens](#6-time--when-delay-happens)
7. [Why — what the data can explain](#7-why--what-the-data-can-explain)
8. [Compare — side by side](#8-compare--side-by-side)
9. [Live — the trips running now](#9-live--the-trips-running-now)
10. [Reports — documents to hand on](#10-reports--documents-to-hand-on)
11. [Notebook — ready-made analyses](#11-notebook--ready-made-analyses)
12. [Model evaluation — how the forecast model is checked](#12-model-evaluation--how-the-forecast-model-is-checked)
13. [Glossary](#13-glossary)

---

## 1. Choosing an agency

When you open the app, it first asks which agency (bus operator) you want to look at.

![Agency selection screen](./01-agency-select.en.png)

- Agencies are grouped by prefecture, the prefecture with the most agencies first. The number beside each heading is how many agencies it holds.
- How far the data reaches is shown once, above the cards (“Data through …”). An agency whose updates stopped several days before the others reads “No updates after …”. An agency whose data has not started arriving reads “No data collected yet”.
- Within a prefecture, agencies with data come first in name order, followed by those whose updates stopped and those with no data.
- When there are many agencies, a “Search by agency name” box appears above the cards.
- The language switch in the top-right corner changes the display language. The links at the bottom open Help, About this app and Admin sign-in.

Click a card to open that agency’s **Pulse** screen (section 4). The app remembers your choice: the next time you open it, it goes straight to that agency’s Pulse. When only one agency is set up, this screen is skipped.

### Switching agencies

Open the agency menu at the left end of the strip above each agency screen (the agency’s name with ▾), type part of a name to narrow the list, and pick another agency. You stay on the same screen, now for the new agency. From a route’s page you land on the **Routes** list instead, because routes belong to one agency. On a phone, the agency menu is under **More**.

You can also type an agency’s name into **Search** at the top of the sidebar (section 2).

---

## 2. Finding your way around

### The sidebar

The sidebar on the left lists the screens. Each one answers one kind of question. The circle beside each screen’s name holds its icon, the same one the bottom bar shows on a phone.

| Screen | What it answers |
|---|---|
| **Pulse** | How service ran over the period, and what changed |
| **Routes** | Which routes run late or on time, and how one route looks stop by stop |
| **Time** | When delay happens: by day, by hour and by day of the week |
| **Why** | Where the time goes: waiting at stops or running between them |
| **Compare** | Weekdays against weekends and holidays route by route, and agencies against each other |
| **Live** | The trips running now |
| **Reports** | Pages to print or hand on: a period summary, a council report, a delay record (for reference) |
| **Notebook** | Ready-made analyses of delay, run as tables and charts, saved as investigations you can export |

Under **Other** are **Help** (this manual) and **About this app**, plus **Send feedback** when this site offers a way to send it. The arrow next to the app’s name collapses the sidebar to icons; hover over an icon to see its name.

The account menu at the bottom of the sidebar (your name, or **Guest**) holds the admin sign-in, the display **Language** and the **Appearance** (follow the system, light or dark).

### My routes

A route you check often can go into **My routes** in the sidebar: on the route’s page (5-6), open **Saved views ▾** at the right end of the scope bar and press “Pin to My routes” at its foot. Each pinned route shows today’s mean delay; click it to open the route’s page. You can pin up to 5 routes per agency, and pressing “Pin to My routes” again unpins a route. Pins are kept in this browser only, so they work without signing in but do not appear in another browser or on another device. My routes is not shown on a phone-sized screen.

### Searching and jumping

**Search** at the top of the sidebar opens a search box (shortcut ⌘K on a Mac, Ctrl+K elsewhere). With the sidebar collapsed to icons it is the magnifier icon; on a phone it is the search button at the left end of the strip at the top of the screen. Type to jump to a screen, an agency, a route, a report or a time band.

### How fresh the data is

At the right end of the strip above every agency screen, “Analyzed through …” shows the last service day the reports include, followed by when the last live reading arrived: “live HH:MM” when one came today, otherwise “last reading … ago”. Click it to see “How fresh the data is”: how far the reports reach, when the last live reading arrived, and how many readings were set aside as implausible; the figures on screen already leave those out. Days without observations are left out, not counted as on time.

When no new reading has arrived for a day or more, a small dot marks the start of that label, and “How fresh the data is” opens with “No new data has arrived; the last reading came ….” Data collection is running behind; the app itself is working. On Live, which states the last live reading in its own side panel, the label shows “Analyzed through …” alone, without the dot.

### On a phone

On a narrow screen the sidebar becomes a bar along the bottom with **Pulse**, **Routes**, **Time**, **Reports** and **More**. **More** holds the agency menu, the other screens, Help and the account menu.

### Notices at the top

On Pulse, Routes, Time, Why and Compare, a notice can appear above the screen.

“… implausible readings are left out of the figures. The figures shown already exclude them.” appears when 0.1% or more of the readings over the last 7 analyzed days were set aside as implausible (likely a stuck or stale feed). Below that there is no notice, and the count appears only under “How fresh the data is”. × dismisses it.

---

## 3. The scope bar: what a screen shows

**Pulse**, **Routes**, **Time**, **Why** and **Compare** (weekdays and weekends/holidays), and the period summary and council report in **Reports**, show the conditions the screen is counting under in one bar, in the strip at the top of the screen (the agency menu at its left end, how fresh the data is at its right) (the delay record for reference has none, since the date and route chosen on it are its conditions). With the default conditions, Pulse’s bar reads like this:

> Period [(period) 30 days ▾]  Days [All ▾]  Timetable [All ▾]  Time [All day ▾]  Routes [All ▾]  Saved views ▾

![The scope bar with its period open](./03-scope-bar.en.png)

Each condition is a label followed by a button with a ▾ that shows its current value. Click the button to change it; the screen updates at once. A condition changed from its default shows in blue, and the period also shows how many days it covers. The bar shows the conditions the screen uses: a screen that counts on-time departures, such as **Routes**, also shows **On time** [within 5 min ▾]. A condition the screen does not use shows greyed when it differs from its default (see below).

| Condition | What you can choose |
|---|---|
| Routes | One or more routes, or all routes |
| Period | “Last 7 days”, “Last 14 days”, “Last 30 days” or “Since collection began”; a span dragged across the small daily chart; or exact “From” and “To” dates |
| Days and timetable | “All”, “Weekdays”, “Weekend” or single days of the week, and a “Timetable type” |
| Time of day | “All hours”, or a time band such as “Morning (05–09)” or “Evening (17–20)” |
| On-time tolerance | How late a departure can leave and still count as on time (“Counted on time up to”): 1, 3 or 5 min (5 min by default), each shown with the on-time share it gives. Under it, “Early departures” chooses whether a departure more than 1 min early is not on time (the default) or every early departure counts as on time. The default pair is the industry standard, counting departures from 1 min early to 5 min late as on time; “Count early departures as on time” with 1 min is the legacy definition, up to 1 min late with every early departure on time |

The “Timetable type” choices follow the agency’s own timetable: weekdays, Saturdays, and Sundays & holidays, or weekdays and weekends & holidays for an agency whose Saturdays and Sundays share one timetable. Each day counts under the timetable the agency’s schedule ran that day, so a public holiday falls under the Sunday or weekend one.

By default a screen covers the 30 days up to the latest complete day with data, and the period choices end on that day too. A screen that uses the timetable type names it in the bar as **Timetable** even at its default, every timetable. A stop, direction or early-departure allowance set by a link, and “Count early departures as on time” each add their own condition to the bar: **Stop**, **Direction** and **Early**. A link or saved view that sets only one of the late and early tolerances takes the default for the other (5 min late, 1 min early).

Once a condition in the bar differs from its default, **Reset** appears at the end of the bar and returns every condition in the bar to its default, the greyed ones included. On a route’s page the route stays.

**Saved views ▾**, at the bar's right end, lists the views you have saved. Each shows its conditions under its name, and the one matching the current conditions has a ✓. Pick one to switch to it, or × to delete it. “Save current conditions” fills in a name suggested from the current conditions; keep it or change it, then press “Save”. Views are kept in this browser, so no account is needed to save one.

A condition the screen does not use is not applied. While it is at its default it stays out of the bar; once it differs, the bar shows it greyed, marked “Not used on this screen”, and **Reset** returns it to its default. The weekday and weekend/holiday gap (8-1), for instance, splits its own days, so days of the week chosen on another screen show greyed in its bar. Where a screen uses the time of day but not an hour range, an hour range set on another screen or by a link shows beside the time of day, as in “7:00–9:59 is not used on this screen”, and **Reset** clears it.

Each screen keeps its own conditions while this browser tab stays open, so changing the period on **Routes** does not change it on **Time**. The conditions are also part of the page address, so a copied link opens the same view.

Live, a route’s page, the agency comparison and the notebook use the same bar and the same controls, each greying a condition it does not use once it differs from its default; their sections describe them. Of the four, only a route’s page has **Saved views** (5-6).

---

## 4. Pulse — the period at a glance

Pulse is the screen an agency opens on. It sums up the period in the scope bar. Under its heading, the screen's question reads “How did service run this period, and what changed?”

![Pulse](./02-pulse.en.png)

The first time you open Pulse, a three-step tour explains what a delay is here, what on time means, and what the screen counts. “Later” closes it for now; “Got it” or × finishes it, and it does not come back in this browser.

Under the average delay, a sentence says what the figure is and how much data it rests on, with a link to this manual. The ⓘ beside “Heaviest hour”, “Averaging … min or more late” and the **Routes to check** heading gives that figure’s definition in a sentence or two, with a link to this manual for more.

- The sentence at the top gives the average delay over the period named in the scope bar (through its last day with data), the average over the same number of days just before it, and the change between the two in minutes and percent. The tag in front of it says “+… min on the … days before”, “−… min on the … days before” or “About the same as the … days before”. It says “about the same” only for a change under 0.1 min or under 5% of the earlier average. The ⓘ icon explains the comparison.
- A sentence about the latest day appears when the period’s last day is among the three slowest days observed in the period, with its average and its place. A day observed less than half as often as a usual day of its type (one collected only in part) is not ranked. When something marked on the charts covers that day (a note, a holiday, heavy rain and so on; see 6-1), the sentence ends with “On that day: …”, naming at most two of them. A partly collected day is not named there, since the sentence only ranks a day it judged fully observed.
- “Average delay”: the period’s average delay in minutes. The sentence at the foot of its card says what that is (for each departure from a stop, the delay the operator’s real-time feed last reported for it: a prediction, not a measured departure, with early departures counted as negative) and what it rests on: “Based on … observations on … days.” When the days the figure covers are not the period the scope bar names, they are given in brackets.
- “Average delay by day”: beside the figure, the daily averages over the period, with a line at the period’s average. “See the trend on Time →” opens the full trend on **Time** (section 6) for the same period and conditions. With fewer than two days of data there is no line to draw, so this card is left out and the link sits under the average delay.
- “Past 90 days (…): average delay”: the average delay over the 90 days up to the day before the period starts, a guide to this agency’s usual level. It keeps the scope bar’s days of the week, time of day, timetable and routes, and is worked out the same way as the period’s average delay. When the feed missed some days, it says how many days had data. The tag beside it says “Better than the past 90 days”, “About the same as the past 90 days” or “Worse than the past 90 days”, with “about the same” by the same rule as the sentence at the top: a difference under 0.1 min, or under 5% of the past 90 days’ average. When either average is below 0 min (departures running early), it is not judged better or worse. When the feed has data on fewer than four in five of the days the conditions select (an agency collected only recently, or a long outage), or there are fewer than 100 observations, no figure is shown and the line says why. With both a time of day and routes chosen, the past 90 days are not compared. When the sentence at the top compares with “the 90 days before”, those are the same 90 days, so this line is left out. The ⓘ icon explains how it is worked out.
- The row below the average delay: “Heaviest hour”, “Averaging … min or more late” (how many routes averaged at least a set number of minutes late, out of the routes observed 100 or more times in the period), **By service day** and **Delay concentration**. “Heaviest hour” opens **Time** (section 6) for the same period and conditions, where every hour is shown by day; “Averaging … min or more late” takes you to **Routes to check**. **By service day** gives each day type’s average delay with the slowest named: weekdays, Saturdays, and Sundays & holidays, or weekdays and weekends & holidays for an agency whose Saturdays and Sundays share one timetable. A day’s type is the timetable the agency’s schedule ran that day; a day type with too few days or observations shows “not enough data” and is left out of the comparison. It links to **Compare** (section 8), which compares weekdays with weekends and holidays route by route, for the same period and conditions. **Delay concentration** shows whether delay sits with a few routes: the share of all delay the top routes carry. Click it for a larger view, which also says which routes the share does not count.
- **Routes to check**: the first five rows of the **Routes** table (section 5-3) for the period and conditions, sorted by average delay, worst first, with the same routes and figures. Only routes observed 100 or more times are listed, since a handful of trips can swing an average. Click a route to open its page (section 5-6), or “See all … routes” to open the **Routes** table over the same days and conditions, with these routes at its top. “No routes need attention” means none qualifies.

If the period has no observations, the screen says so and suggests a change to the conditions.

---

## 5. Routes — which routes run late

### 5-1. The report screens

**Time** and the council report and the delay record (for reference) in **Reports** share one layout. **Why** and **Compare** (weekdays and weekends/holidays) each show their one report across the whole page, with no report row above it, and **Routes** holds every route in one table (5-3).

| Area | Where | What it holds |
|---|---|---|
| Scope bar | Top | The conditions the report counts (section 3) |
| Report row | Above the report | This screen’s reports as one row of buttons, with the chosen report’s one-line description under it |
| Report | Below | The chosen report: a table or charts, the period it covers (“Range: …”), and **Download CSV** where the report has rows to export |

A screen with a report row opens with its first report already showing; click another in the row to switch. On a phone, the row folds into two columns.

If a report takes a while to count, after a few seconds it says “Still working on it…”. For a period longer than a week it says “Still working: a long period takes longer to count.” and offers **Narrow to the last 7 days of the period**.

### 5-2. Not sure how to read a report? Use the ⓘ icon

Click the small ⓘ at the right end of the report row. A popup, “How to read these reports”, explains what each kind of report is for.

![How to read these reports](./06-reports-hint.en.png)

- Rankings find the routes that are chronically late or consistently on time.
- The trend shows whether things are improving or worsening; a rising line means delays are growing.
- The time-band heatmap shows the peak times of the day, such as commuter peaks against midday.
- Delay by route gives each route’s average delay. Switch the timetable between weekdays and weekends/holidays to see which routes run later on weekends and holidays. Days are split by the timetable the agency ran that day, so public holidays count as weekends and holidays.
- CSV export hands the data to Excel or other tools.

Click anywhere else, or press Escape, to close it.

### 5-3. The table on Routes

**Routes** lists the routes observed in the period in one table. Each row is one route, over all of its observations in the period. A line above the table names the period it counts (“30 days (…)”). **Pulse** counts a shorter, more recent period, so the same route can show different figures there.

![Routes screen](./05-routes-ranking.en.png)

The columns:

- **Route**: click a name to open that route’s page (5-6). Where several routes share a name, where each runs is shown beside it.
- **Avg (min)**: the average delay.
- **On-time %**: the share of departures that left within the on-time tolerance in the scope bar. Closer to 100% is better. A “wide margin” mark means the rate’s 95% interval is wider than ±5 points, so the percentage is hard to trust. The interval depends on the rate as well as on the number of departures, and widens as the rate nears 50%. Point at or focus the mark to see that route’s margin in points.
- **Early (> 1 min)**: the share of departures that left more than 1 minute early. When the scope sets an early tolerance, it is the share that left earlier than that, and the header names it.
- **Share over 5 min** and **Over 5 min (count)**: the departures that left more than five minutes late, as a share and as a count.
- **Observations**: the number of observations behind the row. Fewer observations mean less certainty. It is a statistic, so it shows only once **Show statistics** above the table is ticked. The choice is remembered in this browser and applies to the tables that hide statistics: this one, Delay by route (6-2), **Why**’s tables (7), “Headway quality” (5-5) and the period summary (10-1). Shared snapshots leave statistics out whatever the choice. The table’s CSV is unchanged: it always has every column. The “wide margin” and “few data” marks show either way; while the observation counts are hidden, “few data” sits on the figures they qualify.

“Better”, “About the same” and “Worse” beside an on-time rate compare it with the route’s own past 90 days: the 90 days up to the day before the period starts. The past 90 days’ rate keeps the scope bar’s days of the week, timetable and routes and its on-time definition, and is worked out the same way as the table’s. Point at or focus the mark to see that rate. When the feed missed some days, it says how many days had data. A difference under 1 point reads “about the same”. An on-time rate is already a share, so unlike **Pulse**’s average delay it is not judged by a percentage of the past 90 days’ figure. A route observed fewer than 100 times in those days has no mark. When the feed has data on fewer than four in five of the days the conditions select (an agency collected only recently, or a long outage), no route is marked and the line above the table says why. With a time of day chosen, or an on-time window that is not aggregated, the past 90 days are not compared either. The ⓘ icon beside the line above the table explains how it is worked out.

**Sort by** picks the figure the table is sorted by:

| Sort | Order |
|---|---|
| **Average delay** | Highest average delay first |
| **On-time rate** | Lowest on-time rate first |
| **Share over 5 min** | Highest share over 5 min first |
| **Impact (count)** | Most departures over 5 min first; busy routes rise to the top |

**Best first** starts from the other end. The sorted column’s figures are bold, and only that column carries a bar.

If you are not sure where to start, sort by **Average delay** to see which routes are worst, then open the **Trend** on **Time** to see when.

### 5-4. Which routes the table lists

Routes observed fewer than 100 times in the period are left out, whatever the sort, so a route seen on only a handful of trips cannot top the table. Tick “Include routes observed fewer than 100 times” to list those routes too; they carry a “few data” badge, on their observation count, or on the figure the table is sorted by while statistics are hidden.

The table also leaves out route codes the current timetable no longer runs, and routes whose feed always reports zero delay (a feed that repeats the timetable instead of reporting delay says nothing about punctuality). When it leaves any out, “Left out by default:” above the table shows a tick box per reason with how many, and ticking one brings them back. The counts stay the same whatever the sort or the number of rows shown.

The table lists 20 routes at a time. **Next 20 routes** and **Previous 20 routes** under it turn the pages, and the ranks run on across them (page 2 starts at rank 21). The button that names the count, such as **Show all 47 routes**, lists every route in one table, and **Show 20 at a time** goes back to pages. A new sort or new conditions open on the first page. Up to 500 routes load at once, plus any left-out routes you tick back in. When more qualify, the pager counts every one of them (“Ranks 1–20 of 600 routes”), the button reads **Show the top 500 routes**, and once it is pressed a line under the table says how many are shown (“Showing … of …”). Under the table, a line says what counted as on time (with the default conditions, “On time (industry standard) = no more than 5 min late and no more than 1 min early.”) and what the early-departure rate and “over 5 min” count.

The **Export** menu beside the table’s heading has its files under **Download**: “CSV (.csv)” downloads every row of the table, not only the page open, in the table’s order. Its last two columns are the past 90 days’ on-time rate and, where there is none, why. “Excel workbook (.xlsx)” saves the same rows as a workbook in the screen’s language, with the period, the conditions, how many routes are listed and the method version above the table, and a `definitions` sheet. A figure that is unknown or not shown is an empty cell, never 0, and a past-90-days rate that is not shown gives its reason in words.

When the agency has set targets for its routes (on-time rate, excess wait, service delivered or vehicle-km delivered), “Minimum performance standard” follows the table under every sort. It gives each target’s actual figure and says “Meets standard” or “Below standard”. An on-time target is judged against the on-time rate the table shows, over the same period and filters and with the same definition of on time, which the panel names beneath it. A route observed fewer than 100 times, or one whose feed always reports zero delay, is not judged, and the panel says which, with the number of observations. A route’s own page shows its on-time rate from 21 observations, so it can show a rate its panel does not judge. Admins set the targets under **Agencies**.

A service-delivered or vehicle-km target is judged on the route’s own service delivered: the share of the route’s planned trips the feed did not report as not run, never the agency’s figure or another route’s. It reads the period alone, not the table’s other filters, and a line under the table says so. Vehicle-km delivered is the same share, and is not judged where the timetable has no route shapes (shapes.txt). The panel also leaves a route unjudged, and says why, when:

- the agency’s service delivered isn’t shown (the panel gives its reason, such as “this feed doesn’t report cancellations”);
- a day in the period has no record of its planned trips by route;
- the route has fewer than 100 planned trips in the period (the panel gives the number);
- the route is observed fewer than 100 times, or its feed always reports zero delay.

### 5-5. Sorted by on-time rate

![On-time rate](./08-routes-ontime.en.png)

Sorted by **On-time rate**, the table is followed by “Headway quality”, which covers the high-frequency routes (section 13-3). It shows “Excess wait” and “Long-gap rate”; its “Spacing CoV” and “Observations” columns show with **Show statistics** ticked, here and on **Why**. A route observed fewer than 100 times carries “few data” either way.

### 5-6. A route’s own page

Clicking a route’s name — in a report, in **Routes to check** on Pulse, or in the Live trip list — opens that route’s page.

- At the top, “Routes / (route name)” leads back to the list, and the page states its question: “Where does delay build up?”.
- Below it, “This route at a glance” opens with a sentence saying where the route stands in its agency: its mean delay over the period and its place, its on-time rate and its place counted from the lowest, and its share of departures over 5 minutes late. Five figures follow: “Mean delay” (its place among the agency’s routes, most delayed first), “On time” (its place, lowest first), “Over 5 min late” (with how many departures that is), “Median delay” (with the delay one departure in ten reaches) and “Observations” (with the period’s dates). They are the same figures as the **Routes** lists. The mean delay’s place is shown whenever the most-delayed-first list names the route; the on-time place only when the mean-delay and on-time lists were both read whole. “This route by time of day” and “Why this route runs late” open **Time** and **Why** for this route.
- Under the mean delay, the on-time rate and the share over 5 minutes late are the route’s own past 90 days and a tag saying “Better than the past 90 days”, “About the same as the past 90 days” or “Worse than the past 90 days”. They are worked out as on the **Routes** table (5-3). “About the same” is judged for the on-time rate and the share over 5 minutes late as on that table (a difference under 1 point), and for the mean delay as on **Pulse** (chapter 4: a difference under 0.1 min, or under 5% of the past 90 days’ average). A shorter mean delay, a lower share over 5 minutes late and a higher on-time rate are better. When the past 90 days cannot be compared, the line under the on-time rate says why.
- When the route has targets, “Minimum performance standard” follows, with this route’s targets alone (5-4).
- The scope bar under it (chapter 3) sets the page’s conditions. Its **Routes** condition names this route; pick another route there and press **Apply** to move to that route’s page, or pick several to open them in the **Routes** table. A condition that nothing on the page uses, such as a stop chosen on another screen, is not applied, and shows greyed in the bar. **Saved views ▾** at the bar’s right end saves the current conditions, this route among them, and “Pin to My routes” at its foot adds the route to **My routes** in the sidebar (chapter 2).
- **Delay by stop** shows the mean departure delay at each stop. A sentence under the heading says how many observations each stop’s figure rests on, and when they are few, asks you to read the run of stops as a whole rather than one stop alone. When the route runs more than one path, pick one under “Path”; “Other direction” switches to the path running the other way. The page says what share of the route’s observations the path holds.
- A sentence names the segment where delay grows most, and the next largest. A segment’s increase is the mean change for the same trips observed at both of its stops. The segment from the first stop is left out, since most feeds report a first departure as on time.
- Tick “Compare with the previous period” to add the same number of days just before the selected ones (for Sep 24 – Oct 23, Aug 25 – Sep 23); their mean shows in a column beside each stop’s bar.
- Four tabs: “By stop” (every stop named, in route order, with a bar of its mean delay, a line at 5 minutes and its number of observations), “Trips over time” (each trip on the most recent day the route ran), “Map” and “Timetable fit”. Pick a stop by its name or under “Selected stop” to see its figures.
- “CSV (.csv)”, under **Download** in the **Export** menu at the top right, downloads the stop figures.

The figures are means along the chosen path. They show where delay builds up; they do not by themselves establish its cause.

### 5-7. Report cards

For admins, a route’s page shows its **Report card**: one grade, A to F, for a calendar month, by default the newest month whose every day has closed. Pick another month above the card. **Routes → Report cards** lists every route’s grade for a month, with **Download CSV**.

- A high-frequency route (section 13-3) is graded on “Excess wait” and “Bunching”, the share of gaps under a quarter of the planned headway, and takes the worse of the two. Any other route is graded on its on-time rate and its early departures, and takes the worse.
- “Service delivered” under 95% holds the grade at D at best, and under 90% makes it F.
- Each figure has its own letter and a 95% interval (excess wait and bunching have none). A figure the route is not graded on is shown in grey.
- “For the next grade” names each figure that must improve, and to what (such as “Bunching 9.0% → 5.0%”).
- The last three months’ grades sit beside it.
- “N/A” comes with its reason: the route was not observed that month, was observed fewer than 100 times, too few of its planned trips were observed, its on-time interval is too wide, or a figure its grade needs is missing (bunching before it was recorded, a feed that reports no cancelled trips, or fewer than 100 planned trips, under which service delivered is not judged). A missing figure never counts as a pass.
- **Print card** prints the card alone on one page, with how its figures were calculated.

The thresholds and their sources are in the methodology. The figures are computed from the operator feed’s predictions.

---

## 6. Time — when delay happens

Time holds **Trend**, **Delay by route** and **Route forecast**.

### 6-1. Trend

![Trend](./07-time-trend.en.png)

- **Heading**: the weekday and time band that ran latest on average over the period (such as “Latest on average: Wed Morning (5–9h)”). Under it come that average and the days and observations it pools. A weekday and band with few observations is not a candidate. Over a single day, or when no weekday and band has enough observations, the heading stays “Trend”.
- **Average delay by weekday × hour**: the days of the week against the hours of the day. Darker cells mean more delay, an inset ring marks a cell over the moderate or severe threshold, and a faint cell rests on few observations. “By hour” shows each hour; “By band” averages the same period by time band, and the heading’s figure is one of its cells. Pointing at a cell keeps only its hour column and weekday row, and the other charts pick out the same weekday. The sentence above the grid names the day and hour that ran latest hour by hour (such as “Fri 18:00”), with its average. The hour’s average covers that one hour and the heading’s pools all of its band’s hours, so the two figures differ. An hour with few observations is left out of it. Under the grid come the period, how many of its days had observations and how many observations there were, and how the figures are computed.
- The daily chart: the average delay day by day, with a dashed 7-day average and a “Schedule change” mark where a new timetable took effect. A rising line means delays are growing. Drag across the chart to narrow the period (“Drag across the chart to narrow the period”); “Reset period” undoes it.
- Marks on the daily chart: what happened on a day, drawn so a spike is not a mystery. “Schedule change” is a dotted rule across the chart; every other kind is a short bar in its own row under the plot, one bar per run of days:
  - **Note**: an event an admin wrote down for the agency, or for one route (shown only on that route's chart), such as a festival's traffic regulation or roadworks;
  - **Operator alert**: a service alert the operator published in its GTFS-RT feed (a suspension, a detour, a moved stop), over the days it said it was in effect, or, when it gave none, the days it was seen in the feed (an alert posted again after a gap is two marks; these marks follow the days the alerts were read, so a day they were not read also splits a mark). An alert withdrawn before its stated end stops on the day it was found gone, which can be up to one reading later than it came down. Hovering it shows its cause and effect as the operator stated them. An alert naming routes or trips is shown only on those routes' charts, and one whose trips are missing from the loaded timetable is shown nowhere; one naming none covers the agency. Shown only for agencies whose alerts feed an admin has set;
  - **Public holiday**: Japan's public holidays, by their Japanese names;
  - **Heavy rain**: 20 mm of rain or more in the day at the agency's weather station (source: Japan Meteorological Agency); snow is not observed, so it is not marked;
  - **Partly collected day**: a day collected from the archive but observed at less than half of a usual day of the same day type (live-sampled days left out of what is usual), because the feed or its collection was down for part of it; a live-sampled day is not judged this way;
  - **Live-sampled day**: a day most of whose observations came from live polling rather than the archive, so they are sparser.

  Hovering a day lists its marks with their dates, a route's note first. When the worst day has marks, the line under the chart names them (“On the worst day, …”). A checkbox per kind under the chart turns that kind on or off; the choice is kept in this browser. Admins can click a day (or press Enter or Space on it) to open its notes, add one dated that day and scoped to the route in view, or edit and delete one. Notes are public: every reader of the agency's charts sees them. If the marks cannot be read, a line under the chart says which are missing; the figures are unaffected.
- **Time-band heatmap**: hours 0–23 down the side, dates along the bottom. Darker means more delay. Click a cell to narrow the screen to that day and time band.

The shading has five steps, “under 1.5 min”, “1.5–2.5 min”, “2.5–3.5 min”, “3.5–5 min” and “5 min or more”, shown in each chart’s legend; the same minutes are the same colour on every screen. The time bands are the same as the scope bar’s time-of-day choices: late night 0–5h, morning 5–9h, late morning 9–12h, midday 12–14h, afternoon 14–17h, evening 17–20h and night 20–24h.

A trend needs more than one day. For a one-day period, only the heatmap is shown, with a suggestion to pick a longer period.

### 6-2. Delay by route

Each route’s average delay (“Avg (min)”) and the “Observations” it rests on (with **Show statistics** ticked, “Median” and “90th percentile” too; a route observed fewer than 100 times carries “few data”). The list is folded into four groups by average delay, “5 min or more”, “3.5–5 min”, “2.5–3.5 min” and “under 2.5 min”, and only the latest-running group is open. Each group’s heading gives how many routes it holds and which of them runs latest, with its average; select the heading to open or close it. A group with no routes is not shown. Averages are grouped by their value rounded to one decimal place, so 4.96 minutes falls in “5 min or more”. Ranks count down the whole list, so each later group carries on from where the one before it ended. Where several routes share a name, each also gives where it runs and its route ID. The “Timetable type” chips above the table (All services, Weekday, Weekend/Holiday) switch between every day, the days the agency ran its weekday timetable, and the days it ran its weekend or holiday timetable. The chips are the scope bar’s timetable condition, so changing one changes the other. While the bar holds Saturday or Sunday/Holiday, no chip is selected. Each day goes by the timetable the agency ran that day, so a public holiday on a weekday, or a weekday the timetable runs as a holiday (such as Obon), counts as a weekend or holiday. Switch between weekdays and weekends/holidays to see which routes run later on weekends and holidays. The bar’s other conditions, such as days of the week and time of day, apply to this list too. Changing a chip or another condition on the bar folds the list back to its latest-running group.

### 6-3. Route forecast

When routes tend to run late, by day of week and time of day. “Day × time of day (all routes)” shows the agency as a whole, and “Routes that ran late” lists the routes. Click one, or pick it from the “Route” list, for that route’s breakdown.

- Where the machine-learning model forecasts, the dates it forecasts and “ML forecast” appear at the top; for an administrator, “How accurate is it?” opens the model evaluation page. A forecast figure combines the forecasts for the trips that run in that hour.
- A route’s headline names the hour it is likely to run latest (such as “Fri 10/30 18:00”), then the time band that runs latest. When that hour is a forecast, it also gives the range about 8 trips in 10 fall in (“8 runs in 10 within 3.0–17.2 min late”). Only an hour’s forecast has a range; a band or an all-routes figure does not.
- A band’s figure averages its hours (on the all-routes grid, each route’s hours), weighted by how often each was observed before, using the forecast where there is one and the past average otherwise.
- On a screen with forecasts, a cell that shows a past average because the model has no forecast for it carries a small ring, shown in the legend as “No forecast: past average”.

---

## 7. Why — what the data can explain

![Why, for a feed whose arrival times can’t be taken in](./09-why.en.png)

**Dwell/running time** shows, for each route, the average dwell at stops (“Dwell avg”) and the average time spent running between them (“Running avg”), in seconds. Tick **Show statistics** to add their medians and 90th percentiles (“Dwell p50”, “Dwell p90”, “Running p50”, “Running p90”) and the number of observations behind each. An average resting on fewer than 100 observations carries “few data” either way. “Rain vs. dry average delay” shows its observation counts with **Show statistics** ticked too. These are the times actually taken, not delays (chapter 13).

- Beside it are “Rain vs. dry average delay”, which compares days with and without rain, and “Headway quality”, which covers the high-frequency routes.
- The analyses that can be shown come first. The rest are gathered under “Analyses not shown” at the end, each with one of these marks and a sentence giving the reason:
  - “Not supported”: arrival times and related records can’t be taken from the agency’s feed, or the last check found the feed lacks a field the analysis needs.
  - “Needs re-check”: the check of whether the feed sends arrival times and related data has expired and awaits a re-check. The day of the last check is given too.
  - “Not checked”: whether the feed sends arrival times and related data hasn’t been checked yet.
  - “No observations”: there are no observations in this period from which dwell or running time can be calculated.
  - “Not set up”: no weather station is set up for the agency.
  - “Not applicable”: the timetable has no high-frequency route (section 13-3).
- When dwell/running time can’t be shown, **See when delay happens** (the Time screen) and **Compare weekdays with weekends and holidays** (the comparison in section 8-1) are offered.
- These analyses can’t be split by time of day, so they always cover the whole day. **Time** in the scope bar is fixed at “All day”, with the reason shown below the bar. A time band chosen on another screen stays as it is.

### 7-1. Slow segments

Choose **Slow segments** in the switch at the top to see, on a map, how far the running time between each pair of stops (a segment) exceeds the timetable. The routes through a segment are taken together.

- In the scope bar, choose weekdays or weekends under **Days**, and a departure time band under **Time**. Public holidays are counted with weekends. There is no “All day” time band. The **Timetable** can be chosen too. The period is fixed at the newest 8 complete weeks and the routes at all of them, with the reason shown below the bar. The bar’s **Period** gives those weeks’ dates.
- A line is darker the more the newest week exceeds the timetable, and faint where there were too few runs. Segments that stayed slow are drawn wider. Click a line for its median, scheduled running time, speed and more.
- “Segments that stayed slow” lists the segments whose median running time stayed over the timetable for several weeks in a row, up to the newest (the thresholds are in the methodology). They are listed longest-standing first, with the minutes lost per day and the weekly excess. **Download CSV** saves the same list.
- Speed uses the straight line between the two stops, so it reads low on a winding road.
- The values are feed-based estimates. Until the predictions are validated, segments are not ranked as bus-priority candidates. The methodology gives each definition.

---

## 8. Compare — side by side

Four buttons at the top switch between **Weekdays and weekends/holidays**, **Agencies**, **Planned departures** and **Transfers**. One line under the heading asks the question the chosen comparison answers, such as “How does delay differ between weekdays and weekends/holidays, and on which routes is the gap largest?”.

### 8-1. Weekdays and weekends/holidays

**Weekday and weekend/holiday gap** places each route’s average delay on weekdays and on weekends and holidays on one minutes axis (“Average delay (min)”): a circle for weekdays and a diamond for weekends and holidays, joined by a thin line. Routes with the largest gap come first, and each row ends with the gap and the later side, such as “+3.0 min Weekday” (“No gap” when the two figures are the same). The 15 routes with the largest gaps are listed, and “… more routes” shows the rest. Point at or focus a row to see both averages and how many observations each rests on; a route with fewer than 100 observations on either side carries “few data”. The axis starts at 0 and reaches below it only when a route runs early. Days are split the same way as in the reports of section 6-2, so public holidays count as weekends and holidays. Because the page sets weekdays beside weekends and holidays, the bar shows the days fixed at “All”, greyed, with the reason under the row: “This page sets weekdays beside weekends and holidays, so it does not use the days condition.”

### 8-2. Agencies

![Compare agencies](./10-compare-agencies.en.png)

“Compare agencies” lists every agency over the period in the scope bar above the list; click the period to change it, as in chapter 3. The comparison uses the period alone, so a condition chosen on another screen, such as routes or days of the week, is not applied, and shows greyed in the bar when it differs from its default. It ranks only the agencies whose data supports a comparison, latest-running first (“Average delay — lower is better”). An agency whose data stopped reads “No updates after Oct 14” or similar, as on the agency picker, and comes after the agencies whose data is current. The agency selected in the sidebar carries a “Viewing” badge.

Below them, under “Not ranked”, the other agencies are listed by name, never by their figures. A line under the list states how many agencies have figures, how many observations they rest on and over which period, then the conditions for a rank. An agency is ranked only when its observation coverage is at least 70%, its on-time % interval is within ±3 points and its implausible readings are at most 5%. Each unranked row says which check it fails first, with its figure, such as “Observation coverage 41.0% (below 70%)” or “On-time % interval ±3.3 points (wider than ±3)”. Observation coverage cannot be measured for a feed whose trips can't be matched to the timetable. A short period often leaves the smaller agencies unranked, because a few hundred trips cannot pin their on-time % down closely enough. Every agency’s on-time % is counted by the industry standard, from 1 min early to 5 min late. Neither how densely a feed reports nor where a timetable puts its slack is corrected for.

An agency with no observation in the period gets no row: one line after the list names it, such as “No observations in this period (8 agencies): …”. Click a name to open that agency’s Live view.

Each row shows “Avg delay (min)” with its bar, “On-time %” with its 95% interval under it, “Observation coverage” (the trips the feed reported out of those the timetable planned), “Planned trips”, “Service delivered %”, “Vehicle-km delivered %” and “Observations”. Every bar shares one axis, 6, 12, 18 or 24 minutes, whichever holds the latest-running agency. Where an agency has data for only part of the period, its own dates are shown too. Planned trips are the trips the timetable planned over the period; where a timetable plans only some of its days, the figure says so, such as “16/30 days a timetable plans”. Where Service delivered % cannot be shown, “—” is followed by the reason (“no timetable plans this period”, “this feed format cannot report cancellations”, “the feed is not yet checked for cancellations” or “this feed doesn't report cancellations”). Vehicle-km delivered % appears only where Service delivered % does. A “Behind” badge means that agency’s totals have not caught up with its latest data yet. “How to read this” explains each figure. Where ridership weights have been set up, “Weight by ridership” switches the on-time figure to a ridership-weighted one.

Click an agency’s name to open that agency’s **Live** screen.

### 8-3. Planned departures

A map of every operator’s stops by the departures their timetables plan, for a band of hours on a weekday, a Saturday or a Sunday & holiday (by default weekdays, 10:00 to 16:00). It reads the timetable each operator has in force on **Timetable in force on** (today when left empty), on a typical day of the day type: an ordinary day of that type early in that timetable, so a holiday timetable or a one-off service day does not stand for it. **Timetables read** lists each operator’s timetable and typical day.

- **Departures per hour** shades each stop by its departures in the band divided by its hours: none, under 1, 1 to 2, 2 to 3, and 3 or more an hour.
- **Longest gap** brings forward the stops whose longest stretch of the band without a departure is over the threshold chosen under **Highlight gaps over** (60 min by default). A band with no departure at a stop is one gap the length of the band.
- Hours after midnight read 24:00 and later, so a band can run into the night. Click a stop for its departures, longest gap and first and last departure of the day.
- An operator whose timetable cannot be read for the date and day type is listed under **Operators not shown** with the reason, never drawn as a stop without service. A stop the current timetable gives no position is counted below the map.
- A trip’s last stop is not counted as a departure. Each operator’s stops are shown on their own: two operators’ stops at one place are not added together. **All operators at this place** on an opened stop sets every operator there side by side (8-5).
- **Places to monitor (Excel)** and **Places to monitor (CSV)** below the map list, for the same date, day type and hours, the places whose stops of every operator together have a longest gap over the threshold or fewer than 2 departures an hour. The gap threshold is **Highlight gaps over** when it is 60 min or more and shorter than the hours shown, else 60 min. With a **Comparison date (optional)**, each place’s figures on that date’s timetables and the change (newly listed, no longer listed and so on) sit beside them. An operator whose timetable cannot be read is excluded, and a place that leaves undecided reads as cannot be judged. The methodology’s “Places to monitor” gives the definitions.

### 8-4. Transfers

For a transfer at a hub, riders leaving one route and boarding another, often of another operator, **Transfers** shows how often the planned connection held. Admins define the transfers under **Transfers** in the admin pages; the list shows those this agency arrives or departs in. **Transfer** picks one, and the day-type buttons switch between the day types it is read on. The period is the last 28 closed days. The board has no scope bar (chapter 3): the transfer, its day type and that period are its conditions.

- **Connections** counts the connections planned, held, missed and not observed. A connection is held when the second bus was predicted to leave after the first was predicted to arrive, plus the walk between the stops. One with no prediction for either bus is not observed, never held or missed.
- With enough observed connections, a line such as “A planned buffer of 7 min would have held 95% of observed weekday connections” gives the time to plan between the two buses. It is feed-based: computed from the operators' predicted times, not observed passings.
- **Held and missed by hour of arrival** draws, for each hour, the connections planned: held, then missed, then not observed. Hours past 24 are after midnight on the same service day.
- **Realised wait** gives the median and 90th-percentile wait, from stepping off to the departure caught, and the share within 5, 10 and 20 minutes, the waits riders said they would tolerate.
- **Days with the most missed connections** lists the worst days.
- **Download CSV** saves each day's counts, with the definition and the data source in its notes: a monitoring list.
- Below 21 observed connections, the share and the buffer are not given; below 21 known waits, neither are the waits. Days a timetable does not plan are left out and counted under the figures. The definitions are in the methodology.

### 8-5. Places — one stop, every operator

A stop several operators serve, such as 紙屋町 or 八丁堀, read as one place whoever runs the buses. Find one by name under **Places** in the sidebar, or open it from **All operators at this place** on a stop opened on the planned-departures map or on a route’s page. The screen belongs to no one agency, so its heading says **All operators** with the period, and of the conditions in the scope bar (chapter 3) it uses the period and, as the day type its timetable departures are counted for, the days: the Days chip picks weekday, Saturday or Sunday & holiday.

- Timetable departures are counted on each operator’s typical day of the day type chosen. A card at the top gives every operator’s departures together, each operator’s own (operators beyond the first three together, as “Other”), and the date of the timetables they are counted from. **Planned departures by hour** shows each operator’s departures, every operator’s together, and the average interval those give in each hour. An operator whose timetable cannot be read is left out of the total and named with the reason. **How departures and intervals are counted** opens to say how.
- **Observed, by operator** gives, over every day of the period whatever the day type, each operator’s departures observed at the place, its on-time rate with a 95% interval, its mean delay and its observation coverage, listed by operator name. Nothing combines the operators into one figure or ranks them: each figure rests on that operator’s feed predictions, which differ from the actual running by a different amount for each operator.
- An operator whose figures fail a comparability condition, too few observations or low coverage for example, has its on-time rate and delay withheld: one note above the table gives the reason, and its row shows “—”. **How the figures were made** opens to say how.
- **Stops at this place** lists each operator’s stops with a small map. Stops sharing a name close by are one place; the methodology gives the rule.

### 8-6. Corridors — a run of places, every operator

A corridor an administrator has defined, such as 広島駅 → 紙屋町, read across every operator running along it. Open one from **Corridors** in the sidebar or from **Corridors through this place** on a place’s screen. The screen belongs to no one agency, and of the scope bar’s conditions (chapter 3) it uses the period and, as the day type its timetable trips are counted for, the days: the Days chip offers weekday, Saturday, and Sunday & holiday.

- **Places along the corridor** lists its places in order, each linked to its own screen, with a small map. A trip runs along the corridor when it calls at two or more neighbouring places in a row, in either direction.
- Trips are counted on each operator’s typical day of the day type chosen, each trip along the corridor once. A card at the top gives every operator’s trips together, each operator’s own trips and routes beside the colour the chart draws it in (operators beyond the first three share the “Other” colour), and the date of the timetables they are counted from. An operator whose timetable cannot be read is left out of the total and named with the reason. **Planned trips along the corridor by hour** stacks each operator’s trips in each hour as a chart; **View as a table** opens the counts. **How trips are counted** opens to say how.
- **Between neighbouring places**: choose a stretch and a direction. One sentence comes first: the hours with departures, how many each hour has, any hour with none, and the longest wait within one hour. The median planned running time follows. **View as a table** opens every operator’s departures by hour, the average interval and the longest wait within each hour, and **How intervals are counted** opens to say how.
- **Running time between places**: choose the days (weekdays, or weekends and holidays) and a time band for, on each stretch in each direction, every operator with stops at both places side by side: its median running time in the newest complete week, the timetable’s, the excess over it and how many weeks in a row it has been slow, in seconds, by the same rule as **Why**’s “Slow segments”. Operators are listed by name, never combined or ranked, and the figures are estimates from feed predictions, as one line above the table says; **How stretches are read** opens the rule. An operator none of whose timetables over those weeks runs directly between the two places (its trips call at a stop between them or do not run between them) reads “Not read”, one whose timetable runs the stretch directly but no run of which was observed says so, one with too few runs gives its run count, and one whose feed is not confirmed to send arrival times says so; none reads zero.
- **Observed, by place and operator** gives, at each place, the same figures as the place’s screen for each operator whose corridor trips call there: every departure of that operator at the place. Nothing combines operators or places into one figure.
- A place that can no longer be found after the places are rebuilt is marked, and the corridor breaks there.

---

## 9. Live — the trips running now

Live shows the trips reporting now, under the heading “Current observations”. It refreshes itself every 30 seconds. At the top of the side panel, “Last updated …” says how recent the last report is, or “No reports for …” when reports have stopped, and, when the timetable has trips that day, “Today's timetable: first departure …, last arrival …” follows. **Refresh now**, beside them, fetches at once; if another data update is already running, it says so rather than reporting a failure.

![Live](./11-live.en.png)

- The map opens framing all of the agency’s stops, including late at night when no vehicle is reporting.
- The map places each trip at its last reported stop, not at a GPS position. The bar under the map explains the marks: the colour steps of “Each trip’s delay”, “Report trail” and “Number = overlapping trips”, the on-time window apart from those steps, and how many trips have a located stop. Hover over a trip for its details; “Pin this trip” keeps them on screen. In the same bar, “Fit all trips in view” moves the map to frame every trip, and **Layers** switches the map style. When there is no trip to draw, the bar says only “No trips to draw on the map right now”.
- The scope bar above the map, with **Routes** and **On time**, sets what Live shows (chapter 3). Click the routes to choose routes or service patterns, then press **Apply**; choosing new routes also clears the route, direction and trip selected on the map. The on-time tolerance decides which trips count as late. Live shows the trips reporting now, so it uses no period; a period, days of the week, time of day or timetable carried from another screen is not applied, and shows greyed in the bar when it differs from its default.
- **Play the day**, in the bar under the map, replays the day’s observations on the map; “Back to current observations” returns to now.
- **Trips to check**, on the right: “Observed”, “More than 5 min late” and “On-time rate” for the trips reporting now, **Download CSV** for those trips, and a list of the trips later than the on-time window allows (by default more than five minutes late), most delayed first. Under the figures, a note names the on-time window the rate uses and says that it counts different trips from a period’s on-time rate, and another says how many trips left earlier than the window allows, if any did (13-2). Each trip in the list links to its route’s page. “View observed trips” lets you pick a running route, a direction and a trip, and follow how its delay has developed.

When no vehicle is reporting, the top of the side panel says why, once. Nothing is laid over the map, so the map and **Play the day** stay usable. Going by the agency’s timetable for the day, after the last trip it says that today’s service has ended and when the last trip arrived; before the first trip it says when the first trip leaves. If the timetable has no trips for the day, late at night (00:00–05:00) it says “No vehicles are reporting right now”, which is normal. When no new report has arrived for more than ten minutes during service hours, it says when the last one came and how long ago, and that either the operator’s feed has stopped or the app’s own collection is behind. When nothing has ever been received, it says “No live reports received yet”. It goes on to say what the panel will show once trips report, and offers **Refresh now**; when reports have stopped, “Show last reported positions” draws the last reported positions on the map, labelled as not current. The figures and list under **Trips to check** appear only while trips are reporting.

---

## 10. Reports — documents to hand on

Four tabs along the top: **Period summary**, **Saved analyses**, **Council report & delay record** and **Timetable revisions**.

A printed page (“Print / Save as PDF”) ends with its data source: who publishes the agency’s data, with the URLs of the data and of its licence. A CSV that opens with notes (a report’s **Download CSV**, and each table’s CSV in the **Notebook**) carries the same credit as its last note. A CSV whose first row is the table (the period summary, a route’s page, **Live**) has no credit added, so it still loads straight into a spreadsheet or another tool.

### 10-1. Period summary

How service ran over the period, on one printable page: the scope bar, then the period’s figures beside “Mean delay by day” (a chart), then “Mean delay by service pattern” (a table, where a route’s name opens that route’s page; its observation counts show with **Show statistics** ticked).

- The period’s **Mean delay** is the largest figure, with **On time**, **Over 5 min late** and **Observations** under it. One sentence follows: the agency and period, the number of days observed, and which routes the shares rest on.
- Under the chart, a heading names the day whose mean delay rose furthest above its 7-day average, and a short list gives the routes with the most delay that day. “See (date) on Time”, under it, opens **Time** (section 6) for that day. When no day rose above its average, “The trend by day and hour on Time” opens **Time** for the same period and conditions.
- The table lists the 10 routes with the most delay. “Every route on the Routes table” opens every route on **Routes**, for the same period and conditions, with these 10 at the top. The chart and the table stay on this page because it is the document you print and hand on.
- Everything the page exports is in the **Export** menu beside the **Reports** title: under **Download**, “PNG image” and “CSV (.csv)” (the chart’s daily figures and the table of every route), then “Create share link” and “Print / Save as PDF”.
- At the bottom, “View filters and definitions” shows the period and routes the page covers.

Missing observations are not counted as on time; only the periods with observations are shown.

### 10-2. Saved analyses

The analyses saved earlier on a route’s page. Nothing new is added here: to keep conditions, use “Saved views ▾” at the top of a screen (chapter 3). Click one to reopen it with the latest data; **Delete** removes it. They are kept in this browser only, so another browser or device will not show them.

**Saved views** (chapter 3) are a different thing: conditions saved under “Saved views ▾” at the top of a screen are kept in this browser too, in their own list. They do not appear on this tab.

### 10-3. Council report & delay record

The report row above the report switches between **Council report** and **Delay record (for reference)**.

**Council report** is the period’s service, summarised for the council: seven headline figures (“On time”, “Early departures”, “Average delay”, “Observations (stop level)”, “Planned trips”, “Service delivered %”, “Comparison with other operators”), a written summary with its notes, and **Print / Save as PDF**.

- “Observations (stop level)” counts records of a trip leaving a stop (13-1). One trip counts once per stop, so the figure is far larger than the planned trips.
- When a timetable plans only some of the period’s days, the planned trips say so, such as “* 16/30 days a timetable plans”. Service delivered % counts the same days.
- When Service delivered % cannot be shown, “—” is followed by the reason, in the same words as Compare agencies (such as “the feed is not yet checked for cancellations”).
- The notes’ “On-time definition” gives the on-time tolerance used. With the default conditions it reads “On-time definition (industry standard): no more than 5 min late and no more than 1 min early”.
- “Early departures” is the share of departures that left more than 1 minute early (or more than the early tolerance, when one is set). The tile and the notes name that threshold.
- Planned trips, Service delivered % and the data-quality note always cover the whole agency for the period; when a route, day, service or time-of-day condition narrows the on-time figures, the tiles and the summary say “whole agency”.
- “Comparison with other operators” says whether this agency’s figures meet the conditions **Compare agencies** ranks by (8-2): “Comparable” or “Not comparable”. Under “Not comparable” it gives the first condition missed, in the same words as Compare agencies (such as “Observation coverage 41.0% (below 70%)”), and the notes say not to rank this agency’s figures against other operators’. The verdict always reads the whole agency for the period and the on-time definition every operator is judged by (the industry standard), whatever conditions or on-time tolerance the report uses. When the report uses another on-time tolerance, the notes say so.
- Below the figures and the summary, “Corridors this operator runs along” lists, by name and never by a figure, the corridors (the same as on the corridor’s screen) along which this operator runs trips calling at two or more neighbouring places in a row. For each, on the weekday, Saturday and Sunday & holiday typical days of the timetables in force on the period’s last day, it gives every operator’s planned trips, this operator’s, and its share. An operator whose timetable cannot be read is named with the reason and no share is given; trips that cannot be read read “Unknown”, never zero. This operator’s observed figures are given at each place its trips along the corridor call at, with the same figures and conditions as the corridor’s screen, its routes off the corridor included. The other operators running along it are named, without their figures. A corridor broken between this operator’s own places, by a place that can no longer be found, is still listed and said to be broken. With no such corridor, one line says so.
- Under **Download**, the **Export** menu at the top right downloads the report as an “Excel workbook (.xlsx)” or as “PowerPoint, 3 slides (.pptx)”, in the screen’s language. The workbook has a sheet for the figures and notes (`summary`), the corridors (`corridors`), the definitions (`definitions`) and the comparison with other operators (`comparability`). Every sheet starts with the operator, the period, the conditions and the method version. Figures are numbers you can calculate with, and a figure that is unknown or not shown is an empty cell, never 0. The slides are the summary with its main figures and the comparison with other operators, this operator’s figures along each corridor, and the definitions and caveats (the comparison first), each with the method version and the data source at its foot. A shared snapshot’s page offers the same files, made from the snapshot’s figures and carrying its ID.
- When an administrator presses **Print / Save as PDF**, a snapshot of the figures on screen is taken first, and the foot of the printed page reads “Snapshot: (link) (method …)”. The link shows the printed figures as they were, even after the data is rebuilt. If no snapshot can be taken, or the figures were updated after the page opened, the page still prints, without the link, and the screen says so. Changing the view while the snapshot is being taken cancels the print. Anyone else’s print carries no link.

**Delay record (for reference)** gives a passenger a record of how late their trip left the stop where they boarded. This service makes it from the real-time data the operator publishes, as a reference document; it is not a delay certificate issued by the operator, and the record says so.

![Delay record (for reference)](./15-reports-certificate.en.png)

1. Under “Date”, choose the day they travelled. Days up to the last day with data can be chosen.
2. Under “Route”, choose the route they travelled on (“Search routes”).
3. Under “Trip”, pick their trip (“Choose a trip”). Every trip the route ran that day is listed in order of departure, late or not. Each one reads like “17:42 to Hiroshima Station (via Hatchobori)”: the timetable time at the stop where it starts, where it runs to (its last stop), and the destination sign the timetable gives it. A trip missing from the list has no record in the real-time data for that day.
4. Under “Stop you boarded at”, pick the stop (“Choose a stop”). The trip’s stops are listed in order with their timetable times, and a stop with a departure in the real-time data carries “(recorded)”.

The record appears. One sentence, such as “The 17:42 departure left Kamiyacho-higashi 8 min late (17:50).”, gives the timetable time at the chosen stop, the delay and the actual departure, followed by the “Operator”, “Route”, “Date”, “Trip”, “Stop”, “Scheduled departure”, “Actual departure” and “Delay”. A departure on time or early reads “left … on time” or “left … 30 s early”. The delay is the last departure delay the real-time data reported for that stop. Press **Print / Save as PDF**.

When the chosen stop has no departure in the real-time data, the record gives no delay. It says that no departure from the stop was recorded, and names the recorded stops before and after it, with their delays.

When the trip can’t be matched to that day’s timetable, as on a day before the timetable in use started, the trip reads “First recorded at 18:04 (not matched to the timetable)” and its stops read “Stop (not matched to the timetable)”, each with its timetable time. No stop name or start time is shown.

If the route has no real-time data that day, the page says so.

For staff, “Late departures (delay at each trip's first recorded stop)” opens every route’s late departures on the chosen day, with **Download CSV**. The list loads only when it is opened. It picks late trips by their delay at the first stop the real-time data recorded for each, so a trip that left its first stop on time and fell behind later is not in it. In its table, the “Recorded stop” carries “trip start” when the timetable starts that trip there.

### 10-4. Timetable revisions

For each day another timetable took effect (a revision), the timetables before and after it are compared stop by stop. **Revision** picks the one to compare; the newest opens first.

- The **By day type** table gives, for weekdays, Saturdays and Sundays & holidays, the typical day (before → after), the departures and their change, how many stops were left with none, and how many have an earlier last bus. A typical day is an ordinary day of that type under each timetable, near the revision. These day types are fixed by the date alone, unlike the day types elsewhere, which follow the operator’s calendar and may merge Saturday with Sunday & holiday.
- **Stops that changed** lists, for the day type chosen, every stop whose departures, first departure or last departure changed, those that lost the most first. The first and last departures read before → after. **Change by hour** shows only the hours whose count changed, as in “7:00 -1, 8:00 +1”. A stop left with no departures says so.
- The **Routes** table gives, for the day type chosen, each route's trips, last trip and longest gap at its main stop, before → after. **Change** sorts routes by their trips on that day type into Fewer trips, More trips, Same trips, New route and No trips left. Once a whole week after the revision is aggregated, it adds the on-time rate and mean delay over equal whole weeks on each side (up to four), and the same figures pooled by change. These come from the delays the operator's real-time feed predicted.
- A day type with no day in force under one of the timetables shows a dash and is not compared.
- **Download CSV** saves the changed stops, with the versions compared, their typical days and the data source in its notes: a draft of a monitoring list.
- **Download Excel** saves the whole comparison as one workbook in the screen’s language: the day-type totals, the stops that changed, the new service gaps under the band chosen above, and every day type’s routes with their observed figures and a `definitions` sheet. A figure that is unknown is an empty cell, never 0.
- Stop names are the current timetable’s; a stop it no longer has shows its ID. A trip’s last stop is not counted as a departure.

---

## 11. Notebook — ready-made analyses

The investigation notebook holds ready-made analyses of delay. Each one runs a fixed analysis and shows a table or chart, so you do not have to find the right report first. The figures are the screens' own; the notebook keeps them as a record with their conditions. Each result is kept as a step in a saved thread, with exports and the evidence behind it. You pick an analysis; you do not type a question. Open it with **Notebook** in the sidebar, below the screens.

![Notebook](./12-ask-landing.en.png)

### 11-1. Running an analysis

- The scope bar at the top shows the conditions your analyses will cover: period, days of the week and timetable, time of day, and routes (chapter 3). Click one to change it. A new investigation starts from the conditions of the screen you came from; once an investigation is open, each change is saved to it as you make it.
- A line under the heading states the current conditions in words. Analyses run under them.
- Under “Run at once”, press **Run** and the result comes straight away: “5 most delayed routes” or “5 least on-time routes”. The ranks past the fifth are on **Routes**, through the link at the end of the result.
- “Analyses for one route” each need one route first: “Explore all stops by pattern”, “Which stops have larger delays?”, “Route delay trend”, “Weekday vs Weekend/Holiday” and “Route overview”. Pick the route, then press an analysis. When the scope bar narrows the routes, only those are offered; when it names one route, the analyses run on it without a pick. The route delay trend is counted by week.
- **Start another analysis**, after a result, returns to the first screen. The scope bar keeps that investigation’s conditions, and an analysis chosen there becomes a new investigation. Analyses take their days of the week and timetable from the scope bar, except “Weekday vs Weekend/Holiday”, which splits the days itself and leaves the bar’s days and timetable aside.

### 11-2. Reading the result

![Notebook result](./13-ask-answer.en.png)

- The analysis name heads the result, with the conditions it was answered under (period, routes and so on) beside it and the table or chart under it. It is a result already fetched: opening it fetches nothing new, and changing the scope bar does not change it.
- A line under the summary gives the figures’ basis: how many observations they rest on, which value they are, which readings were left out, and the method.
- Buttons under the result suggest next steps: “View morning peak only”, “View on the map”, “Compare with the period before”, and for a trend “View by week” or “View by month”. The morning peak, the week or month buckets and the comparison with the period before run the analysis again under this result’s own conditions, changing only that one thing. The period before is the answered period moved back by its own length, rounded up to whole weeks, so it never overlaps the original and covers the same weekdays.
- Each result ends with a link that opens the screen its figures come from, for the result’s own period and conditions: “Open on …” after a ranking or weekday-against-weekend result (**Routes** or **Compare**), “See the daily trend on Time” after a trend, “Open this route's page” after a route overview, and “See it stop by stop on this route's page” after a stop analysis. A result kept from before these links were added has none.
- **Export**, beside the heading, saves a PNG image of the chart, a CSV for each table, and “Result and conversation (JSON)”.
- “Where this result comes from”, after the result, opens on the investigation steps, the returned data, and how it was aggregated. A “SQL only” badge means the figures were computed directly from the data; “LLM” marks a summary written by a language model from a result already fetched.
- Each analysis you run becomes a step of the investigation. “Investigation steps”, inside “Where this result comes from”, lists them so you can look back; “Return to latest” brings you back to the newest.

### 11-3. Optional: a follow-up question in your own words

The notebook works without this. Where it is available to your account, a box under the latest result, “Ask about this result...”, takes a follow-up question in your own words. Press the send button (the paper-plane icon) for an answer grounded in the result on screen. As the note under the box says, the AI runs only when you send, and it answers from the stored result without fetching new data. For a stop-by-stop answer, select a stop first.

The box is for digging into the result already on screen; to start a new ranking, use an analysis card instead. If an answer cannot be produced, a message says why — the question is too long, traffic is high, or the connection dropped — so shorten the question, wait a moment, or try again.

When the box is not shown, free-text follow-ups are not available to your account. The investigation cards still work, because they are computed directly from the data.

### 11-4. Your investigations

On the notebook’s first screen, “Your investigations” beside the analyses lists your earlier investigations by date; search them to open one. While an investigation is open, “← Your investigations” at the top leads back to that screen, where you can start a new one. Each investigation’s menu renames, pins or deletes it. Investigations you run without signing in are kept only in the browser where you ran them.

If you are not sure which report to open, picking an analysis in the Notebook is often the quickest way in.

---

## 12. Model evaluation — how the forecast model is checked

**Model evaluation**, under **Reference** in the sidebar on admin pages and open to administrators only, shows how the ML model behind the route forecast on **Time** (6-3) is checked each week; its heading is “ML forecast model evaluation”. It opens without choosing an agency, and “← Back to (agency)” at the top returns to the Pulse of the agency you were viewing.

- The verdict: whether the latest evaluation was “Adopted” or “Not adopted (the previous model stays in use)”, when it was evaluated, and the model in use. When it was not adopted, “Why it was not adopted” lists the reasons.
- “Against the usual estimate”: how much less error the model’s forecast has than the usual estimate, which is the average delay at the same weekday and hour over the past 4 weeks. It also shows whether the “Adoption bar” was reached and how the gain varied by test day.
- “Runs inside the forecast range”: the share of actual delays that fell inside the forecast range, against its target.
- “By agency”: how each agency was scored (“On the model”, “Partly on the model” or “On the usual estimate (too little history)”), its comparison with the usual estimate and its mean error. An agency whose route forecast uses the model is marked “In the route forecast now”.
- “Past evaluations”: each week’s date, verdict and comparison with the usual estimate.

The evaluation is updated every Sunday. Until the first one, the page says “No evaluation yet.” When ML forecasts are not in the route forecast, the page says so at the top.

---

## 13. Glossary

What the words on the screens and in this manual mean.

### 13-1. Units of data

- **Feed**: the data an agency publishes. Delays are the departure delays its real-time feed (GTFS-Realtime) reports at each stop, used as they are; the Service does not work delays out from the timetable and vehicle positions. Route names, scheduled times, timetables and planned trips come from the timetable feed (GTFS).
- **Observation** (“Observations” in the tables): one trip departing one stop counts as one observation. When the same trip and stop are reported many times, the last report is used. “Observations” counts these, so one trip gives one observation per stop. The council report’s “Observations (stop level)” is the same count.
- **Reading**: one report from the feed. An observation keeps only the last reading of each trip at each stop.
- **First recorded stop**: the first stop where the real-time data reported the trip’s departure. For a trip with no report from the stop where it starts, it is a later stop. The staff list of late departures picks each trip by its delay there; the delay record (for reference) gives the delay at the stop where the passenger boarded.
- **Set aside as implausible**: a report more than 2 hours (7,200 seconds) late or early is left out as a feed fault.
- **Missing data**: days or hours with no observations are left out, not counted as on time.
- **Service day**: the date turns over at 04:00. A report that arrives between midnight and 04:00 counts toward the previous day.
- **Timetable type**: each day is classed by the timetable the agency ran that day, as weekdays, Saturdays, or Sundays & holidays; for an agency whose Saturday and Sunday timetables are the same, as weekdays or weekends & holidays. A day the timetable cannot class is classed by its day of the week and public holidays.
- **Route**: what the agency’s timetable codes as one route. Each row of the **Routes** table is one route. Route pickers put routes that share a name under one entry, with a count of its variants.
- **Service pattern**: one of the routes that share a name. A route picker lists the name once; open it to pick one of its service patterns.

### 13-2. Delay figures

- **Average delay**: the mean of the observations’ departure delays, in minutes. Early departures stay in the mean as negative delays.
- **Early departure**: an observation that left before its scheduled time; its delay is negative.
- **On time** and **On-time %**: an observation is on time when it left no later than the on-time tolerance and no earlier than the early tolerance. By default that is the industry standard, from 1 minute early to 5 minutes late. “Count early departures as on time” counts every early departure, and with 1 minute that is the legacy definition. On-time % is the share of observations that were on time. In the **Notebook**, an investigation that names how late counts, such as “on-time rate within 5 min”, counts every early departure as on time.
- **Early-departure rate**: the share of observations that left more than 1 minute early, or more than the early tolerance when one is set. It is counted whether or not early departures count as on time.
- **Over 5 min**: an observation whose departure delay is more than 5 minutes (300 seconds), whatever the on-time tolerance. “Share over 5 min” is their share of the observations, and “Over 5 min (count)” is how many there were.
- **Live’s “On-time rate” and “More than 5 min late”**: Live takes the latest report of each trip reporting now. The “On-time rate” is the share of those trips that were on time, under the same on-time window as the other screens (by default 1 minute early to 5 minutes late). On-time % on the other screens counts every observation in a period, while Live counts only the trips reporting now, so the two count different things. “More than 5 min late” is the number of trips later than the on-time window allows, and the time in its name follows the window’s late edge. A trip exactly 5 minutes late is on time, so under the default window it is counted the same way as “Over 5 min” on the other screens. A trip that left earlier than the early tolerance counts as neither late nor on time, and the note under the figures says how many there are.
- **p50 and p90**: the values halfway along (the median) and 90% of the way along when the values are sorted from smallest. p90 is a guide to a value exceeded about one time in ten. They are approximations, worked out from counts grouped into fixed-width steps.
- **wide margin**: shown when the 95% confidence interval (Wilson) of the on-time % is wider than ±5 points.
- **few data**: shown for a route with fewer than 100 observations.
- **Dwell**: the time, in seconds, from a trip’s arrival at a stop to its departure from it. The actual arrival and departure times are the scheduled times plus the delays the feed reports, so dwell is available only from feeds that report arrival delays. It counts only a departure the feed reported after it reported the arrival. A departure reported only before the arrival is a prediction, and gives no dwell.
- **Running**: the time, in seconds, from a trip’s departure from one stop to its arrival at the next. Where the stops in between have no report, it covers the whole stretch. The departure it starts from can be one the feed reported only as a prediction, before the trip reached that stop.

### 13-3. Service and spacing

- **Planned trips**: the number of trips the timetable planned to run over the period, counted day by day from the timetables running that day. When a timetable plans only some of the period’s days, the figure says how many were counted, such as “16/30 days a timetable plans”.
- **Service delivered %**: the share of planned trips not reported as cancelled. Trips the feed reports as cancelled, or as skipping every stop it gives a delay or a status for, are taken off the planned trips; a stop the feed lists with neither counts neither way, a trip that skips only some stops still ran, and a trip that never appears in the feed is not counted as cancelled. It shows “—” for a feed format that cannot report cancellations, or a feed a check has not confirmed reports them. It also shows “—” where the feed reported no cancelled trip in the period or the 90 days up to its end: nothing would come off the planned trips, so it would read 100% whatever ran. It returns once the feed reports one. Compare agencies and the council report give the reason.
- **Vehicle-km delivered %**: service delivered % applied to the planned vehicle-km, so the share is the same as service delivered %; a cancelled trip’s distance is taken to be an average trip’s. It is left out where service delivered % is, and shows “—” for an agency whose timetable has no route shapes (shapes.txt).
- **Headway quality**: for the high-frequency routes, how far the actual spacing strays. A route is high-frequency on a day when, in that day’s timetable, gaps of 12 minutes or less cover at least half of its scheduled gap time and its median stop sees five departures an hour or more for three hours in a row or more. A route frequent only in a morning burst or one rush is not. “Excess wait” is the average extra wait that the irregular spacing adds over the planned spacing.
