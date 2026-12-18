# Delay Dashboard — User Manual

This manual explains how to use and read the Delay Dashboard, one screen at a time. The full definitions of the figures are in “Methodology”, linked from About this app.

The screenshots use real data from Aomori City Bus (青森市バス), and their dates and figures are from the day they were taken. Every agency’s screens work the same way.

## 1. Choosing an agency

When you open the app, it first asks which agency (bus operator) you want to look at.

![Agency selection screen](./01-agency-select.en.png)

Agencies are grouped by prefecture, and each card shows the span its data covers. Agencies with no data yet are folded together at the end, under “No data yet (n)”. Use “Search by agency name” to narrow the list.

Click a card to open that agency’s **Pulse** (section 4). The app remembers your choice and starts on that Pulse next time. To switch to another agency, use the agency menu at the left end of the strip at the top of the screen (the agency’s name with ▾).

## 2. Finding your way around

The sidebar on the left lists the screens. Each screen answers one question.

| Screen | What it tells you |
|---|---|
| **Pulse** | How service ran over the period, and what changed |
| **Routes** | Which routes run late, and how one route looks stop by stop |
| **Time** | When delay happens |
| **Why** | Whether the time goes on waiting at stops or running between them |
| **Compare** | Weekdays against weekends and holidays, agencies against each other, planned departures, transfers |
| **Live** | The trips running now, and a replay of a past day |
| **Reports** | Documents to print or hand to someone |
| **Notebook** | Ready-made analyses you run and keep as investigations |

Under **Other** you’ll find **Places** and **Corridors** (section 12), **Pilot evaluations**, **Help** (this manual) and **About this app**. The account menu at the bottom of the sidebar switches **Language** and **Appearance**. You don’t need to sign in to look around.

- **Search**: **Search** at the top of the sidebar (⌘K on a Mac, Ctrl+K elsewhere) jumps to a screen, agency, route and more. Press g and then a letter to go straight to a screen. For example, g p opens Pulse and g r opens Routes.
- **My routes**: on a route’s page, open “Saved views ▾” and choose “Pin to My routes” to add the route to the sidebar. You can pin up to five routes per agency, saved in this browser only.
- **How fresh the data is**: “Analyzed through …” at the right end of the strip at the top is the last service day in the reports. When no new data has arrived for a day or more, a small dot appears at the start. It means collection is running late, not that the app is broken.
- **On a phone**: a bar at the bottom replaces the sidebar. The agency menu and the other screens are under **More**.

## 3. The scope bar: what a screen shows

On most agency screens, the bar at the top says in one line what is being counted. Click a button with ▾ to change a condition, and the screen updates straight away.

![The scope bar with its period open](./03-scope-bar.en.png)

| Condition | What you can choose |
|---|---|
| Period | “Last 7 days”, “Last 14 days”, “Last 30 days”, “Since collection began”, or a start and end date |
| Days | “All”, “Weekdays”, “Weekend”, or single days of the week |
| Timetable | Follows the agency’s timetable: weekday, Saturday, Sunday/holiday and so on |
| Time | “All hours”, or a time band such as “Morning (05–09)” |
| Routes | All routes, or one or more routes |
| On time | How late a departure can leave and still count as on time (1, 3 or 5 min), and how early departures count |

The default period is the 30 days up to the latest day with complete data. The default on-time window is up to 5 minutes late and up to 1 minute early. “Timetable” sorts each day by the timetable the agency ran that day, so a weekday holiday run on the Sunday/holiday timetable counts as Sunday/holiday.

- “Save current conditions” keeps the current conditions under **Saved views**, in this browser only.
- Once you change a condition, **Reset** appears at the end of the bar and puts the defaults back.
- A condition the screen doesn’t use is greyed out if you changed it from the default, with “Not used on this screen”.
- While the tab stays open, each screen remembers its own conditions. They are also part of the page’s address (URL), so a link you send opens the same view.

## 4. Pulse — the period at a glance

Pulse is the first screen you see after choosing an agency. It sums up the period in the scope bar so you can take it in at a glance.

![Pulse](./02-pulse.en.png)

- **The opening sentence**: compares the period’s average delay with the past 90 days.
- **Average delay**: the period’s average delay in minutes (13-2). The line under it says how many days and observations it rests on.
- **Past 90 days**: the average over the 90 days up to the day before the period starts, a guide to the usual level. It carries a tag such as “Better than the past 90 days”.
- **Average delay by day**: “See the trend on Time →” opens **Time** with the same conditions.
- The cards below show the hour with the most delay, how many routes run late, the average for each day type and how concentrated the delay is. Click one for a closer look.
- **Routes to check**: the five routes with the highest average delay, among routes observed at least 100 times.

Click the ⓘ beside a figure to see its definition and a link to the matching part of this manual.

## 5. Routes — which routes run late

The **Routes** screen puts every route observed in the period into one table. Each row is one route.

![Routes screen](./05-routes-ranking.en.png)

- The columns include the average delay, on-time rate, early-departure rate and share over 5 minutes. Tick “Show statistics” to add the observation count.
- “Better”, “About the same” and “Worse” beside an on-time rate compare it with the route’s own past 90 days. “wide margin” means the on-time rate has a wide error, so it is hard to compare as it stands.
- **Sort by** picks the figure to sort on. Start by sorting on the average delay to find the slow routes, then go to **Time** to see when they run late.
- Routes observed fewer than 100 times, routes that have stopped running and routes whose delay is always reported as zero are left out by default. Tick “Include routes observed fewer than 100 times” or the other boxes to put them back.
- The **Export** menu saves every row of the table as CSV or Excel.

![On-time rate](./08-routes-ontime.en.png)

Sorted by **On-time rate**, the table is followed by “Headway quality”. For routes with frequent service, it shows the extra wait caused by uneven intervals (“Excess wait”) and more.

Click a route to open its page. “This route at a glance” says where the route stands in its agency, and the page lists the average delay at each stop. When the route runs more than one path, pick one under “Path”, and use “Other direction” for the opposite way. The tabs are “By stop”, “Trips over time”, “Map” and “Timetable fit”. The figures show where delay builds up, but not, on their own, why.

## 6. Time — when delay happens

The **Time** screen has three reports: **Trend**, **Delay by route** and **Route forecast**. The ⓘ at the right end of the switch opens “How to read these reports”.

![How to read these reports](./06-reports-hint.en.png)

![Trend](./07-time-trend.en.png)

- **Trend**: the heading names the weekday and time band with the most delay on average. In the weekday × hour table, darker cells mean more delay, and a faint cell rests on few observations. The dashed line on the daily chart is the “7-day average”.
- Marks on the daily chart show schedule changes, operator alerts, public holidays, heavy rain, partly collected days and more. They help explain a sudden spike. Heavy rain marks a day with 20 mm of rain or more at the agency’s weather station (JMA AMeDAS). A partly collected day was observed at under half of a usual day of the same day type. A live-sampled day got most of its observations from live polling rather than the archive, so they are sparser.
- **Delay by route**: groups the routes by the size of their average delay. Switch between the **Weekday** and **Weekend/Holiday** chips to spot routes that run later at weekends.
- **Route forecast**: the weekdays and time bands when each route tends to run late. Where it says “ML forecast”, it uses a forecast model; elsewhere it uses the past average.

## 7. Why — what the data can explain

The **Why** screen shows where the time goes. Use the switch at the top to choose “Dwell/running time” or “Slow segments”.

![Why, for a feed whose arrival times can’t be taken in](./09-why.en.png)

- **Dwell/running time**: each route’s “Dwell avg” and “Running avg”, in seconds (13-2). These are time spent, not delays. A feed that doesn’t send arrival times can’t separate the two, and the screen says why, as in the screenshot above. These figures can’t be split by time of day, so they always cover the whole day.
- **Slow segments**: a map of how far the running time between neighbouring stops exceeds the timetable. The period is fixed to the latest eight complete weeks. The darker the line, the further the segment ran over in the latest week; a thick line marks a segment that has stayed slow.

## 8. Compare — side by side

The buttons at the top switch between “Weekdays and weekends/holidays”, “Agencies”, “Planned departures” and “Transfers”.

![Compare agencies](./10-compare-agencies.en.png)

- **Weekdays and weekends/holidays**: the gap in average delay between weekdays and weekends/holidays, overall and route by route. This page splits the days itself, so it doesn’t use the Days condition in the bar.
- **Agencies**: one table of every agency, compared over the period only. Only agencies with enough data to compare are ranked; the others follow under “Not ranked”, each with the condition it misses. The conditions are under “Comparability conditions” in “Methodology”. Every agency’s on-time rate uses the same definition, with no adjustment for how detailed a feed is or how much slack a timetable builds in. Click an agency’s name to open its **Live** screen. Open “How to read this” for what each column means, such as Planned trips, Service delivered %, Observation coverage and Vehicle-km delivered %. “Behind” marks an agency whose totals haven’t caught up with the latest data yet, so the most recent days may be missing.
- **Planned departures**: a map of every agency’s stops, coloured by how many departures the timetable plans. Switch to “Longest gap” to highlight stops with long stretches without a departure.
- **Transfers**: for transfers an admin has set up, how often the planned connections held. The period is the latest 28 days.

## 9. Live — the trips running now

**Live** shows the trips running now (its heading reads “Current observations”). It refreshes every 30 seconds.

![Live](./11-live.en.png)

- The map shows each trip at the stop it last reported, not at a GPS position.
- “Trips to check” in the right-hand panel gives the count of trips reporting now and a list of the late ones.
- Live’s “On-time rate” counts only the trips reporting now, each once by its latest report. It counts something different from the on-time rate for a period.
- When no vehicle is reporting, the panel says why. No vehicles between midnight and 5 a.m. is normal.

### 9-1. Bus Town

**Bus Town** replays a past day, showing where buses ran late and by how much. Open it from “Replay a past day in Bus Town” on the Live map, or with g b on the keyboard. Positions between stops are estimated. For a day it can’t replay, “Open this day on Time” shows that day’s observations.

## 10. Reports — documents to hand on

The **Reports** screen has four tabs: “Period summary”, “Saved analyses”, “Council report & delay record” and “Timetable revisions”. A printed page (“Print / Save as PDF”) ends with the data source.

- **Period summary**: the period on one printable page. The **Export** menu saves an image or CSV, and offers “Create share link”.
- **Saved analyses**: analyses saved earlier. Nothing new is added here, so to keep the current conditions, use “Saved views” (section 3).
- **Council report**: a summary of the period for a regional transport council. It can also be saved as Excel or PowerPoint.
- **Delay record (for reference)**: choose the date, route, trip and the stop you boarded at, and it shows how late that trip left. It is a reference built from the real-time data the agency publishes, not a delay certificate issued by the operator. Open “Late departures (delay at each trip's first recorded stop)” to list the chosen date's late trips on every route.
- **Timetable revisions**: compares the timetable before and after each revision, showing how departures and last trips changed.

![Delay record (for reference)](./15-reports-certificate.en.png)

## 11. Notebook — ready-made analyses

The **Notebook** lets you pick a ready-made analysis and run it. You choose an analysis rather than type a question. The figures are the same as on the other screens.

![Notebook](./12-ask-landing.en.png)

- A new investigation starts from the conditions of the screen you were just on.
- Under “Run at once”, press “Run” and the result appears straight away. Under “Analyses for one route”, pick a route first.

![Notebook result](./13-ask-answer.en.png)

- The conditions a result ran under sit beside it. Changing the conditions later doesn’t change a result already run. The line under the summary gives the basis for the figures.
- Open “Where this result comes from” to see what data was fetched and how it was counted.
- Where follow-ups are available, an “Ask about this result...” box appears under the result. An AI answers from the result on screen and fetches no new data.
- Past investigations are listed under “Your investigations”. Investigations run without signing in are saved in that browser only.

## 12. Places and corridors (every agency)

Two screens under **Other** in the sidebar look across agencies. The only conditions they use are the period and the days.

- **Places**: a stop served by several operators, seen as one place. Search under “Stop name”, or follow “All operators at this place →” from the **Planned departures** map. “Observed, by operator” lists operators by name and never adds them together or ranks them, because the gap between a feed’s predictions and what actually happens differs from one operator to the next.
- **Corridors**: a run of stops set by an admin, seen across every operator that runs along it. Running time between stops is judged the same way as **Why**’s “Slow segments”.

## 13. Glossary

The words used on screen and in this manual. The full definitions are in “Methodology”, linked from About this app.

### 13-1. Units of data

- **Delay**: the departure delay the real-time feed (GTFS-Realtime) reports at each stop, used as it is. It is the feed’s prediction, not a measured departure time.
- **Observation** and **Observations**: one trip leaving one stop is one observation. When the same trip and stop are reported more than once, the last value is used.
- **Service day**: the date changes at 4 a.m. Reports from midnight to just before 4 a.m. count toward the previous day’s service.
- **Implausible reading**: a report more than two hours late or early is left out.
- **Route**: a unit of service the timetable gives one code. Each row of the **Routes** table is one route.

### 13-2. Delay figures

- **Average delay**: the average departure delay across observations, in minutes. Each departure uses the last delay the feed reported for it, a prediction. Early departures count as negative.
- **On-time rate**: the share of observations no later than the on-time window and no earlier than the early window. The default is up to 5 minutes late and up to 1 minute early. A stop with no delay report counts as neither on time nor late.
- **Early-departure rate**: the share of observations that left earlier than the early window allows (1 minute by default).
- **Over 5 min**: an observation more than 5 minutes late. Changing the on-time window doesn’t change it.
- **wide margin**: shown when the on-time rate’s 95% confidence interval is wider than ±5 points.
- **few data**: shown when a route has fewer than 100 observations.
- **Median** and **p90**: shown in the Notebook’s tables, in minutes. The median is the middle delay when all are sorted; p90 is the delay 90% of observations stay within, so about one in ten runs later.
- **Dwell**: the time, in seconds, from a trip’s arrival at a stop to its departure. It can only be worked out for feeds that send arrival delays.
- **Running**: the time, in seconds, from a trip’s departure from one stop to its arrival at the next.
