#!/bin/sh
# Called by certbot after every successful issuance or renewal (registered once by `deploy/oci/tls.sh issue`; certbot keeps it in the lineage's renewal file).
# Copies the new certificate and key into the directory the frontend container mounts, then asks Nginx to load them ONLY IF its configuration still tests clean: a bad file
# can therefore never take the site down (the old certificate keeps serving; the hook exits non-zero so certbot reports the failure).
#
# Environment: RENEWED_LINEAGE (set by certbot: .../live/<name>), EBR_HOME (the repository), EBR_TLS_DIR (default $EBR_HOME/tls),
#              EBR_COMPOSE_FILES (default: -f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml), COMPOSE_PROJECT_NAME (default ebr)
set -eu
: "${RENEWED_LINEAGE:?run by certbot}"
HOME_DIR="${EBR_HOME:?set EBR_HOME to the repository directory}"
TLS="${EBR_TLS_DIR:-$HOME_DIR/tls}"
FILES="${EBR_COMPOSE_FILES:--f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml}"
[ -s "$RENEWED_LINEAGE/fullchain.pem" ] && [ -s "$RENEWED_LINEAGE/privkey.pem" ] || { echo "no certificate in $RENEWED_LINEAGE" >&2; exit 1; }
# keep the previous pair, so a bad new one can be put back
cp -p "$TLS/fullchain.pem" "$TLS/fullchain.pem.previous" 2>/dev/null || true
cp -p "$TLS/privkey.pem" "$TLS/privkey.pem.previous" 2>/dev/null || true
cp "$RENEWED_LINEAGE/fullchain.pem" "$TLS/fullchain.pem.new" && cp "$RENEWED_LINEAGE/privkey.pem" "$TLS/privkey.pem.new"
# Nginx runs as uid/gid 101: the key is readable by that group only
if [ "$(id -u)" = 0 ]; then chown root:101 "$TLS/fullchain.pem.new" "$TLS/privkey.pem.new"; fi
chmod 644 "$TLS/fullchain.pem.new"; chmod 640 "$TLS/privkey.pem.new"
mv "$TLS/fullchain.pem.new" "$TLS/fullchain.pem" && mv "$TLS/privkey.pem.new" "$TLS/privkey.pem"
cd "$HOME_DIR"
# shellcheck disable=SC2086
if docker compose $FILES exec -T frontend nginx -t >/dev/null 2>&1; then
  docker compose $FILES exec -T frontend nginx -s reload
  echo "certificate installed and Nginx reloaded"
else
  echo "nginx -t failed with the new certificate; putting the previous pair back" >&2
  [ -s "$TLS/fullchain.pem.previous" ] && cp -p "$TLS/fullchain.pem.previous" "$TLS/fullchain.pem"
  [ -s "$TLS/privkey.pem.previous" ] && cp -p "$TLS/privkey.pem.previous" "$TLS/privkey.pem"
  exit 1
fi
