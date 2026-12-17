# Audience and job

English | [日本語](audience.ja.md)

Who the app is for, the one job it does for them, and what that means for each
screen. Read it before proposing, building or reviewing anything a reader sees. A
screen, a default or a new feature that serves no one here needs a reason before it
is built.

## What the app is

A personal project, run by one person: a portfolio piece that is also meant to be
genuinely usable. It reads the GTFS and GTFS-Realtime feeds that Japanese operators
publish and turns them into reliability figures that can be compared across feeds
and regions, nationwide rather than for one city.

It works from public feeds alone. It needs no operator's internal systems and no
relationship with any operator. It is not a marketing tool, and it is not a product
sold to operators or negotiated with them.

## The primary user and their job

**People interested in transit or data**: researchers, students, journalists and
transit enthusiasts.

Their job: *compare how reliably buses run across feeds and regions, and dig into
where and when the delays happen, with figures they can check and cite.*

They come on their own initiative and explore. They need:

- each figure with its basis: definition, period, data source and how much data it
  rests on;
- comparisons that are fair, or that say why two things cannot be compared;
- a path from a headline down to the routes, stops, hours and segments behind it;
- results they can keep and cite: definition-stamped CSV, chart images, snapshot
  links and the method version.

## Secondary readers

- **People who work with GTFS data**, who want to know how complete a feed is and
  how far its predictions can be trusted.
- **People evaluating the work**: the repository, this documentation and the
  methodology are part of the portfolio, so they are written to be read.

## Not the primary user

- **Council and transport-policy staff preparing 地域公共交通協議会 material.**
  The features made for that paperwork are frozen (see Frozen features below), and
  nothing new is built for it.
- **Operators.** Nothing is made for an operator's use or for dealing with
  operators: no notices, letters or deliverables addressed to them. Anyone,
  operators included, can report an error in a figure through the methodology's
  corrections contact.
- **Dispatchers and 運行管理者.** Their bus-location vendor's console already serves
  real-time operations. Live is a way to look at today, not a dispatch tool.
- **Passengers planning a trip.** Journey planners already show them real-time
  predictions.
- **Demand-responsive transport planning.** It needs ridership, cost and subsidy
  data that the app does not hold.
- **ML delay forecasting.** No user above needs a day-ahead forecast. The model
  evaluation page is an admin page, and further ML work is parked.

## Frozen features

These stay in the code and keep working, but nothing further is built for them: no
new mode, figure, export or layout. A defect that breaks one may still be fixed.
They served the council persona above.

| Feature | Where it lives | Its doc |
|---|---|---|
| Route report cards: A–F grades and monthly issuing | **Routes** → Report cards, and the route's page | [route-report-card.md](route-report-card.md) |
| The council report (協議会レポート) and its print layout | **Reports** → Council report & delay record | [reports-tab.md](reports-tab.md) |
| Council Excel and PowerPoint files, and the 様式 presets | Each screen's Export menu | [office-exports.md](office-exports.md) |
| Pilot evaluations (実証運行) | `/experiments`, admin **Pilot evaluations** | [experiments.md](experiments.md) |
| Ridership import (IC and 乗降調査 counts) | admin **Ridership data** | [ridership.md](ridership.md) |
| Delay forecasting | admin **Model evaluation**, the VPS workbench | [ml-forecast.md](ml-forecast.md) |

## Consequences for the product

- **Nationwide.** Any public Japanese GTFS-RT feed is a candidate. Nothing in a
  screen, a default or a figure assumes one city or one operator.
- **Numbers carry their basis.** Each figure states its definition, its period and
  the data behind it. A figure resting on thin data says so rather than ranking
  anything.
- **Fair comparisons.** A board that ranks feeds or agencies ranks only what
  coverage, sample size and comparable service can defend. It lists the rest with
  the reason.
- **Honest about what a delay is.** Every delay is the feed's prediction at its
  last poll, not a measured departure, and the screens say so. Prediction validation
  measures how far that prediction can be trusted.
- **One period everywhere.** The screen a user lands on, its headline figures and
  the scope bar above them describe the same period.
- **Exploring before printing.** Screens and their CSV, image and snapshot exports
  serve someone digging in. Print layouts get no new work.
- **Readers need no account.** They read anonymously; only the deployment's admins
  sign in. A figure is shared through a snapshot link, which an admin creates, and no
  reader personal data is held.

## Screens

The default screen after choosing an agency is **Pulse**.

| Screen | Its question for the reader |
|---|---|
| **Pulse** (概況) | How did this agency's period go, and what changed? |
| **Routes** (路線) | Which routes account for it? Its report-card view is frozen. |
| **Time** (時間) | At which days and hours? |
| **Why** (要因) | Is it dwell at stops or running between them, and which segments run slower than the timetable? |
| **Compare** (比較) | Period against period, agency against agency, planned departures at every stop, and connections at hubs. |
| **Live** (ライブ) | What is running today, and how did delay move across a day? A look, not a dispatch console. |
| **Reports** (レポート) | The period summary, saved analyses and timetable revisions. Its "Council report & delay record" view holds the frozen council report beside the delay record. |
| **Notebook** (調査ノート) | Ready-made analyses run as tables and charts, kept as saved threads with exports and per-stop evidence. Its figures are the screens' own, kept as a record with their conditions. Each result links to the screen it comes from. It is not a free-text Q&A. Where enabled, a result offers an optional AI follow-up. |
| **Bus Town** (バスタウン) | A past service day, replayed stop by stop. Filed under Live; a day too old to replay still shows its observations per hour. |
| **Places** (停留所（全事業者）) | One stop as a rider sees it, across every operator that serves it. |
| **Corridors** (路線軸（全事業者）) | A run of places in order, read across every operator along it. |
| **Snapshot** (`/s/…`) | The figures a screen showed, frozen with their method stamp, so a citation stays reproducible. |

The method stamp of every figure, and of the agency comparison, ends with the
agency's feed quality: observation coverage and the share of implausible readings.
Admins also see the monthly feed-quality scorecard, the other admin pages and
**Model evaluation**.

## Knowing whether it works

Readers are anonymous, so signed-in activity (`user_activity_daily`) counts admins,
not readers. The reader signal is a cookie-free count kept on the server:
`anonymous_activity_daily` holds requests per route template per day, with no
address, hash, cookie or caller identity attached. The admin **Usage** page
(`/admin/usage`, `GET /api/admin/usage`) reads it alongside signed-in traffic.

The other signal is what readers say. The sidebar's **Send feedback** link opens the
address the deployment sets in `FEEDBACK_URL`, an https form or a `mailto:` address.
Without one, the link is not shown.
