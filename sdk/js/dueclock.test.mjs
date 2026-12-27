// node --test sdk/js/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { ApiError, DueClock, verifyWebhook } from "./dueclock.mjs";

const reply = (status, body, headers = {}) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });

test("sends the key, builds the query and retries once after a 429", async () => {
  const calls = [];
  const answers = [reply(429, {}, { "Retry-After": "0" }), reply(200, { invoices: [] })];
  const dc = new DueClock("https://x.example//", "dc_k", async (url, init) => { calls.push([url, init.headers["X-API-Key"]]); return answers.shift(); });
  assert.deepEqual(await dc.invoices(true), { invoices: [] });
  assert.deepEqual(calls, [["https://x.example/v1/invoices?include_paid=true", "dc_k"], ["https://x.example/v1/invoices?include_paid=true", "dc_k"]]);
});

test("a refusal is raised with its status", async () => {
  const dc = new DueClock("https://x.example", "k", async () => reply(404, { detail: "not found" }));
  await assert.rejects(dc.invoice("nope"), (e) => e instanceof ApiError && e.status === 404 && e.detail === "not found");
});

test("webhook signatures: the right one passes; wrong, stale and junk ones are false", () => {
  const good = "t=100,v1=" + createHmac("sha256", "s").update("100.").update("{}").digest("hex");
  assert.equal(verifyWebhook("s", "{}", good, 300, 100), true);
  for (const [header, now] of [[good, 1000], [good + "0", 100], ["", 100], ["garbage,,=", 100], ["t=x,v1=a", 100], ["t=100,v1=é", 100]]) {
    assert.equal(verifyWebhook("s", "{}", header, 300, now), false, header);
  }
});
