#!/usr/bin/env node
/**
 * One-shot, non-sensitive Kilo free-pool canary.
 *
 * This script is intentionally opt-in and makes exactly two outbound requests:
 * GET the public model roster, then one synthetic chat completion. It never
 * retries, never falls back to another provider, and refuses any model not
 * explicitly marked isFree=true by the current roster.
 */
const BASE = (process.env.KILO_BASE ?? "https://ai-gateway.kilo.ai/api/v1").replace(/\\/+$/, "");
const timeout = AbortSignal.timeout(45_000);

function fail(message, status) {
  console.error(JSON.stringify({ ok: false, status: status ?? null, error: message }));
  process.exitCode = 1;
}

const started = Date.now();
try {
  const rosterResponse = await fetch(`${BASE}/models`, {
    headers: {
      accept: "application/json",
      "user-agent": "ASTRA-OFM-one-shot-canary",
      "http-referer": "https://github.com/lokeshpuri9779-alt/media-utils",
      "x-title": "ASTRA OFM Canary",
    },
    redirect: "error",
    signal: timeout,
  });
  if (!rosterResponse.ok) {
    fail(`Model roster request rejected (HTTP ${rosterResponse.status}); no inference sent.`, rosterResponse.status);
  } else {
    const roster = await rosterResponse.json();
    const rows = Array.isArray(roster?.data) ? roster.data : [];
    const freeRows = rows.filter(row => row && row.isFree === true && typeof row.id === "string" && row.id.length > 0);
    if (freeRows.length === 0) {
      fail("No model is explicitly marked isFree=true; no inference sent.");
    } else {
      const model = freeRows[0].id;
      const response = await fetch(`${BASE}/chat/completions`, {
        method: "POST",
        headers: {
          "content-type": "application/json",
          accept: "application/json",
          "user-agent": "ASTRA-OFM-one-shot-canary",
          "http-referer": "https://github.com/lokeshpuri9779-alt/media-utils",
          "x-title": "ASTRA OFM Canary",
        },
        body: JSON.stringify({
          model,
          stream: false,
          max_tokens: 24,
          messages: [{ role: "user", content: "Reply with exactly the single word PONG. This is a synthetic connectivity test." }],
        }),
        redirect: "error",
        signal: timeout,
      });
      if (!response.ok) {
        fail(`Single inference request rejected (HTTP ${response.status}); no retry or fallback was attempted.`, response.status);
      } else {
        const result = await response.json();
        const answer = result?.choices?.[0]?.message?.content;
        if (typeof answer !== "string" || answer.trim().length === 0) {
          fail("Inference returned no text content.");
        } else {
          const ok = answer.trim() === "PONG";
          console.log(JSON.stringify({
            ok,
            model,
            elapsedMs: Date.now() - started,
            reply: answer.trim().slice(0, 120),
            policy: "synthetic prompt only; no retry; no fallback; no ASTRA/private data",
          }, null, 2));
          if (!ok) process.exitCode = 1;
        }
      }
    }
  }
} catch (error) {
  fail(`Canary failed without retry: ${String(error?.name ?? "Error")}: ${String(error?.message ?? error).slice(0, 180)}`);
}
