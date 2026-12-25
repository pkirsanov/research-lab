# Calibration harness

Pooled backtests for flash reversal, anticipation entries, duration triggers and J Bravo signals. Analysis only.

    python3 fetch.py                 # fetch and publish shared series
    python3 datapack.py              # latest values from shared series only
    python3 harness.py [--offline]   # writes results.json
    python3 report.py                # report.html
    python3 -m unittest test_harness

Rules and falsifiers: PREREGISTRATION.md. Generated outputs are not committed: this repo is public and they draw on private agent ledgers.

Requires the canonical shared_data.py (SHARED_DATA_LIB) and, for live series, the fetchers beside it; neither is in this repo.
