# Daily status report (report-only)

`astra_v2/status_report.py::build_status_report` aggregates, from
already-recorded state only:

- today's confirmed uploads split Shorts/long, from receipts
  (`receipt_reconcile`), with counter-drift problems named — quote
  receipts, not raw counters, when `counters_clean` is false;
- eligible/blocked supply from the supply diagnostic (unknown stays
  unknown, never faked);
- the staged long-form advisory cap and its blockers (`long_ramp`);
- the duration gap: confirmed Shorts whose recorded story beats sum
  under the 45–60s experiment target (beat sum is a floor; verify
  against the rendered artifact);
- analytics as `unverified` unless verified figures are passed in.

It never uploads, approves, or sets `publisher_eligible`. Wiring it
into a scheduled status surface is a separate step behind the existing
gates; the live publisher is untouched.
