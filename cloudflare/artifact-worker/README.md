# RA7IM private HTML artifact sharing

This service keeps HTML artifacts in a private Cloudflare R2 bucket and serves them from a separate Worker origin. The app origin never serves user-authored HTML.

## Provision once

1. In Cloudflare, create an R2 bucket named `ra7im-private-artifacts`.
2. From this directory run `npx wrangler login`, then `npx wrangler r2 bucket create ra7im-private-artifacts`, then `npx wrangler deploy`.
3. Create a high-entropy management secret and set it with `npx wrangler secret put ADMIN_TOKEN`. Do not commit or paste this value into chat.
4. Copy the deployed `https://ra7im-private-artifacts.<your-subdomain>.workers.dev` address.

## Configure RA7IM in Termux

Set these environment variables in the server launch environment (keep the secret private):

- `RA7IM_ARTIFACT_SHARE_API=https://ra7im-private-artifacts.<your-subdomain>.workers.dev`
- `RA7IM_ARTIFACT_SHARE_TOKEN=<same ADMIN_TOKEN value>`

Restart the local RA7IM server. The share button will upload only HTML artifacts up to 16 MiB. The Worker returns an unguessable 256-bit URL. Anyone possessing that URL can view the artifact; it is not indexed or publicly listed. The revoke button deletes its R2 object.

## Security and operational notes

- Keep the R2 bucket private; do not enable public bucket access or custom public domains.
- The Worker uses its own `workers.dev` origin, isolated from RA7IM's app origin.
- Public share URLs are bearer links: treat them as secrets. Anyone with a link can view it until revoked.
- The Worker applies restrictive CSP, disables network connections/forms, and prevents framing.
- R2 objects are not listed by any public route. Upload and revoke require the management secret.
- Deploying the Worker and configuring the local environment are required before sharing works. No credentials belong in the repository.
