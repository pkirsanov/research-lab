# Calibration harness

Pooled backtests for flash reversal, anticipation entries, duration triggers and J Bravo signals. Analysis only.

    python3 harness.py [--offline]   # publishes to shared data, writes results.json
    python3 report.py                # report.html
    python3 -m unittest test_harness

Rules and falsifiers: PREREGISTRATION.md. Generated outputs are not committed: this repo is public and they draw on private agent ledgers.
