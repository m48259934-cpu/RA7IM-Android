# RA7IM private HTML artifact sharing (free Workers KV)

The Worker stores each HTML artifact as one value in a private Cloudflare Workers KV namespace. It does not require R2, a paid Workers plan, or a payment card. The app origin never serves user-authored HTML.

## Free-plan limits and artifact size

Cloudflare's Workers Free plan currently includes 1 GB of KV storage, 100,000 reads/day, 1,000 writes/day, and 1,000 deletes/day. A KV value can be up to 25 MiB; RA7IM deliberately limits each HTML artifact to 16 MiB. These are provider limits, not a guarantee of unlimited use. Do not upgrade or enable paid usage for this feature.

Official limits: https://developers.cloudflare.com/kv/platform/limits/
Official pricing: https://developers.cloudflare.com/kv/platform/pricing/

## One-time setup in the Cloudflare dashboard (no Wrangler required)

1. Do not activate R2 and do not enter payment details.
2. Open **Storage & databases → Workers KV** and create a namespace named `ra7im-private-artifacts`.
3. Open **Workers & Pages**, create a Worker named `ra7im-private-artifacts`, and deploy the starter Worker once.
4. Open the Worker's **Settings → Bindings**, add a **KV namespace** binding with variable name `ARTIFACTS`, and select the namespace created in step 2.
5. Open **Settings → Variables and Secrets** and add a secret named `ADMIN_TOKEN`. Generate a long random secret locally; never commit it or paste it into chat.
6. Open **Edit code** (or Quick Edit), replace the starter code with `src/index.js` from this directory, and deploy.
7. Copy the Worker's `https://ra7im-private-artifacts.<your-subdomain>.workers.dev` URL.

If deploying with Wrangler from a supported computer instead, replace `REPLACE_WITH_KV_NAMESPACE_ID` in `wrangler.toml` with the namespace ID shown by Cloudflare before deploying. Termux on Android ARM64 cannot run Wrangler's bundled `workerd`, so use the dashboard steps above.

## Configure RA7IM in Termux

Set these environment variables in the server launch environment (keep the secret private):

- `RA7IM_ARTIFACT_SHARE_API=https://ra7im-private-artifacts.<your-subdomain>.workers.dev`
- `RA7IM_ARTIFACT_SHARE_TOKEN=<same ADMIN_TOKEN value>`

Restart the local RA7IM server. The share button uploads only HTML artifacts up to 16 MiB. The Worker returns an unguessable 256-bit URL. Anyone possessing that URL can view the artifact; it is not indexed or publicly listed. The revoke button deletes its KV key.

## Security and operational notes

- The KV namespace is private; do not expose its contents through dashboard/API credentials.
- The Worker uses its own `workers.dev` origin, isolated from RA7IM's app origin.
- Share URLs are bearer links: anyone possessing a link can view it until revocation propagates.
- Workers KV is eventually consistent. Reads use a 30-second cache TTL, so revocation may take a short time to become visible everywhere; do not promise instantaneous global revocation.
- The Worker applies restrictive CSP, disables network connections/forms, and prevents framing.
- KV keys are not listed by any public route. Upload and revoke require the management secret.
- The Cloudflare Free plan has finite daily/storage limits. Stop using the feature if the dashboard indicates a paid upgrade is required; do not enable billing.
- No credentials belong in the repository.
