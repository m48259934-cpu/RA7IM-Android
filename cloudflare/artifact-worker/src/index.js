const MAX_BYTES = 16 * 1024 * 1024;
const TOKEN_PATTERN = /^[a-f0-9]{64}$/;

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
    },
  });
}

function authorized(request, env) {
  const supplied = request.headers.get("authorization") || "";
  const expected = "Bearer " + env.ADMIN_TOKEN;
  if (!env.ADMIN_TOKEN || supplied.length !== expected.length) return false;
  let diff = 0;
  for (let i = 0; i < expected.length; i++) diff |= supplied.charCodeAt(i) ^ expected.charCodeAt(i);
  return diff === 0;
}

function validToken(token) {
  return typeof token === "string" && TOKEN_PATTERN.test(token);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: { "allow": "GET, POST, DELETE, OPTIONS" } });
    }

    if (request.method === "GET" && url.pathname.startsWith("/s/")) {
      const token = url.pathname.slice(3);
      if (!validToken(token)) return new Response("Not found", { status: 404 });
      const stored = await env.ARTIFACTS.get(token, "arrayBuffer");
      if (!stored) return new Response("Not found", { status: 404 });
      const body = stored instanceof ArrayBuffer ? new Uint8Array(stored) : stored;
      return new Response(body, {
        headers: {
          "content-type": "text/html; charset=utf-8",
          "content-length": String(body.byteLength),
          "cache-control": "private, no-store, max-age=0",
          "content-security-policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none'; frame-src 'none'; sandbox allow-scripts",
          "x-content-type-options": "nosniff",
          "referrer-policy": "no-referrer",
          "x-robots-tag": "noindex, nofollow, noarchive",
          "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
          "x-frame-options": "DENY",
        },
      });
    }

    if (!authorized(request, env)) return json({ ok: false, error: "Unauthorized" }, 401);

    if (request.method === "POST" && url.pathname === "/api/shares") {
      const declared = Number(request.headers.get("content-length") || 0);
      if (declared > MAX_BYTES + 64 * 1024) return json({ ok: false, error: "Artifact exceeds 16MB" }, 413);
      let form;
      try { form = await request.formData(); } catch { return json({ ok: false, error: "Invalid multipart upload" }, 400); }
      const file = form.get("file");
      if (!(file instanceof File) || !/\.html?$/i.test(file.name)) return json({ ok: false, error: "HTML file required" }, 400);
      if (!file.size || file.size > MAX_BYTES) return json({ ok: false, error: "Artifact exceeds 16MB" }, 413);
      const token = [...crypto.getRandomValues(new Uint8Array(32))].map(x => x.toString(16).padStart(2, "0")).join("");
      // Cloudflare KV supports values up to 25 MiB; the app limit remains 16 MiB.
      await env.ARTIFACTS.put(token, await file.arrayBuffer(), {
        metadata: { filename: file.name.slice(0, 120), size: file.size },
      });
      return json({ ok: true, token, url: url.origin + "/s/" + token }, 201);
    }

    if (request.method === "DELETE" && url.pathname.startsWith("/api/shares/")) {
      const token = url.pathname.slice("/api/shares/".length);
      if (!validToken(token)) return json({ ok: false, error: "Invalid token" }, 400);
      await env.ARTIFACTS.delete(token);
      return json({ ok: true, revoked: true });
    }

    return json({ ok: false, error: "Not found" }, 404);
  },
};
