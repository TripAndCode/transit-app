"""Scheduled delivery: the daily digest to a Slack incoming webhook or an email
list, and the monthly council report to an email list, sent by the
deployment rather than to anyone's account. Readers have no account, so there
is no per-reader subscription: who receives what is the deployment's own
setting (`docs/deploy-standalone.en.md`, "Deliver the digest and the monthly
report").

- :mod:`pipeline.delivery.channels` holds the two transports and their
  settings, which come from the environment only and are never logged.
- :mod:`pipeline.delivery.ledger` records what each channel accepted, so a
  timer that fires twice for one period sends once.
- :mod:`pipeline.delivery.council` renders the monthly council report.
- :mod:`pipeline.delivery.run` is what the two CLI commands call.

Everything is behind the ``scheduled_delivery_enabled`` kill switch
(:mod:`pipeline.flags`), off by default; printing the digest to stdout is not.
"""
