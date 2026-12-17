# Delay Dashboard — User Manual

This manual goes through the Delay Dashboard one screen at a time. Read it when you first use the app, or when a screen leaves you unsure how to read it.

The screenshots use real data from Aomori City Bus (青森市バス). Their dates and figures are from the day they were taken, so the screens you open will show different ones. Every agency’s screens work the same way.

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
12. [Model evaluation (for admins)](#12-model-evaluation-for-admins)
13. [Glossary](#13-glossary)

---

## 1. Choosing an agency

When you open the app, it first asks which agency (bus operator) you want to look at.

![Agency selection screen](./01-agency-select.en.png)

- Agencies are grouped by prefecture, with the prefectures that have the most agencies first.
- “Data through …” at the top says how far the data reaches.
- Each card shows the span its data covers and how many observations it holds. An agency whose updates have stopped reads “No updates after …”.
- Agencies with no data yet are folded together at the end, under “No data yet (n)”.
- When there are many agencies, use “Search by agency name” to narrow the list.
- The top-right corner switches the display language. The links at the bottom open Help, About this app and Admin sign-in.

Click a card to open that agency’s **Pulse** (section 4). The app remembers your choice and starts on that Pulse the next time you open it. When only one agency is set up, you skip this screen.

### Switching agencies

Use the agency menu at the left end of the strip at the top of the screen (the agency’s name with ▾). Type part of a name to narrow the list. You stay on the same screen, now showing the new agency. The one exception is a route’s page: routes belong to one agency, so you land on the **Routes** list instead.

You can also type an agency’s name into Search (section 2). On a phone, the agency menu is under **More**.

---

## 2. Finding your way around

### The sidebar

The sidebar on the left lists the screens. Each screen answers one question.

| Screen | What it tells you |
|---|---|
| **Pulse** | How service ran over the period, and what changed |
| **Routes** | Which routes run late, and how one route looks stop by stop |
| **Time** | When delay happens: by day, by day of the week and by hour |
| **Why** | Where the time goes: waiting at stops or running between them |
| **Compare** | Weekdays against weekends and holidays, agencies against each other, planned departures, transfers |
| **Live** | The trips running now, and a replay of a past day (Bus Town) |
| **Reports** | Documents to print or hand to someone |
| **Notebook** | Ready-made analyses you run and keep as investigations |

On a computer, the sidebar is drawn like a route map. Today’s figures sit under two of the screens: “Today’s mean …” under **Pulse**, and “… unusually late today” under **Live**.

Under **More** you’ll find **Places**, **Corridors**, **Pilot evaluations**, **Help** (this manual) and **About this app**. Where the site takes feedback, **Send feedback** is there too.

The arrow beside the app’s name folds the sidebar down to icons. The account menu at the bottom (your name, or **Guest**) holds Admin sign-in, **Language** and **Appearance** (System, Light or Dark). You don’t need to sign in to look around.

### My routes

You can add the routes you check often to **My routes** in the sidebar. On a route’s page (5-4), open “Saved views ▾” at the right end of the scope bar and choose “Pin to My routes”. Choose it again to remove the route.

- My routes shows each route’s average delay today. Click one to open its page.
- You can pin up to five routes per agency.
- The list is saved in this browser only. It doesn’t follow you to another browser or device.
- It doesn’t appear on a phone.

### Searching and jumping

Click **Search** at the top of the sidebar to open the search box. The shortcut is ⌘K on a Mac and Ctrl+K elsewhere. Type a name to jump to a screen, agency, route, report or time band. When nothing matches, “Find a stop” searches **Places** (8-5) for what you typed.

From the keyboard, press g and then a letter to go straight to a screen. For example, g p opens Pulse and g r opens Routes. Hover over a screen in the sidebar to see its letter.

### How fresh the data is

The right end of the strip at the top reads “Analyzed through …”. That is the last service day in the reports. After it comes the time the app last received live data.

Click it to open “How fresh the data is”. It shows how far the reports reach and how much data was set aside as implausible. The figures on screen already leave that data out.

When no new data has arrived for a day or more, a small dot appears at the start. It means data collection is running late, not that the app is broken. When many readings are set aside, a notice also appears at the top of the screen (“… implausible readings are left out of the figures.”).

### On a phone

On a narrow screen, a bar at the bottom replaces the sidebar. It holds **Pulse**, **Routes**, **Time**, **Reports** and **More**. **More** holds the agency menu, the other screens, Help and the account menu.

---

## 3. The scope bar: what a screen shows

On most agency screens, the bar at the top says in one line what is being counted. The first time you open Pulse, it reads like this:

> Period [(period) 30 days ▾]  Days [All ▾]  Timetable [All ▾]  Time [All day ▾]  Routes [All ▾]  Saved views ▾

![The scope bar with its period open](./03-scope-bar.en.png)

Each button with ▾ shows the current value. Click it to change the value, and the screen updates straight away. A condition you have changed from the default shows in blue. The period button shows the number of days. When some days in the period have no data, it also shows how many days were observed.

| Condition | What you can choose |
|---|---|
| Period | “Last 7 days”, “Last 14 days”, “Last 30 days”, “Since collection began”, or exact “From” and “To” dates. You can also drag across the small daily chart |
| Days | “All”, “Weekdays”, “Weekend”, or single days of the week |
| Timetable | Follows the agency’s timetable: “Weekday”, “Saturday” and “Sunday/Holiday”, or “Weekday” and “Weekend/Holiday” |
| Time | “All hours”, or a time band such as “Morning (05–09)” or “Evening (17–20)” |
| Routes | All routes, or one or more routes |
| On time | How late a departure can leave and still count as on time (1, 3 or 5 min), and how early departures count |

The default period is the 30 days up to the latest day with complete data. The default on-time window is the industry standard: up to 5 minutes late and up to 1 minute early. Only screens that count on-time departures, such as **Routes**, show the “On time” condition.

- **Saved views**: “Save current conditions” saves the current conditions under a name. Pick one from the list to switch back to it. Saved views stay in this browser.
- **Reset**: appears at the end of the bar once you change a condition. It puts every condition back to its default.
- **Unused conditions**: a condition the screen doesn’t use is greyed out if you changed it from the default, with “… is not used on this screen”.

While the tab stays open, each screen remembers its own conditions. Changing the period on **Routes** doesn’t change it on **Time**. The conditions are also part of the page’s address (URL), so a link you send opens the same view.

---

## 4. Pulse — the period at a glance

Pulse is the first screen you see after choosing an agency. It sums up the period set in the scope bar so you can take it in at a glance.

![Pulse](./02-pulse.en.png)

The first time you open it, a short tour explains what delay and on time mean here. “Later” closes it. Finish it with “Got it” and it won’t appear again in this browser.

- **The opening sentence**: compares the period’s average delay with the past 90 days, as in “The average was … min, … longer than the past 90 days”. It is left out when there is no past 90 days to compare with. When the latest day ran especially late for the period, the sentence also gives that day’s average and its place.
- **Average delay**: the period’s average delay in minutes, from the feed’s predictions (13-2). The line under it says how many days and observations it rests on.
- **Past 90 days**: the average over the 90 days up to the day before the period starts, a guide to the agency’s usual level. It carries a tag: “Better than the past 90 days”, “About the same as the past 90 days” or “Worse than the past 90 days”. When there isn’t enough data, it says why instead of giving a figure.
- **Average delay by day**: a line of each day’s average over the period. “See the trend on Time →” opens **Time** (section 6) with the same conditions.
- **Heaviest hour**, **Averaging … min or more late**, **By service day** and **Delay concentration**: the peak of the delay, how many routes run that late on average, the average for each day type such as weekdays or weekends/holidays, and whether the delay sits on a few routes. Click one for a closer look.
- **Routes to check**: the five routes with the highest average delay, the same as the top of the **Routes** table (5-1). Only routes observed at least 100 times are listed. Click a route to open its page.

Click the ⓘ beside a figure to see its definition and a link to the matching part of this manual.

---

## 5. Routes — which routes run late

The **Routes** screen puts every route observed in the period into one table. Click a route to open its page.

### 5-1. The table on Routes

![Routes screen](./05-routes-ranking.en.png)

Each row is one route, pooling every observation in the period. The period counted is shown above the table.

| Column | What it shows |
|---|---|
| Route | Click it to open the route’s page (5-4) |
| Avg (min) | The average delay |
| On-time % | The share of departures within the on-time window. Closer to 100% is better |
| Early (> 1 min) | The share of departures that left more than 1 minute early |
| Share over 5 min, Over 5 min (count) | The departures more than 5 minutes late, as a share and as a count |
| Observations | How many observations the row rests on. Shown once you tick “Show statistics” |

- “Better”, “About the same” and “Worse” beside an on-time rate compare it with the route’s own past 90 days.
- “wide margin” means the on-time rate has a wide error, so it is hard to compare as it stands (13-2).
- **Sort by** picks the figure to sort on: **Average delay**, **On-time rate**, **Share over 5 min** or **Impact (count)**. “Best first” reverses the order.
- Under **Download** in the **Export** menu, you can save every row of the table as CSV or Excel.
- When the agency has set targets for its routes, a “Minimum performance standard” follows the table.

Not sure where to start? Sort by **Average delay** to find the slow routes, then go to **Time** (section 6) to see when they run late.

### 5-2. Which routes the table lists

- Routes observed fewer than 100 times are left out by default, so a handful of trips can’t swing the order. Tick “Include routes observed fewer than 100 times” to add them; they carry “few data”.
- Routes that have stopped running, and routes whose delay is always reported as zero, are left out too. They are listed above the table under “Left out by default:”. Tick one to put it back.
- The table shows 20 routes at a time. Use the buttons under it to move to the next page or show every route in one table.

### 5-3. Sorted by on-time rate

![On-time rate](./08-routes-ontime.en.png)

Sorted by **On-time rate**, the table is followed by “Headway quality”. For routes with frequent service (13-3), it shows the “Excess wait” and the “Long-gap rate”.

### 5-4. A route’s own page

A route’s page looks at one route in detail. You can open it from the **Routes** table, from **Routes to check** on Pulse, or from the trip list on Live.

- **This route at a glance**: a sentence says where the route stands in its agency, followed by its average delay, on-time rate, share over 5 minutes and more, each with its place. Each also carries a tag comparing it with the past 90 days.
- “This route by time of day →” and “Why this route runs late →” open **Time** and **Why** for this route alone.
- **Delay by stop**: the mean departure delay at each stop. When the route runs more than one path, pick one under “Path”, and use “Other direction” to switch to the opposite way. A sentence names the segment where delay grows most. Tick “Compare with the previous period” to add the average for the same number of days just before.
- Four tabs: “By stop”, “Trips over time” (each trip on the last day the route ran), “Map” and “Timetable fit”.
- The **Export** menu saves the stop figures as CSV.

The figures are averages along the chosen path. They show where delay builds up, but not, on their own, why.

Admins also see the route’s **Report card** on this page: a monthly grade from A to F.

---

## 6. Time — when delay happens

The **Time** screen has three reports, **Trend**, **Delay by route** and **Route forecast**, chosen with the switch at the top. The ⓘ at the right end of the switch opens “How to read these reports”, which says what each report is for.

![How to read these reports](./06-reports-hint.en.png)

### 6-1. Trend

![Trend](./07-time-trend.en.png)

- **Heading**: the weekday and time band with the most delay on average over the period, as in “Latest on average: Wed Morning (5–9h)”.
- **Average delay by weekday × hour**: days of the week against the hours of the day (0–23). Darker cells mean more delay; a faint cell rests on few observations.
- **The daily chart**: the average delay day by day. The dashed line is the “7-day average”. A rising line means delay is growing. Drag across the chart to narrow the period, and use “Reset period” to undo it.
- **Time-band heatmap**: hours down the side, dates along the bottom. Click a cell to narrow the screen to that day and time band.

Marks on the daily chart show what happened on a day, which helps explain a sudden spike. Tick the boxes under the chart to turn each kind of mark on or off.

| Mark | What it means |
|---|---|
| Schedule change | A new timetable took effect |
| Note | An event an admin wrote down, such as a traffic restriction or roadworks |
| Operator alert | A service alert the operator published, such as a suspension or a detour |
| Public holiday | A national public holiday |
| Heavy rain | 20 mm of rain or more in the day (source: Japan Meteorological Agency) |
| Partly collected day | A day observed at less than half the usual level |
| Live-sampled day | A day observed mostly through live polling, so its observations are sparser |

The shading has five steps: “under 1.5 min”, “1.5–2.5 min”, “2.5–3.5 min”, “3.5–5 min” and “5 min or more”. The same minutes are the same colour on every screen. A trend needs a period of two days or more.

### 6-2. Delay by route

Each route’s average delay, folded into four groups by size: “5 min or more”, “3.5–5 min”, “2.5–3.5 min” and “under 2.5 min”. Only the slowest group starts open. Click a group’s heading to open or close it.

The chips above the list (**All services**, **Weekday**, **Weekend/Holiday**) pick the days counted. Switch between weekday and weekend/holiday to spot routes that run later at weekends. Each day is sorted by the timetable the agency ran that day, so a public holiday counts with weekends.

### 6-3. Route forecast

The weekdays and time bands when each route tends to run late. “Day × time of day (all routes)” shows the whole agency, and “Routes that ran late” lists the routes. Click a route to see its breakdown.

When a forecast model is available, the screen says “ML forecast” and uses the model’s forecast. Hours without a forecast use the past average, marked with a small dot in the cell.

---

## 7. Why — what the data can explain

The **Why** screen shows where the time goes. Use the switch at the top to choose “Dwell/running time” or “Slow segments”.

![Why, for a feed whose arrival times can’t be taken in](./09-why.en.png)

**Dwell/running time** shows, for each route, the average time spent at stops (“Dwell avg”) and running between them (“Running avg”), in seconds. They are time at stops and between stops, not delays, and they rest on the feed’s predictions (13-1, 13-2).

- Under it come “Rain vs. dry average delay” and “Headway quality”.
- A feed that doesn’t send arrival times can’t separate dwell from running. The screen then reads “(agency)’s feed can’t separate dwell from running time”, and “See when delay happens” takes you to **Time**. The screenshot above shows this case.
- Analyses the screen can’t show are gathered at the end under “Analyses not shown”, each with its reason.
- These analyses can’t be split by time of day, so they always cover the whole day.

### 7-1. Slow segments

A map of how far the running time on each segment, from one stop to the next, exceeds the timetable.

- Use “Days” in the bar to choose weekdays or weekends/holidays, and “Time” to choose the departure time band. The period is fixed to the latest eight complete weeks.
- The darker the line, the further the segment ran over in the latest week. A segment that has stayed slow is drawn thicker. Click a line for its figures.
- “Segments that stayed slow” lists the segments that have run slower than the timetable for several weeks in a row, longest-standing first. “Download CSV” saves the list.
- The figures are estimates based on the feed’s predicted times.

---

## 8. Compare — side by side

The four buttons at the top switch the comparison: “Weekdays and weekends/holidays”, “Agencies”, “Planned departures” and “Transfers”. The line under the heading puts what each comparison answers as a question.

### 8-1. Weekdays and weekends/holidays

The page opens with “Average delay, weekday vs weekend/holiday”. It says which runs later on average and by how many minutes, with the days and observations behind each side. When there is no gap, it reads “No gap in average delay”.

Under it, “Route by route” draws each route’s weekday average (a circle) and weekend/holiday average (a diamond), joined by a line. Routes with the biggest gap come first; the rest open under “… more routes”.

This page splits weekdays from weekends and holidays itself, so it doesn’t use the Days condition in the bar.

### 8-2. Agencies

![Compare agencies](./10-compare-agencies.en.png)

One table of every agency. The only condition it uses is the period.

- Agencies with enough data to compare are ranked, highest average delay first.
- An agency is ranked when its observation coverage is at least 70%, its on-time rate’s 95% confidence interval is within ±3 points, and outliers are at most 5%.
- The other agencies follow under “Not ranked” in name order, each with the first condition it misses and its number, such as “Observation coverage 41.0% (below 70%)”.
- Agencies with no observations in the period are named on one last line, “No observations in this period (n agencies):”.
- Each row shows the average delay, on-time rate, “Observation coverage”, “Planned trips”, “Service delivered %” and more. “How to read this” explains each one.
- “Behind” means the agency’s figures haven’t caught up with its latest data yet.
- Click an agency’s name to open its **Live** screen.

Every agency’s on-time rate uses the same industry-standard definition. No adjustment is made for how detailed a feed is, or for how much slack a timetable builds in.

### 8-3. Planned departures

A map of every agency’s stops, coloured by how many departures the timetable plans. Choose a day type (weekday, Saturday or Sunday/holiday) and a time band. The default is weekdays, 10:00 to 16:00.

- “Departures per hour” colours each stop by its number of departures.
- “Longest gap” highlights stops with no departure for longer than “Highlight gaps over” (60 minutes by default).
- Click a stop to see its departures, its longest gap, and its first and last departure. “All operators at this place →” sets every operator that stops there side by side (8-5).
- Agencies whose timetable can’t be read are listed under “Operators not shown”, each with its reason.
- Below the map, you can save a list of places with few departures (Places to monitor) as Excel or CSV.

### 8-4. Transfers

How often the connections planned at a hub, from one route to another, actually held. Transfers are set up by an admin. Pick one under “Transfers” and switch between day types. The period is the latest 28 days.

- “Connections” shows how many planned connections held, how many were missed and how many had no observation.
- With enough observations, it suggests how many minutes to allow for the transfer in the next timetable.
- You can also see “Held and missed by hour of arrival”, “Realised wait against the riders’ tolerances” and “Days with the most missed connections”.
- The figures are based on the feed’s predicted times.

### 8-5. Places — one stop, every operator

A place is a stop served by several operators, treated as one place whoever runs it. Search by name from “Places” under **More** in the sidebar, or follow “All operators at this place →”. The only conditions in the bar are the period and the days (weekday, Saturday or Sunday/holiday).

- Type a name into “Stop name”. Results come in two groups: “Served by more than one operator” and “Served by one operator”.
- A place’s page opens with the number of departures on the chosen day. It adds up each operator’s timetable on a typical day of that kind.
- “Planned departures by hour” shows the departures hour by hour. “View as a table” shows the numbers.
- “Observed, by operator” gives each operator’s on-time rate and average delay over the period. Operators are listed by name, never added together or ranked, because the gap between a feed’s predictions and what actually happens differs from one operator to the next.
- You can also see “Stops at this place” and “Corridors through this place”.

### 8-6. Corridors — a run of places, every operator

A corridor is a run of places set by an admin (for example, Hiroshima Station → Kamiyacho), seen across every operator that runs along it. Open one from “Corridors” under **More** in the sidebar, or from “Corridors through this place” on a place’s page. When no corridor has been set up yet, the screen says so and links to “Find a place”.

- The page opens with the number of trips along the corridor on the chosen day.
- “Planned trips along the corridor by hour” stacks each operator’s trips hour by hour.
- “Trips along the corridor on time, by operator” gives the share of each operator’s trips along the corridor that ran on time.
- Pick a stretch under “Between neighbouring places” for a one-sentence summary of its departure hours and intervals.
- “Running time between places” shows, stretch by stretch and operator by operator, how far the running time exceeds the timetable. It is judged the same way as **Why**’s “Slow segments”.
- You can also see “Observed, by place and operator” and “Places along the corridor”.

Open “How trips are counted”, “How intervals are counted” and “How stretches are read” for the details.

---

## 9. Live — the trips running now

**Live** shows the trips running now (its heading reads “Current observations”). It refreshes every 30 seconds. The top of the right-hand panel shows the time of the last report (“Last updated …”). “Refresh now” fetches the latest straight away.

![Live](./11-live.en.png)

- The map shows each trip at the stop it last reported, not at a GPS position.
- Hover over a trip for its details. “Pin this trip” keeps them on screen.
- The bar under the map holds “Fit all trips in view”, “Layers” (the map style) and “Play the day”. During a replay, “Back to current observations” returns to now.
- The bar above the map offers “Routes” and “On time”. Live is about the trips running now, so the period and the other conditions don’t apply.
- “Trips to check” in the right-hand panel gives “Observed”, “More than 5 min late” and “On-time rate” for the trips reporting now, and a list of the late trips. A trip in the list takes you to its route’s page. “Download CSV” saves the list.

Live’s “On-time rate” counts only the trips reporting now. It counts something different from the on-time rate for a period (13-2).

When no vehicle is reporting, the top of the right-hand panel says why. After the last trip it reads “Today’s service has ended”; before the first trip it gives the first departure time. No vehicles between midnight and 5 a.m. is normal. When reports stop arriving for a while, it gives the time the last one came in.

### 9-1. Bus Town

**Bus Town** replays a past day, showing where buses ran late and by how much. Open it from “Replay a past day in Bus Town” on the Live map, from **More** on a phone, or with g b on the keyboard.

- Choose a day under “Day to replay”. The list holds recent days with observations.
- You can play, pause and choose the speed (“… min/s”).
- “On time right now” shows how many of the buses running at that moment were on time, alongside the “Slowest route”.
- Positions between stops are estimated. Open “How we know” for how it works.
- Bus Town replays a single day, so the period, days, time and routes conditions don’t apply.
- For a day it can’t replay, “Open this day on Time” shows that day’s observations on the **Time** screen.

---

## 10. Reports — documents to hand on

The **Reports** screen has four tabs: “Period summary”, “Saved analyses”, “Council report & delay record” and “Timetable revisions”.

A printed page (“Print / Save as PDF”) ends with the data source. A CSV that opens with notes carries the same source at the end of its notes.

### 10-1. Period summary

The period on one printable page.

- The period’s “Average delay” in large type, next to the “On-time rate”, “Share over 5 min” and “Observations”.
- An “Average delay by day” chart. It also names the day whose average delay rose furthest above the 7-day average, and the routes that ran latest that day.
- A table of the ten routes with the highest average delay. “Every route on the Routes table” opens the **Routes** table.
- The **Export** menu saves a PNG image or CSV, and offers “Create share link” and “Print / Save as PDF”.

### 10-2. Saved analyses

Analyses saved earlier from a route’s page. Nothing new is added here; to keep the current conditions, use “Saved views” (section 3). Click one to reopen it with the latest data, or “Delete” to remove it.

### 10-3. Council report & delay record

The switch at the top chooses between the **Council report** and the **Delay record (for reference)**.

The **Council report** sums up the period for a regional transport council. It holds the main figures (on-time rate, early rate, average delay, planned trips, service delivered % and more), a written summary and notes. The **Export** menu also saves it as Excel or PowerPoint.

The **Delay record (for reference)** records how late the trip you rode left a stop. It is a reference built by this service from the real-time data the agency publishes, not a delay certificate issued by the operator.

![Delay record (for reference)](./15-reports-certificate.en.png)

1. Under “Date”, choose the day you rode.
2. Under “Route”, choose the route you rode.
3. Under “Trip”, choose your trip. The day’s trips are listed in departure order.
4. Under “Stop you boarded at”, choose the stop. Stops with a departure on record are marked “(recorded)”.

You get one sentence, such as “The 17:42 departure left Kamiyacho-higashi 8 min late (17:50).”, with the scheduled time, the actual departure and the delay. “Print / Save as PDF” prints it. When the chosen stop has no record, it gives the delay at the recorded stops just before and after.

For staff, “Late departures (delay at each trip's first recorded stop)” lists every trip that left late on the chosen day.

### 10-4. Timetable revisions

Compares the timetable before and after each date it changed (a revision). Choose the revision under “Revision”. The latest one opens first.

- “By day type” shows, for weekdays, Saturdays and Sundays/holidays, how departures rose or fell and how many stops lost all their departures.
- “Stops that changed” lists the stops whose departures, first trip or last trip changed, those that lost the most departures first.
- “Routes” compares each route’s trips and last trip before and after. Once a week of figures has built up after the revision, it adds the on-time rate and average delay before and after.
- “Download CSV” and “Download Excel” save the comparison.

---

## 11. Notebook — ready-made analyses

The **Notebook** lets you pick a ready-made analysis and run it straight away. You choose an analysis rather than type a question. Results come as tables and charts, and are kept, with their conditions, as an investigation. The figures are the same as on the other screens.

![Notebook](./12-ask-landing.en.png)

### 11-1. Running an analysis

- The bar at the top (section 3) shows the analysis’s conditions. A new investigation starts from the conditions of the screen you were just on.
- Under “Run at once”, press “Run” and the result appears straight away. These cover, for example, the routes with the most delay and the routes with the lowest on-time rate.
- Under “Analyses for one route”, pick a route first, then run. These are “Explore all stops by pattern”, “Which stops have larger delays?”, “Route delay trend”, “Weekday vs Weekend/Holiday” and “Route overview”.
- “Start another analysis”, after a result, takes you back to the start.

### 11-2. Reading the result

![Notebook result](./13-ask-answer.en.png)

- The heading is the analysis’s name, with the conditions it ran under beside it. Changing the conditions later doesn’t change a result already run.
- The line under the summary gives the basis for the figures: how many observations they rest on and how they were counted.
- The buttons under the result suggest a next step, such as “View morning peak only” or “Compare with the period before”.
- The link at the end of a result opens the screen that shows the same figures, with the same conditions.
- **Export** saves a PNG image of the chart, a CSV for each table, and “Result and conversation (JSON)”.
- Open “Where this result comes from” to see how the investigation went, what data it fetched and how it was counted. “SQL only” marks figures counted straight from the data; “LLM” marks a summary an AI wrote from the result. “Return to latest” goes back to the latest result.

### 11-3. Optional: a follow-up question in your own words

Where follow-ups are available, an “Ask about this result...” box appears under the latest result. Type a question and an AI answers from the result on screen. The AI runs only when you send a question, and it fetches no new data. For a new ranking, choose an analysis instead.

If the box doesn’t appear, follow-ups aren’t available, but the analyses still work.

### 11-4. Your investigations

“Your investigations”, on the Notebook’s opening screen, lists past investigations by date. Search to find one and open it. Each investigation’s menu lets you rename, pin or delete it. Investigations run without signing in are saved in that browser only.

---

## 12. Model evaluation (for admins)

**Model evaluation** in the admin area (headed “ML forecast model evaluation”) is open to admins only. It shows how the forecast model behind **Time**’s Route forecast (6-3) was checked each week.

---

## 13. Glossary

What the words on screen and in this manual mean. The full definitions are in “Methodology”, linked from About this app.

### 13-1. Units of data

- **Feed**: the data an agency publishes. Delay is the departure delay the real-time feed (GTFS-Realtime) reports at each stop, used as it is. It is the feed’s prediction, not a measured departure time, and this service does not work out delay from vehicle positions. Route names, scheduled times and planned trips come from the timetable feed (GTFS).
- **Observation** and **Observations**: one trip leaving one stop counts as one observation. When the same trip and stop are reported more than once, the last value is used. A trip gives as many observations as the stops it calls at.
- **Implausible reading**: a report more than two hours late or early is treated as a feed fault and left out.
- **Missing data**: a day or hour with no observations is never counted as on time; it is left out.
- **Service day**: the date changes at 4 a.m. Reports from midnight to just before 4 a.m. count toward the previous day’s service.
- **Timetable type**: each day is classed as weekday, Saturday or Sunday/holiday by the timetable the agency ran that day. For an agency that runs the same timetable on Saturdays and Sundays, it is weekday or weekend/holiday.
- **Route**: a unit of service the timetable gives one code. Each row of the **Routes** table is one route.

### 13-2. Delay figures

- **Average delay**: the average departure delay across observations, in minutes. Each departure uses the last delay the real-time feed reported for it, a prediction rather than a measured time. Early departures count as negative.
- **Early**: an observation that left before its scheduled time.
- **On time** and **On-time rate**: a departure is on time when it is no later than the on-time window and no earlier than the early window. The default is the industry standard: up to 5 minutes late and up to 1 minute early. The on-time rate is the share of observations that were on time.
- **Early rate**: the share of observations that left more than 1 minute early.
- **Over 5 min**: an observation more than 5 minutes late. Changing the on-time window doesn’t change it.
- **Live’s “On-time rate”**: counts each trip reporting now once, using its latest report. The on-time rate on other screens counts every observation in the period, so the two count different things.
- **p50** and **p90**: line the values up from smallest to largest, and these are the values at the 50% mark (the median) and the 90% mark. p90 is the time exceeded about one time in ten.
- **wide margin**: shown when the on-time rate’s 95% confidence interval is wider than ±5 points.
- **few data**: shown when a route has fewer than 100 observations.
- **Dwell**: the time, in seconds, from a trip’s arrival at a stop to its departure. It can only be worked out for feeds that send arrival delays.
- **Running**: the time, in seconds, from a trip’s departure from one stop to its arrival at the next.

### 13-3. Service and spacing

- **Planned trips**: the trips the timetable planned to run in the period.
- **Service delivered %**: the share of planned trips that were not reported cancelled. For an agency whose feed doesn’t report cancellations, it reads “—” with the reason.
- **Vehicle-km delivered %**: the planned vehicle-km with the service delivered % applied.
- **Headway quality**: for routes with frequent service, how far the actual intervals strayed. “Excess wait” is the extra average wait caused by uneven intervals, compared with a service that ran exactly to plan.
