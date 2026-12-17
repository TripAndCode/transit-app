# Feed directory

English | [日本語](README.md)

`japan.csv` lists GTFS-RT feeds with their GTFS static zips, so a new deployment can pick agencies from a list ([deploy guide](../docs/deploy-standalone.en.md)). Read this page too when you add a feed to the list.

The CSV is the source. `agencies.csv` is a copy of the rows that have an `agency_id`, and `tests/unit/test_feeds_catalogue.py` fails when the two differ. `scripts/bus_kyo_association_feeds.py` reads the Hiroshima Bus Association's rows from it.

| Column | What it holds |
| --- | --- |
| `name_ja` | The agency's name. |
| `prefecture` | The prefecture of the operator's head office. The association's list does not state it, so it is filled in by hand; correct it if it is wrong. |
| `agency_id` | The id `agencies.csv` uses. Blank for a row with no copy there. |
| `realtime_url` | The TripUpdates feed. It starts with `https://` and no other row repeats it. |
| `static_url` | The GTFS static zip. It starts with `https://`. |
| `ingest_strategy`, `static_strategy` | Set only for rows `seed_agencies` can load. Like `agency_id`, both are set or both are blank. Blank means "let `add_agency` probe it". |
| `licence` | The licence the publisher states. |
| `platform` | The system that serves the feed. |
| `source` | Where the row came from. |
| `verdict`, `verdict_date`, `probe_seconds`, `verdict_reason` | The last `add_agency --dry-run` verdict (a `pipeline.feed_probe.Verdict` value), its date, how many seconds it polled, and the reason the probe printed. Blank means never probed. |
| `coverage_refuted` | The optional RT fields the probe found the feed leaves empty. Space-separated, and only on a row with a verdict. |
| `note` | Anything else worth knowing. |

A verdict records its date only: a feed can change afterwards. [The guide](../docs/deploy-standalone.en.md) explains each verdict.

## Add a feed

1. Take the realtime and static URLs from the publisher, and note where they came from in `source`.
2. Probe it during service hours, since an empty feed gives `empty`. Use a throwaway database, never a dev one; the standalone stack's own database from the guide is fine. With that stack running:
   `docker compose --profile standalone exec app python gtfs_pipeline.py add_agency --dry-run --feed-url '<realtime>' --static-url '<static>'`
   This polls for the default probe length.
3. Add the row with the verdict, the date (`YYYY-MM-DD`), the seconds it polled and the reason as printed. Quote a refusal's reason as printed too.
4. `poetry run pytest tests/unit/test_feeds_catalogue.py` checks the columns, that no feed URL repeats, and that the rows agree with `agencies.csv`.

## Licence

- Rows from `bus-kyo.or.jp` come from the Hiroshima Bus Association's list (<https://www.bus-kyo.or.jp/gtfs-open-data>). The page states that the data is provided under Creative Commons CC0. It also says the feeds may be interrupted or stopped without notice, and that the operators and system vendors accept no liability for that.
- A blank `licence` means the repository records none. Check the publisher's terms before relying on it.
- Poll gently: the poller's pace is the `POLL_INTERVAL_SEC` row of [the guide](../docs/deploy-standalone.en.md).
