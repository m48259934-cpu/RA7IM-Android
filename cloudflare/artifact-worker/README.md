# RA7IM private HTML artifact sharing

This service stores HTML artifacts in a private Cloudflare Workers KV namespace and serves them from a separate Worker origin. The app origin never serves user-authored HTML.

## Provision and bind KV

1. In Cloudflare, create a Workers KV namespace named `ra7im-private-artifacts` (or use the namespace already created for RA7IM).
2. Open the Worker **Settings → Bindings → Add binding → KV namespace**.
3. Set the variable/binding name to exactly `ARTIFACTS`, select the `ra7im-private-artifacts` namespace, and deploy the binding.
4. Copy the namespace ID from the KV namespace details. Replace `REPLACE_WITH_KV_NAMESPACE_ID` in `wrangler.toml` with that ID so later Wrangler deployments preserve the binding.
5. From this directory run `npx wrangler login`, then `npx wrangler deploy`.
6. Create a high-entropy management secret and set it with `npx wrangler secret put ADMIN_TOKEN`. Do not commit or paste this value into chat.
7. Copy the deployed `https://ra7im-private-artifacts.<your-subdomain>.workers.dev` address.

Cloudflare KV supports values up to 25 MiB, so the app's 16 MiB HTML limit fits within one KV value. This implementation stores each artifact as one binary value under a random 256-bit key. KV is eventually consistent; a newly created link may take a short time to become readable globally.

## Configure RA7IM in Termux

Set these environment variables in the server launch environment (keep the secret private):

- `RA7IM_ARTIFACT_SHARE_API=https://ra7im-private-artifacts.<your-subdomain>.workers.dev`
- `RA7IM_ARTIFACT_SHARE_TOKEN=<same ADMIN_TOKEN value>`

Restart the local RA7IM server. The share button uploads only HTML artifacts up to 16 MiB. The Worker returns an unguessable 256-bit URL. Anyone possessing that URL can view the artifact until it is revoked; links are not indexed or publicly listed. The revoke button deletes the KV value.

## Security and operational notes

- Do not expose the KV namespace through any other public route.
- The Worker uses its own `workers.dev` origin, isolated from RA7IM's app origin.
- Public share URLs are bearer links: treat them as secrets. Anyone with a link can view it until revoked.
- The Worker applies restrictive CSP, disables network connections/forms, and prevents framing.
- KV keys are not listed by any public route. Upload and revoke require the management secret.
- Deploying the Worker and configuring the local environment are required before sharing works. No credentials belong in the repository.
