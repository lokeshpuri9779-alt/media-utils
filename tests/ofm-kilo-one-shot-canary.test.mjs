import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("../scripts/ofm-kilo-one-shot-canary.mjs", import.meta.url));

async function runWithServer(handler) {
  const requests = [];
  const server = createServer(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const body = Buffer.concat(chunks).toString("utf8");
    requests.push({ method: req.method, url: req.url, body });
    handler(req, res, requests);
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const { port } = server.address();
  const child = spawn(process.execPath, [script], {
    env: { ...process.env, KILO_BASE: `http://127.0.0.1:${port}` },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let stdout = "";
  let stderr = "";
  child.stdout.setEncoding("utf8").on("data", chunk => stdout += chunk);
  child.stderr.setEncoding("utf8").on("data", chunk => stderr += chunk);
  const [code] = await once(child, "close");
  await new Promise(resolve => server.close(resolve));
  return { code, stdout, stderr, requests };
}

const json = (res, status, value) => {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(JSON.stringify(value));
};

test("sends one synthetic completion only to a roster-listed free model", async () => {
  const result = await runWithServer((req, res) => {
    if (req.url === "/models") {
      return json(res, 200, { data: [
        { id: "paid/model", isFree: false },
        { id: "free/model-a", isFree: true },
        { id: "free/model-b", isFree: true },
      ] });
    }
    if (req.url === "/chat/completions") return json(res, 200, { choices: [{ message: { content: "PONG" } }] });
    json(res, 404, {});
  });
  assert.equal(result.code, 0, result.stderr);
  assert.equal(result.requests.length, 2);
  assert.deepEqual(result.requests.map(x => [x.method, x.url]), [["GET", "/models"], ["POST", "/chat/completions"]]);
  const payload = JSON.parse(result.requests[1].body);
  assert.equal(payload.model, "free/model-a");
  assert.equal(payload.stream, false);
  assert.equal(payload.max_tokens, 24);
  assert.deepEqual(payload.messages, [{ role: "user", content: "Reply with exactly the single word PONG. This is a synthetic connectivity test." }]);
  assert.match(result.stdout, /"ok": true/);
});

test("refuses inference when no model is explicitly free", async () => {
  const result = await runWithServer((_req, res) => json(res, 200, { data: [
    { id: "paid/model", isFree: false },
    { id: "ambiguous/model" },
  ] }));
  assert.equal(result.code, 1);
  assert.equal(result.requests.length, 1);
  assert.equal(result.requests[0].url, "/models");
  assert.match(result.stderr, /No model is explicitly marked isFree=true/);
});

test("does not retry or fall back after an inference rejection", async () => {
  const result = await runWithServer((req, res) => {
    if (req.url === "/models") return json(res, 200, { data: [{ id: "free/model", isFree: true }] });
    json(res, 503, { error: "synthetic test rejection" });
  });
  assert.equal(result.code, 1);
  assert.equal(result.requests.length, 2);
  assert.deepEqual(result.requests.map(x => x.url), ["/models", "/chat/completions"]);
  assert.match(result.stderr, /no retry or fallback was attempted/);
});

test("does not send inference when the model roster is rate-limited", async () => {
  const result = await runWithServer((_req, res) => json(res, 429, { error: "synthetic rate limit" }));
  assert.equal(result.code, 1);
  assert.equal(result.requests.length, 1);
  assert.equal(result.requests[0].url, "/models");
  assert.match(result.stderr, /Model roster request rejected \(HTTP 429\); no inference sent/);
});

test("refuses to follow a model-roster redirect", async () => {
  const result = await runWithServer((_req, res) => {
    res.writeHead(302, { location: "/redirect-target" });
    res.end();
  });
  assert.equal(result.code, 1);
  assert.equal(result.requests.length, 1);
  assert.equal(result.requests[0].url, "/models");
  assert.doesNotMatch(result.requests.map(x => x.url).join(" "), /redirect-target|chat\/completions/);
});
