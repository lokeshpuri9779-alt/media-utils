import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import worker, { decideRecovery, reconcile } from "./worker.js";

const now = Date.parse("2026-12-24T12:00:00Z");
const run = (overrides = {}) => ({
  id: 1,
  event: "schedule",
  head_branch: "main",
  status: "completed",
  conclusion: "success",
  created_at: "2026-12-24T11:00:00Z",
  updated_at: "2026-12-24T11:01:00Z",
  ...overrides,
});

test("active push-triggered production run blocks duplicate recovery", () => {
  const decision = decideRecovery([
    run({ event: "push", status: "in_progress", conclusion: null, created_at: "2026-12-24T10:00:00Z" }),
  ], now);
  assert.equal(decision.action, "skip");
  assert.equal(decision.reason, "active_caption_run");
});

test("waiting approval state also blocks duplicate recovery", () => {
  const decision = decideRecovery([
    run({ status: "waiting", created_at: "2026-12-24T10:00:00Z" }),
  ], now);
  assert.equal(decision.action, "skip");
  assert.equal(decision.reason, "active_caption_run");
});

test("recently completed long run does not trigger an immediate duplicate dispatch", () => {
  const decision = decideRecovery([
    run({ created_at: "2026-12-24T11:20:00Z", updated_at: "2026-12-24T11:59:00Z" }),
  ], now);
  assert.equal(decision.action, "skip");
  assert.equal(decision.reason, "recent_caption_activity");
});

test("recent activity does not dispatch", () => {
  const decision = decideRecovery([run({ created_at: "2026-12-24T11:55:00Z", updated_at: "2026-12-24T11:55:00Z" })], now);
  assert.equal(decision.action, "skip");
  assert.equal(decision.reason, "recent_caption_activity");
});

test("stale production activity dispatches one caption workflow", () => {
  const decision = decideRecovery([run()], now);
  assert.equal(decision.action, "dispatch");
  assert.equal(decision.reason, "caption_activity_overdue");
});

test("recent failed run applies retry cooldown", () => {
  const decision = decideRecovery([
    run({ conclusion: "failure", updated_at: "2026-12-24T11:50:00Z" }),
  ], now);
  assert.equal(decision.action, "skip");
  assert.equal(decision.reason, "recent_failure_cooldown");
});

test("recent workflow dispatch applies recovery cooldown", () => {
  const decision = decideRecovery([
    run({ event: "workflow_dispatch", created_at: "2026-12-24T11:50:00Z" }),
  ], now);
  assert.equal(decision.action, "skip");
  assert.equal(decision.reason, "recovery_cooldown");
});

test("non-main runs and unrelated events do not count as production activity", () => {
  const decision = decideRecovery([
    run({ head_branch: "feature/topic" }),
    run({ event: "pull_request" }),
  ], now);
  assert.equal(decision.action, "dispatch");
});

test("reconcile dispatches only after stale-run checks pass", async () => {
  const calls = [];
  const fetchImpl = async (url, options = {}) => {
    calls.push({ url, options });
    if (String(url).includes("/runs?")) {
      return Response.json({ workflow_runs: [run()] });
    }
    return new Response(null, { status: 204 });
  };
  const result = await reconcile({ GITHUB_TOKEN: "test-token" }, fetchImpl, now);
  assert.equal(result.dispatched, true);
  assert.equal(calls.length, 2);
  assert.match(calls[1].url, /astra-parallel-caption-batch\.yml\/dispatches$/);
  assert.deepEqual(JSON.parse(calls[1].options.body), { ref: "main" });
});

test("health endpoint never exposes credentials", async () => {
  const response = await worker.fetch(
    new Request("https://worker.example/health"),
    { GITHUB_TOKEN: "do-not-leak" },
  );
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { status: "ok", service: "astra-caption-scheduler" });
});

test("Cloudflare deployment is manual-only and validates its scoped secrets", () => {
  const workflow = readFileSync(
    ".github/workflows/deploy-astra-cloudflare-caption-scheduler.yml",
    "utf8",
  );
  assert.match(workflow, /workflow_dispatch:/);
  assert.doesNotMatch(workflow, /^\s+push:/m);
  assert.match(workflow, /secrets\.CLOUDFLARE_API_TOKEN/);
  assert.match(workflow, /secrets\.CLOUDFLARE_ACCOUNT_ID/);
  assert.match(workflow, /secrets\.ASTRA_SCHEDULER_GITHUB_TOKEN/);
});
