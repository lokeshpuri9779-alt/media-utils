const API_VERSION = "2022-11-28";
const DEFAULTS = {
  branch: "main",
  workflow: "astra-parallel-caption-batch.yml",
  maxGapMinutes: 12,
  failureRetryMinutes: 15,
  recoveryCooldownMinutes: 15,
  maxActiveRuns: 1,
};
const PRODUCTION_EVENTS = new Set(["schedule", "workflow_dispatch", "push"]);
const FAILURE_CONCLUSIONS = new Set(["failure", "timed_out", "action_required"]);
const ACTIVE_RUN_STATUSES = new Set(["queued", "in_progress", "waiting", "requested", "pending"]);

function minutesSince(iso, nowMs) {
  const timestamp = Date.parse(iso || "");
  return Number.isFinite(timestamp) ? Math.max(0, (nowMs - timestamp) / 60000) : Infinity;
}

export function decideRecovery(runs, nowMs, config = {}) {
  const cfg = { ...DEFAULTS, ...config };
  const eligible = (Array.isArray(runs) ? runs : []).filter(
    (run) => run?.head_branch === cfg.branch && PRODUCTION_EVENTS.has(run?.event),
  );
  const active = eligible.filter((run) => ACTIVE_RUN_STATUSES.has(run.status));
  if (active.length >= cfg.maxActiveRuns) {
    return { action: "skip", reason: "active_caption_run", activeRuns: active.length };
  }

  const latestActivity = eligible.reduce((latest, run) => {
    // Completed runs are most recent at updated_at, not created_at. A long
    // render may finish many minutes after it was dispatched.
    const activity = Date.parse(run.updated_at || run.created_at || "");
    return Number.isFinite(activity) ? Math.max(latest, activity) : latest;
  }, 0);
  const gapMinutes = latestActivity ? Math.max(0, (nowMs - latestActivity) / 60000) : Infinity;

  const recentFailure = eligible.some(
    (run) =>
      run.status === "completed" &&
      FAILURE_CONCLUSIONS.has(run.conclusion) &&
      minutesSince(run.updated_at || run.created_at, nowMs) < cfg.failureRetryMinutes,
  );
  if (recentFailure) {
    return { action: "skip", reason: "recent_failure_cooldown", activeRuns: 0, gapMinutes };
  }

  const recentRecovery = eligible.some(
    (run) =>
      run.event === "workflow_dispatch" &&
      minutesSince(run.created_at, nowMs) < cfg.recoveryCooldownMinutes,
  );
  if (recentRecovery) {
    return { action: "skip", reason: "recovery_cooldown", activeRuns: 0, gapMinutes };
  }

  if (gapMinutes < cfg.maxGapMinutes) {
    return { action: "skip", reason: "recent_caption_activity", activeRuns: 0, gapMinutes };
  }
  return { action: "dispatch", reason: "caption_activity_overdue", activeRuns: 0, gapMinutes };
}

async function githubRequest(url, token, fetchImpl, options = {}) {
  const response = await fetchImpl(url, {
    ...options,
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: "Bearer " + token,
      "X-GitHub-Api-Version": API_VERSION,
      "User-Agent": "astra-caption-scheduler",
      ...(options.headers || {}),
    },
  });
  if (!response.ok && response.status !== 204) {
    const detail = (await response.text()).slice(0, 500);
    throw new Error("GitHub API " + response.status + ": " + detail);
  }
  return response;
}

export async function reconcile(env, fetchImpl = fetch, nowMs = Date.now()) {
  if (!env.GITHUB_TOKEN) throw new Error("GITHUB_TOKEN secret is required");
  const owner = env.GITHUB_OWNER || "lokeshpuri9779-alt";
  const repo = env.GITHUB_REPO || "media-utils";
  const branch = env.GITHUB_BRANCH || DEFAULTS.branch;
  const workflow = env.GITHUB_WORKFLOW || DEFAULTS.workflow;
  const config = {
    branch,
    workflow,
    maxGapMinutes: Number(env.MAX_GAP_MINUTES || DEFAULTS.maxGapMinutes),
    failureRetryMinutes: Number(env.FAILURE_RETRY_MINUTES || DEFAULTS.failureRetryMinutes),
    recoveryCooldownMinutes: Number(env.RECOVERY_COOLDOWN_MINUTES || DEFAULTS.recoveryCooldownMinutes),
    maxActiveRuns: Number(env.MAX_ACTIVE_RUNS || DEFAULTS.maxActiveRuns),
  };
  const base = "https://api.github.com/repos/" + owner + "/" + repo + "/actions/workflows/" + workflow;
  const listing = await githubRequest(
    base + "/runs?branch=" + encodeURIComponent(branch) + "&per_page=100",
    env.GITHUB_TOKEN,
    fetchImpl,
  );
  const payload = await listing.json();
  const decision = decideRecovery(payload.workflow_runs || [], nowMs, config);
  if (decision.action === "skip") {
    return { ...decision, workflow, branch };
  }

  const dispatch = await githubRequest(
    base + "/dispatches",
    env.GITHUB_TOKEN,
    fetchImpl,
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ref: branch }) },
  );
  if (dispatch.status !== 204) {
    throw new Error("Unexpected workflow dispatch status: " + dispatch.status);
  }
  return { ...decision, workflow, branch, dispatched: true };
}

export default {
  async scheduled(_controller, env, ctx) {
    ctx.waitUntil(
      reconcile(env)
        .then((result) => console.log(JSON.stringify({ event: "astra_caption_scheduler", ...result })))
        .catch((error) => console.error(JSON.stringify({
          event: "astra_caption_scheduler_error",
          message: String(error?.message || error),
        }))),
    );
  },

  async fetch(request) {
    const url = new URL(request.url);
    if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/health")) {
      return Response.json({ status: "ok", service: "astra-caption-scheduler" });
    }
    return new Response("Not found", { status: 404 });
  },
};
