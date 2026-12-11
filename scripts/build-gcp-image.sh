#!/usr/bin/env bash
# Build reproducible de la imagen común GCP y push a Artifact Registry; fija el
# DIGEST inmutable en gcp-run.tfvars (SPEC §12 paso 3).
source "$(dirname "$0")/lib.sh"
need docker gcloud
REPO=$(tf_out gcp-base artifact_registry); [[ -n "$REPO" ]] || die "Aplique primero el stack gcp-base"
TAG="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo local)-$(timestamp)"
IMAGE="$REPO/nexo-gcp:$TAG"
gcloud auth configure-docker "${REPO%%/*}" --quiet >/dev/null
c_info "docker build $IMAGE"
docker build --platform linux/amd64 -f "$ROOT/gcp/app/Dockerfile" -t "$IMAGE" "$ROOT"
docker push "$IMAGE" >/dev/null
DIGEST=$(docker inspect --format='{{index .RepoDigests 0}}' "$IMAGE")
[[ "$DIGEST" == *@sha256:* ]] || die "No se obtuvo digest"
sed -i "s#^image *=.*#image         = \"$DIGEST\"#" "$ENV_DIR/gcp-run.tfvars"
save_state GCP_IMAGE "$DIGEST"
c_ok "Imagen: $DIGEST"
