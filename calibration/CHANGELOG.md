# Changelog

## 1.0.0 (2026-12-25)
- harness.py, report.py, shared_data.py (provisional §39 client), events.schema.json, tests.
- PREREGISTRATION.md 1.0.0, hash in PREREGISTRATION.sha256.

## 1.1.0 (2026-12-25)
- Forced primary-cause relabel (rubric A4), credit-calm proxy, tail and drawdown measures, deterioration-scoreboard redesign, ISM trigger.
- Fixed a v1.1 development bug where ISM values overwrote the 30Y series; regression test added.

## 1.2.0 (2026-12-25)
- Blind cause labels (A5) replace the v1.1 relabel. §37 triggers as written (Y30_PEAK, ISM47). Untested queue H1-H4 pre-registered.
- shared_data.py 2.0.0: writes through the canonical client, reads both stores. Own client code removed.
- fetch.py is the only fetcher; harness no longer fetches. datapack.py added.
