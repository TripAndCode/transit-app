# Security Policy

English | [日本語](SECURITY.ja.md)

## Reporting a vulnerability

Report a suspected vulnerability privately, through GitHub's security advisory feature: open a [new draft security advisory](https://github.com/TripAndCode/transit-app/security/advisories/new) for this repository. Do not open a public issue or pull request about it.

Include as much detail as you can: the affected component, steps to reproduce, and the potential impact.

## Scope

This policy covers the FastAPI backend (API), the React single-page app (frontend) and the GTFS-RT collector. Infrastructure outside this repository, such as hosting, managed databases and third-party services, is out of scope.

## What not to do

Do not run tests, scans or load against the agencies' live feeds or the production deployment. Use a local or throwaway environment for any proof of concept.

## Response expectations

We aim to acknowledge a new advisory within a few business days. How long a fix takes depends on its severity and complexity. We keep the advisory thread updated as we work on it.
