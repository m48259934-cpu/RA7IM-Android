import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

function kvMock() {
  const values = new Map();
  return {
    values,
    async put(key, value, options = {}) {
      values.set(key, { bytes: Buffer.from(value), options });
    },
    async get(key, type) {
      const item = values.get(key);
      if (!item) return null;
      return type === "arrayBuffer"
        ? item.bytes.buffer.slice(item.bytes.byteOffset, item.bytes.byteOffset + item.bytes.byteLength)
        : item.bytes.toString();
    },
    async delete(key) { values.delete(key); },
  };
}

function env() {
  return { ADMIN_TOKEN: "test-secret", ARTIFACTS: kvMock() };
}

test("rejects unauthenticated upload and revoke", async () => {
  const e = env();
  const upload = await worker.fetch(new Request("https://share.test/api/shares", { method: "POST" }), e);
  assert.equal(upload.status, 401);
  const revoke = await worker.fetch(new Request("https://share.test/api/shares/" + "a".repeat(64), { method: "DELETE" }), e);
  assert.equal(revoke.status, 401);
});

test("stores HTML in KV behind a random bearer URL and returns restrictive headers", async () => {
  const e = env();
  const form = new FormData();
  form.append("file", new Blob(["<h1>private</h1>"], { type: "text/html" }), "demo.html");
  const response = await worker.fetch(new Request("https://share.test/api/shares", {
    method: "POST",
    headers: { authorization: "Bearer test-secret" },
    body: form,
  }), e);
  assert.equal(response.status, 201);
  const created = await response.json();
  assert.match(created.token, /^[a-f0-9]{64}$/);
  assert.equal(created.url, "https://share.test/s/" + created.token);
  assert.equal(e.ARTIFACTS.values.size, 1);
  const view = await worker.fetch(new Request(created.url), e);
  assert.equal(view.status, 200);
  assert.match(view.headers.get("content-security-policy"), /sandbox allow-scripts/);
  assert.match(view.headers.get("content-security-policy"), /connect-src 'none'/);
  assert.equal(view.headers.get("x-frame-options"), "DENY");
  assert.match(view.headers.get("x-robots-tag"), /noindex/);
  assert.match(view.headers.get("permissions-policy"), /geolocation=\(\)/);
  assert.equal(await view.text(), "<h1>private</h1>");
});

test("revocation deletes the KV value", async () => {
  const e = env();
  const token = "b".repeat(64);
  await e.ARTIFACTS.put(token, "<p>x</p>");
  const response = await worker.fetch(new Request("https://share.test/api/shares/" + token, {
    method: "DELETE",
    headers: { authorization: "Bearer test-secret" },
  }), e);
  assert.equal(response.status, 200);
  const view = await worker.fetch(new Request("https://share.test/s/" + token), e);
  assert.equal(view.status, 404);
});

test("rejects malformed and missing share tokens", async () => {
  const e = env();
  assert.equal((await worker.fetch(new Request("https://share.test/s/not-a-token"), e)).status, 404);
  assert.equal((await worker.fetch(new Request("https://share.test/s/" + "c".repeat(64)), e)).status, 404);
});

test("rejects non-HTML uploads", async () => {
  const e = env();
  const form = new FormData();
  form.append("file", new Blob(["zip"], { type: "application/zip" }), "file.zip");
  const response = await worker.fetch(new Request("https://share.test/api/shares", {
    method: "POST",
    headers: { authorization: "Bearer test-secret" },
    body: form,
  }), e);
  assert.equal(response.status, 400);
});

test("rejects HTML larger than 16 MiB", async () => {
  const e = env();
  const form = new FormData();
  form.append("file", new Blob([new Uint8Array(16 * 1024 * 1024 + 1)]), "large.html");
  const response = await worker.fetch(new Request("https://share.test/api/shares", {
    method: "POST",
    headers: { authorization: "Bearer test-secret" },
    body: form,
  }), e);
  assert.equal(response.status, 413);
});
