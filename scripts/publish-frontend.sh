#!/usr/bin/env bash
# Genera config.js (sin secretos) desde outputs y publica la SPA en S3 + invalidación CloudFront.
source "$(dirname "$0")/lib.sh"
need aws
BUCKET=$(tf_out aws spa_bucket); DIST=$(tf_out aws cloudfront_distribution_id)
[[ -n "$BUCKET" ]] || die "Aplique primero el stack aws"
BUILD="$ROOT/frontend/.build"; rm -rf "$BUILD"; mkdir -p "$BUILD"; cp -r "$ROOT/frontend/"{index.html,css,js} "$BUILD/"
cat > "$BUILD/config.js" <<CFG
window.NEXO_CONFIG = {
  apiBase: "",
  authMode: "$(tf_out aws auth_mode)",
  environment: "${NEXO_ENV:-demo}",
  version: "5.0.0+$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo local)",
  term: "2027-I",
  pollMs: 2000,
  clouds: { aws: "$(tf_out aws region)", gcp: "$(tf_out gcp-base region)", azure: "$(tf_out azure resource_group)" },
  paymentsProvider: "$(tf_out aws payments_provider)"
};
CFG
aws s3 sync "$BUILD" "s3://$BUCKET" --delete --cache-control "public,max-age=60" --exclude "config.js" >/dev/null
aws s3 cp "$BUILD/config.js" "s3://$BUCKET/config.js" --cache-control "no-store" >/dev/null
aws cloudfront create-invalidation --distribution-id "$DIST" --paths "/*" >/dev/null
c_ok "Portal: $(tf_out aws portal_url)"
