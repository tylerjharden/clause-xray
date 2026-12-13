#!/usr/bin/env bash
# Build the static site and deploy the Worker described in wrangler.toml.
# Needs CLOUDFLARE_API_TOKEN (Workers Scripts:Edit, Workers Routes/Custom Domains) and
# CLOUDFLARE_ACCOUNT_ID in the environment.
set -euo pipefail
cd "$(dirname "$0")/.."
(cd web && npm ci && npm run build)
test -f web/out/index.html
npx --yes wrangler@4 deploy "$@"
