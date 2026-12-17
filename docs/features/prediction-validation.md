# Prediction validation

English | [日本語](prediction-validation.ja.md)

Every delay figure the app reports is a feed's prediction, stamped as the value basis `feed_prediction`. A
vendor's predictor can run early or late of what its buses did, by a different amount for each feed. This page
covers how to measure that gap against archived vehicle positions, and what the product does with the result.

## What it compares

`scripts/validate_vp_predictions.py` rebuilds each trip's stop passages from its vehicle track, and holds the
reading the app kept for each stop event against them. Its module docstring is the method. It reads R2's `rt/`,
`vp/` and `static/`, and no database.

It decodes TripUpdates as the static_join strategy does, so it works only for static_join feeds whose
VehiclePositions the collector archives. Those feeds are listed in `etc/vehicle_positions.tsv` on the collector
host, from the template `oracle_cloud/v3/etc/vehicle_positions.tsv.example`
([VehiclePositions archive](../ops-monitoring-deploy.md#vehiclepositions-archive)).

The report gives the error (kept minus observed delay) as MAE, bias and 90th percentile, and how many stop events
had an observed passage, broken down by lead time, hour and timepoint, with the reason each stop event without a
passage has none. It also gives the on-time rate twice, from the kept and from the observed delays. That
difference is how far the prediction moves the figure the product reports.

## Running it

`--fetch` needs the R2 read credentials exported: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`,
`OBJECT_STORE_BUCKET` and `OBJECT_STORE_ENDPOINT`.

```bash
poetry run python scripts/validate_vp_predictions.py --agency <id> \
    --from YYYY-MM-DD --to YYYY-MM-DD --archives <dir> --fetch
```

- `--archives` is a local mirror of R2's layout, and `--fetch` downloads what it lacks.
- The report lands in `~/.cache/transit-app/vp-validation/<id>/<FROM>_<TO>.json`, with a Markdown table beside
  it.
- R2 keeps `vp/` for `R2_VP_RETENTION_DAYS` (`oracle_cloud/v3/bin/prune-r2.sh`). Nothing older can be validated.

The offsets are a dated finding, not a constant, so they never go into the code or the docs. Rerun the validation
when a feed changes vendor or predictor, or when another feed starts archiving VehiclePositions.

## Recording it

`scripts/record_prediction_validation.py` writes a report's counts to `prediction_validations`. Counts rather
than percentages, so every reader computes the rates from one source.

```bash
poetry run python scripts/record_prediction_validation.py \
    ~/.cache/transit-app/vp-validation/<id>/<FROM>_<TO>.json [...] [--apply]
```

- It writes to the database `DATABASE_URL` names, without loading `.env`, so it is an operator step. It is a dry
  run unless you pass `--apply`.
- It refuses a report made under another `SCHEMA`, one missing an archive or a timetable, one with no observed
  passage, and two reports for the same agency and dates.

## What the stamp says

A definition stamp that names its scope's timetables (`stamp_build`) adds each agency's newest validation: its
dates, its on-time window, and how many points the kept on-time rate stood above or below the observed one. An
agency with no recorded validation gets no line. The
stamp's fields are in [analysis-tab.md](analysis-tab.md).

## What agency comparison does with it

The offset differs from feed to feed, and no check on a feed's own data can see it. Ranking agencies on predicted
delays would rank each feed's prediction bias, not its service. So the comparability gate never ranks a figure
whose value basis is in `PREDICTED_VALUE_BASES`, and gives the reason `predicted_basis`
([network-tab.md](network-tab.md#comparability-gate)). The council report says the same. The route report card
still grades routes, because it ranks no agencies.

A basis built from observed passages would not be in that set. The VehiclePositions pollers keep running to feed
one, and their [stop steps](../ops-monitoring-deploy.md#stop) apply only if it is abandoned.
