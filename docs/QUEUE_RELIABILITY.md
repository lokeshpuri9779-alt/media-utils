# Queue reliability: TTL, dead-letter, reservation durability

Scope: V2 publisher state (`astra_v2/control.py`, `astra_v2/run.py`), the
SQLite package queue (`astra_v2/adaptive_queue.py`), and durable-orchestrator
checkpoints (`runtime_state.py`, `durable_orchestrator.py`). No publish
semantics change: quota, copyright, approval and duplicate safeguards are
untouched, and expiry is never a retry signal.

## Contract

- **Reservation before upload.** `begin_upload_attempt` stamps the reservation
  with `attempt_id`, `reserved_at` and `expires_at` (default TTL 6h,
  `ASTRA_RESERVATION_TTL_SECONDS`, clamped 300s–24h) and appends an
  `attempt_ledger` entry. `persist_state_verified` then writes atomically
  (unique tmp file, fsync file + directory) and strict-reads the state back;
  the transfer only starts once the ledger entry is provably on disk. A
  mismatch raises before upload (fail closed).
- **Indeterminate outcomes.** Any transfer error other than a quota rejection
  marks the attempt `indeterminate` and dead-letters it immediately. Quota
  rejections are recorded as `rejected_quota` and also dead-lettered, matching
  the previous never-retry behaviour. The `reserved` tombstone is always
  retained, so the content ID stays duplicate-blocked.
- **TTL sweep.** Each run dead-letters expired reservations first, then —
  after `reconcile()` gives YouTube one last chance to confirm — expired
  pending uploads (default TTL 72h, `ASTRA_PENDING_TTL_SECONDS`, clamped
  1h–30d) and stale `needs_review` entries. Legacy records without a parseable
  timestamp fail closed into the dead-letter queue; legacy reservations with
  an `at` timestamp expire at `at + TTL`.
- **Dead-letter records** live in `state["dead_letter"]` keyed
  `reserved:<cid>` / `pending:<video_id>` / `needs_review:<video_id>`, with
  `reason`, `dead_lettered_at`, `expires_at`, the full original `record`,
  `auto_retry: false` and `requires_manual_reconciliation: true`. Routing is
  idempotent: the first record wins. Terminal private/failed processing in
  `reconcile()` also dead-letters (the `needs_review` entry is kept).
- **SQLite queue.** `enqueue` stamps `enqueued_at`/`expires_at` (default TTL
  7 days, `ttl_seconds=None` disables); `claim` dead-letters TTL-expired ready
  rows in the same transaction so they can never be claimed;
  `sweep_expired()` dead-letters expired leases as indeterminate (never
  requeues); `dead_letters()` lists routed rows. Connections use WAL +
  `synchronous=FULL`. New columns migrate in place; legacy rows without an
  expiry remain claimable.
- **Checkpoints.** `checkpoint()` stamps `checkpointed_at`/`expires_at`
  (default 7 days); `plan_job` dead-letters stale checkpoints before planning
  and reports them as `dead_lettered`. `runtime_state.load` fails closed on
  non-object/malformed-bucket state; `save` fsyncs the directory after rename.

## Operator reconciliation

A dead-lettered content ID must not be reused until a human checks YouTube
(search the channel for the `ASTRA-V2-ID:<cid>` description marker / title).
If no upload exists, remove the `reserved` tombstone and the dead-letter
entry together; if it does exist, record it in `published` with its video ID.
There is deliberately no automated unblock path.

## Blocked / not done here

- `.github/workflows/**` untouched: no workflow currently surfaces
  `dead_letter` counts or runs `sweep_expired()` for the SQLite queue; wiring
  an alert/report step needs a workflow diff.
- `astra_v2/adaptive_shared_queue.py` (Postgres warehouse) unchanged: its
  schema CHECK constraint only allows `ready|reserved|published`, so TTL/DLQ
  there needs an external DB migration plus a `dead_letter` status; expired
  leases already list via `expired()` and are never requeued.
- State-file persistence across Actions runs remains whatever the existing
  workflows restore/commit; this change makes each write durable and verified
  but does not add a new cross-run store.
