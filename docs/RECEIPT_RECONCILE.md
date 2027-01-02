# Receipt reconciliation (report-only)

`astra_v2/receipt_reconcile.py` recounts a day's confirmed uploads from
the receipt map in the autonomy state (`astra_v2_state.json`) instead of
trusting its `confirmed_today` / `attempts` counters, which have drifted
from the receipts before.

- Shorts and long-form receipts are counted separately.
- Duplicate `video_id`s, missing ids/titles, unparseable or future
  `confirmed_at` timestamps, pending-but-published entries, counter
  drift and a present quota block are each flagged by name.
- Pure and read-only: it never mutates state, never uploads, never
  approves, and `publisher_eligible` stays `False`. The existing
  publisher remains the only upload path, with its quota, copyright,
  originality and approval gates untouched.

Rule for status reports: quote the counters only when `clean` is true;
otherwise quote the receipt list and name the problem.
