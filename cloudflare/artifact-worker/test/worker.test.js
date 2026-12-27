import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

function bucketMock() {
  const objects = new Map();
  return {
    objects,
    async put(key, value, options = {}) {
      const bytes = value instanceof ReadableStream
        ? Buffer.from(await new Response(value).arrayBuffer())
        : Buffer.from(value);
      objects.set(key, { bytes, options });
    },
    async get(key) {
      const item = objects.get(key);
      if (!item) return null;
      return {
        body: new ReadableStream({
          start(controller) { controller.enqueue(item.bytes); controller.close(); },
        }),
        size: item.bytes.length,
      };
    },
    async delete(key) { objects.delete(key); },
  };
}

function env() {
  return { ADMIN_TOKEN: "test-secret", ARTIFACTS: bucketMock() };
}

test("rejects unauthenticated upload and revoke", async () => {
  const e = env();
  const upload = await worker.fetch(new Request("https://share.test/api/shares", { method: "POST" }), e);
  assert.equal(upload.status, 401);
  const revoke = await worker.fetch(new Request("https://share.test/api/shares/" + "a".repeat(64), { method: "DELETE" }), e);
  assert.equal(revoke.status, 401);
});

test("stores HTML behind a random bearer URL and returns restrictive headers", async () => {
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
  const view = await worker.fetch(new Request(created.url), e);
  assert.equal(view.status, 200);
  assert.match(view.headers.get("content-security-policy"), /sandbox allow-scripts/);
  assert.match(view.headers.get("content-security-policy"), /connect-src 'none'/);
  assert.equal(view.headers.get("x-frame-options"), "DENY");
  assert.match(view.headers.get("x-robots-tag"), /noindex/);
  assert.match(view.headers.get("permissions-policy"), /geolocation=\(\)/);
  assert.equal(await view.text(), "<h1>private</h1>");
});

test("revocation removes the shared object", async () => {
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
