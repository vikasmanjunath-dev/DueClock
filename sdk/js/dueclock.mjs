// Minimal DueClock API client for Node 18+ (global fetch). Single file: copy it into your project.
//   import { DueClock, verifyWebhook } from "./dueclock.mjs";
//   const dc = new DueClock("https://your-server", "dc_...");
//   const { invoices } = await dc.invoices();
import { createHmac, timingSafeEqual } from "node:crypto";

export class ApiError extends Error {
  constructor(status, detail) { super(`HTTP ${status}: ${JSON.stringify(detail)}`); this.status = status; this.detail = detail; }
}

// Retry-After may be a number of seconds or an HTTP date; anything unreadable waits one second.
function retryAfterSeconds(value) {
  const n = Number(value ?? 1);
  return Number.isFinite(n) ? Math.min(Math.max(n, 0), 30) : 1;
}

export class DueClock {
  constructor(baseUrl, apiKey, fetchImpl = globalThis.fetch) { this.seen = new Map(); this.base = baseUrl.replace(/\/+$/, ""); this.key = apiKey; this.fetch = fetchImpl; }

  async request(method, path, { json, params } = {}, retry = true) {
    const qs = params ? "?" + new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])) : "";
    const slot = method === "GET" ? path + qs : "";          // GET answers that carried an ETag are kept, at most 100
    const known = this.seen.get(slot);
    const r = await this.fetch(this.base + path + qs, { method, headers: { "X-API-Key": this.key, ...(known ? { "If-None-Match": known.tag } : {}), ...(json ? { "Content-Type": "application/json" } : {}) }, body: json ? JSON.stringify(json) : undefined });
    if (r.status === 429 && retry) { await new Promise((ok) => setTimeout(ok, retryAfterSeconds(r.headers.get("Retry-After")) * 1000)); return this.request(method, path, { json, params }, false); }
    if (r.status >= 400) {                        // read the body once: a proxy's error page is not JSON
      const text = await r.text();
      let detail = text.slice(0, 200);
      try { detail = JSON.parse(text).detail; } catch { /* keep the text */ }
      throw new ApiError(r.status, detail);
    }
    if (r.status === 304 && known) return JSON.parse(known.text);
    if (!(r.headers.get("content-type") || "").startsWith("application/json")) return Buffer.from(await r.arrayBuffer());
    const text = await r.text(), tag = r.headers.get("etag");
    if (slot && tag) {
      this.seen.delete(slot);
      this.seen.set(slot, { tag, text });
      if (this.seen.size > 100) this.seen.delete(this.seen.keys().next().value);
    }
    return JSON.parse(text);
  }

  invoices(includePaid = false, asOf) { return this.request("GET", "/v1/invoices", { params: { include_paid: includePaid, ...(asOf ? { as_of: asOf } : {}) } }); }
  invoice(id) { return this.request("GET", `/v1/invoices/${id}`); }
  certificate(id) { return this.request("GET", `/v1/invoices/${id}/certificate`); }
  addAdjustment(id, kind, date, amount, note = "") { return this.request("POST", `/v1/invoices/${id}/adjustments`, { json: { kind, date, amount, note } }); }
  worklist(limit = 15) { return this.request("GET", "/v1/worklist", { params: { limit } }); }
  forecast() { return this.request("GET", "/v1/forecast"); }
  createWebhook(url, events = []) { return this.request("POST", "/v1/webhook-endpoints", { json: { url, events } }); }
  webhooks() { return this.request("GET", "/v1/webhook-endpoints"); }
  deleteWebhook(id) { return this.request("DELETE", `/v1/webhook-endpoints/${id}`); }
  settlement(id, whatIf = {}) { return this.request("POST", `/v1/invoices/${id}/settlement`, { json: whatIf }); }
  uploadEvidence(id, kind, filename, data, note = "") { return this.request("POST", `/v1/invoices/${id}/evidence`, { json: { kind, filename, content_base64: Buffer.from(data).toString("base64"), note } }); }
  evidenceBundle(id) { return this.request("GET", `/v1/invoices/${id}/evidence/bundle`); }
  analytics() { return this.request("GET", "/v1/analytics"); }
}

/** Check X-DueClock-Signature against the RAW body (string or Buffer) and reject replays. */
export function verifyWebhook(secret, rawBody, header, toleranceS = 300, now = Math.floor(Date.now() / 1000)) {
  let ts;
  try { ts = Number(Object.fromEntries(header.split(",").map((p) => p.split(/=(.*)/s).slice(0, 2))).t); } catch { return false; }
  if (!Number.isFinite(ts) || Math.abs(now - ts) > toleranceS) return false;
  const want = `t=${ts},v1=` + createHmac("sha256", secret).update(`${ts}.`).update(rawBody).digest("hex");
  const a = Buffer.from(want), b = Buffer.from(header);
  return a.length === b.length && timingSafeEqual(a, b);
}
